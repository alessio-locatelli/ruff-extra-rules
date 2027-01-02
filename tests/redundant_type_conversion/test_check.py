from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from typing import NoReturn

import pytest

import pre_commit_hooks.ast_checks.redundant_type_conversion as tri006_module
import pre_commit_hooks.ast_checks.redundant_type_conversion.daemon as daemon_module
from pre_commit_hooks.ast_checks._base import FixOutcome, Violation
from pre_commit_hooks.ast_checks._cli import main
from pre_commit_hooks.ast_checks.redundant_type_conversion import RedundantTypeConversionCheck
from pre_commit_hooks.ast_checks.redundant_type_conversion import base as ty_base
from pre_commit_hooks.ast_checks.redundant_type_conversion.confidence import ConfidenceLevel

from ._helpers import FakeSession


def _fail_if_called() -> NoReturn:
    raise AssertionError("get_session() must not be called")


def test_check_id_and_error_code() -> None:
    check = RedundantTypeConversionCheck()
    assert check.check_id == "redundant-type-conversion"
    assert check.error_code == "TR6"


def test_is_not_cacheable() -> None:
    assert RedundantTypeConversionCheck().cacheable is False


def test_tracks_direct_inputs() -> None:
    assert RedundantTypeConversionCheck().tracks_direct_inputs is True


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        (
            ConfidenceLevel.CONSERVATIVE,
            {"str(", "int(", "float(", "bool(", "bytes(", "frozenset(", "tuple("},
        ),
        (
            ConfidenceLevel.AGGRESSIVE,
            {
                "str(",
                "int(",
                "float(",
                "bool(",
                "bytes(",
                "frozenset(",
                "tuple(",
                "list(",
                "dict(",
                "set(",
                "bytearray(",
            },
        ),
    ],
    ids=["conservative", "aggressive"],
)
def test_prefilter_pattern_matches_the_configured_levels_eligible_constructors(
    level: ConfidenceLevel, expected: set[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(daemon_module, "socket_exists_for", lambda _root: False)
    pattern = RedundantTypeConversionCheck(level=level).get_prefilter_pattern()
    assert pattern is not None
    assert set(pattern) == expected


def test_fix_always_declines() -> None:
    check = RedundantTypeConversionCheck()
    violation = Violation(
        check_id="redundant-type-conversion", error_code="TR6", line=1, col=0, message="x", fixable=False
    )
    assert check.fix(Path("test.py"), [violation], "x = 1\n", ast.parse("x = 1\n")).outcomes == (FixOutcome.DECLINED,)


def test_check_never_calls_get_session_when_the_file_has_no_real_candidate(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "print(1)\n"
    monkeypatch.setattr(tri006_module, "get_session", _fail_if_called)

    violations = RedundantTypeConversionCheck().check(Path("test.py"), ast.parse(source), source)

    assert violations == []


def test_check_never_calls_get_session_when_every_candidate_is_suppressed(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)  # pytriage: TR6\n"
    monkeypatch.setattr(tri006_module, "get_session", _fail_if_called)

    violations = RedundantTypeConversionCheck().check(Path("test.py"), ast.parse(source), source)

    assert violations == []


def _patch_session(monkeypatch: pytest.MonkeyPatch, session: FakeSession) -> None:
    monkeypatch.setattr(tri006_module, "get_session", lambda: session)


def test_forget_direct_input_is_a_no_op_when_no_session_is_active(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ty_base, "peek_session", lambda: None)

    RedundantTypeConversionCheck().forget_direct_input(Path("gone.py"))


def test_forget_direct_input_forwards_to_the_active_session(monkeypatch: pytest.MonkeyPatch) -> None:
    forgotten: list[Path] = []
    session = SimpleNamespace(forget_direct_input=forgotten.append)
    monkeypatch.setattr(ty_base, "peek_session", lambda: session)
    filepath = Path("gone.py")

    RedundantTypeConversionCheck().forget_direct_input(filepath)

    assert forgotten == [filepath]


def test_check_flags_a_redundant_conservative_case(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)\n"
    session = FakeSession(
        diagnostics_by_content={source: frozenset(), "y = x\n": frozenset()},
        hover_by_position={(0, 8): "str"},
    )
    _patch_session(monkeypatch, session)

    violations = RedundantTypeConversionCheck().check(Path("test.py"), ast.parse(source), source)

    assert len(violations) == 1
    assert violations[0].check_id == "redundant-type-conversion"
    assert violations[0].error_code == "TR6"
    assert violations[0].line == 1
    assert violations[0].fixable is False
    assert "str" in violations[0].message
    assert "pytriage: TR6" in violations[0].message


def test_check_reuses_a_cached_result_for_identical_source(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)\n"
    session = FakeSession(
        diagnostics_by_content={source: frozenset(), "y = x\n": frozenset()},
        hover_by_position={(0, 8): "str"},
    )
    _patch_session(monkeypatch, session)
    check = RedundantTypeConversionCheck()

    first = check.check(Path("test.py"), ast.parse(source), source)
    opened_after_first = session.opened_content.copy()
    second = check.check(Path("test.py"), ast.parse(source), source)

    assert second == first
    assert session.opened_content == opened_after_first


def test_check_hedges_the_message_for_a_non_exact_aggressive_match(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)\n"
    session = FakeSession(
        diagnostics_by_content={source: frozenset(), "y = x\n": frozenset()},
        hover_by_position={(0, 8): "LiteralString"},
    )
    _patch_session(monkeypatch, session)

    violations = RedundantTypeConversionCheck(level=ConfidenceLevel.AGGRESSIVE).check(
        Path("test.py"), ast.parse(source), source
    )

    assert len(violations) == 1
    message = violations[0].message
    assert "already `str`" not in message
    assert "LiteralString" in message
    assert "not `str`" in message
    assert "pytriage: TR6" in message


def _copy_hint(constructor: str, receiver: str, argument_type: str, rationale: str) -> str:
    return (
        f"Redundant `{constructor}(...)` conversion: `{receiver}` is already `{argument_type}`, so "
        f"`{constructor}({receiver})` only makes a shallow copy. If you don't need a copy, use `{receiver}` directly. "
        f"If you do, use `{receiver}.copy()`: {rationale}. Or add '# pytriage: TR6' to suppress."
    )


def _no_effect(constructor: str, argument_type: str) -> str:
    return (
        f"Redundant `{constructor}(...)` conversion: the argument is already `{argument_type}`, so "
        f"wrapping it in `{constructor}()` has no effect. Or add '# pytriage: TR6' to suppress."
    )


_FASTER = "it states the intent and runs faster"


@pytest.mark.parametrize(
    ("constructor", "argument", "hover", "expected"),
    [
        ("list", "items", "list[int]", _copy_hint("list", "items", "list[int]", _FASTER)),
        ("dict", "self.config", "dict[str, int]", _copy_hint("dict", "self.config", "dict[str, int]", _FASTER)),
        ("bytearray", 'buffers["raw"]', "bytearray", _copy_hint("bytearray", 'buffers["raw"]', "bytearray", _FASTER)),
        ("set", "tags", "set[str]", _copy_hint("set", "tags", "set[str]", "it states the intent")),
        (
            "list",
            "values",
            "list[int] | list[str]",
            _copy_hint("list", "values", "list[int] | list[str]", _FASTER),
        ),
        ("list", "[1, 2]", "list[int]", _no_effect("list", "list[int]")),
        ("dict", "{key: 1 for key in keys}", "dict[str, int]", _no_effect("dict", "dict[str, int]")),
        ("tuple", "pair", "tuple[int, int]", _no_effect("tuple", "tuple[int, int]")),
        (
            "list",
            "values",
            "Sequence[int]",
            (
                "Redundant `list(...)` conversion: `ty` sees no difference with or without this wrap here, though "
                "the argument's own type is `Sequence[int]`, not `list` -- verify before removing. "
                "Or add '# pytriage: TR6' to suppress."
            ),
        ),
    ],
    ids=[
        "list-name",
        "dict-attribute",
        "bytearray-subscript",
        "set-name",
        "list-union",
        "list-literal",
        "dict-comprehension",
        "tuple-name",
        "list-non-exact",
    ],
)
def test_check_suggests_copy_only_for_a_copy_of_an_existing_mutable_value(
    monkeypatch: pytest.MonkeyPatch, constructor: str, argument: str, hover: str, expected: str
) -> None:
    source = f"y = {constructor}({argument})\n"
    hover_char = len(f"y = {constructor}({argument}") - 1
    session = FakeSession(
        diagnostics_by_content={source: frozenset(), f"y = {argument}\n": frozenset()},
        hover_by_position={(0, hover_char): hover},
    )
    _patch_session(monkeypatch, session)

    violations = RedundantTypeConversionCheck(level=ConfidenceLevel.AGGRESSIVE).check(
        Path("test.py"), ast.parse(source), source
    )

    assert [violation.message for violation in violations] == [expected]


def test_check_honors_pytriage_inline_ignore(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)  # pytriage: TR6\n"
    session = FakeSession(diagnostics_by_content={}, hover_by_position={})
    _patch_session(monkeypatch, session)

    violations = RedundantTypeConversionCheck().check(Path("test.py"), ast.parse(source), source)

    assert violations == []
    assert session.opened_content == []


def test_tracking_check_records_a_pytriage_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)  # pytriage: TR6\n"
    session = FakeSession(
        diagnostics_by_content={source: frozenset(), "y = x  # pytriage: TR6\n": frozenset()},
        hover_by_position={(0, 8): "str"},
    )
    _patch_session(monkeypatch, session)

    check_result = RedundantTypeConversionCheck().check_with_suppression_tracking(
        Path("test.py"), ast.parse(source), source
    )

    assert check_result == []
    assert [(usage.check_id, usage.error_code, usage.line) for usage in check_result.suppression_usages] == [
        ("redundant-type-conversion", "TR6", 1)
    ]


def test_tracking_check_does_not_reuse_normal_analysis_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = "y = str(x)  # pytriage: TR6\nz = int(value)\n"
    session = FakeSession(diagnostics_by_content={}, hover_by_position={})
    _patch_session(monkeypatch, session)
    ignored_lines_seen: list[set[int]] = []

    def decide(
        _session: object,
        _filepath: Path,
        _candidates: object,
        _source: str,
        *,
        level: object,  # noqa: ARG001 -- Match the analysis callback's keyword signature.
        ignored_lines: set[int],
    ) -> list[SimpleNamespace]:
        ignored_lines_seen.append(ignored_lines)
        return [
            SimpleNamespace(
                candidate=SimpleNamespace(constructor="str", arg=ast.Name("x")), line=1, col=4, argument_type="str"
            ),
            SimpleNamespace(
                candidate=SimpleNamespace(constructor="int", arg=ast.Name("value")), line=2, col=4, argument_type="int"
            ),
        ]

    monkeypatch.setattr(tri006_module, "decide_candidates", decide)
    check = RedundantTypeConversionCheck()

    assert check.check(Path("test.py"), ast.parse(source), source)[0].line == 2
    tracked = check.check_with_suppression_tracking(Path("test.py"), ast.parse(source), source)

    assert ignored_lines_seen == [{1}, set()]
    assert [usage.line for usage in tracked.suppression_usages] == [1]
    assert [violation.line for violation in tracked] == [2]


def test_tracking_check_records_each_pytriage_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)  # pytriage: TR6\nz = int(a)  # pytriage: TR6\n"
    session = FakeSession(
        diagnostics_by_content={
            source: frozenset(),
            "y = x  # pytriage: TR6\nz = int(a)  # pytriage: TR6\n": frozenset(),
            "y = str(x)  # pytriage: TR6\nz = a  # pytriage: TR6\n": frozenset(),
        },
        hover_by_position={(0, 8): "str", (1, 8): "int"},
    )
    _patch_session(monkeypatch, session)

    check_result = RedundantTypeConversionCheck().check_with_suppression_tracking(
        Path("test.py"), ast.parse(source), source
    )

    assert check_result == []
    assert [usage.line for usage in check_result.suppression_usages] == [1, 2]


def test_tracking_check_handles_cached_format_suppressed_redundancies(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)  # pytriage: TR6\n# fmt: off\nz = int(a)\n# fmt: on\nw = bool(value)\n"
    session = FakeSession(diagnostics_by_content={}, hover_by_position={})
    redundancies = [
        (1, 8, "str"),
        (3, 8, "int"),
        (5, 8, "bool"),
    ]
    filepath = Path("test.py")
    session.cache_redundancies(
        filepath,
        source,
        tri006_module._cache_key(ConfidenceLevel.CONSERVATIVE, collect_suppression_usage=False),
        redundancies,
    )
    session.cache_redundancies(
        filepath,
        source,
        tri006_module._cache_key(ConfidenceLevel.CONSERVATIVE, collect_suppression_usage=True),
        redundancies,
    )
    _patch_session(monkeypatch, session)
    check = RedundantTypeConversionCheck()

    tracked = check.check_with_suppression_tracking(filepath, ast.parse(source), source)
    direct = check.check(filepath, ast.parse(source), source)

    assert [usage.line for usage in tracked.suppression_usages] == [1]
    assert [violation.line for violation in direct] == [5]


@pytest.mark.parametrize(
    "comment",
    ["# type: ignore", "# pyright: ignore", "# pyright: ignore[reportArgumentType]", "# ty: ignore", "# TY: IGNORE"],
    ids=["type-ignore", "pyright-ignore", "pyright-ignore-code", "ty-ignore", "case-insensitive"],
)
def test_check_skips_a_line_with_a_third_party_suppression_comment(
    monkeypatch: pytest.MonkeyPatch, comment: str
) -> None:
    source = f"y = str(x)  {comment}\n"
    session = FakeSession(diagnostics_by_content={}, hover_by_position={})
    _patch_session(monkeypatch, session)

    violations = RedundantTypeConversionCheck().check(Path("test.py"), ast.parse(source), source)

    assert violations == []
    assert session.opened_content == []


def test_check_does_not_flag_a_line_with_an_unrelated_comment(monkeypatch: pytest.MonkeyPatch) -> None:
    source = "y = str(x)  # not a suppression comment\n"
    session = FakeSession(
        diagnostics_by_content={source: frozenset(), "y = x  # not a suppression comment\n": frozenset()},
        hover_by_position={(0, 8): "str"},
    )
    _patch_session(monkeypatch, session)

    violations = RedundantTypeConversionCheck().check(Path("test.py"), ast.parse(source), source)

    assert len(violations) == 1


def test_end_to_end_through_main_reports_a_violation(
    git_worktree: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    source = "y = str(x)\n"
    filepath = git_worktree / "module.py"
    filepath.write_text(source)

    session = FakeSession(
        diagnostics_by_content={source: frozenset(), "y = x\n": frozenset()},
        hover_by_position={(0, 8): "str"},
    )
    _patch_session(monkeypatch, session)

    exit_code = main([str(filepath), "--select=redundant-type-conversion"])

    assert exit_code == 1
    assert "TR6" in capsys.readouterr().err
