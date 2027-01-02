from __future__ import annotations

from enum import Enum, auto
from functools import partial
from typing import TYPE_CHECKING, ClassVar

from pre_commit_hooks.ast_checks._base import (
    CheckResult,
    FixOutcome,
    FixResult,
    SuppressionUsage,
    Violation,
    byte_col_to_char_col,
    find_ignored_lines_and_pytriage_comments,
    ignore_pattern_for,
    record_suppression_usage_if_ignored,
    split_lines_like_ast,
)
from pre_commit_hooks.ast_checks._options import EnumOption
from pre_commit_hooks.ast_checks.redundant_type_conversion.base import TyCheck

from .analysis import Finding, OverlyBroadReturnTypeLevel, find_findings
from .catalog import PREFILTER_PATTERNS
from .inference import infer_return

if TYPE_CHECKING:
    import ast
    from pathlib import Path

    from pre_commit_hooks.ast_checks._options import CheckOption

CHECK_ID = "overly-broad-return-type"
ERROR_CODE = "TR13"
IGNORE_PATTERN = ignore_pattern_for(ERROR_CODE)


def _message(finding: Finding) -> str:
    advice = (
        f"use `{finding.suggestion}`" if finding.suggestion is not None else f"use a `{finding.concrete}` annotation"
    )
    return (
        f"Return type `{finding.annotation}` is broader than `{finding.concrete}`, "
        f"the only type this function returns{' besides `None`' if finding.returns_none else ''}; {advice}. "
        f"Or add '# pytriage: {ERROR_CODE}' to suppress."
    )


class Inference(Enum):
    SYNTAX = auto()
    TY = auto()


class OverlyBroadReturnTypeCheck(TyCheck):
    __slots__ = ("_inference", "_level")

    OPTIONS: ClassVar[tuple[CheckOption, ...]] = (
        EnumOption(
            name="inference",
            values=Inference,
            default=Inference.SYNTAX,
            help="Use syntax alone (default) or ask ty about unresolved returns.",
        ),
        EnumOption(
            name="level",
            values=OverlyBroadReturnTypeLevel,
            default=OverlyBroadReturnTypeLevel.CONSERVATIVE,
            help=(
                "Which functions overly-broad-return-type (TR13) checks. "
                "'conservative' (default) checks functions and methods that no subclass can override; "
                "'aggressive' also checks other methods that neither override nor are overridden in the same file."
            ),
        ),
    )

    def __init__(
        self,
        level: OverlyBroadReturnTypeLevel = OverlyBroadReturnTypeLevel.CONSERVATIVE,
        inference: Inference = Inference.SYNTAX,
    ) -> None:
        self._inference = inference
        self._level = level

    @property
    def check_id(self) -> str:
        return CHECK_ID

    @property
    def error_code(self) -> str:
        return ERROR_CODE

    @property
    def cacheable(self) -> bool:
        return self._inference is Inference.SYNTAX

    @property
    def tracks_direct_inputs(self) -> bool:
        return not self.cacheable

    def get_prefilter_pattern(self) -> list[str] | None:
        return list(PREFILTER_PATTERNS) if self.cacheable else None

    def check(self, filepath: Path, tree: ast.Module, source: str) -> CheckResult:
        infer = None if self.cacheable else partial(infer_return, filepath, source)
        findings = find_findings(tree, self._level, infer)
        if not findings:
            return CheckResult()
        ignored_lines, format_suppressed, comments = find_ignored_lines_and_pytriage_comments(source, IGNORE_PATTERN)
        lines = split_lines_like_ast(source)
        violations: list[Violation] = []
        suppression_usages: list[SuppressionUsage] = []
        for finding in findings:
            if record_suppression_usage_if_ignored(
                suppression_usages,
                comments,
                ignored_lines=ignored_lines,
                format_suppressed=format_suppressed,
                check_id=CHECK_ID,
                error_code=ERROR_CODE,
                candidate_lines=finding.candidate_lines,
            ):
                continue
            violations.append(
                Violation(
                    check_id=CHECK_ID,
                    error_code=ERROR_CODE,
                    line=finding.node.lineno,
                    col=byte_col_to_char_col(lines[finding.node.lineno - 1], finding.node.col_offset),
                    message=_message(finding),
                    fixable=False,
                )
            )
        return CheckResult(violations, suppression_usages)

    def fix(
        self,
        _filepath: Path,
        violations: list[Violation],
        _source: str,
        _tree: ast.Module,
        _encoding: str = "utf-8",
    ) -> FixResult:
        return FixResult.for_violations(violations, FixOutcome.DECLINED)
