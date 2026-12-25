from __future__ import annotations

import ast
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from pre_commit_hooks.ast_checks._base import (
    BaseCheck,
    CheckResult,
    FixOutcome,
    FixResult,
    Violation,
    find_ignored_lines,
    find_ignored_lines_and_pytriage_comments,
    find_suppression_usage,
    ignore_pattern_for,
)
from pre_commit_hooks.ast_checks._options import EnumOption

from .analysis import RedundantConversion, decide_candidates
from .candidates import find_candidates
from .confidence import MUTABLE_CONSTRUCTORS, ConfidenceLevel, eligible_constructors, is_exact_match
from .session import get_session, peek_session, record_direct_input_if_session_active

if TYPE_CHECKING:
    from pre_commit_hooks.ast_checks._options import CheckOption

IGNORE_PATTERN = ignore_pattern_for("TR6")

THIRD_PARTY_IGNORE_PATTERN = re.compile(r"#\s*(?:type|pyright|ty)\s*:\s*ignore\b", re.IGNORECASE)

ERROR_CODE = "TR6"
CHECK_ID = "redundant-type-conversion"


def _cache_key(level: ConfidenceLevel, *, collect_suppression_usage: bool) -> str:
    return f"v3:{level.name}:{'tracking' if collect_suppression_usage else 'normal'}"


_SHARED_VALUE_TYPES = (ast.Name, ast.Attribute, ast.Subscript)

_FASTER_COPY_CONSTRUCTORS = frozenset({"list", "dict", "bytearray"})

_SUPPRESSION_HINT = f"Or add '# pytriage: {ERROR_CODE}' to suppress."


def _format_message(conversion: RedundantConversion, source: str) -> str:
    constructor = conversion.candidate.constructor
    argument_type = conversion.argument_type
    if not is_exact_match(argument_type, constructor):
        return (
            f"Redundant `{constructor}(...)` conversion: `ty` sees no difference with or without this wrap here, "
            f"though the argument's own type is `{argument_type}`, not `{constructor}` -- verify before removing. "
            f"{_SUPPRESSION_HINT}"
        )
    argument = conversion.candidate.arg
    if constructor not in MUTABLE_CONSTRUCTORS or not isinstance(argument, _SHARED_VALUE_TYPES):
        return (
            f"Redundant `{constructor}(...)` conversion: the argument is already `{argument_type}`, so "
            f"wrapping it in `{constructor}()` has no effect. {_SUPPRESSION_HINT}"
        )
    receiver = ast.get_source_segment(source, argument)
    rationale = (
        "it states the intent and runs faster" if constructor in _FASTER_COPY_CONSTRUCTORS else "it states the intent"
    )
    return (
        f"Redundant `{constructor}(...)` conversion: `{receiver}` is already `{argument_type}`, so "
        f"`{constructor}({receiver})` only makes a shallow copy. If you don't need a copy, use `{receiver}` directly. "
        f"If you do, use `{receiver}.copy()`: {rationale}. {_SUPPRESSION_HINT}"
    )


class RedundantTypeConversionCheck(BaseCheck):
    __slots__ = ("_level",)

    OPTIONS: ClassVar[tuple[CheckOption, ...]] = (
        EnumOption(
            name="level",
            values=ConfidenceLevel,
            default=ConfidenceLevel.CONSERVATIVE,
            help=(
                "How eagerly redundant-type-conversion (TR6) reports a violation. 'conservative' (default) "
                "flags str/int/float/bool/bytes/frozenset/tuple conversions, only when the wrapped value already "
                "matches that type exactly. 'aggressive' also flags copy-producing conversions "
                "(list/dict/set/bytearray) and a looser match, e.g. an already-list[str] value passed somewhere "
                "only an Iterable[str] is required -- an explicit opt-in to the aliasing/mutation risk a "
                "copy-producing constructor's result can carry."
            ),
        ),
    )

    def __init__(self, level: ConfidenceLevel = ConfidenceLevel.CONSERVATIVE) -> None:
        self._level = level

    @property
    def check_id(self) -> str:
        return CHECK_ID

    @property
    def error_code(self) -> str:
        return ERROR_CODE

    @property
    def cacheable(self) -> bool:
        return False

    @property
    def tracks_direct_inputs(self) -> bool:
        return True

    def get_prefilter_pattern(self) -> list[str] | None:
        from . import daemon  # noqa: PLC0415 -- Load daemon support only when checking its state.

        if daemon.socket_exists_for(Path.cwd()):
            return None
        return [f"{name}(" for name in eligible_constructors(self._level)]

    def check(self, filepath: Path, tree: ast.Module, source: str) -> CheckResult:
        return self._check(filepath, tree, source, collect_suppression_usage=False)

    def check_with_suppression_tracking(self, filepath: Path, tree: ast.Module, source: str) -> CheckResult:
        return self._check(filepath, tree, source, collect_suppression_usage=True)

    def _check(self, filepath: Path, tree: ast.Module, source: str, *, collect_suppression_usage: bool) -> CheckResult:
        candidates = find_candidates(tree, eligible_constructors(self._level))
        if not candidates:
            return CheckResult()

        if collect_suppression_usage:
            ignored_lines, format_suppressed, comments = find_ignored_lines_and_pytriage_comments(
                source, IGNORE_PATTERN, THIRD_PARTY_IGNORE_PATTERN
            )
            pytriage_lines = {
                comment.line
                for comment in comments
                if self.error_code in comment.codes and comment.line not in format_suppressed
            }
            analysis_ignored_lines = ignored_lines - pytriage_lines
        else:
            ignored_lines = find_ignored_lines(source, IGNORE_PATTERN, THIRD_PARTY_IGNORE_PATTERN)
            format_suppressed = set()
            comments = ()
            analysis_ignored_lines = ignored_lines
        if not any(candidate.line not in analysis_ignored_lines for candidate in candidates):
            return CheckResult()

        session = get_session()
        cache_key = _cache_key(self._level, collect_suppression_usage=collect_suppression_usage)
        redundancies = session.cached_redundancies(filepath, source, cache_key)
        if redundancies is None:
            redundant = decide_candidates(
                session, filepath, candidates, source, level=self._level, ignored_lines=analysis_ignored_lines
            )
            redundancies = [(item.line, item.col, _format_message(item, source)) for item in redundant]
            session.cache_redundancies(filepath, source, cache_key, redundancies)

        violations = []
        suppression_usages = []
        for line, col, message in redundancies:
            if line in ignored_lines:
                if collect_suppression_usage:
                    usage = find_suppression_usage(comments, format_suppressed, self.check_id, self.error_code, (line,))
                    if usage is not None:
                        suppression_usages.append(usage)
                continue
            violations.append(
                Violation(
                    check_id=CHECK_ID,
                    error_code=ERROR_CODE,
                    line=line,
                    col=col,
                    message=message,
                    fixable=False,
                )
            )
        return CheckResult(violations, suppression_usages)

    def record_direct_input(self, filepath: Path, source: str) -> None:
        record_direct_input_if_session_active(filepath, source)

    def forget_direct_input(self, filepath: Path) -> None:
        session = peek_session()
        if session is not None:
            session.forget_direct_input(filepath)

    def fix(
        self,
        _filepath: Path,
        violations: list[Violation],
        _source: str,
        _tree: ast.Module,
        _encoding: str = "utf-8",
    ) -> FixResult:
        return FixResult.for_violations(violations, FixOutcome.DECLINED)

    def reconcile_direct_inputs(self, _direct_inputs: list[Path]) -> list[Path]:
        session = peek_session()
        if session is None:
            return []
        return session.reconcile_direct_inputs()
