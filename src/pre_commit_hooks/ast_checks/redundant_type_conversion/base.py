from __future__ import annotations

from typing import TYPE_CHECKING

from pre_commit_hooks.ast_checks._base import BaseCheck

from .session import peek_session, record_direct_input_if_session_active

if TYPE_CHECKING:
    from pathlib import Path


class TyCheck(BaseCheck):
    __slots__ = ()

    def record_direct_input(self, filepath: Path, source: str) -> None:
        if self.tracks_direct_inputs:
            record_direct_input_if_session_active(filepath, source)

    def forget_direct_input(self, filepath: Path) -> None:
        session = peek_session()
        if session is not None:
            session.forget_direct_input(filepath)

    def reconcile_direct_inputs(self, _direct_inputs: list[Path]) -> list[Path]:
        if not self.tracks_direct_inputs:
            return []
        session = peek_session()
        if session is None:
            return []
        return session.reconcile_direct_inputs()
