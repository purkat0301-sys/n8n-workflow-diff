"""Command line: n8n-workflow-diff OLD NEW | --rev REV FILE | normalize FILE"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import __version__
from .diff import diff
from .model import NotAWorkflow, build, canonical
from .render import to_json, to_markdown, to_text


def _git_show(rev: str, path: Path) -> str:
    try:
        return subprocess.run(["git", "show", f"{rev}:./{path.as_posix()}"], capture_output=True, text=True, check=True, encoding="utf-8").stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        raise ValueError(f"cannot read {path} at {rev}: {detail.strip().splitlines()[-1] if detail.strip() else 'git failed'}") from None


def _load(text: str, label: str):
    try:
        return json.loads(text)
    except ValueError as exc:
        raise ValueError(f"{label} is not valid JSON: {exc}") from None


def _read(path: Path):
    try:
        return _load(path.read_text(encoding="utf-8-sig"), str(path))
    except OSError as exc:
        raise ValueError(f"cannot read {path}: {exc}") from None


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="n8n-workflow-diff", description="Semantic diff for n8n workflow JSON. Also: n8n-workflow-diff normalize FILE (for git textconv).")
    p.add_argument("paths", nargs="+", type=Path, help="OLD NEW, or with --rev a single FILE")
    p.add_argument("--rev", metavar="REV[..REV2]", help="compare FILE at REV with the working tree (or with REV2)")
    p.add_argument("--format", choices=["text", "markdown", "json"], default="text")
    p.add_argument("--positions", action="store_true", help="also report moved nodes")
    p.add_argument("--pin-data", action="store_true", help="also report changes in pinned test data")
    p.add_argument("--keep-order", action="store_true",
                   help="compare named rows (headers, query and body parameters, Set fields) by position, not by name")
    p.add_argument("--exit-code", action="store_true", help="exit 1 when there are changes (like git diff --exit-code)")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return p


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv and argv[0] == "normalize":
            ap = argparse.ArgumentParser(prog="n8n-workflow-diff normalize", description="Print a canonical, secret-free form of a workflow (git textconv).")
            ap.add_argument("file", type=Path)
            ap.add_argument("--pin-data", action="store_true")
            ap.add_argument("--positions", action="store_true")
            ap.add_argument("--keep-order", action="store_true", help="do not sort named parameter rows")
            a = ap.parse_args(argv[1:])
            print(json.dumps(canonical(_read(a.file), a.pin_data, a.positions, not a.keep_order), indent=2, ensure_ascii=False))
            return 0
        args = build_parser().parse_args(argv)
        if args.rev:
            if len(args.paths) != 1:
                raise ValueError("--rev takes exactly one FILE")
            f = args.paths[0]
            a_rev, _, b_rev = args.rev.partition("..")
            old_obj = _load(_git_show(a_rev, f), f"{f} at {a_rev}")
            new_obj = _load(_git_show(b_rev, f), f"{f} at {b_rev}") if b_rev else _read(f)
        else:
            if len(args.paths) != 2:
                raise ValueError("give OLD and NEW files (or --rev REV FILE)")
            old_obj, new_obj = _read(args.paths[0]), _read(args.paths[1])
        old, new = build(old_obj, args.pin_data, not args.keep_order), build(new_obj, args.pin_data, not args.keep_order)
    except (ValueError, NotAWorkflow) as exc:
        print(f"n8n-workflow-diff: {exc}", file=sys.stderr)
        return 2
    changes = diff(old, new, args.positions)
    print({"text": to_text, "markdown": to_markdown, "json": to_json}[args.format](changes, old, new))
    return 1 if (changes and args.exit_code) else 0
