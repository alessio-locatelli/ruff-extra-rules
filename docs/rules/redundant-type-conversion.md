# redundant-type-conversion (TR6)

Flags a builtin type/collection conversion call — `str(...)`, `list(...)`, and similar — that `ty` considers redundant given the real, statically-known type of the value it wraps, including when that value's type is declared in a different file.

## Why?

A conversion call like `str(x)` or `list(bar)` sometimes wraps a value that's already exactly the type being converted to. That adds indirection without changing anything. This check catches that case even when it spans a call site and an imported function's own parameter type — the same value passed into a function whose parameter is already the right type.

## Prerequisite: `ty`

This check delegates detection to [Astral's `ty`](https://github.com/astral-sh/ty) type checker, run as a background language-server process. It needs `ty` available on `PATH`:

```bash
uv tool install ty
```

or as your own project's dev dependency. If `ty` isn't found, or an installed `ty` doesn't behave the way this check expects, the check fails as soon as a file actually gives it something to flag, with a message explaining which of the two happened and what to do about it — never a silent, empty result. A run over files with nothing for this check to report never needs `ty` at all.

Run this check with your project's own virtual environment active. `ty` resolves whichever version is first on `PATH` at that moment, and needs your project's own dependencies importable to correctly infer their types — an inactive shell can silently pick up a different, unrelated `ty` install (with different diagnostics, since `ty` is pre-1.0) instead of the one pinned as your project's own dev dependency.

Also run it from inside the project being checked. `ty` resolves its own workspace root from the current working directory, so invoking this check's CLI directly (rather than through prek/pre-commit, which always runs a hook from the repo it's checking) against a file outside the current directory points `ty` at the wrong project — it won't see that project's own dependencies or configuration, which can change its diagnostics. If a file falls entirely outside the resolved project root, this check can't get any diagnostics for it at all; rather than treat that silence as "nothing to report," it skips the file and logs a warning explaining why. The same applies if `ty`'s own project configuration excludes the file from its checked scope (for example, a project that keeps `tests/` outside `ty`'s enforcement surface) — this check verifies `ty` is actually checking a file before trusting its silence, and skips the file with a warning otherwise. That verification probes two unrelated diagnostic rules (an invalid assignment and an invalid argument type); if a project's `ty` config disables both of those specific rules, the probe can't tell that apart from the file being out of scope, and this check skips the file with the same warning even though `ty` is actually checking it. This is a known, accepted limitation — disabling both rules at once is not a configuration we've seen in practice.

This check keeps `ty` running in a small background process, stored under your project's own `.cache/pre_commit_hooks/` directory (see "Cross-file coverage" below for why). If your environment can't run a background process that outlives the current commit — some sandboxed CI runners, for example — this check falls back to a private, per-commit `ty` session automatically; you don't need to configure anything either way.

## Example

```python
# pkg/callee.py
def takes_list(items: list[int]) -> int: ...


# caller.py
from pkg.callee import takes_list


def process(bar: list[int]) -> None:
    takes_list(list(bar))  # Redundant: bar is already list[int]
```

```python
def echo(value: str) -> str:
    return str(value)  # Redundant: value is already str
```

## Reporting level

`--redundant-type-conversion-level={conservative,aggressive}` (default `conservative`) controls how broadly a conversion is flagged:

- **`conservative`** (default): flags only the lowest-risk conversions — `str`, `int`, `float`, `bool`, `bytes`, `frozenset`, and `tuple` — and only when the wrapped value is already exactly that type. These seven avoid mutable-copy semantics: none of them produce a mutable result, so removing the call can't turn a distinct copy into a shared, mutable reference. (`tuple` and `frozenset` do return the same object as their argument when it's already exactly that type, but since both are immutable, that shared identity is harmless.) "already exactly that type" is a static/declared type, not a runtime guarantee — a value declared `int` that's actually holding a `bool` (or another subclass) at runtime is a case this level can't distinguish, and removing the conversion there would change the runtime value.
- **`aggressive`**: also flags `list`, `dict`, `set`, and `bytearray` conversions, and a broader class of matches where the wrapped value merely satisfies what the surrounding code expects rather than matching it exactly (e.g. passing an already-`list[str]` value somewhere only an `Iterable[str]` is required). These four constructors normally produce an independent copy of their argument — flagging them by default risks reporting a conversion that's redundant to a type checker but not to code that relies on that copy being distinct from the original (e.g. mutating one without affecting the other, or relying on it to deduplicate). `aggressive` also broadens matching enough that it can occasionally flag a conversion whose wrapped value isn't really compatible with the constructor at all, when the surrounding code accepts a very wide range of types (e.g. assigning to something typed `object`) and so doesn't distinguish one from the other either way — review a `aggressive`-only report before removing the call.

When `aggressive` reports `list(x)`, `dict(x)`, `set(x)`, or `bytearray(x)` and `x` already has that type, the conversion only makes a shallow copy. If you don't need the copy, use `x` directly. If you do, write `x.copy()`: it says a copy is intended, it isn't reported, and for `list`, `dict`, and `bytearray` it's faster.

