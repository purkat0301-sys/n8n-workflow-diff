"""Normalise a workflow into comparable pieces."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any

# Keys that change on every save or export and say nothing about behaviour.
WORKFLOW_NOISE = {"id", "versionId", "createdAt", "updatedAt", "meta", "instanceId", "shared", "triggerCount",
                  "isArchived", "staticData", "pinData", "nodes", "connections", "name", "tags"}
NODE_NOISE = {"id", "name", "position", "webhookId"}

_SECRET_KEY = re.compile(r"(?:^|[-_ .])(?:api[-_ ]?key|apikey|x[-_]api[-_]key|authorization|auth[-_]?token|access[-_]?token|"
                         r"refresh[-_]?token|client[-_]?secret|secret|password|passwd|token|private[-_]?key)(?:$|[-_ .])", re.I)
_SECRET_VALUE = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,}|AKIA[0-9A-Z]{16}|"
                           r"AIza[0-9A-Za-z_-]{35}|xox[abprs]-[A-Za-z0-9-]{10,}|eyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,})"
                           r"|Bearer\s+[A-Za-z0-9._~+/=-]{16,}|-----BEGIN [A-Z ]*PRIVATE KEY-----")


def hide(value: str) -> str:
    """Stand-in for a secret: different secrets give different stand-ins, none reveals the value."""
    return "<secret " + hashlib.sha256(value.encode()).hexdigest()[:6] + ">"


def _looks_secret_literal(value: str) -> bool:
    v = value.strip()
    return len(v) >= 8 and not v.startswith("=") and not re.search(r"<[^>]+>|\{\{|your[-_ ]|changeme", v, re.I)


def named_rows(value: Any) -> bool:
    """True for a list of rows that each carry a unique, non-empty string `name`, such as
    n8n header, query and body parameter tables or Set-node assignments. Their order has no
    effect on what the node sends, so they are matched by name instead of by position."""
    if not isinstance(value, list) or not value:
        return False
    names = [v.get("name") if isinstance(v, dict) else None for v in value]
    return all(isinstance(n, str) and n != "" for n in names) and len(set(names)) == len(names)


def row_label(name: str) -> str:
    """Path segment for a named row: [name="Authorization"] (JSON-quoted, so any character is safe)."""
    name = _SECRET_VALUE.sub(lambda m: hide(m.group(0)), name)
    return "[name=" + json.dumps(name, ensure_ascii=False) + "]"


def flatten(value: Any, path: str = "", out: dict[str, Any] | None = None, by_name: bool = True) -> dict[str, Any]:
    """Leaf values by path, e.g. {"parameters.headers[0].value": "x"}. Empty {} and [] are dropped: n8n treats them as unset.

    With `by_name` (the default) rows of a named table get a name path instead of an index,
    e.g. `parameters.headerParameters.parameters[name="Accept"].value`, so reordering them is not a change.
    """
    out = {} if out is None else out
    if isinstance(value, dict):
        # n8n header/query rows look like {"name": "Authorization", "value": "..."}
        row_secret = isinstance(value.get("name"), str) and bool(_SECRET_KEY.search(value["name"]))
        for k, v in value.items():
            p = f"{path}.{k}" if path else str(k)
            if isinstance(v, str) and ((row_secret and k == "value") or _SECRET_KEY.search(str(k))) and _looks_secret_literal(v):
                out[p] = hide(v)
            else:
                flatten(v, p, out, by_name)
    elif isinstance(value, list):
        if by_name and named_rows(value):
            for v in value:  # the whole row, name included, so secret-row detection still sees the name
                flatten(v, path + row_label(v["name"]), out, by_name)
        else:
            for i, v in enumerate(value):
                flatten(v, f"{path}[{i}]", out, by_name)
    else:
        if isinstance(value, str) and _SECRET_VALUE.search(value):
            value = _SECRET_VALUE.sub(lambda m: hide(m.group(0)), value)
        out[path] = value
    return out


@dataclass
class Node:
    name: str
    id: str | None
    type: str
    attrs: dict[str, Any]  # flattened, without name/id/position
    position: tuple | None = None


@dataclass
class Model:
    name: str
    nodes: dict[str, Node]
    edges: set[tuple[str, str, int, str, int]]  # (source, kind, output index, target, target index)
    settings: dict[str, Any]  # flattened workflow-level fields
    pin: dict[str, Any] = field(default_factory=dict)  # flattened pinData


class NotAWorkflow(ValueError):
    pass


def build(obj: Any, include_pin_data: bool = False, by_name: bool = True) -> Model:
    if isinstance(obj, dict) and isinstance(obj.get("workflow"), dict) and "nodes" not in obj:
        obj = obj["workflow"]
    if isinstance(obj, list) and len(obj) == 1:
        obj = obj[0]
    if not (isinstance(obj, dict) and isinstance(obj.get("nodes"), list)):
        raise NotAWorkflow("not an n8n workflow (no 'nodes' list)")
    parsed: list[Node] = []
    for raw in obj["nodes"]:
        if not isinstance(raw, dict) or not isinstance(raw.get("name"), str):
            continue
        rest = {k: v for k, v in raw.items() if k not in NODE_NOISE}
        pos = raw.get("position")
        parsed.append(Node(raw["name"], raw.get("id") if isinstance(raw.get("id"), str) else None,
                           str(raw.get("type", "")), flatten(rest, by_name=by_name), tuple(pos) if isinstance(pos, list) else None))
    # n8n wants unique names, but exports sometimes hold duplicates (usually sticky notes). Order them by content so that
    # re-ordering the file does not change which one is "(2)".
    nodes: dict[str, Node] = {}
    seen: dict[str, int] = {}
    for n in sorted(parsed, key=lambda n: (n.name, json.dumps(n.attrs, sort_keys=True, default=str), n.id or "")):
        seen[n.name] = seen.get(n.name, 0) + 1
        if seen[n.name] > 1:
            n.name = f"{n.name} (duplicate {seen[n.name]})"
        nodes[n.name] = n
    edges = set()
    conns = obj.get("connections")
    for src, kinds in (conns.items() if isinstance(conns, dict) else []):
        for kind, outputs in (kinds.items() if isinstance(kinds, dict) else []):
            for oi, outs in enumerate(outputs if isinstance(outputs, list) else []):
                for e in outs if isinstance(outs, list) else []:
                    if isinstance(e, dict) and isinstance(e.get("node"), str):
                        edges.add((src, str(kind), oi, e["node"], int(e.get("index", 0)) if isinstance(e.get("index", 0), int) else 0))
    settings = flatten({k: v for k, v in obj.items() if k not in WORKFLOW_NOISE})
    if isinstance(obj.get("tags"), list):
        settings["tags"] = sorted(str(t.get("name", t)) if isinstance(t, dict) else str(t) for t in obj["tags"])
    pin = flatten(obj.get("pinData", {})) if include_pin_data and isinstance(obj.get("pinData"), dict) else {}
    return Model(obj.get("name") if isinstance(obj.get("name"), str) else "", nodes, edges, settings, pin)


def _mask_tree(value: Any, row_secret: bool = False, by_name: bool = False) -> Any:
    if isinstance(value, dict):
        secret_row = isinstance(value.get("name"), str) and bool(_SECRET_KEY.search(value["name"]))
        out = {}
        for k in sorted(value, key=str):
            v = value[k]
            if isinstance(v, str) and ((secret_row and k == "value") or _SECRET_KEY.search(str(k))) and _looks_secret_literal(v):
                out[k] = hide(v)
            else:
                out[k] = _mask_tree(v, by_name=by_name)
        return out
    if isinstance(value, list):
        if by_name and named_rows(value):
            value = sorted(value, key=lambda v: v["name"])
        return [_mask_tree(v, by_name=by_name) for v in value]
    if isinstance(value, str) and _SECRET_VALUE.search(value):
        return _SECRET_VALUE.sub(lambda m: hide(m.group(0)), value)
    return value


def canonical(obj: Any, include_pin_data: bool = False, keep_positions: bool = False, by_name: bool = True) -> dict:
    """A stable, secret-free JSON form: no ids, positions or save timestamps, nodes sorted by name,
    and (with `by_name`) named parameter rows sorted by name."""
    if isinstance(obj, dict) and isinstance(obj.get("workflow"), dict) and "nodes" not in obj:
        obj = obj["workflow"]
    if isinstance(obj, list) and len(obj) == 1:
        obj = obj[0]
    if not (isinstance(obj, dict) and isinstance(obj.get("nodes"), list)):
        raise NotAWorkflow("not an n8n workflow (no 'nodes' list)")
    drop = {"id", "versionId", "createdAt", "updatedAt", "meta", "instanceId", "shared", "triggerCount", "isArchived", "staticData"}
    if not include_pin_data:
        drop.add("pinData")
    out = {k: _mask_tree(v) for k, v in obj.items() if k not in drop and k not in ("nodes", "connections")}
    nodes = []
    for n in sorted((n for n in obj["nodes"] if isinstance(n, dict)), key=lambda n: str(n.get("name"))):
        drop_n = {"id", "webhookId"} | (set() if keep_positions else {"position"})
        nodes.append(_mask_tree({k: v for k, v in n.items() if k not in drop_n}, by_name=by_name))
    out["nodes"] = nodes
    conns = obj.get("connections")
    out["connections"] = _mask_tree(conns) if isinstance(conns, dict) else {}
    return dict(sorted(out.items()))
