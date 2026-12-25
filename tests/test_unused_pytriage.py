from __future__ import annotations

import ast
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from pre_commit_hooks.ast_checks._base import (
    ASTCheck,
    BaseCheck,
    CheckResult,
    CheckUnavailableError,
    FixOutcome,
    FixResult,
    SuppressionUsage,
    Violation,
)
from pre_commit_hooks.ast_checks._cli import main
from pre_commit_hooks.ast_checks._orchestrator import CheckOrchestrator, load_checks
from pre_commit_hooks.ast_checks.excessive_blank_lines import ExcessiveBlankLinesCheck
from pre_commit_hooks.ast_checks.meaningless_vars import MeaninglessVarsCheck, MeaninglessVarsLevel
from pre_commit_hooks.ast_checks.unused_pytriage import UnusedPytriageCheck
from pre_commit_hooks.ast_checks.validate_function_name import ValidateFunctionNameCheck

if TYPE_CHECKING:
    from collections.abc import Callable


class _CacheableRerunCheck(BaseCheck):
    __slots__ = ("_suppression_usage_line", "_violation_line")

    def __init__(self, *, violation_line: int | None, suppression_usage_line: int | None) -> None:
        self._violation_line = violation_line
        self._suppression_usage_line = suppression_usage_line

    @property
    def check_id(self) -> str:
        return "cacheable-check"

    @property
    def error_code(self) -> str:
        return "TR97"

    def get_prefilter_pattern(self) -> list[str] | None:
        return None

    def check(self, _filepath: Path, _tree: ast.Module, source: str) -> CheckResult:
        if "# fixed" in source or self._violation_line is None:
            return CheckResult()
        suppression_usages = (
            ()
            if self._suppression_usage_line is None
            else (SuppressionUsage(self.check_id, self.error_code, self._suppression_usage_line),)
        )
        return CheckResult(
            [Violation(self.check_id, self.error_code, self._violation_line, 0, "needs fixing", fixable=False)],
            suppression_usages,
        )


class _AlwaysFixingRerunCheck(BaseCheck):
    __slots__ = ("_replacement", "_suppression_usage_line", "_violation_line")

    def __init__(
        self,
        *,
        violation_line: int,
        suppression_usage_line: int | None,
        replacement: tuple[str, str] | None = None,
    ) -> None:
        self._violation_line = violation_line
        self._suppression_usage_line = suppression_usage_line
        self._replacement = replacement

    @property
    def check_id(self) -> str:
        return "always-fixing-check"

    @property
    def error_code(self) -> str:
        return "TR98"

    @property
    def cacheable(self) -> bool:
        return False

    def get_prefilter_pattern(self) -> list[str] | None:
        return None

    def check(self, _filepath: Path, _tree: ast.Module, source: str) -> CheckResult:
        if "# fixed" in source:
            return CheckResult()
        return CheckResult(
            [Violation(self.check_id, self.error_code, self._violation_line, 0, "needs fixing", fixable=True)]
        )

    def check_with_suppression_tracking(self, filepath: Path, tree: ast.Module, source: str) -> CheckResult:
        suppression_usages = (
            ()
            if self._suppression_usage_line is None
            else (SuppressionUsage(self.check_id, self.error_code, self._suppression_usage_line),)
        )
        return CheckResult(self.check(filepath, tree, source), suppression_usages)

    def fix(
        self, filepath: Path, violations: list[Violation], source: str, _tree: ast.Module, _encoding: str = "utf-8"
    ) -> FixResult:
        if self._replacement is None:
            fixed_source = source + "# fixed\n"
        else:
            fixed_source = source.replace(*self._replacement) + "# fixed\n"
        filepath.write_text(fixed_source)
        return FixResult.for_violations(violations, FixOutcome.APPLIED)


class _RecordingRerunAudit(UnusedPytriageCheck):
    __slots__ = ("_report_with_usages", "calls")

    def __init__(self, *, report_with_usages: bool) -> None:
        self._report_with_usages = report_with_usages
        self.calls: list[tuple[tuple[SuppressionUsage, ...], frozenset[str]]] = []

    def check_with_suppression_usage(
        self, _source: str, usages: tuple[SuppressionUsage, ...], active_error_codes: frozenset[str]
    ) -> CheckResult:
        self.calls.append((usages, active_error_codes))
        if self._report_with_usages or not usages:
            return CheckResult([Violation(self.check_id, self.error_code, 1, 0, "unused", fixable=False)])
        return CheckResult()


