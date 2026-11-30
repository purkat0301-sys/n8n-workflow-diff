# What was measured

Run on 2026-11-29 with `eval/run_eval.py`. The inputs are real files that are not stored in this repository, and only counts are published here.

- **Workflow set:** a public archive of n8n.io community templates (github.com/nusquama/n8nworkflows.xyz, 10,439 workflow files). Each workflow keeps its author's own license, so the files are used for measurement only, with nothing copied or adapted.
- **Git history:** the n8n repository (github.com/n8n-io/n8n, fair-code license), read locally for the history of its test workflow files.

## 1. Noise and single edits (2,000 sampled workflows, seed 1)

No one wrote labels: the expected result of each edit is known by construction.

| Test | Result |
|---|---:|
| shuffle the nodes, move every node, scramble ids, new save timestamps: diff should be empty | 0 non-empty / 2000 (0 crashes) |
| add one parameter to a node: exactly one `node-changed` | 1995 / 1995 |
| disable one node: exactly one `node-changed` | 1990 / 1990 |
| add one node: exactly one `node-added`, nothing else | 1995 / 1995 |
| rename one node and update its connections: exactly one `node-renamed`, nothing else | 1995 / 1995 |
| add one workflow setting: exactly one `setting-changed` | 1995 / 1995 |

(The edit tests skip the few workflows with duplicate names or one node.) A first run showed 2 of 2000 noise-only diffs. Both had several nodes with the same name,
and which one was "the" node depended on file order. Duplicate names are now ordered by content, and the noise test is 0 / 2000.

## 2. Replay check on every diff

For every case above, and for the real history below, the change list is replayed on the old workflow and must give the new one (`apply(old, diff(old, new)) == new`).
It held in every case: 9,970 / 9,970 synthetic and 67 / 67 real. This shows a diff loses no information about nodes, parameters, connections or settings (empty `{}` / `[]` count as unset). It does not show that the report is easy to read.

## 3. Real before/after pairs from git history

Test workflow files (names containing `workflow`) in the n8n repository: 219 files, 82 consecutive version pairs; 67 were workflow files on both sides. The other 15 matched the name pattern but were not workflows (schema and package JSON). All 82 pairs were examined.

| | Count |
|---|---:|
| pairs compared | 67 |
| replay ok | 67 |
| pairs with semantic changes | 51 |
| commits where the file text changed but the workflow did not (positions, ids, formatting) | 15 |

Across the 51 pairs the tool reported 347 parameter changes, 50 added nodes, 10 removed nodes, 30 renames, 62 added and 23 removed connections, and 5 setting changes.
There are no human labels for these, so this says nothing about whether a reviewer would call the report correct. It does show the tool runs on real history without crashing and that 22% of the touched pairs were noise only.

## Known gaps

- Lists are compared by position, so reordering the rows of a header or query table shows as several changes. (Fixed in 0.2.0: rows with unique names are matched by name. The numbers on this page were measured with 0.1.0 and have not been re-run.)
- Renames are found by node id, or by an identical node under a new name. A node that is renamed and edited at once, in files without ids, shows as removed plus added.
- Nodes with identical names are given stable "(duplicate N)" labels, not matched by meaning.

## Reproduce

```bash
python eval/run_eval.py mutations <folder with workflow .json files> --sample 2000 --seed 1
python eval/run_eval.py history <git repo> '(^|/)([^/]*\.)?workflow[^/]*\.json$'
```
