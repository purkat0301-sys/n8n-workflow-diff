import copy
import json
from pathlib import Path

import pytest
from conftest import base

from n8n_workflow_diff.cli import main
from n8n_workflow_diff import __version__

EX = Path(__file__).resolve().parents[1] / "examples"


def run(capsys, *argv):
    code = main(list(argv))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_no_changes_prints_so_and_exits_zero(write, capsys):
    p = write("a.json", base())
    code, out, _ = run(capsys, str(p), str(write("b.json", base())), "--exit-code")
    assert code == 0 and out.strip().endswith("no changes")


def test_exit_code_flag(write, capsys):
    new = base()
    new["nodes"][1]["parameters"]["url"] = "https://other.example"
    a, b = write("a.json", base()), write("b.json", new)
    assert run(capsys, str(a), str(b))[0] == 0
    code, out, _ = run(capsys, str(a), str(b), "--exit-code")
    assert code == 1 and "parameters.url" in out


def test_formats(write, capsys):
    new = base()
    new["nodes"][1]["parameters"]["url"] = "https://other.example"
    a, b = write("a.json", base()), write("b.json", new)
    _, md, _ = run(capsys, str(a), str(b), "--format", "markdown")
    assert md.startswith("### n8n workflow changes: `Flow`") and "```diff" in md
    _, js, _ = run(capsys, str(a), str(b), "--format", "json")
    data = json.loads(js)
    assert data["summary"]["nodes_changed"] == 1 and data["changes"][0]["path"] == "parameters.url" and data["changes"][0]["new"] == "https://other.example"


def test_bad_input_exits_two(write, capsys, tmp_path):
    good = write("g.json", base())
    assert run(capsys, str(good), str(write("n.json", {"a": 1})))[0] == 2
    assert run(capsys, str(good), str(write("x.json", "{oops")))[0] == 2
    assert run(capsys, str(good), str(tmp_path / "missing.json"))[0] == 2
    assert run(capsys, str(good))[0] == 2
    assert run(capsys, "--rev", "HEAD", str(good), str(good))[0] == 2


def test_normalize_prints_canonical_json_without_secrets(write, capsys):
    wf = base()
    wf["nodes"][1]["parameters"]["apiKey"] = "supersecretvalue123"
    code, out, _ = run(capsys, "normalize", str(write("a.json", wf)))
    data = json.loads(out)
    assert code == 0 and "supersecretvalue123" not in out and "versionId" not in data and "position" not in data["nodes"][0]
    assert run(capsys, "normalize", str(write("bad.json", {"a": 1})))[0] == 2


def test_rev_compares_against_git_history(repo, capsys, monkeypatch):
    tmp, git = repo
    f = tmp / "flow.json"
    f.write_text(json.dumps(base()))
    git("add", "."); git("commit", "-q", "-m", "one")
    new = copy.deepcopy(base())
    new["nodes"][1]["parameters"]["url"] = "https://two.example"
    f.write_text(json.dumps(new))
    git("commit", "-qam", "two")
    f.write_text(json.dumps(base()))  # working tree goes back to version one
    monkeypatch.chdir(tmp)
    code, out, _ = run(capsys, "--rev", "HEAD", "flow.json", "--format", "json")
    assert code == 0 and json.loads(out)["changes"][0]["new"] == "https://x.example/a"
    _, out, _ = run(capsys, "--rev", "HEAD~1..HEAD", "flow.json", "--format", "json")
    assert json.loads(out)["changes"][0]["new"] == "https://two.example"
    assert run(capsys, "--rev", "HEAD~5", "flow.json")[0] == 2
    assert run(capsys, "--rev", "HEAD", "nope.json")[0] == 2


def test_example_pair_report(capsys):
    code, out, _ = run(capsys, str(EX / "invoice-digest.old.json"), str(EX / "invoice-digest.new.json"))
    assert code == 0
    for line in ['> node renamed: "Post summary" -> "Post to #finance"', '- node "Spare" (noOp)', '+ node "Keep a copy" (googleSheets)',
                 '- connection "Load invoices" -> "Spare"', '+ connection "Post to #finance" -> "Keep a copy"',
                 '~ workflow settings.timezone: "UTC" -> "Europe/Berlin"']:
        assert line in out
    assert "demo-token" not in out and "position" not in out
    assert out.strip().splitlines()[-1] == "1 node(s) added, 1 removed, 1 renamed, 3 changed, 1 connection(s) added, 1 removed, 1 setting(s) changed"


def test_version(capsys):
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out
