"""Turn a change list into text, Markdown or JSON."""

from __future__ import annotations

import difflib
import json

from .diff import Change
from .model import Model

KINDS = ("node-renamed", "node-removed", "node-added", "node-changed", "edge-removed", "edge-added", "setting-changed", "pin-data-changed")


def short_type(t: str) -> str:
    return t.replace("n8n-nodes-base.", "").replace("@n8n/n8n-nodes-langchain.", "ai:") if t else "?"


def fmt(v, limit: int = 70) -> str:
    s = json.dumps(v, ensure_ascii=False)
    return s if len(s) <= limit else s[: limit - 1] + f"...(+{len(s) - limit + 1} chars)"


def _is_text_block(c: Change) -> bool:
    return isinstance(c.old, str) and isinstance(c.new, str) and ("\n" in c.old or "\n" in c.new or max(len(c.old), len(c.new)) > 160)


def _block(c: Change, max_lines: int = 24) -> list[str]:
    lines = list(difflib.unified_diff(c.old.splitlines(), c.new.splitlines(), lineterm="", n=1))[2:]
    if len(lines) > max_lines:
        lines = lines[:max_lines] + [f"... {len(lines) - max_lines} more diff line(s)"]
    return lines


def summary(changes: list[Change]) -> dict:
    count = lambda k: sum(1 for c in changes if c.kind == k)
    return {"nodes_added": count("node-added"), "nodes_removed": count("node-removed"), "nodes_renamed": count("node-renamed"),
            "nodes_changed": len({c.node for c in changes if c.kind == "node-changed"}),
            "edges_added": count("edge-added"), "edges_removed": count("edge-removed"),
            "settings_changed": count("setting-changed"), "pin_data_changed": count("pin-data-changed")}


def _edge(e) -> str:
    extra = "" if (e[1], e[2], e[4]) == ("main", 0, 0) else f"  [{e[1]} out {e[2]} -> in {e[4]}]"
    return f'"{e[0]}" -> "{e[3]}"{extra}'


def _sentence(s: dict) -> str:
    parts = [(s["nodes_added"], "node(s) added"), (s["nodes_removed"], "removed"), (s["nodes_renamed"], "renamed"),
             (s["nodes_changed"], "changed"), (s["edges_added"], "connection(s) added"), (s["edges_removed"], "removed"),
             (s["settings_changed"], "setting(s) changed"), (s["pin_data_changed"], "node(s) with pinned data changed")]
    return ", ".join(f"{n} {label}" for n, label in parts if n) or "no changes"


def to_text(changes: list[Change], old: Model, new: Model) -> str:
    types = {**{n.name: n.type for n in old.nodes.values()}, **{n.name: n.type for n in new.nodes.values()}}
    lines: list[str] = []
    for c in changes:
        if c.kind == "node-renamed":
            lines.append(f'> node renamed: "{c.old_name}" -> "{c.node}"')
    for c in changes:
        if c.kind == "node-removed":
            lines.append(f'- node "{c.node}" ({short_type(types.get(c.node, ""))})')
    for c in changes:
        if c.kind == "node-added":
            lines.append(f'+ node "{c.node}" ({short_type(types.get(c.node, ""))})')
    by_node: dict[str, list[Change]] = {}
    for c in changes:
        if c.kind == "node-changed":
            by_node.setdefault(c.node, []).append(c)
    for name, cs in by_node.items():
        lines.append(f'~ node "{name}" ({short_type(types.get(name, ""))})')
        for c in cs:
            if c.op == "add":
                lines.append(f"    + {c.path}: {fmt(c.new)}")
            elif c.op == "remove":
                lines.append(f"    - {c.path}: {fmt(c.old)}")
            elif _is_text_block(c):
                lines.append(f"    ~ {c.path}:")
                lines += [f"        {x}" for x in _block(c)]
            else:
                lines.append(f"    ~ {c.path}: {fmt(c.old)} -> {fmt(c.new)}")
    for c in changes:
        if c.kind == "edge-removed":
            lines.append(f"- connection {_edge(c.edge)}")
    for c in changes:
        if c.kind == "edge-added":
            lines.append(f"+ connection {_edge(c.edge)}")
    for c in changes:
        if c.kind == "setting-changed":
            lines.append(f"~ workflow {c.path}: {fmt(c.old) if c.op != 'add' else '(unset)'} -> {fmt(c.new) if c.op != 'remove' else '(unset)'}")
    for c in changes:
        if c.kind == "pin-data-changed":
            lines.append(f'~ pinned data of "{c.node}" changed')
    head = f"workflow: {new.name or old.name or '(unnamed)'}"
    return "\n".join([head] + lines + [f"{_sentence(summary(changes))}"]) if changes else f"{head}\nno changes"


def to_markdown(changes: list[Change], old: Model, new: Model) -> str:
    text = to_text(changes, old, new).splitlines()
    title = f"### n8n workflow changes: `{new.name or old.name or 'unnamed'}`"
    if not changes:
        return title + "\n\nNo changes."
    return title + "\n\n```diff\n" + "\n".join(_diffify(l) for l in text[1:-1]) + "\n```\n\n" + text[-1] + "."


def _diffify(line: str) -> str:
    # Markdown diff fences colour lines that start with + or -; keep ~ and > lines readable with a leading space
    return line if line[:1] in "+-" else " " + line


def to_json(changes: list[Change], old: Model, new: Model) -> str:
    return json.dumps({"workflow": new.name or old.name, "summary": summary(changes), "changes": [c.as_dict() for c in changes]}, indent=2, ensure_ascii=False)
