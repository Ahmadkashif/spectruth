"""Summarise a full run, and draw the page from a stored summary."""
from __future__ import annotations

import html
import json
from collections import Counter
from importlib import resources
from pathlib import Path

from .check import BREAKING, Finding, compare, recheck
from .score import CHANGES

e = html.escape
KIND_WORDS = {
    "null": "Empty where it may not be", "unlisted value": "Value not on the list", "missing field": "Promised, but absent",
    "wrong type": "Another type", "bad format": "Another format", "bad pattern": "Another pattern", "status code": "Unlisted status",
    "content type": "Unlisted content type", "swapped coordinates": "Coordinates the wrong way round", "forbidden field": "Extra fields not allowed",
    "out of range": "Outside the limits", "ambiguous": "Fits two options at once", "undocumented field": "Never mentioned",
}


def groups(findings: list[Finding]) -> list[Finding]:
    """Merge unlisted values of one field, so each place on the page is one entry."""
    out: dict[tuple, Finding] = {}
    for f in findings:
        key = (f.kind, f.label)
        if key not in out:
            out[key] = Finding(**{**f.__dict__, "responses": set(f.responses), "endpoints": set(f.endpoints)})
            continue
        g = out[key]
        g.bad += f.bad
        g.responses |= f.responses
        g.endpoints |= f.endpoints
        if f.example not in g.example:
            g.example += ", " + f.example
    return list(out.values())


def summary(spec: dict, responses: list[dict], score: dict) -> dict:
    """Totals of a full run, with one short snippet per difference. This is all the repo keeps of a recording."""
    findings, depth = compare(spec, responses)
    entries = groups(findings)
    hard = {p for f in entries if f.kind in BREAKING for p in f.endpoints}
    soft = {p for f in entries if f.kind == "undocumented field" for p in f.endpoints}
    asked = {r["path"] for r in responses if r["status"]}
    read = {r["path"] for r in responses if r["status"] == 200 and r["body"] is not None}
    days = sorted(r["at"][:10] for r in responses)
    gets = sorted(p for p, item in spec["paths"].items() if "get" in item)
    return {
        "title": spec["info"]["title"], "version": spec["info"]["version"], "from": days[0], "to": days[-1],
        "responses": len(responses), "compared_in_full": depth["body"], "never_seen": sum(f.kind == "never seen" for f in entries),
        "endpoints": {p: "none" if p not in asked else "bad" if p in hard else "soft" if p in soft else "ok" if p in read else "thin" for p in gets},
        "entries": [{"kind": f.kind, "label": f.label, "says": f.says, "example": "an " + f.detail.rsplit(" ", 1)[1] if f.kind == "wrong type" and f.detail.endswith(("object", "array")) else f.example, "detail": f.detail, "bad": f.bad, "total": f.total,
                     "responses": len(f.responses), "endpoints": sorted(f.endpoints), "fields": [n for n, _, _ in f.names], "snippet": f.snippet}
                    for f in entries if f.kind != "never seen"],
        "planted": score,
    }


def _entry(f: dict) -> str:
    share = f["bad"] / f["total"] if f["total"] else 1
    if f["fields"]:
        n = len(f["fields"])
        sends = f"{n} field{'s' * (n != 1)}: " + ", ".join(f["fields"][:8]) + (" and more" if n > 8 else "")
    else:
        sends = {"None": "null", "''": "an empty text"}.get(f["example"], f["example"])
    where = f"{len(f['endpoints'])} endpoints" if len(f["endpoints"]) > 1 else f["endpoints"][0]
    note = f"<p class=note>{e(f['detail'][0].upper() + f['detail'][1:])}.</p>" if f["detail"] and f["kind"] in ("null", "content type") else ""
    label = f["label"].removeprefix("status ").removeprefix("content type ")
    return (f'<li data-kind="{e(f["kind"])}"><h3>{e(label).replace(".", ".<wbr>")}</h3><p class=where>{e(KIND_WORDS[f["kind"]])}. {e(where)}</p>'
            f'<div class=pair><p class=says><b>Manual</b>{e(f["says"] or "a value")}</p><p class=sends><b>Service</b>{e(sends)}</p></div>'
            f'<p class=count><i style="--w:{max(share, .01):.3f}"></i>{f["bad"]:,} of {f["total"]:,}</p>{note}</li>')


def _score(changes: dict) -> str:
    rows = []
    for name, c in changes.items():
        a, b = c["plain_validator"] / c["tried"], c["spectruth"] / c["tried"]
        rows.append(f'<tr><th scope=row>{e(CHANGES[name][0].upper() + CHANGES[name][1:])}</th>'
                    f'<td data-label="Plain validator"><i class=a style="--w:{a:.3f}"></i>{a:.0%}</td>'
                    f'<td data-label="spectruth"><i class=b style="--w:{b:.3f}"></i>{b:.0%}</td></tr>')
    return "".join(rows)


def run(out: Path) -> str:
    here = resources.files("spectruth.bundled")
    s = json.loads(here.joinpath("results.json").read_text(encoding="utf-8"))
    entries = s["entries"]
    confirmed = sum(recheck(f["kind"], f["label"], f["snippet"]) for f in entries)
    hard, soft = [f for f in entries if f["kind"] in BREAKING], [f for f in entries if f["kind"] not in BREAKING]
    state = Counter(s["endpoints"].values())
    asked = len(s["endpoints"]) - state["none"]
    buttons = "".join(f'<button type=button data-show="{e(k)}">{e(KIND_WORDS[k])} <span>{n}</span></button>'
                      for k, n in Counter(f["kind"] for f in hard + soft).most_common())
    day = s["from"] if s["from"] == s["to"] else f"{s['from']} to {s['to']}"
    fill = {
        "HARD": len(hard), "SOFT": len(soft), "RESPONSES": s["responses"], "ASKED": asked, "ENDPOINTS": len(s["endpoints"]),
        "BODY": s["compared_in_full"], "UNSEEN": s["never_seen"], "DAY": day, "VERSION": s["version"], "CONFIRMED": confirmed,
        "TOTAL": len(entries), "BUTTONS": buttons, "ENTRIES": "".join(map(_entry, hard + soft)),
        "MAP": "".join(f"<li class={v}><span>{e(p)}</span></li>" for p, v in s["endpoints"].items()),
        "SCORE": _score(s["planted"]["changes"]), "TRIED": next(iter(s["planted"]["changes"].values()))["tried"],
    }
    page = here.joinpath("page.html").read_text(encoding="utf-8")
    for k, v in fill.items():
        page = page.replace("{{" + k + "}}", str(v))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    top = "\n".join(f"  {KIND_WORDS[f['kind']]}: {f['label']}, {f['bad']:,} of {f['total']:,} values" for f in sorted(hard, key=lambda f: -f["responses"])[:6])
    return (f"Checked now, offline: {confirmed} of {len(entries)} stored snippets still show their difference\n"
            f"Recorded {day}: {s['title']} {s['version']}, {s['responses']} responses, {asked} of {len(s['endpoints'])} endpoints\n"
            f"{len(hard)} places do not match the document, on {state['bad']} endpoints\n{top}\n"
            f"{len(soft)} objects carry fields the document never mentions\nWrote {out}")
