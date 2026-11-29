"""Compare two normalised workflows."""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .model import Model, Node


@dataclass
class Change:
    kind: str  # node-added node-removed node-renamed node-changed edge-added edge-removed setting-changed pin-data-changed
    node: str | None = None  # node name (new name for renames)
    path: str | None = None
    op: str | None = None  # add | remove | change (for path-level changes)
    old: Any = None
    new: Any = None
    attrs: dict | None = None  # full attributes for added / removed nodes
    old_name: str | None = None  # for renames
    edge: tuple | None = None
    detail: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        d = {k: v for k, v in self.__dict__.items() if v not in (None, {}) or k in ("old", "new") and self.op in ("change", "remove", "add")}
        if self.edge:
            d["edge"] = {"from": self.edge[0], "kind": self.edge[1], "output": self.edge[2], "to": self.edge[3], "input": self.edge[4]}
        d.pop("detail", None)
        return d


def _same_attrs(a: Node, b: Node) -> bool:
    return a.type == b.type and a.attrs == b.attrs


def _rename_map(old: Model, new: Model) -> dict[str, str]:
    mapping: dict[str, str] = {}
    new_by_id: dict[str, list[str]] = {}
    for n in new.nodes.values():
        if n.id:
            new_by_id.setdefault(n.id, []).append(n.name)
    old_ids: dict[str, int] = {}
    for n in old.nodes.values():
        if n.id:
            old_ids[n.id] = old_ids.get(n.id, 0) + 1
    for n in old.nodes.values():
        if not n.id or old_ids[n.id] != 1 or len(new_by_id.get(n.id, [])) != 1:
            continue
        target = new_by_id[n.id][0]
        if target != n.name and n.name not in new.nodes and target not in old.nodes:
            mapping[n.name] = target
    taken = set(mapping.values())
    removed = [n for n in old.nodes.values() if n.name not in new.nodes and n.name not in mapping]
    added = [n for n in new.nodes.values() if n.name not in old.nodes and n.name not in taken]
    for r in removed:
        for a in added:
            if a.name not in taken and _same_attrs(r, a):
                mapping[r.name] = a.name
                taken.add(a.name)
                break
    return mapping


def diff(old: Model, new: Model, positions: bool = False) -> list[Change]:
    out: list[Change] = []
    rename = _rename_map(old, new)
    for o, n in sorted(rename.items(), key=lambda kv: kv[1]):
        out.append(Change("node-renamed", node=n, old_name=o))
    renamed_new = set(rename.values())
    for name in sorted(set(old.nodes) - set(new.nodes) - set(rename)):
        out.append(Change("node-removed", node=name, attrs=old.nodes[name].attrs))
    for name in sorted(set(new.nodes) - set(old.nodes) - renamed_new):
        out.append(Change("node-added", node=name, attrs=new.nodes[name].attrs))
    pairs = [(n, n) for n in sorted(set(old.nodes) & set(new.nodes))] + [(o, n) for o, n in sorted(rename.items(), key=lambda kv: kv[1])]
    for o, n in pairs:
        a, b = old.nodes[o].attrs, new.nodes[n].attrs
        for path in sorted(set(a) | set(b)):
            if path in a and path in b:
                if a[path] != b[path] or type(a[path]) is not type(b[path]):
                    out.append(Change("node-changed", node=n, path=path, op="change", old=a[path], new=b[path]))
            elif path in a:
                out.append(Change("node-changed", node=n, path=path, op="remove", old=a[path]))
            else:
                out.append(Change("node-changed", node=n, path=path, op="add", new=b[path]))
        if positions and old.nodes[o].position != new.nodes[n].position:
            out.append(Change("node-changed", node=n, path="position", op="change", old=list(old.nodes[o].position or ()), new=list(new.nodes[n].position or ())))
    mapped = {(rename.get(s, s), k, oi, rename.get(t, t), ti) for s, k, oi, t, ti in old.edges}
    for e in sorted(new.edges - mapped):
        out.append(Change("edge-added", edge=e))
    for e in sorted(mapped - new.edges):
        out.append(Change("edge-removed", edge=e))
    if old.name != new.name:
        out.append(Change("setting-changed", path="name", op="change", old=old.name, new=new.name))
    for path in sorted(set(old.settings) | set(new.settings)):
        a, b = old.settings.get(path, _MISSING), new.settings.get(path, _MISSING)
        if a != b:
            out.append(Change("setting-changed", path=path, op="change" if a is not _MISSING and b is not _MISSING else "add" if a is _MISSING else "remove",
                              old=None if a is _MISSING else a, new=None if b is _MISSING else b))
    pin_nodes = sorted({p.split(".")[0].split("[")[0] for p in set(old.pin) | set(new.pin) if old.pin.get(p, _MISSING) != new.pin.get(p, _MISSING)})
    for name in pin_nodes:
        out.append(Change("pin-data-changed", node=rename.get(name, name)))
    return out


_MISSING = object()


def apply(model: Model, changes: list[Change]) -> Model:
    """Replay a change list on a model. Used to prove a diff is complete: apply(old, diff(old, new)) == new."""
    m = copy.deepcopy(model)
    renames = {c.old_name: c.node for c in changes if c.kind == "node-renamed"}
    for old_name, new_name in renames.items():
        node = m.nodes.pop(old_name)
        node.name = new_name
        m.nodes[new_name] = node
    m.edges = {(renames.get(s, s), k, oi, renames.get(t, t), ti) for s, k, oi, t, ti in m.edges}
    for c in changes:
        if c.kind == "node-removed":
            del m.nodes[c.node]
        elif c.kind == "node-added":
            m.nodes[c.node] = Node(c.node, None, str(c.attrs.get("type", "")), dict(c.attrs))
        elif c.kind == "node-changed" and c.path != "position":
            attrs = m.nodes[c.node].attrs
            if c.op == "remove":
                del attrs[c.path]
            else:
                attrs[c.path] = c.new
            if c.path == "type":
                m.nodes[c.node].type = str(c.new)
        elif c.kind == "edge-added":
            m.edges.add(c.edge)
        elif c.kind == "edge-removed":
            m.edges.discard(c.edge)
        elif c.kind == "setting-changed":
            if c.path == "name":
                m.name = c.new
            elif c.op == "remove":
                del m.settings[c.path]
            else:
                m.settings[c.path] = c.new
    return m


def same(a: Model, b: Model) -> bool:
    return (a.name == b.name and set(a.nodes) == set(b.nodes) and a.edges == b.edges and a.settings == b.settings
            and all(a.nodes[k].attrs == b.nodes[k].attrs for k in a.nodes))
