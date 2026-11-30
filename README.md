> **Need to review a change to an n8n workflow without scrolling through moved nodes and new ids? Start here.**
> n8n-workflow-diff compares two workflow JSON files by meaning: nodes added, removed, renamed or edited, connections rewired, settings changed. It ignores positions and save stamps, and it never prints a secret.

<div align="center">

# n8n-workflow-diff

**A readable semantic diff for n8n workflow JSON, for pull requests and `git diff`.**

[![CI](https://github.com/purkat0301-sys/n8n-workflow-diff/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/n8n-workflow-diff/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)
[![Dependencies: 0](https://img.shields.io/badge/dependencies-0-brightgreen.svg)](pyproject.toml)

<img src="docs/diff.svg" alt="n8n-workflow-diff report for two versions of an example workflow" width="900">

<sub>Real output on the made-up pair in <a href="examples">examples/</a>, made with <a href="https://github.com/purkat0301-sys/readme-shots">readme-shots</a>. Companions: <a href="https://github.com/purkat0301-sys/n8n-workflow-lint">n8n-workflow-lint</a> checks one file, <a href="https://github.com/purkat0301-sys/n8n-workflow-diagram">n8n-workflow-diagram</a> draws it.</sub>

</div>

---

## Why

An n8n workflow is one JSON file. Drag a node and the diff shows a changed `position`; save twice and `versionId` and `updatedAt` change; swap two nodes in the list and half the file moves. The two lines that matter, a new URL and a rewired connection, are lost in the noise, and an API key that changed shows up in the diff in clear text.

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/n8n-workflow-diff

n8n-workflow-diff old.json new.json
n8n-workflow-diff --rev HEAD~1 workflows/orders.json        # that file at HEAD~1 vs your working copy
n8n-workflow-diff --rev main..HEAD workflows/orders.json --format markdown   # paste into a PR
```

| Option | Meaning |
|---|---|
| `--format text\|markdown\|json` | Terminal report, a ```` ```diff ```` block for PR comments, or machine-readable changes |
| `--exit-code` | Exit 1 when something changed (like `git diff --exit-code`); without it the exit code is 0 |
| `--positions` | Also report moved nodes |
| `--pin-data` | Also report changes in pinned test data (off by default) |
| `--keep-order` | Compare named rows (headers, query and body parameters, Set fields) by position instead of by name |

Exit code `2` means an unreadable file, a file that is not a workflow, or a git error.

## What it reports

- `+ node` / `- node` / `~ node` with each changed parameter path, and a short line diff for long or multi-line values such as Code node source.
- `> node renamed`, found by node id, or by an identical node under a new name; connections are compared after the rename, so a rename is one line and not a pile of rewired connections.
- `+ connection` / `- connection` including the connection type (AI sub-node links) and output and input numbers.
- **Named rows are matched by name**: header, query and body parameter tables and Set-node fields. Reordering them is not a change, and an edit shows as `headerParameters.parameters[name="Accept"].value` instead of a cascade of `[0]`, `[1]`, `[2]` changes.
- Workflow-level changes: name, active flag, settings, tags.
- Secrets: header values named `Authorization` or `x-api-key`, fields such as `password` or `apiKey`, and well-known token shapes are shown as `<secret 1a2b3c>`. A changed secret shows as a change with a different short code, and the value is never printed.

## Git `diff` that ignores the noise

`normalize` prints a canonical form of a workflow: sorted (nodes, and named rows by name), no ids, positions or save stamps, secrets hidden. Use it as a textconv filter and plain `git diff` and `git log -p` become readable:

```bash
echo '*.n8n.json diff=n8n' >> .gitattributes
git config diff.n8n.textconv "n8n-workflow-diff normalize"
```

On the example pair, the raw `git diff` has 64 changed lines (positions, timestamps and ids included) and the filtered one 44, with no positions, ids, timestamps or secrets in it.

## What was measured

[docs/EVAL.md](docs/EVAL.md) has the numbers. Inputs were real files that are not in this repo.

- On 2,000 sampled community workflows: shuffled nodes, moved nodes and new save stamps gave an empty diff every time (0 / 2000), and five kinds of single edit (parameter, disable, add node, rename, setting) each produced exactly the one expected change (1,990 to 1,995 cases per edit kind).
- A replay check: applying the reported changes to the old file must give the new file. It held for 9,970 synthetic cases and for 67 real before/after pairs taken from the n8n repository's git history. 15 of those 67 file changes were noise only.
- There are no human labels for how readable the reports are. 35 unit tests run on Python 3.10 to 3.13.

## Limits

- Lists of rows that each have a unique `name` are matched by name; every other list (for example Switch rules, where order matters) is compared by position, so reordering it shows as several changes.
- A node renamed and edited at once is matched only through its id; files without ids show it as removed plus added.
- Nodes with identical names are labelled "(duplicate N)" in a stable order and are not matched by meaning.
- It does not run or validate workflows. Use n8n-workflow-lint for checks.

## Compared with other options

I searched GitHub for n8n workflow diff tools on 2026-11-29 and found no matching project. n8n can keep workflows in a Git repository through its source control feature, and those JSON diffs are what this tool reads; plain `git diff` and general JSON diff tools do not know about node positions, ids or renames.

## Develop

```bash
python -m pip install -r requirements-dev.txt -e .
python -m pytest
```

Dependencies are pinned in `requirements-dev.txt`, and the workflow actions are pinned to commit SHAs. Plan: [ROADMAP.md](ROADMAP.md). Changes: [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
