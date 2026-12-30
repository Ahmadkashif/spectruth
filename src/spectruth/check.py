"""Compare a value with its schema and say, in plain terms, where they differ.

Two things set this apart from an ordinary validator. Fields the document never
mentions are reported, although JSON Schema allows them. And findings are keyed by
the named schema they belong to, so one mistake used on ten endpoints is one finding.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from urllib.parse import urlparse
from uuid import UUID

BREAKING = {
    "wrong type": "The value has another type than documented",
    "null": "The value is null, and the document does not allow null",
    "missing field": "A field documented as always present is absent",
    "unlisted value": "The value is not in the documented list",
    "status code": "The status code is not documented",
    "content type": "The content type is not documented",
    "forbidden field": "The document says no other fields may appear",
    "bad pattern": "The text does not fit the documented pattern",
    "out of range": "The number or length is outside the documented limits",
    "bad format": "The text is not in the documented format",
    "ambiguous": "The value fits more than one option that should exclude each other",
    "swapped coordinates": "The second number cannot be a latitude, so latitude seems to come first",
}
QUIET = {
    "undocumented field": "The document never mentions this field",
    "never seen": "Documented, but absent from every recorded value",
}

LISTS = ("undocumented field", "forbidden field")     # reported once per object, with the field names


@dataclass(frozen=True)
class Node:
    schema: dict | bool
    label: str      # named schema plus path, for example Alert.geocode.UGC[]


@dataclass
class Finding:
    kind: str
    label: str
    detail: str = ""
    bad: int = 0                # values that differ
    total: int = 0              # values looked at in the same place
    responses: set = field(default_factory=set)
    endpoints: set = field(default_factory=set)
    example: str = ""
    says: str = ""              # what the document promises
    snippet: dict | None = None # smallest schema and value that show the difference
    names: list = field(default_factory=list)   # extra fields: (name, times seen, example)


def type_name(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "boolean"
    if isinstance(v, (int, float)):
        return "integer" if isinstance(v, int) or v.is_integer() else "number"
    return {str: "string", list: "array", dict: "object"}[type(v)]


def same(a, b) -> bool:
    """JSON equality: true is not 1."""
    return type_name(a) == type_name(b) and a == b


def good_format(name: str, v: str) -> bool:
    try:
        if name == "date-time":
            datetime.fromisoformat(v)
            return bool(re.match(r"\d{4}-\d\d-\d\d[Tt ]\d\d:\d\d:\d\d(\.\d+)?([Zz]|[+-]\d\d:\d\d)$", v))
        if name == "date":
            return str(date.fromisoformat(v)) == v
        if name == "uuid":
            return bool(UUID(v)) and len(v) == 36
        if name == "uri":
            return bool(urlparse(v).scheme) and not re.search(r"\s", v)
        if name == "email":
            return bool(re.fullmatch(r"[^@\s]+@[^@\s]+", v))
    except ValueError:
        return False
    return True


def promise(s: dict) -> str:
    """A schema in a few words."""
    out = " or ".join(s["type"]) if isinstance(s.get("type"), list) else str(s.get("type", "a value"))
    if "enum" in s:
        listed = [str(e) for e in s["enum"]]
        out += ", one of " + ", ".join(listed[:6]) + (f" and {len(listed) - 6} more" if len(listed) > 6 else "")
    return out + (f", format {s['format']}" if "format" in s else "")


def empty(v):
    """An empty value of the same type, when only the type matters."""
    return {} if isinstance(v, dict) else [] if isinstance(v, list) else v


def plain(s: dict) -> dict:
    """A schema without its prose."""
    return {k: v for k, v in s.items() if k not in ("description", "example", "examples", "title", "default")}


class Checker:
    def __init__(self, spec: dict):
        self.spec = spec
        self.findings: dict[tuple, Finding] = {}
        self.values = Counter()                     # values seen per place
        self.fields = defaultdict(Counter)          # object place: field name counts
        self.known = defaultdict(set)               # object place: documented fields
        self.where = ("", 0)                        # endpoint, response number

    # Recording

    def report(self, kind: str, label: str, value, detail: str = "", says: str = "",
               schema: dict | None = None, shown=None) -> None:
        f = self.findings.setdefault((kind, label, detail), Finding(kind, label, detail, says=says))
        if f.snippet is None and schema is not None:
            f.snippet = {"schema": plain(schema), "value": value if shown is None else shown}
        f.bad += 1
        f.endpoints.add(self.where[0])
        f.responses.add(self.where[1])
        if not f.example:
            f.example = repr(value) if isinstance(value, str) else str(value)
            f.example = f.example if len(f.example) < 90 else f.example[:87] + "..."

    # Reading the document

    def resolve(self, ref: str):
        node = self.spec
        for part in ref.removeprefix("#/").split("/"):
            node = node[part.replace("~1", "/").replace("~0", "~")]
        return node

    def flatten(self, node: Node, value) -> list[Node]:
        """All plain schemas that apply to the value, with $ref, allOf and the best oneOf branch followed."""
        s = node.schema
        if not isinstance(s, dict):
            return [node]
        out = [node]
        if "$ref" in s:
            name = s["$ref"].rsplit("/", 1)[-1]
            out += self.flatten(Node(self.resolve(s["$ref"]), name), value)
        for part in s.get("allOf", ()):
            out += self.flatten(Node(part, node.label), value)
        for word in ("oneOf", "anyOf"):
            if word in s:
                options = [Node(o, node.label) for o in s[word]]
                costs = [self.cost(o, value) for o in options]
                if word == "oneOf" and sum(c < 1 for c in costs) > 1:
                    out.append(Node({"x-ambiguous": True}, node.label))
                out += self.flatten(options[costs.index(min(costs))], value)
        return out

    def cost(self, node: Node, value) -> float:
        """How badly a value fits: 1 per breaking difference, a little per undocumented field."""
        trial = Checker(self.spec)
        trial.check([node], value)
        return sum(f.bad * (1 if f.kind in BREAKING and f.kind not in ("bad format", "swapped coordinates") else 0.001)
                   for f in trial.findings.values())

    # Comparing

    def check(self, nodes: list[Node], value) -> None:
        flat: list[Node] = []
        for n in nodes:
            flat += [x for x in self.flatten(n, value) if x not in flat]
        for label in {n.label for n in flat}:
            self.values[label] += 1
        for n in flat:
            self.leaf(n, value)
        if isinstance(value, dict):
            self.object(flat, value)
        elif isinstance(value, list):
            for item in value:
                children = [Node(n.schema["items"], n.label + "[]") for n in flat if isinstance(n.schema, dict) and "items" in n.schema]
                if children:
                    self.check(children, item)

    def leaf(self, n: Node, v) -> None:
        s = n.schema
        if s is False:
            self.report("forbidden field", n.label, v)
        if not isinstance(s, dict):
            return
        if "x-ambiguous" in s:
            self.report("ambiguous", n.label, v)
        kind = type_name(v)
        if "type" in s:
            allowed = s["type"] if isinstance(s["type"], list) else [s["type"]]
            if kind not in allowed and not (kind == "integer" and "number" in allowed):
                if v is None:
                    note = "`nullable: true` is written, but has no meaning in OpenAPI 3.1" if s.get("nullable") else ""
                    self.report("null", n.label, v, note, promise(s), schema=s)
                else:
                    self.report("wrong type", n.label, v, f"documented {' or '.join(allowed)}, got {kind}", promise(s), schema=s, shown=empty(v))
                return
        if "enum" in s and not any(same(v, e) for e in s["enum"]):
            if v is None:
                self.report("null", n.label, v, "null is an allowed type, but is not in the list of values, so it is still not allowed", promise(s), schema=s)
            else:
                self.report("unlisted value", n.label, v, repr(v), promise(s), schema=s)
        if "const" in s and not same(v, s["const"]):
            self.report("unlisted value", n.label, v, repr(v), "always " + repr(s["const"]), schema=s)
        if isinstance(v, str):
            if "pattern" in s and not re.search(s["pattern"], v):
                self.report("bad pattern", n.label, v, s["pattern"], "text that fits " + s["pattern"], schema=s)
            if len(v) < s.get("minLength", 0) or len(v) > s.get("maxLength", len(v)):
                self.report("out of range", n.label, v, schema=s)
            if not good_format(s.get("format", ""), v):
                self.report("bad format", n.label, v, s["format"], promise(s), schema=s)
        elif kind in ("integer", "number"):
            if v < s.get("minimum", v) or v > s.get("maximum", v):
                self.report("out of range", n.label, v, schema=s)
        elif isinstance(v, list):
            if len(v) < s.get("minItems", 0) or len(v) > s.get("maxItems", len(v)):
                self.report("out of range", n.label, f"{len(v)} items", schema=s, shown=[0] * len(v))

    def object(self, flat: list[Node], value: dict) -> None:
        shapes = [n for n in flat if isinstance(n.schema, dict)]
        described = [n for n in shapes if n.schema.get("properties")]
        is_open = any(n.schema.get("additionalProperties") not in (None, False) for n in shapes)
        for n in shapes:
            for name in n.schema.get("required", ()):
                if name not in value:
                    self.report("missing field", f"{n.label}.{name}", "absent", says="always present",
                                schema={"type": "object", "required": [name]}, shown={})
        for n in described:
            self.known[n.label] |= set(n.schema["properties"])
            self.fields[n.label].update(value.keys())
        for name, v in value.items():
            children = []
            for n in shapes:
                props = n.schema.get("properties", {})
                if name in props:
                    children.append(Node(props[name], f"{n.label}.{name}"))
                elif n.schema.get("additionalProperties") is False:
                    self.report("forbidden field", f"{n.label}.{name}", v,
                                schema={"properties": {k: {} for k in n.schema.get("properties", {})}, "additionalProperties": False}, shown={name: 0})
                elif "additionalProperties" in n.schema:
                    children.append(Node(n.schema["additionalProperties"], f"{n.label}.*"))
            if children:
                self.check(children, v)
            elif described and not is_open and not any(n.schema.get("additionalProperties") is False for n in shapes):
                # Name the most specific shape: the one sharing most fields with the value.
                home = max(described, key=lambda n: len(set(n.schema["properties"]) & set(value)))
                self.report("undocumented field", f"{home.label}.{name}", v, says="nothing",
                            schema={"properties": {k: {} for k in home.schema["properties"]}}, shown={name: 0})
        if value.get("type") in GEOMETRY and "coordinates" in value:
            if swapped(value["coordinates"]):
                self.report("swapped coordinates", next((n.label for n in shapes if n.label), "geometry"), first_position(value["coordinates"]), says="GeoJSON, where longitude comes first",
                            schema={"properties": {"type": {}, "coordinates": {}}},
                            shown={"type": "Point", "coordinates": next(p for p in positions(value["coordinates"]) if abs(p[1]) > 90)})


GEOMETRY = {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon"}


def positions(c):
    if isinstance(c, list) and c and isinstance(c[0], (int, float)):
        yield c
    elif isinstance(c, list):
        for x in c:
            yield from positions(x)


def first_position(c):
    return next(iter(positions(c)), None)


def swapped(coordinates) -> bool:
    """GeoJSON puts longitude first, so a second number beyond 90 cannot be a latitude."""
    return any(len(p) > 1 and abs(p[1]) > 90 for p in positions(coordinates))


# Whole responses


def check_response(c: Checker, number: int, r: dict) -> str:
    """Check one recorded response. Returns what could be compared."""
    c.where = (r["path"], number)
    op = c.spec["paths"][r["path"]]["get"]
    c.values["status " + r["path"]] += 1
    answers = op["responses"]
    code = str(r["status"])
    answer = answers.get(code) or answers.get(code[0] + "XX") or answers.get("default")
    if answer is None:
        c.report("status code", "status " + r["path"], r["status"], code, "statuses " + ", ".join(answers),
                 schema={"answers": {k: {} for k in answers}}, shown={"status": r["status"], "type": r["type"]})
        return "status only"
    if "$ref" in answer:
        answer = c.resolve(answer["$ref"])
    content = answer.get("content") or {}
    if not content:
        return "status only"
    match = next((v for k, v in content.items() if k.split(";")[0].lower() == r["type"] or
                  k == "*/*" or (k.endswith("/*") and r["type"].startswith(k[:-1]))), None)
    c.values["content type " + r["path"]] += 1
    if match is None:
        c.report("content type", "content type " + r["path"], r["type"], f"on status {code}", ", ".join(content),
                 schema={"answers": {code: {"content": {k: {} for k in content}}}}, shown={"status": r["status"], "type": r["type"]})
        return "status only"
    if (r["body"] is None and "json" not in r["type"]) or not match.get("schema"):
        return "status and type"
    c.check([Node(match["schema"], f"{r['path']} {code}")], r["body"])
    return "body"


def compare(spec: dict, responses: list[dict], min_seen: int = 20) -> tuple[list[Finding], Counter]:
    """All findings for a set of recorded responses, most widespread first."""
    c, depth = Checker(spec), Counter()
    for i, r in enumerate(responses):
        if r["status"] == 0 or r["path"] not in spec["paths"]:
            depth["not compared"] += 1
            continue
        depth[check_response(c, i, r)] += 1
    out, shapes = [], {}
    for f in c.findings.values():
        parent, _, _ = f.label.rpartition(".")
        f.total = c.values[f.label] or c.values[parent]
        if f.kind in ("missing field", *LISTS):
            f.total = c.values[parent]
        if f.kind not in LISTS:
            out.append(f)
            continue
        # One line per object, listing the extra fields.
        name = f.label.removeprefix(parent + ".")
        g = shapes.setdefault((f.kind, parent), Finding(f.kind, parent, total=f.total, says="nothing" if f.kind in QUIET else "no other fields allowed"))
        g.names.append((name, f.bad, f.example))
        g.bad = max(g.bad, f.bad)
        g.responses |= f.responses
        g.endpoints |= f.endpoints
    for g in shapes.values():
        g.names.sort(key=lambda n: (-n[1], n[0]))
        g.detail = ", ".join(n for n, _, _ in g.names)
        g.example = g.names[0][2]
        first = c.findings[(g.kind, f"{g.label}.{g.names[0][0]}", "")]
        g.snippet = {**first.snippet, "value": {n: 0 for n, _, _ in g.names[:3]}}
        out.append(g)
    for label, names in c.known.items():
        if c.values[label] >= min_seen:
            for name in sorted(names - set(c.fields[label])):
                out.append(Finding("never seen", f"{label}.{name}", total=c.values[label]))
    out.sort(key=lambda f: (f.kind in QUIET, list({**BREAKING, **QUIET}).index(f.kind), -len(f.responses), f.label, f.detail))
    return out, depth


def recheck(kind: str, label: str, snippet: dict) -> bool:
    """Run the comparison again on one stored snippet: is the same kind of difference found?"""
    schema, value = snippet["schema"], snippet["value"]
    if "answers" in schema:
        c = Checker({"paths": {"/": {"get": {"responses": schema["answers"]}}}})
        check_response(c, 0, {"path": "/", "body": None, **value})
    else:
        c = Checker({})
        c.check([Node(schema, label)], value)
    return any(f.kind == kind for f in c.findings.values())