def _make_cacheable_rerun_check(
    *, violation_line: int | None, suppression_usage_line: int | None
) -> _CacheableRerunCheck:
    return _CacheableRerunCheck(violation_line=violation_line, suppression_usage_line=suppression_usage_line)


def _make_always_fixing_rerun_check(
    *, violation_line: int, suppression_usage_line: int | None, replacement: tuple[str, str] | None = None
) -> _AlwaysFixingRerunCheck:
    return _AlwaysFixingRerunCheck(
        violation_line=violation_line, suppression_usage_line=suppression_usage_line, replacement=replacement
    )


def _make_recording_rerun_audit(*, report_with_usages: bool) -> _RecordingRerunAudit:
    return _RecordingRerunAudit(report_with_usages=report_with_usages)


def test_unused_pytriage_reports_redundant_known_suppression(
    git_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("def example():\n    result = 1  # pytriage: TR1\n    return result\n")

    assert (
        main(
            [
                str(filepath),
                "--select",
                "meaningless-vars,unused-pytriage",
            ]
        )
        == 1
    )

    assert "TR8" in capsys.readouterr().err


def test_unused_pytriage_reports_a_code_on_a_non_candidate_line(
    git_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("while True:  # pytriage: TR1\n    break\n")

    assert main([str(filepath), "--select", "meaningless-vars,unused-pytriage", "--no-fix"]) == 1
    assert "TR8" in capsys.readouterr().err


def test_unused_pytriage_alone_does_not_audit_inactive_checks(
    git_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("def example():\n    result = 1  # pytriage: TR1\n    return result\n")

    assert main([str(filepath), "--select", "unused-pytriage"]) == 0
    assert capsys.readouterr().err == ""


def test_unused_pytriage_is_opt_in_by_default() -> None:
    assert "unused-pytriage" not in {check.check_id for check in load_checks()}
    assert "unused-pytriage" in {check.check_id for check in load_checks(select={"unused-pytriage"})}


def test_unused_pytriage_keeps_a_used_suppression_clean(git_worktree: Path, capsys: pytest.CaptureFixture[str]) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("def example():\n    result = get_result()  # pytriage: TR1\n    return result\n")

    assert (
        main([str(filepath), "--select", "meaningless-vars,unused-pytriage", "--meaningless-vars-level", "aggressive"])
        == 0
    )
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(
    "comment",
    ["# pytriage: TR1,TR1", "# pytriage: TR99", "# pytriage: TR8"],
    ids=["duplicate", "unknown", "self"],
)
def test_unused_pytriage_ignores_non_reportable_entries(
    git_worktree: Path, capsys: pytest.CaptureFixture[str], comment: str
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text(f"def example():\n    result = 42  {comment}\n    return result\n")

    assert main([str(filepath), "--select", "meaningless-vars,unused-pytriage"]) == (1 if "TR1" in comment else 0)
    if "TR1" in comment:
        assert "TR1, TR1" in capsys.readouterr().err
    else:
        assert capsys.readouterr().err == ""


def test_unused_pytriage_does_not_audit_format_suppressed_comments(
    git_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("# fmt: off\ndef example():\n    result = 42  # pytriage: TR1\n    return result\n# fmt: on\n")

    assert main([str(filepath), "--select", "meaningless-vars,unused-pytriage"]) == 0
    assert capsys.readouterr().err == ""


def test_unused_pytriage_reports_at_the_final_location_after_other_fixes(
    git_worktree: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text('"""Doc."""\n\n\n\ndef example():\n    result = 42  # pytriage: TR1\n    return result\n')

    assert (
        main(
            [
                str(filepath),
                "--select",
                "excessive-blank-lines,meaningless-vars,unused-pytriage",
                "--fix",
            ]
        )
        == 1
    )
    assert ":5:18: TR8:" in capsys.readouterr().err


@pytest.mark.parametrize(
    "second_select",
    [
        pytest.param({"meaningless-vars", "unused-pytriage"}, id="audit"),
        pytest.param({"meaningless-vars"}, id="plain"),
    ],
)
def test_unused_pytriage_uses_cached_suppression_usage(
    git_worktree: Path, monkeypatch: pytest.MonkeyPatch, second_select: set[str]
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("def example():\n    result = get_result()  # pytriage: TR1\n    return result\n")
    cache_dir = git_worktree / "cache"
    check_args = {"meaningless-vars": {"level": MeaninglessVarsLevel.AGGRESSIVE}}
    checks = load_checks(select={"meaningless-vars", "unused-pytriage"}, check_args=check_args)

    first = CheckOrchestrator(checks=checks, cache_dir=cache_dir)
    assert first.process_files([str(filepath)]) == {}

    def fail_if_called(*_args: object, **_kwargs: object) -> list[object]:
        raise AssertionError("meaningless-vars should be served from its cache")

    monkeypatch.setattr(MeaninglessVarsCheck, "_check", fail_if_called)
    second = CheckOrchestrator(checks=load_checks(select=second_select, check_args=check_args), cache_dir=cache_dir)
    assert second.process_files([str(filepath)]) == {}


def test_unused_pytriage_ignores_a_cache_entry_written_without_the_audit(git_worktree: Path) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("def get_rows():  # pytriage: TR4\n    for row in ():\n        yield row\n")
    cache_dir = git_worktree / "cache"

    CheckOrchestrator(checks=load_checks(select={"validate-function-name"}), cache_dir=cache_dir).process_files(
        [str(filepath)]
    )
    violations = CheckOrchestrator(
        checks=load_checks(select={"validate-function-name", "unused-pytriage"}), cache_dir=cache_dir
    ).process_files([str(filepath)])

    assert violations == {}


def test_unused_pytriage_supports_checks_with_a_default_tracking_hook(git_worktree: Path) -> None:
    class PlainCheck(BaseCheck):
        @property
        def check_id(self) -> str:
            return "plain-check"

        @property
        def error_code(self) -> str:
            return "TR99"

        @property
        def cacheable(self) -> bool:
            return False

        def get_prefilter_pattern(self) -> list[str]:
            return ["# pytriage:"]

        def check(self, _filepath: Path, _tree: ast.Module, _source: str) -> CheckResult:
            return CheckResult([], [SuppressionUsage("plain-check", "TR99", 2)])

    filepath = git_worktree / "module.py"
    filepath.write_text("x = 1\n# pytriage: TR99\n")

    assert (
        CheckOrchestrator(checks=[cast("ASTCheck", PlainCheck()), UnusedPytriageCheck()]).process_files([str(filepath)])
        == {}
    )


def test_unused_pytriage_failure_is_recorded(git_worktree: Path) -> None:
    class FailingAudit(UnusedPytriageCheck):
        __slots__ = ()

        def check_with_suppression_usage(
            self, _source: str, _usages: tuple[SuppressionUsage, ...], _active_error_codes: frozenset[str]
        ) -> CheckResult:
            raise RuntimeError("audit failed")

    filepath = git_worktree / "module.py"
    filepath.write_text("x = 1  # pytriage: TR99\n")
    orchestrator = CheckOrchestrator(checks=[FailingAudit()])

    assert orchestrator.process_files([str(filepath)]) == {}
    assert orchestrator.rule_failures == [(str(filepath), "unused-pytriage")]


def test_unused_pytriage_refresh_records_an_audit_failure_after_fix(git_worktree: Path) -> None:
    class FailingRefreshAudit(UnusedPytriageCheck):
        __slots__ = ("calls",)

        def __init__(self) -> None:
            self.calls = 0

        def check_with_suppression_usage(
            self, source: str, usages: tuple[SuppressionUsage, ...], active_error_codes: frozenset[str]
        ) -> CheckResult:
            self.calls += 1
            if self.calls == 2:
                raise RuntimeError("refresh audit failed")
            return super().check_with_suppression_usage(source, usages, active_error_codes)

    filepath = git_worktree / "module.py"
    filepath.write_text('"""Doc."""  # pytriage: TR99\n\n\n\ndef example() -> str:\n    return "hi"\n')
    audit = FailingRefreshAudit()
    orchestrator = CheckOrchestrator(checks=[ExcessiveBlankLinesCheck(), audit], fix_mode=True)

    orchestrator.process_files([str(filepath)])

    assert audit.calls == 2
    assert orchestrator.rule_failures == [(str(filepath), "unused-pytriage")]


def test_unused_pytriage_rerun_retains_always_rerun_suppression_context(git_worktree: Path) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("x = 1  # pytriage: TR99\n")
    cache_dir = git_worktree / "cache"
    cacheable_check = cast("ASTCheck", _make_cacheable_rerun_check(violation_line=None, suppression_usage_line=None))
    CheckOrchestrator(checks=[cacheable_check, UnusedPytriageCheck()], cache_dir=cache_dir).process_files(
        [str(filepath)]
    )
    audit = _make_recording_rerun_audit(report_with_usages=True)

    violations = CheckOrchestrator(
        checks=[
            cacheable_check,
            _make_always_fixing_rerun_check(violation_line=1, suppression_usage_line=1),
            audit,
        ],
        cache_dir=cache_dir,
        fix_mode=True,
    ).process_files([str(filepath)])

    assert audit.calls[-1] == ((SuppressionUsage("always-fixing-check", "TR98", 1),), frozenset({"TR97", "TR98"}))
    violations_for_file = violations[str(filepath)]
    assert [violation.check_id for violation in violations_for_file].count("unused-pytriage") == 1
    assert [violation.check_id for violation in violations_for_file].count("always-fixing-check") == 1


def test_unused_pytriage_rerun_discards_stale_cached_usage_after_always_fix(
    git_worktree: Path,
) -> None:
    filepath = git_worktree / "module.py"
    filepath.write_text("x = 1  # pytriage: TR97\nbad = 1\n")
    cache_dir = git_worktree / "cache"
    cacheable_check = cast("ASTCheck", _make_cacheable_rerun_check(violation_line=2, suppression_usage_line=1))
    CheckOrchestrator(checks=[cacheable_check, UnusedPytriageCheck()], cache_dir=cache_dir).process_files(
        [str(filepath)]
    )
    audit = _make_recording_rerun_audit(report_with_usages=False)

    violations = CheckOrchestrator(
        checks=[
            cacheable_check,
            _make_always_fixing_rerun_check(
                violation_line=2, suppression_usage_line=None, replacement=("bad = 1", "good = 1")
            ),
            audit,
        ],
        cache_dir=cache_dir,
        fix_mode=True,
    ).process_files([str(filepath)])

    assert audit.calls[-1] == ((), frozenset({"TR97", "TR98"}))
    assert [violation.check_id for violation in violations[str(filepath)]] == [
        "always-fixing-check",
        "cacheable-check",
        "unused-pytriage",
    ]
    assert "# pytriage: TR97" in filepath.read_text()


@pytest.fixture
def patch_parsed_source(
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[[tuple[str, ast.Module] | None], None]:
    def patch(parsed: tuple[str, ast.Module] | None) -> None:
        monkeypatch.setattr(CheckOrchestrator, "_parsed_source", lambda _self, _filepath: parsed)

    return patch


def test_unused_pytriage_refresh_handles_a_missing_file(
    tmp_path: Path, patch_parsed_source: Callable[[tuple[str, ast.Module] | None], None]
) -> None:
    filepath = tmp_path / "module.py"
    orchestrator = CheckOrchestrator(checks=[])
    patch_parsed_source(None)
    violations_result = CheckResult([Violation("test", "TR99", 1, 0, "message", fixable=False)])

    orchestrator._refresh_unused_pytriage(filepath, [], [UnusedPytriageCheck()], violations_result)

    assert violations_result == [Violation("test", "TR99", 1, 0, "message", fixable=False)]
    assert orchestrator.rule_failures == []


def test_unused_pytriage_refresh_skips_an_unavailable_check(
    tmp_path: Path, patch_parsed_source: Callable[[tuple[str, ast.Module] | None], None]
) -> None:
    filepath = tmp_path / "module.py"
    orchestrator = CheckOrchestrator(checks=[])
    orchestrator._unavailable_check_ids.add("unavailable")

    class UnavailableCheck:
        check_id = "unavailable"
        error_code = "TR99"

    patch_parsed_source(("x = 1\n", ast.parse("x = 1\n")))
    violations_result = CheckResult([Violation("test", "TR99", 1, 0, "message", fixable=False)])
    orchestrator._refresh_unused_pytriage(
        filepath, [cast("ASTCheck", UnavailableCheck())], [UnusedPytriageCheck()], violations_result
    )

    assert violations_result == [Violation("test", "TR99", 1, 0, "message", fixable=False)]
    assert orchestrator.rule_failures == []


@pytest.mark.parametrize(
    "case",
    [
        (RuntimeError("refresh failed"), "failing-check", True, []),
        (
            CheckUnavailableError("refresh unavailable"),
            "unavailable-check",
            False,
            [("unavailable-check", "refresh unavailable")],
        ),
    ],
    ids=["failure", "unavailable"],
)
def test_unused_pytriage_refresh_records_check_outcomes(
    tmp_path: Path,
    patch_parsed_source: Callable[[tuple[str, ast.Module] | None], None],
    case: tuple[Exception, str, bool, list[tuple[str, str]]],
) -> None:
    raised, expected_check_id, expect_rule_failure, expected_unavailable = case
    filepath = tmp_path / "module.py"
    orchestrator = CheckOrchestrator(checks=[])

    class RaisedCheck:
        error_code = "TR99"

        @property
        def check_id(self) -> str:
            return expected_check_id

        @staticmethod
        def check_with_suppression_tracking(_filepath: Path, _tree: object, _source: str) -> CheckResult:
            raise raised

    patch_parsed_source(("x = 1\n", ast.parse("x = 1\n")))
    orchestrator._refresh_unused_pytriage(
        filepath, [cast("ASTCheck", RaisedCheck())], [UnusedPytriageCheck()], CheckResult()
    )

    assert orchestrator.rule_failures == ([(filepath.as_posix(), expected_check_id)] if expect_rule_failure else [])
    assert orchestrator.unavailable_checks == expected_unavailable


def test_unused_pytriage_fix_declines() -> None:
    violation = Violation("unused-pytriage", "TR8", 1, 0, "unused", fixable=False)

    fix_result = UnusedPytriageCheck().fix(Path("test.py"), [violation], "x = 1\n", ast.parse("x = 1\n"))

    assert fix_result.outcomes == (FixOutcome.DECLINED,)


@pytest.mark.parametrize(
    ("source", "expected_lines"),
    [
        ("def get_total(numbers):  # pytriage: TR4\n    return sum(numbers)\n", [1]),
        (
            (
                "def get_total(numbers):  # pytriage: TR4\n"
                "    return sum(numbers)\n"
                "def get_max(numbers):  # pytriage: TR4\n"
                "    return max(numbers)\n"
            ),
            [1, 3],
        ),
        (
            (
                "def get_total(numbers):  # pytriage: TR4\n"
                "    return sum(numbers)\n"
                "# fmt: off\n"
                "def get_max(numbers):\n"
                "    return max(numbers)\n"
                "# fmt: on\n"
            ),
            [1],
        ),
    ],
    ids=["single", "multiple", "format-suppressed"],
)
def test_validate_function_name_records_pytriage_usage(source: str, expected_lines: list[int]) -> None:
    check_result = ValidateFunctionNameCheck().check_with_suppression_tracking(
        Path("test.py"), ast.parse(source), source
    )

    assert check_result == []
    assert [(usage.check_id, usage.error_code, usage.line) for usage in check_result.suppression_usages] == [
        ("validate-function-name", "TR4", line) for line in expected_lines
    ]


def test_validate_function_name_tracks_a_suppression_alongside_an_unsuppressed_suggestion() -> None:
    source = (
        "def get_total(numbers):  # pytriage: TR4\n"
        "    return sum(numbers)\n"
        "def get_max(numbers):\n"
        "    return max(numbers)\n"
    )

    check_result = ValidateFunctionNameCheck().check_with_suppression_tracking(
        Path("test.py"), ast.parse(source), source
    )

    assert [(usage.check_id, usage.error_code, usage.line) for usage in check_result.suppression_usages] == [
        ("validate-function-name", "TR4", 1)
    ]
    assert [violation.error_code for violation in check_result] == ["TR4"]
