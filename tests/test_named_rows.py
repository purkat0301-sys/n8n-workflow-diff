import copy
import json

from conftest import node

from n8n_workflow_diff.cli import main
from n8n_workflow_diff.diff import apply, diff, same
from n8n_workflow_diff.model import build, canonical, flatten, named_rows, row_label


def http(headers, query=None):
    params = {"url": "https://api.example.com/x", "sendHeaders": True,
              "headerParameters": {"parameters": headers}}
    if query is not None:
        params["sendQuery"] = True
        params["queryParameters"] = {"parameters": query}
    return {"name": "W", "nodes": [node("h", "Call API", "n8n-nodes-base.httpRequest", params, 4.2)], "connections": {}}


H = [{"name": "Accept", "value": "application/json"}, {"name": "X-Client", "value": "forge"},
     {"name": "Authorization", "value": "Bearer abcdefghijklmnopqrstuvwxyz012345"}]


def changes(a, b, by_name=True):
    return diff(build(a, by_name=by_name), build(b, by_name=by_name))


def test_named_rows_detection():
    assert named_rows(H)
    assert not named_rows([])
    assert not named_rows([{"name": "a"}, {"name": "a"}])        # duplicate names: order may matter
    assert not named_rows([{"name": "a"}, {"value": 1}])          # a row without a name
    assert not named_rows([{"name": ""}])
    assert not named_rows(["a", "b"])
    assert row_label('we"ird]') == '[name="we\\"ird]"]'


def test_reordered_headers_and_query_are_not_a_change():
    old = http(H, [{"name": "page", "value": "1"}, {"name": "limit", "value": "50"}])
    new = http(list(reversed(H)), [{"name": "limit", "value": "50"}, {"name": "page", "value": "1"}])
    assert changes(old, new) == []
    assert changes(old, new, by_name=False) != []                 # --keep-order restores positional matching


def test_edit_inside_a_moved_row_is_one_change():
    new_h = copy.deepcopy([H[2], H[0], H[1]])
    new_h[1]["value"] = "text/csv"                                # Accept, now in a different position
    (c,) = changes(http(H), http(new_h))
    assert c.kind == "node-changed" and c.op == "change"
    assert c.path == 'parameters.headerParameters.parameters[name="Accept"].value'
    assert (c.old, c.new) == ("application/json", "text/csv")


def test_added_and_removed_rows_are_named():
    new_h = [H[0], H[2], {"name": "X-Trace", "value": "1"}]       # X-Client removed, X-Trace added
    got = {(c.op, c.path) for c in changes(http(H), http(new_h))}
    assert ('remove', 'parameters.headerParameters.parameters[name="X-Client"].name') in got
    assert ('add', 'parameters.headerParameters.parameters[name="X-Trace"].value') in got
    assert all("[0]" not in p and "[1]" not in p for _, p in got)


def test_secret_row_is_still_hidden_by_name():
    flat = flatten(http(H)["nodes"][0])
    value = flat['parameters.headerParameters.parameters[name="Authorization"].value']
    assert value.startswith("<secret ") and "abcdefghij" not in json.dumps(flat)


def test_token_shaped_row_name_is_masked_in_the_path():
    rows = [{"name": "ghp_" + "A" * 36, "value": "x"}]
    flat = flatten({"p": rows})
    assert all("AAAAAAAAAA" not in k for k in flat)


def test_replay_property_holds_with_named_rows():
    old = http(H, [{"name": "page", "value": "1"}])
    new = http([H[1], {"name": "Accept", "value": "text/csv"}], [{"name": "page", "value": "2"}, {"name": "q", "value": "a"}])
    a, b = build(old), build(new)
    assert same(apply(a, diff(a, b)), b)


def test_set_node_assignments_matched_by_name():
    def setnode(assignments):
        return {"name": "W", "connections": {}, "nodes": [node("s", "Shape", "n8n-nodes-base.set",
                {"assignments": {"assignments": assignments}}, 3.4)]}
    a1 = {"id": "1", "name": "total", "value": "={{ $json.sum }}", "type": "number"}
    a2 = {"id": "2", "name": "currency", "value": "EUR", "type": "string"}
    assert changes(setnode([a1, a2]), setnode([a2, a1])) == []


def test_normalize_sorts_named_rows_unless_keep_order(tmp_path, capsys):
    p = tmp_path / "w.json"
    p.write_text(json.dumps(http(list(reversed(H)))), encoding="utf-8")
    assert main(["normalize", str(p)]) == 0
    rows = json.loads(capsys.readouterr().out)["nodes"][0]["parameters"]["headerParameters"]["parameters"]
    assert [r["name"] for r in rows] == ["Accept", "Authorization", "X-Client"]
    assert main(["normalize", str(p), "--keep-order"]) == 0
    rows = json.loads(capsys.readouterr().out)["nodes"][0]["parameters"]["headerParameters"]["parameters"]
    assert [r["name"] for r in rows] == ["Authorization", "X-Client", "Accept"]
    assert canonical(http(H)) == canonical(http(list(reversed(H))))


def test_cli_keep_order_flag(tmp_path, capsys):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    a.write_text(json.dumps(http(H)), encoding="utf-8")
    b.write_text(json.dumps(http(list(reversed(H)))), encoding="utf-8")
    assert main([str(a), str(b), "--exit-code"]) == 0
    capsys.readouterr()
    assert main([str(a), str(b), "--exit-code", "--keep-order"]) == 1
    assert "abcdefghij" not in capsys.readouterr().out
