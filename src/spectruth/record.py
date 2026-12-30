"""Record real responses, slowly, following a small plan file.

A plan is a JSON list of steps. Each step names a path template from the spec:

  {"path": "/alerts/{id}", "params": {"id": {"from": "/alerts/active", "at": "features.*.id", "take": 3}}}

A parameter is a list of values, or values picked out of responses already recorded.
Parameters that belong together share a key: {"latitude,longitude": ["39.7,-97.1"]}.
Only GET is used. Redirects are recorded, not followed.
"""
from __future__ import annotations

import http.client
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from itertools import product, zip_longest
from pathlib import Path
from typing import Iterator

AGENT = "spectruth-conformance-check/0.1"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def pick(body, at: str) -> list:
    """Values at a dotted path. `*` means every item. `|3` keeps the last 3 parts of a URL-like value."""
    at, _, last = at.partition("|")
    found = [body]
    for part in filter(None, at.split(".")):
        nxt = []
        for v in found:
            if part == "*":
                nxt += v if isinstance(v, list) else list(v.values()) if isinstance(v, dict) else []
            elif part == "keys()" and isinstance(v, dict):
                nxt += list(v)
            elif isinstance(v, dict) and part in v:
                nxt.append(v[part])
        found = nxt
    values = [v for v in found if isinstance(v, (str, int, float))]
    return ["/".join(str(v).rstrip("/").split("/")[-int(last):]) for v in values] if last else values


def spread(values: list, n: int) -> list:
    """n values spaced evenly through the distinct ones, so not only the first few."""
    values = list(dict.fromkeys(values))
    if len(values) <= n:
        return values
    return [values[i * (len(values) - 1) // max(1, n - 1)] for i in range(n)]


def expand(step: dict, seen: list[dict]) -> Iterator[str]:
    """Every URL path a step asks for."""
    names, columns = [], []
    for name, want in step.get("params", {}).items():
        if isinstance(want, dict):
            pools = [pick(r["body"], want["at"]) for r in seen if r["path"] == want["from"] and r["status"] == 200]
            mixed = [v for row in zip_longest(*pools) for v in row if v is not None]
            want = spread(mixed, want.get("take", 1))
        names.append(name)
        columns.append(want)
    for values in product(*columns):
        url = step["path"]
        for name, value in zip(names, values):
            keys = name.split(",")
            parts = re.split(r"[/,]", str(value)) if len(keys) > 1 else [str(value)]
            for key, part in zip(keys, parts):
                url = url.replace("{" + key + "}", urllib.parse.quote(part, safe=":"))
        yield url


def fetch(base: str, url: str, accept: str | None) -> dict:
    headers = {"User-Agent": AGENT}
    if accept:
        headers["Accept"] = accept
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        r = opener.open(urllib.request.Request(base + url, headers=headers), timeout=40)
    except urllib.error.HTTPError as e:
        r = e
    with r:
        raw = r.read(8_000_000)
        kind = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        status = r.status
    body = None
    if "json" in kind:
        try:
            body = json.loads(raw)
        except ValueError:
            kind += " (not valid JSON)"
    return {"status": status, "type": kind, "size": len(raw), "body": body}


def run(plan: list[dict], base: str, out: Path, gap: float = 1.0, seconds: float = 100) -> tuple[int, bool]:
    """Append responses to `out`. Returns (new responses, finished). Safe to stop and repeat."""
    seen = [json.loads(x) for x in out.read_text().splitlines()] if out.exists() else []
    done = {(r["url"], r["accept"]) for r in seen}
    start, new = time.monotonic(), 0
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "a", encoding="utf-8") as f:
        for step in plan:
            for accept in step.get("accept", [None]):
                for url in list(expand(step, seen)):
                    full = url + ("?" + step["query"] if step.get("query") else "")
                    if (full, accept) in done:
                        continue
                    if time.monotonic() - start > seconds:
                        return new, False
                    row = {"path": step["path"], "url": full, "accept": accept, "probe": step.get("probe", ""),
                           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
                    try:
                        row |= fetch(base, full, accept)
                    except (urllib.error.URLError, TimeoutError, http.client.HTTPException, ConnectionError):
                        row |= {"status": 0, "type": "", "size": 0, "body": None}
                    f.write(json.dumps(row, separators=(",", ":")) + "\n")
                    f.flush()
                    seen.append(row)
                    done.add((full, accept))
                    new += 1
                    time.sleep(gap * (6 if row["status"] in (0, 429, 503) else 1))
    return new, True
