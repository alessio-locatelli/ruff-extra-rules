from __future__ import annotations

from typing import TYPE_CHECKING

from pre_commit_hooks.ast_checks.redundant_type_conversion.confidence import split_top_level
from pre_commit_hooks.ast_checks.redundant_type_conversion.session import get_session

from .catalog import CONSTRUCTORS

if TYPE_CHECKING:
    import ast
    from pathlib import Path

    from .catalog import ConcreteType

_TYPES = {item.name: item for item in CONSTRUCTORS.values()}


def infer_return(filepath: Path, source: str, statement: ast.Return) -> ConcreteType | None:
    session = get_session()
    line = statement.lineno
    col = statement.col_offset
    key = f"TR13:{line}:{col}"
    cached = session.cached_redundancies(filepath, source, key)
    if cached is not None:
        return _TYPES[cached[0][2]] if cached else None
    assert statement.end_lineno is not None
    assert statement.end_col_offset is not None
    source_bytes = source.encode()
    lines = source_bytes.splitlines(keepends=True)
    start = sum(map(len, lines[: line - 1])) + col
    end = sum(map(len, lines[: statement.end_lineno - 1])) + statement.end_col_offset
    name = "_tr13"
    while name in source:
        name += "_"
    value = source_bytes[start + len("return") : end].decode()
    prefix = source_bytes[:start].decode()
    suffix = source_bytes[end:].decode()
    binding = f"{name} = ({value})"
    position = len(lines[line - 1][:col].decode().encode("utf-16-le")) // 2
    with session.analysis_transaction():
        try:
            session.open_or_update(filepath, f"{prefix}{binding}; return {name}{suffix}")
            hover = session.hover(filepath, line - 1, position)
            if not hover:
                return None
            head, _, _ = hover.partition("[")
            concrete = _TYPES.get(head) if all(len(split_top_level(hover, op)) == 1 for op in ("|", "&")) else None
            if concrete:
                module, kind = concrete.qualified_name
                before = f"{prefix}{binding}; import builtins as {name}_b, {module} as {name}_m; return "
                probe = f"{before}{name} if not {name}_b.isinstance({name}, {name}_m.{kind}) else None{suffix}"
                session.open_or_update(filepath, probe)
                offset = len(before.rsplit("\n", 1)[-1].encode("utf-16-le")) // 2
                narrowed = session.hover(filepath, statement.end_lineno - 1, offset)
                if not narrowed:
                    return None
                if narrowed != "Never":
                    concrete = None
        finally:
            session.finalize(filepath, source)
    session.cache_redundancies(filepath, source, key, [(line, col, concrete.name)] if concrete else [])
    return concrete
