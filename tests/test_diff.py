import copy

import pytest
from conftest import base, link, node

from n8n_workflow_diff.diff import apply, diff, same
from n8n_workflow_diff.model import NotAWorkflow, build, canonical, flatten, hide


def d(old, new, **kw):
    return diff(build(old, kw.get("pin", False)), build(new, kw.get("pin", False)), kw.get("positions", False))


def kinds(changes):
    return [c.kind for c in changes]


def test_identical_workflows_have_no_changes(wf):
    assert d(wf, copy.deepcopy(wf)) == []


def test_noise_is_ignored(wf):
    new = copy.deepcopy(wf)
    new["versionId"], new["updatedAt"], new["id"] = "v2", "2027-01-01T00:00:00Z", "w2"
    new["meta"] = {"instanceId": "zzz"}
    for i, n in enumerate(new["nodes"]):
        n["position"] = [i * 7, i * 3]
        n["webhookId"] = f"hook-{i}"
    new["nodes"].reverse()
    assert d(wf, new) == []


def test_positions_are_reported_only_on_request(wf):
    new = copy.deepcopy(wf)
    new["nodes"][1]["position"] = [999, 9]
    assert d(wf, new) == []
    c = d(wf, new, positions=True)
    assert [(x.node, x.path) for x in c] == [("Fetch", "position")]


def test_changed_added_removed_parameters(wf):
    new = copy.deepcopy(wf)
    new["nodes"][1]["parameters"]["url"] = "https://x.example/b"
    new["nodes"][1]["parameters"]["method"] = "POST"
    del new["nodes"][2]["parameters"]["v"]
    got = {(c.node, c.path, c.op) for c in d(wf, new)}
    assert got == {("Fetch", "parameters.url", "change"), ("Fetch", "parameters.method", "add"), ("Shape", "parameters.v", "remove")}


def test_type_change_and_disabled_flag(wf):
    new = copy.deepcopy(wf)
    new["nodes"][2]["disabled"] = True
    new["nodes"][2]["typeVersion"] = 3.5
    assert {(c.path, c.op) for c in d(wf, new)} == {("disabled", "add"), ("typeVersion", "change")}


def test_value_type_changes_count(wf):
    new = copy.deepcopy(wf)
    new["nodes"][2]["parameters"]["v"] = True  # 1 == True in Python, but it is a different value in JSON
    assert [c.path for c in d(wf, new)] == ["parameters.v"]


def test_added_and_removed_nodes_and_edges(wf):
    new = copy.deepcopy(wf)
    new["nodes"].append(node("d", "Save", "n8n-nodes-base.noOp"))
    new["connections"] = link("Start", "Fetch", "Shape", "Save")
    c = d(wf, new)
    assert kinds(c) == ["node-added", "edge-added"] and c[0].node == "Save" and c[1].edge == ("Shape", "main", 0, "Save", 0)
    c = d(new, wf)
    assert kinds(c) == ["node-removed", "edge-removed"]


def test_rename_by_id_keeps_edges_and_reports_other_edits(wf):
    new = copy.deepcopy(wf)
    new["nodes"][1]["name"] = "Get items"
    new["nodes"][1]["parameters"]["url"] = "https://x.example/z"
    new["connections"] = link("Start", "Get items", "Shape")
    c = d(wf, new)
    assert kinds(c) == ["node-renamed", "node-changed"]
    assert (c[0].old_name, c[0].node) == ("Fetch", "Get items") and c[1].node == "Get items"


def test_rename_without_ids_is_found_when_the_node_is_otherwise_identical(wf):
    new = copy.deepcopy(wf)
    for n in wf["nodes"] + new["nodes"]:
        del n["id"]
    new["nodes"][2]["name"] = "Shape v2"
    new["connections"] = link("Start", "Fetch", "Shape v2")
    assert kinds(d(wf, new)) == ["node-renamed"]


def test_rename_plus_edit_without_ids_is_remove_and_add(wf):
    new = copy.deepcopy(wf)
    for n in wf["nodes"] + new["nodes"]:
        del n["id"]
    new["nodes"][2]["name"] = "Shape v2"
    new["nodes"][2]["parameters"]["v"] = 2
    new["connections"] = link("Start", "Fetch", "Shape v2")
    assert set(kinds(d(wf, new))) == {"node-removed", "node-added", "edge-removed", "edge-added"}


def test_edge_details_matter(wf):
    new = copy.deepcopy(wf)
    new["connections"]["Fetch"]["main"][0][0]["index"] = 1
    assert set(kinds(d(wf, new))) == {"edge-added", "edge-removed"}
    ai = copy.deepcopy(wf)
    ai["connections"]["Shape"] = {"ai_tool": [[{"node": "Fetch", "type": "ai_tool", "index": 0}]]}
    assert kinds(d(wf, ai)) == ["edge-added"]


def test_workflow_level_changes(wf):
    new = copy.deepcopy(wf)
    new["name"] = "Flow 2"
    new["active"] = True
    new["settings"]["timezone"] = "UTC"
    new["tags"] = [{"name": "b"}, {"name": "a"}]
    got = {(c.path, c.op) for c in d(wf, new)}
    assert got == {("name", "change"), ("active", "change"), ("settings.timezone", "add"), ("tags", "add")}
    wf2 = copy.deepcopy(new)
    wf2["tags"] = [{"name": "a"}, {"name": "b"}]
    assert [c for c in d(new, wf2)] == []


