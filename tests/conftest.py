import copy
import json
import subprocess
from pathlib import Path

import pytest


def node(id_, name, type_="n8n-nodes-base.set", params=None, version=1, pos=(0, 0), **extra):
    n = {"id": id_, "name": name, "type": type_, "typeVersion": version, "position": list(pos), "parameters": params or {}}
    n.update(extra)
    return n


def link(*names):
    return {a: {"main": [[{"node": b, "type": "main", "index": 0}]]} for a, b in zip(names, names[1:])}


def base():
    return {"id": "w1", "name": "Flow", "versionId": "v1", "active": False, "updatedAt": "2026-01-01T00:00:00Z",
            "nodes": [node("a", "Start", "n8n-nodes-base.manualTrigger"),
                      node("b", "Fetch", "n8n-nodes-base.httpRequest", {"url": "https://x.example/a"}, 4.2, (200, 0)),
                      node("c", "Shape", "n8n-nodes-base.set", {"v": 1}, 3.4, (400, 0))],
            "connections": link("Start", "Fetch", "Shape"), "settings": {"executionOrder": "v1"}}


@pytest.fixture()
def wf():
    return copy.deepcopy(base())


@pytest.fixture()
def write(tmp_path):
    def _w(name, obj):
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")
        return p
    return _w


@pytest.fixture()
def repo(tmp_path):
    def git(*a):
        subprocess.run(["git", "-C", str(tmp_path), "-c", "user.name=t", "-c", "user.email=t@example.com", *a], check=True, capture_output=True)
    git("init", "-q")
    return tmp_path, git
