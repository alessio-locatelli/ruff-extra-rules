# Extra rules for Ruff

Extra Python rule checks and fixups that run as a pre-commit/prek hook alongside ruff — not a replacement for it.

**ℹ️ Ruff is a trademark of Astral Software Inc. This project is independent and is not affiliated with or endorsed by Astral Software Inc.**

---

[![pre-commit](https://img.shields.io/badge/pre--commit-enabled-brightgreen?logo=pre-commit&logoColor=white)](https://github.com/pre-commit/pre-commit)
[![Python 3.14+](https://img.shields.io/badge/python-3.14+-blue.svg)](https://www.python.org/downloads/)
[![codecov](https://codecov.io/github/alessio-locatelli/ruff-extra-rules/graph/badge.svg?token=TMZ7VAVVUL)](https://codecov.io/github/alessio-locatelli/ruff-extra-rules)
[![Known Vulnerabilities](https://snyk.io/test/github/alessio-locatelli/ruff-extra-rules/badge.svg)](https://snyk.io/test/github/alessio-locatelli/ruff-extra-rules)

## Project Status

- Stopgap until ruff adds plugin support ([astral-sh/ruff#283](https://github.com/astral-sh/ruff/issues/283)); see the [FAQ](docs/faq.md#what-will-happen-to-this-project-when-ruff-has-a-plugin-system) for what will happen then.
- This project is in the alpha stage, but it is already being used in a commercial project. Please open an issue if you see anything that can be improved.

## Available Checks

Individual checks are toggled with `--select`/`--ignore` (or the matching `pyproject.toml` keys), and `--fix` applies whatever each check's own fix logic considers safe — mirroring `ruff check`'s own `--select`/`--ignore`/`--fix` flags:

- `--select=<id>,<id>` restricts the hook to **only** the listed check(s).
- `--extend-select=<id>,<id>` adds checks to the normal selection without disabling the defaults.
- `--ignore=<id>,<id>` excludes the listed check(s) — it composes with `--select` rather than replacing it, just like `ruff check --select`/`--ignore`.

Checks that require `ty` run by default with the optional `ruff-extra-rules-ty` hook. Use `--extend-select` to enable opt-in checks.

| Rule                                                                 | Code | Enabled by&nbsp;default | Requires `ty` | Description                                                                                                                                                                       | Related Ruff issue                                                                                                          |
| -------------------------------------------------------------------- | ---- | :---------------------: | :-----------: | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| [meaningless-vars](docs/rules/meaningless-vars.md)                   | TR1  |           Yes           |      No       | Flags meaningless variable names like `data`, `result`, and `results`.                                                                                                            | [astral-sh/ruff#3845](https://github.com/astral-sh/ruff/issues/3845) (partial — one item in a broad tracking issue)         |
| [excessive-blank-lines](docs/rules/excessive-blank-lines.md)         | TR2  |           Yes           |      No       | Collapses multiple blank lines after a module header to a single one.                                                                                                             | —                                                                                                                           |
| [redundant-super-init](docs/rules/redundant-super-init.md)           | TR3  |           Yes           |      No       | Flags `**kwargs` forwarded to a parent `__init__` that accepts none.                                                                                                              | —                                                                                                                           |
| [validate-function-name](docs/rules/validate-function-name.md)       | TR4  |           Yes           |      No       | Flags functions where `get_*` is misused or inappropriate and suggests a more specific verb.                                                                                      | —                                                                                                                           |
| [redundant-assignment](docs/rules/redundant-assignment.md)           | TR5  |           Yes           |      No       | Flags (and optionally inlines) variable assignments that add no clarity.                                                                                                          | [astral-sh/ruff#10108](https://github.com/astral-sh/ruff/issues/10108) (partial — covers only the single-use-variable case) |
| [redundant-type-conversion](docs/rules/redundant-type-conversion.md) | TR6  |           Yes           |      Yes      | Flags a builtin type conversion that `ty` considers redundant given the argument's real type, including across files. Requires [`ty`](https://github.com/astral-sh/ty) on `PATH`. | —                                                                                                                           |
| [misplaced-comment](docs/rules/misplaced-comment.md)                 | TR7  |           Yes           |      No       | Moves a trailing comment off a closing bracket onto the expression line.                                                                                                          | —                                                                                                                           |
| [unused-pytriage](docs/rules/unused-pytriage.md)                     | TR8  |         Opt-in          |      No       | Reports unused `# pytriage` suppression comments. Report-only.                                                                                                                    | —                                                                                                                           |
| [redundant-dict-get](docs/rules/redundant-dict-get.md)               | TR9  |           Yes           |      Yes      | Reports `dict.get()` calls where local control flow, containers, or required TypedDict fields prove the key exists.                                                               | —                                                                                                                           |
| [redundant-enum-value](docs/rules/redundant-enum-value.md)           | TR10 |           Yes           |      No       | Reports direct `.value` access on members of local `StrEnum` and `IntEnum` declarations.                                                                                          | [astral-sh/ruff#20808](https://github.com/astral-sh/ruff/issues/20808) (partial — `StrEnum` only, not `IntEnum`)            |
| [defined-far-from-use](docs/rules/defined-far-from-use.md)           | TR11 |           Yes           |      No       | Reports a variable assigned far from its first use or before an early exit that does not need it.                                                                                 | [astral-sh/ruff#15477](https://github.com/astral-sh/ruff/issues/15477)                                                      |
| [suppression-rationale](docs/rules/suppression-rationale.md)         | TR12 |         Opt-in          |      No       | Requires an inline or preceding explanation for Ruff and `pytriage` suppression comments. Report-only.                                                                            | [astral-sh/ruff#5182](https://github.com/astral-sh/ruff/issues/5182)                                                        |
| [overly-broad-return-type](docs/rules/overly-broad-return-type.md)   | TR13 |           Yes           |      Yes      | Flags an abstract return annotation, such as `Mapping`, when the function always returns one concrete type, such as `MappingProxyType`. Report-only.                              | —                                                                                                                           |

## Installation

Linting requires Git on `PATH` and runs within the current Git working tree.

Add to your `.pre-commit-config.yaml` — the same file [prek](https://github.com/j178/prek) and pre-commit both read:

```yaml
repos:
  - repo: https://github.com/alessio-locatelli/ruff-extra-rules
    rev: <tag> # pin a release tag; see the CHANGELOG for what each one changes
    hooks:
      - id: ruff-extra-rules
      - id: ruff-extra-rules-ty # optional: adds TR6, TR9 and TR13, see below
```

`ruff-extra-rules-ty` runs [redundant-type-conversion](docs/rules/redundant-type-conversion.md), [redundant-dict-get](docs/rules/redundant-dict-get.md) and [overly-broad-return-type](docs/rules/overly-broad-return-type.md). When `unused-pytriage` is enabled through `extend-select`, it also audits TR6, TR9 and TR13 suppressions. The hook is optional and requires [`ty`](https://github.com/astral-sh/ty) on `PATH`.

`ruff-extra-rules` excludes TR6, TR9 and TR13; `ruff-extra-rules-ty` owns those checks and the shared `unused-pytriage` audit. Both read the same configuration and accept the same options; a check one hook can't run is simply left out rather than rejected, so a single configuration works for both. To catch settings that no hook you run will apply, list your hooks in `hooks` (see below).

Run `check-ast` and `ruff-check` in the same `.pre-commit-config.yaml` — syntax errors are their job, not this tool's; see the [FAQ](docs/faq.md#does-this-catch-syntax-errors).

## Configuration

Settings go in your `pyproject.toml`, under `[tool.ruff-extra-rules]`:

```toml
[tool.ruff-extra-rules]
fix = true                          # apply safe fixes without passing --fix
exclude = ["vendor/**"]             # glob patterns, relative to this file
ignore = ["misplaced-comment"]      # or select = [...] to run only certain checks
extend-select = ["unused-pytriage"]
hooks = ["ruff-extra-rules"]         # optional: the hooks this project runs

[tool.ruff-extra-rules.meaningless-vars]
level = "aggressive"                # each check's own settings live in its own table

[tool.ruff-extra-rules.per-file-ignores]
"tests/**" = ["meaningless-vars"]   # switch a check off in the files it matches
"!src/**" = ["redundant-assignment"] # an initial `!` flips it: everywhere but src/
```

Patterns use the same glob syntax as `ruff`'s, so an entry copied from your `[tool.ruff.lint.per-file-ignores]` covers the same files. `--per-file-ignores 'tests/**:meaningless-vars'` is the command-line form.

The nearest `pyproject.toml` with a `[tool.ruff-extra-rules]` table, searching upward from where the command runs, is the one used — so a monorepo can configure everything from its root. The search stops at your git repository. Command-line arguments win over the file, `--config` points at a specific file, and `--isolated` ignores configuration files entirely. `extend-select` adds to either the default selection or an explicit `select` list; `ignore` is applied afterward.

With `hooks` set, a check you select or configure that none of the listed hooks runs is an error instead of being silently skipped — e.g. a `[tool.ruff-extra-rules.redundant-type-conversion]` table when `hooks` lists only `ruff-extra-rules`.

### Inline Suppression

Use `# pytriage: <code>` (e.g., `# pytriage: TR1`), or a comma-separated list to suppress more than one check on the same line (`# pytriage: TR1,TR5`).

`ruff format`'s own `# fmt: off` / `# fmt: on`, `# fmt: skip`, and YAPF's `# yapf: disable` / `# yapf: enable` are honored the same way: a line they cover is never reported and never fixed by any check.

## Releases

Every release has notes in the [changelog](CHANGELOG.md). [Releases](docs/releases.md) explains what a version number tells you about an upgrade.

---

See [FAQ](docs/faq.md) for more information.
