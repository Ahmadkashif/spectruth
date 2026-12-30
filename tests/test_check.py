import pytest

from spectruth.check import Checker, Node, compare, swapped


def spec_with(schema, status="200", kind="application/json", **schemas):
    return {"openapi": "3.1.0", "paths": {"/t": {"get": {"responses": {status: {"content": {kind: {"schema": schema}}}}}}},
            "components": {"schemas": schemas}}


def answer(body, status=200, kind="application/json"):
    return {"path": "/t", "url": "/t", "status": status, "type": kind, "size": 1, "body": body}


def kinds(schema, body, **schemas):
    found, _ = compare(spec_with(schema, **schemas), [answer(body)])
    return {(f.kind, f.label.rsplit("200", 1)[-1]) for f in found}


PERSON = {"type": "object", "required": ["name"], "properties": {"name": {"type": "string"}, "age": {"type": "integer"},
          "level": {"enum": ["low", "high"]}, "seen": {"type": "string", "format": "date-time"}}}


@pytest.mark.parametrize("body, expected", [
    ({"name": "a", "age": 3, "level": "low", "seen": "2026-01-01T00:00:00Z"}, set()),
    ({"name": None}, {("null", ".name")}),
    ({"age": 3}, {("missing field", ".name")}),
    ({"name": "a", "age": "3"}, {("wrong type", ".age")}),
    ({"name": "a", "level": "mid"}, {("unlisted value", ".level")}),
    ({"name": "a", "seen": "yesterday"}, {("bad format", ".seen")}),
    ({"name": "a", "extra": 1}, {("undocumented field", "")}),
])
def test_each_kind_of_difference(body, expected):
    assert kinds(PERSON, body) == expected


def test_status_and_content_type():
    found, _ = compare(spec_with(PERSON), [answer({"name": "a"}, status=404), answer({"name": "a"}, kind="text/plain")])
    assert [(f.kind, f.example) for f in found] == [("status code", "404"), ("content type", "'text/plain'")]


def test_nullable_is_explained_in_3_1():
    found, _ = compare(spec_with({"type": "string", "nullable": True}), [answer(None)])
    assert found[0].kind == "null" and "no meaning in OpenAPI 3.1" in found[0].detail


def test_fields_documented_across_allof_branches_are_not_reported():
    schema = {"allOf": [{"$ref": "#/components/schemas/Base"}, {"properties": {"items": {"type": "array", "items": {"properties": {"b": {}}}}}}]}
    base = {"type": "object", "properties": {"id": {}, "items": {"type": "array", "items": {"properties": {"a": {}}}}}}
    assert kinds(schema, {"id": 1, "items": [{"a": 1, "b": 2}]}, Base=base) == set()
    assert kinds(schema, {"id": 1, "items": [{"a": 1, "c": 2}]}, Base=base) != set()


def test_oneof_reports_against_the_closest_option_only():
    schema = {"oneOf": [{"type": "object", "required": ["a", "b", "c"], "properties": {"a": {}, "b": {}, "c": {}}},
                        {"type": "object", "required": ["x"], "properties": {"x": {"type": "integer"}}}]}
    assert kinds(schema, {"x": "1"}) == {("wrong type", ".x")}


def test_additional_properties():
    typed = {"type": "object", "additionalProperties": {"type": "integer"}}
    assert kinds(typed, {"TX": 3}) == set()
    assert kinds(typed, {"TX": "3"}) == {("wrong type", ".*")}
    assert kinds({"properties": {"a": {}}, "additionalProperties": False}, {"b": 1}) == {("forbidden field", "")}


def test_true_is_not_one_and_a_whole_float_is_an_integer():
    assert kinds({"enum": [1]}, True) == {("unlisted value", "")}
    assert kinds({"type": "integer"}, True) == {("wrong type", "")}
    assert kinds({"type": "integer"}, 2.0) == set()


def test_one_schema_used_in_many_places_is_one_finding_with_counts():
    spec = spec_with({"type": "array", "items": {"$ref": "#/components/schemas/P"}}, P=PERSON)
    found, _ = compare(spec, [answer([{"name": "a"}, {"name": None}]), answer([{"name": None}])])
    f = [f for f in found if f.kind == "null"]
    assert [(x.label, x.bad, x.total, len(x.responses)) for x in f] == [("P.name", 2, 3, 2)]


def test_never_seen_needs_enough_values():
    spec = spec_with({"type": "array", "items": {"$ref": "#/components/schemas/P"}}, P=PERSON)
    few, _ = compare(spec, [answer([{"name": "a"}] * 19)])
    many, _ = compare(spec, [answer([{"name": "a"}] * 20)])
    assert few == [] and {f.label for f in many} == {"P.age", "P.level", "P.seen"}


def test_swapped_coordinates():
    assert swapped([[[37.7, -122.1], [36.8, -121.9]]])
    assert not swapped([[[-122.1, 37.7], [-121.9, 36.8]]])
    assert not swapped([10, 20])     # could be either, so say nothing


def test_circular_reference_ends():
    tree = {"type": "object", "properties": {"kids": {"type": "array", "items": {"$ref": "#/components/schemas/Tree"}}, "n": {"type": "integer"}}}
    assert kinds({"$ref": "#/components/schemas/Tree"}, {"kids": [{"kids": [{"n": "x"}]}]}, Tree=tree) == {("wrong type", "Tree.n")}


def test_checker_leaves_the_response_unchanged():
    body = {"name": "a", "extra": {"deep": [1, None]}}
    Checker(spec_with(PERSON)).check([Node(PERSON, "p")], body)
    assert body == {"name": "a", "extra": {"deep": [1, None]}}
