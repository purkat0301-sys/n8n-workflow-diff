#!/usr/bin/env python3
"""Evaluate n8n-workflow-diff on real files you provide. Nothing from them is stored; only counts are printed.

usage:
  run_eval.py mutations <folder with workflow .json files> [--sample N] [--seed S]
  run_eval.py history   <git repo> <path regex> [--max-pairs N]

mutations: shuffle/jitter noise must give an empty diff; known single edits must give exactly the expected change; every diff must replay (apply(old, diff) == new).
history:   real before/after versions of workflow files from git history (the commits are the ground truth, nobody wrote labels).
           Checks the replay property, and counts commits where the raw text changed but the workflow did not.
"""

import argparse
import copy
import json
import random
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from n8n_workflow_diff.diff import apply, diff, same  # noqa: E402
from n8n_workflow_diff.model import NotAWorkflow, build  # noqa: E402


def is_wf(o):
    return isinstance(o, dict) and isinstance(o.get("nodes"), list) and isinstance(o.get("connections"), dict)


def noise(wf, rng):
    wf = copy.deepcopy(wf)
    rng.shuffle(wf["nodes"])
    for n in wf["nodes"]:
        if isinstance(n, dict):
            n["position"] = [rng.randint(-500, 500), rng.randint(-500, 500)]
            if "id" in n:
                n["id"] = n["id"][::-1] if isinstance(n["id"], str) else n["id"]
    for k in ("versionId", "updatedAt", "createdAt"):
        wf[k] = "changed"
    wf["meta"] = {"instanceId": "x"}
    return wf


def edit(kind, wf, rng):
    wf = copy.deepcopy(wf)
    nodes = [n for n in wf["nodes"] if isinstance(n, dict) and isinstance(n.get("name"), str)]
    names = [n["name"] for n in nodes]
    if len(set(names)) != len(names) or len(nodes) < 2:
        return None
    n = rng.choice(nodes)
    if kind == "param-edit":
        n.setdefault("parameters", {})["zzNewParam"] = "x" + str(rng.random())
        return wf, ("node-changed", 1)
    if kind == "disable":
        if n.get("disabled"):
            return None
        n["disabled"] = True
        return wf, ("node-changed", 1)
    if kind == "add-node":
        wf["nodes"].append({"id": "zz-new", "name": "Zz New Node", "type": "n8n-nodes-base.noOp", "typeVersion": 1, "position": [0, 0], "parameters": {}})
        return wf, ("node-added", 1)
    if kind == "rename":
        old_name, new_name = n["name"], n["name"] + " v2"
        n["name"] = new_name
        text = json.dumps(wf["connections"]).replace(json.dumps(old_name), json.dumps(new_name))
        wf["connections"] = json.loads(text)
        wf["connections"] = {(new_name if k == old_name else k): v for k, v in wf["connections"].items()}
        return wf, ("node-renamed", 1)
    if kind == "setting":
        wf.setdefault("settings", {})["zzSetting"] = "on"
        return wf, ("setting-changed", 1)
    return None


KINDS = ["param-edit", "disable", "add-node", "rename", "setting"]


def mutations(a):
    rng = random.Random(a.seed)
    loaded = []
    for p in sorted(a.folder.rglob("*.json")):
        try:
            o = json.loads(p.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError):
            continue
        if is_wf(o):
            loaded.append(o)
    rng.shuffle(loaded)
    pool = loaded[: a.sample]
    print(f"workflows loaded: {len(loaded)}; sample: {len(pool)} (seed {a.seed})")
    bad = crash = 0
    for wf in pool:
        try:
            m0, m1 = build(wf), build(noise(wf, rng))
            if diff(m0, m1):
                bad += 1
        except Exception:
            crash += 1
    print(f"noise only (shuffle nodes, move nodes, new ids order, new save stamps): non-empty diffs {bad}/{len(pool)}; crashes {crash}")
    for kind in KINDS:
        done = ok = replay = 0
        for wf in pool:
            r = edit(kind, wf, rng)
            if r is None:
                continue
            new, (want_kind, want_n) = r
            done += 1
            a_, b_ = build(wf), build(new)
            ch = diff(a_, b_)
            got = Counter(c.kind for c in ch)
            extra_ok = {"add-node": {"node-added"}, "rename": {"node-renamed"}}.get(kind, {want_kind})
            ok += (set(got) == extra_ok and (kind != "param-edit" or got[want_kind] == 1))
            replay += same(apply(a_, ch), b_)
        print(f"  {kind:12} exact expected change {ok}/{done}; replay ok {replay}/{done}")


def run(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8", errors="replace")


def history(a):
    log = run(a.repo, "log", "--name-status", "--format=C %H", "--", "*.json").stdout
    rx = re.compile(a.pattern)
    versions: dict[str, list[str]] = {}
    cur = None
    for line in log.splitlines():
        if line.startswith("C "):
            cur = line[2:]
        elif line.startswith("M\t") and rx.search(line[2:]):
            versions.setdefault(line[2:], []).append(cur)
    pairs = [(f, cs[i + 1], cs[i]) for f, cs in versions.items() for i in range(len(cs) - 1)]
    print(f"files matching: {len(versions)}; consecutive version pairs: {len(pairs)}")
    stats = Counter()
    kinds = Counter()
    for f, old_sha, new_sha in pairs[: a.max_pairs]:
        o, n = run(a.repo, "show", f"{old_sha}:{f}"), run(a.repo, "show", f"{new_sha}:{f}")
        if o.returncode or n.returncode:
            stats["blob unavailable"] += 1
            continue
        try:
            oo, nn = json.loads(o.stdout), json.loads(n.stdout)
        except ValueError:
            stats["not json"] += 1
            continue
        if not (is_wf(oo) and is_wf(nn)):
            stats["not workflows"] += 1
            continue
        try:
            a_, b_ = build(oo), build(nn)
            ch = diff(a_, b_)
        except NotAWorkflow:
            stats["not workflows"] += 1
            continue
        stats["pairs compared"] += 1
        stats["replay ok"] += same(apply(a_, ch), b_)
        if o.stdout != n.stdout and not ch:
            stats["raw text changed, workflow unchanged"] += 1
        if ch:
            stats["with semantic changes"] += 1
        for c in ch:
            kinds[c.kind] += 1
    for k, v in stats.items():
        print(f"  {k}: {v}")
    print("  change kinds:", dict(kinds))


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    m = sub.add_parser("mutations")
    m.add_argument("folder", type=Path)
    m.add_argument("--sample", type=int, default=2000)
    m.add_argument("--seed", type=int, default=1)
    h = sub.add_parser("history")
    h.add_argument("repo", type=Path)
    h.add_argument("pattern")
    h.add_argument("--max-pairs", type=int, default=400)
    a = ap.parse_args()
    mutations(a) if a.cmd == "mutations" else history(a)


if __name__ == "__main__":
    main()
