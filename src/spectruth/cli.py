from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from . import demo, record, score
from .check import BREAKING, QUIET, Finding, compare
from .store import load_responses, load_spec


def fix(f: Finding) -> str:
    """The change to the document that would make it match, if the service is right."""
    return {
        "null": "allow null: type: [..., \"null\"]",
        "missing field": "remove it from `required`",
        "unlisted value": f"add {f.detail} to the list",
        "wrong type": "document the type that is sent",
        "status code": f"document status {f.detail}",
        "content type": f"document {f.example}",
        "undocumented field": "document " + (f.detail if len(f.names) < 6 else f"these {len(f.names)} fields"),
        "forbidden field": "document these fields, or allow others",
        "bad pattern": "loosen the pattern",
        "bad format": "correct or remove `format`",
        "swapped coordinates": "fix the service, or document the order",
    }.get(f.kind, "")


def as_text(findings: list[Finding], limit: int = 0) -> str:
    lines, last = [], None
    for f in findings[:limit or None]:
        if f.kind != last:
            lines.append(f"\n{f.kind.upper()}: {({**BREAKING, **QUIET})[f.kind]}")
            last = f.kind
        if f.kind == "never seen":
            lines.append(f"  {f.label}  (0 of {f.total})")
            continue
        lines.append(f"  {f.label}  ({f.bad} of {f.total} values, {len(f.responses)} responses, {len(f.endpoints)} endpoints)")
        if f.detail:
            lines.append(f"      {f.detail[:150]}")
        lines.append(f"      seen: {f.example}   fix: {fix(f)}")
    return "\n".join(lines).strip()


def cmd_check(a) -> int:
    findings, depth = compare(load_spec(a.spec), load_responses(a.responses))
    if a.json:
        print(json.dumps([{**f.__dict__, "responses": len(f.responses), "snippet": f.snippet, "endpoints": sorted(f.endpoints), "fix": fix(f)} for f in findings], indent=1))
    else:
        print(as_text(findings))
        print(f"\n{sum(depth.values())} responses, {depth['body']} compared in full.")
    return 1 if any(f.kind in BREAKING for f in findings) else 0


def cmd_record(a) -> int:
    new, finished = record.run(json.loads(a.plan.read_text()), a.base, a.out, max(a.gap, 0.5), a.seconds)
    print(f"{new} new responses in {a.out}. " + ("Finished." if finished else "Run again to continue."))
    return 0


def cmd_summarise(a) -> int:
    spec, responses = load_spec(a.spec), [r for r in load_responses(a.responses) if r["status"]]
    text = json.dumps(demo.summary(spec, responses, score.run(spec, responses)), indent=1)
    if re.search(r"[\w.]+@[\w.]+\.\w+|\d{3}[-.) ]+\d{3}[-. ]+\d{4}", text):
        raise ValueError("the summary holds something like an email address or phone number, so it was not written")
    a.out.write_text(text + "\n", encoding="utf-8")
    print(f"Wrote {a.out}")
    return 0


def cmd_demo(a) -> int:
    print(demo.run(a.out))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="spectruth", description="Compare an OpenAPI document with what the API really returns.")
    sub = p.add_subparsers(required=True)
    s = sub.add_parser("check", help="compare recorded responses with a document; exit code 1 if anything could break a client")
    s.add_argument("spec", type=Path)
    s.add_argument("responses", type=Path)
    s.add_argument("--json", action="store_true")
    s.set_defaults(run=cmd_check)
    s = sub.add_parser("record", help="record responses slowly, following a plan (GET only)")
    s.add_argument("plan", type=Path)
    s.add_argument("--base", required=True, help="for example https://api.weather.gov")
    s.add_argument("--out", type=Path, default=Path("data/responses.jsonl"))
    s.add_argument("--gap", type=float, default=1.0, help="seconds between requests, at least 0.5")
    s.add_argument("--seconds", type=float, default=100, help="stop after this long; run again to continue")
    s.set_defaults(run=cmd_record)
    s = sub.add_parser("demo", help="re-check the stored weather.gov snippets and write demo/index.html (offline)")
    s.add_argument("--out", type=Path, default=Path("demo/index.html"))
    s.set_defaults(run=cmd_demo)
    s = sub.add_parser("summarise", help="full run plus planted changes; writes totals and one short snippet per difference")
    s.add_argument("spec", type=Path)
    s.add_argument("responses", type=Path)
    s.add_argument("--out", type=Path, default=Path("src/spectruth/bundled/results.json"))
    s.set_defaults(run=cmd_summarise)
    a = p.parse_args(argv)
    try:
        return a.run(a)
    except (OSError, ValueError) as e:
        print(f"spectruth: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