This check has its own dedicated `ruff-extra-rules-ty` hook (see the main [README](../../README.md#installation)) rather than running through `ruff-extra-rules` itself: it shares one persistent `ty` session across files (see "Cross-file coverage" below), so it runs as a single serial process instead of alongside pre-commit/prek's own parallel-batched workers.

```yaml
- id: ruff-extra-rules-ty
```

```yaml
# Also catch copy-producing and structural-match conversions:
- id: ruff-extra-rules-ty
  args: [--redundant-type-conversion-level=aggressive]
```

This check does not support `--fix` — it only reports.

## Cross-file coverage

Catching a redundant conversion at a call site whose parameter type is declared in another file needs both files examined together — but not necessarily in the same commit. This check keeps a small background process running between commits specifically for this: once it has seen both the call site and the file whose signature changed at least once, a later commit that only touches the signature still re-examines every call site that depends on it, with no extra configuration needed. The background process is scoped to your project, stops itself automatically after a period of inactivity, and restarts transparently if `ty` itself gets upgraded.

The very first time this check runs in a project, or after the background process has been idle long enough to stop itself, it hasn't seen every file yet — a conversion depending on a file it's never examined won't be caught until that file is checked at least once. Running this check over the whole project once, for example `pre-commit run --all-files`, gives it full cross-file coverage immediately rather than waiting for normal commits to build it up.

## Suppression

```python
def echo(value: str) -> str:
    return str(value)  # pytriage: TR6
```

A line already carrying a third-party type-checker suppression comment — `# type: ignore`, `# pyright: ignore`, `# ty: ignore` — is never flagged either, so a suppression you've already placed for an unrelated reason can't get misreported as a redundant conversion.

## Coverage

A conversion is only examined when the value it wraps is a plain name, attribute, subscript, or literal — a number, `True`/`False`, a string, or a list/dict/set/tuple literal. A compound argument — `str(root / name)`, `list(a or b)`, `str(get_value())` — is left alone, so a necessary conversion around one is never reported.

`ty`'s diagnostics can't see a difference between two types that produce different `repr()`/`str()` output once interpolated — a `frozenset` and a `tuple` are equally valid to embed in an f-string as far as type-checking is concerned, even though their literal text differs (`frozenset({'a'})` vs `('a',)`). When a conversion's result — directly, or via the variable it's assigned to (including a chain of plain reassignments, an attribute or subscript target's own base name, or a value nested inside an assigned list/dict/tuple literal) — is later interpolated into an f-string, passed to `str.format()`, or supplied to `%`-formatting (recognized when the format string is a literal, an f-string, or a name bound to one), and the wrapped value isn't already exactly the constructor's type, this check leaves it alone rather than risk changing what actually gets embedded in the string. A format string built by concatenating or otherwise composing pieces at runtime (`fmt = "%s" + suffix`) isn't traced back to a literal, so a conversion feeding that composed string's formatting is outside this guard's reach — as with any static analysis, prefer a `conservative`-level report, or review an `aggressive`-only one, when the surrounding code is this dynamic.

At `aggressive` level, a `list`/`dict`/`set`/`bytearray` conversion assigned to a name (directly, through a chain of plain reassignments, through any depth of attribute/subscript target, or through a `for`/comprehension target — including one that destructures a same-shaped tuple/list literal element) that's later mutated in place — a subscript assignment or deletion, an augmented assignment, or a call to a mutating method such as `.append()`, `.update()`, or `.add()` — is never reported: removing the conversion there would turn a distinct copy into a shared, mutable reference to the original value, changing what the mutation actually affects. A `for`/comprehension target over a non-literal iterable, or a `with` target (none of these four constructors are context managers), isn't traced this way and stays subject to `aggressive` mode's usual aliasing/mutation caveat.

At `aggressive` level, TR6 leaves conversions to `tuple` and `frozenset` alone when the argument's inferred type is a mutable collection or a live view. For example, `tuple(a_list)` and `frozenset(a_set)` create immutable values even when the surrounding code only reads them. TR6 still reports redundant conversions whose argument already has the target type.

At `aggressive` level, TR6 also leaves `set(...)` and `frozenset(...)` conversions alone when the argument can contain duplicates, such as a list or tuple. Removing the conversion would keep the duplicates.

At `aggressive` level, `dict(...)` is never reported when the wrapped value is a `dict` subclass that behaves differently from a plain `dict`: a `defaultdict` or `Counter` answers a missing key instead of raising `KeyError`, and two `OrderedDict`s compare equal only when their keys are in the same order. Removing the conversion would hand that object to the caller.

At `aggressive` level, a conversion that isn't already an exact type match is never reported when it's a direct positional or keyword argument of a call to a logging method (`.debug()`, `.info()`, `.warning()`, `.warn()`, `.error()`, `.exception()`, `.critical()`, `.fatal()`, on any receiver): a structured logger commonly renders its raw argument differently from the converted form (e.g. `logger.warning("msg", path=str(a_path))` loses the distinct `PosixPath(...)` rendering a logging backend would otherwise show for `a_path` itself). A value that only reaches the logging call indirectly — through an intermediate variable, a wrapper function, or a container literal built inline — is outside this guard's reach and stays subject to `aggressive` mode's usual weakly-typed-sink caveat.

At `aggressive` level, a conversion that isn't already an exact type match is never reported when it's a direct positional or keyword argument of a call whose parameter accepts anything: one typed `Any` or `object`, an unannotated one, or one `ty` can't resolve. Such a parameter can't reveal a type mismatch, yet the conversion can still change what the call does at runtime. A value that reaches such a call only indirectly, through an intermediate variable or as part of a larger expression, stays subject to `aggressive` mode's usual weakly-typed-sink caveat.
