# Contributing

PRs are welcome! If you plan to contribute a major change, please open an issue or discussion first to ensure we share a common understanding of the intended submission. See `AGENTS.md` for linting requirements, testing guidelines, and the expected quality baseline.

For the technical walkthrough of how checks are built (if you're forking this or just curious), see [docs/adding-a-check.md](docs/adding-a-check.md).

## Cutting a release

[docs/releases.md](docs/releases.md) is the policy this checklist implements; read it first to pick the number.

1. Move the `## [Unreleased]` notes in [CHANGELOG.md](CHANGELOG.md) into a `## [X.Y.Z] - YYYY-MM-DD` section.
2. Set `__version__` in `src/pre_commit_hooks/__init__.py` to the same version. Nothing else records it.
3. Commit, then tag `vX.Y.Z` and push the tag.

The tag runs `.github/workflows/release.yaml`, which refuses to publish unless the tag, the built distributions and the newest changelog section agree, and then creates the GitHub release from that section. To check before tagging:

```bash
uv build
uv run python -m release.validate vX.Y.Z
```

## Performance benchmarks

The benchmark suite measures the direct ast-check invocation and the equivalent local `prek` hook against small, typical, and large Python files. Each path is measured with an empty check cache and with a populated one.

Install the standalone `prek` executable before running these commands; see the [official installation documentation](https://prek.j178.dev/installation/).

```bash
uv run pytest tests/performance --benchmark-only --benchmark-json=benchmark-results.json
uv run python -m benchmarks.regression benchmark-results.json benchmarks/baseline.json
```

The suite passes `--ignore=redundant-type-conversion`, and before clearing this repository's cache it shuts down the check's background `ty` process, which loses that process's cross-file state. Ignore the check in ad-hoc measurements too, unless you are measuring it. It keeps a background `ty` process per git repository for up to 15 idle minutes, so timing it in many throwaway repositories leaves one such process behind for each, and moving or deleting a repository's `.cache/pre_commit_hooks/` while its process runs leaves it unreachable until that timeout.

The local command compares against the recorded medians. CI measures the fixed `reference_commit` from `benchmarks/baseline.json` on the same runner as the candidate. This accounts for runner speed while preserving a fixed point of comparison across releases. To reproduce that comparison, run the suite in a separate checkout of the reference with the same Python and prek versions, then add `--reference-report path/to/reference.json` to the comparison command.

CI uploads both reports and lists flagged timings in the job summary. On `main`, any flagged timing fails **Benchmark review**, even if the pull request already explained it.

On a pull request, reproduce the flagged cases locally and compare them with the base revision on the same machine. The author can review the results. Add a line starting with `Performance review <full PR head SHA>:` to the PR description, followed on the same line by what you measured and why the result is acceptable. Copy the prefix from the failed job. Rerun just **Benchmark review** to check the updated description against the original measurements. A new commit needs its own explanation if CI flags it.

To change `baseline.json`, run the suite, update the reference commit and recorded medians together when changing the reference, and include a `Performance baseline rationale:` section in the pull request body that explains the intentional trade-off. CI requires that section whenever the baseline changes.