def test_pin_data_only_with_flag(wf):
    new = copy.deepcopy(wf)
    new["pinData"] = {"Fetch": [{"json": {"a": 1}}]}
    assert d(wf, new) == []
    c = d(wf, new, pin=True)
    assert [(x.kind, x.node) for x in c] == [("pin-data-changed", "Fetch")]


def test_secrets_are_hidden_but_changes_still_show(wf):
    wf["nodes"][1]["parameters"]["headerParameters"] = {"parameters": [{"name": "Authorization", "value": "Bearer abcdefghijklmnop1234"}]}
    new = copy.deepcopy(wf)
    new["nodes"][1]["parameters"]["headerParameters"]["parameters"][0]["value"] = "Bearer zyxwvutsrqponmlk9876"
    new["nodes"][1]["parameters"]["body"] = "key sk-" + "q" * 30
    c = d(wf, new)
    shown = repr([(x.old, x.new) for x in c])
    assert "abcdefghijklmnop" not in shown and "zyxwvutsrqpon" not in shown and "q" * 30 not in shown
    assert {x.path for x in c} == {'parameters.headerParameters.parameters[name="Authorization"].value', "parameters.body"}


def test_expressions_and_placeholders_are_not_hidden():
    out = flatten({"a": {"name": "Authorization", "value": "={{ $json.t }}"}, "apiKey": "<YOUR_KEY>", "password": "short", "x": "plain text"})
    assert out["a.value"] == "={{ $json.t }}" and out["apiKey"] == "<YOUR_KEY>" and out["password"] == "short" and out["x"] == "plain text"
    assert hide("a") != hide("b") and hide("a").startswith("<secret ")


def test_empty_containers_count_as_unset(wf):
    assert flatten({"a": {}, "b": [], "c": {"d": []}, "e": 0}) == {"e": 0}
    new = copy.deepcopy(wf)
    new["nodes"][2]["parameters"] = {"options": {}}
    del new["nodes"][2]["parameters"]["options"]
    new["nodes"][1]["parameters"]["options"] = {}
    assert [c.path for c in d(wf, new)] == ["parameters.v"]


@pytest.mark.parametrize("mutator", [
    lambda w: w["nodes"].append(node("z", "New", params={"a": [1, {"b": 2}]})),
    lambda w: w["nodes"].pop(1),
    lambda w: w["nodes"][1]["parameters"].update(url="https://changed.example"),
    lambda w: w["nodes"][1].update(name="Renamed"),
    lambda w: w["connections"].pop("Start"),
    lambda w: w["settings"].update(a=1),
    lambda w: w.update(name="Other"),
])
def test_applying_the_diff_to_old_gives_new(wf, mutator):
    new = copy.deepcopy(wf)
    mutator(new)
    if any(n["name"] == "Renamed" for n in new["nodes"]):
        new["connections"] = link("Start", "Renamed", "Shape")
    a, b = build(wf), build(new)
    assert same(apply(a, diff(a, b)), b)


def test_input_shapes(wf):
    assert build({"workflow": wf}).name == "Flow" and build([wf]).name == "Flow"
    for bad in ({"a": 1}, [1, 2], "x", [wf, wf]):
        with pytest.raises(NotAWorkflow):
            build(bad)


def test_canonical_form_is_stable_and_secret_free(wf):
    wf["nodes"][1]["parameters"]["apiKey"] = "supersecretvalue123"
    other = copy.deepcopy(wf)
    other["nodes"].reverse()
    other["nodes"][0]["position"] = [5, 5]
    other["versionId"] = "zzz"
    a, b = canonical(wf), canonical(other)
    assert a == b and "supersecretvalue123" not in repr(a) and [n["name"] for n in a["nodes"]] == ["Fetch", "Shape", "Start"]
    assert "position" in canonical(wf, keep_positions=True)["nodes"][0] and "pinData" not in a


def test_malformed_pieces_do_not_crash():
    odd = {"nodes": [{"name": "A"}, 5, {"type": "x"}, {"name": "B", "position": "no"}],
           "connections": {"A": {"main": "oops"}, "B": {"main": [[{"node": 7}], None, [{"node": "A", "index": "x"}]]}, "C": 3}}
    m = build(odd)
    assert set(m.nodes) == {"A", "B"} and ("B", "main", 2, "A", 0) in m.edges


def test_duplicate_node_names_do_not_depend_on_file_order(wf):
    wf["nodes"] += [node("n1", "Sticky Note", "n8n-nodes-base.stickyNote", {"content": "first"}), node("n2", "Sticky Note", "n8n-nodes-base.stickyNote", {"content": "second"})]
    other = copy.deepcopy(wf)
    other["nodes"].reverse()
    assert d(wf, other) == []
    other["nodes"][0]["parameters"]["content"] = "changed" if other["nodes"][0]["name"] == "Sticky Note" else other["nodes"][0]["parameters"].get("content", "")
    assert len(build(wf).nodes) == 5
