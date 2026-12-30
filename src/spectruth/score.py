"""How much drift can be caught? Plant blind changes in real responses and look.

The change is made without looking at the document. Some changes break nothing the
document promises, and those are counted as missed too: they show how much the
document leaves open.
"""
from __future__ import annotations

import copy
import random
from collections import Counter

from .check import BREAKING, Checker, check_response

SEED = 20261230
CHANGES = {
    "set to null": "a value becomes null",
    "removed": "a field disappears",
    "retyped": "text becomes a number, or a number becomes text",
    "renamed value": "a text value becomes one never seen before",
    "added": "a new field appears",
}


def places(body, path=()) -> list[tuple]:
    """Path to every field of every object, looking at 3 items per list."""
    out = []
    if isinstance(body, dict):
        for k, v in body.items():
            if k != "@context":
                out.append(path + (k,))
                out += places(v, path + (k,))
    elif isinstance(body, list):
        for i in range(min(3, len(body))):
            out += places(body[i], path + (i,))
    return out


def plant(body, change: str, rng: random.Random):
    """A changed copy of the body, or None if this change has nowhere to go."""
    body = copy.deepcopy(body)
    options = places(body)
    rng.shuffle(options)
    for path in options:
        home = body
        for p in path[:-1]:
            home = home[p]
        v = home[path[-1]]
        if change == "set to null" and v is not None:
            home[path[-1]] = None
        elif change == "removed":
            del home[path[-1]]
        elif change == "retyped" and isinstance(v, (str, int, float)) and not isinstance(v, bool):
            home[path[-1]] = 7 if isinstance(v, str) else str(v)
        elif change == "renamed value" and isinstance(v, str):
            home[path[-1]] = "brand-new-value"
        elif change == "added":
            home["brandNewField"] = 1
        else:
            continue
        return body
    return None


def problems(spec: dict, r: dict) -> Counter:
    c = Checker(spec)
    check_response(c, 0, r)
    return Counter({k: f.bad for k, f in c.findings.items()})


def run(spec: dict, responses: list[dict], per_change: int = 200, max_size: int = 60_000) -> dict:
    """Share of planted changes that raise a new finding, with and without the undocumented field check."""
    rng = random.Random(SEED)
    pool = [r for r in responses if r["status"] == 200 and r["body"] is not None and r["size"] <= max_size]
    by_path: dict[str, list[dict]] = {}
    for r in pool:
        by_path.setdefault(r["path"], []).append(r)
    paths = sorted(by_path)
    before: dict[int, Counter] = {}
    out = {}
    for change in CHANGES:
        tried = plain = full = 0
        while tried < per_change:
            r = rng.choice(by_path[rng.choice(paths)])      # every endpoint equally likely
            body = plant(r["body"], change, rng)
            if body is None:
                continue
            tried += 1
            if id(r) not in before:
                before[id(r)] = problems(spec, r)
            new = problems(spec, {**r, "body": body}) - before[id(r)]
            # A plain validator checks neither undocumented fields nor, by default, formats.
            plain += any(k[0] in BREAKING and k[0] not in ("bad format", "swapped coordinates") for k in new)
            full += bool(new)
        out[change] = {"tried": tried, "plain_validator": plain, "spectruth": full}
    return {"endpoints": len(paths), "changes": out}
