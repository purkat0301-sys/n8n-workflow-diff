# Changelog

Dates are Asia/Shanghai.

## [0.2.0] - 2026-11-30
- Rows of a list where every row has a unique, non-empty `name` (HTTP header, query and body parameters, Set-node assignments) are matched by name, so reordering them is not a change. Paths read `parameters[name="Accept"].value`. Secret rows are still hidden; token-shaped row names are masked in paths.
- `normalize` sorts such rows by name, so the git textconv diff also ignores reordering.
- `--keep-order` (diff and normalize) restores position-based comparison.
- 10 tests (45 total). The evaluation numbers in docs/EVAL.md are from 0.1.0 and were not re-run.

## [0.1.0] - 2026-11-29
- Semantic diff of two workflow files: nodes, parameters, connections, settings; rename detection; secrets hidden.
- Text, Markdown and JSON output; `--rev` to compare with git history; `normalize` for git textconv.
- Evaluation notes in docs/EVAL.md.
