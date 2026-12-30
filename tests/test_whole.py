"""The comparison against an independent validator, the stored snippets, and the commands."""
import json
import random
import re
import socket
from importlib import resources
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator
from made_up import SPEC, answers

from spectruth import cli, record, score
from spectruth.check import BREAKING, Checker, compare, recheck
from spectruth.store import load_responses, load_spec

HARD = set(BREAKING) - {"bad format", "swapped coordinates"}
DATA = Path(__file__).parents[1] / "data"
RESULTS = json.loads(resources.files("spectruth.bundled").joinpath("results.json").read_text())


def schema_for(spec, r):
    all_answers = spec["paths"][r["path"]]["get"]["responses"]
    a = all_answers.get(str(r["status"])) or all_answers.get("default") or {}
    if "$ref" in a:
        a = Checker(spec).resolve(a["$ref"])
    return (a.get("content") or {}).get(r["type"], {}).get("schema")


def verdicts(spec, responses, rounds):
    """How often both tools were asked about the same body, how often it was bad, how often they disagreed."""
    rng, compared, bad, differ = random.Random(5), 0, 0, 0
    for r in responses:
        schema = schema_for(spec, r)
        if not schema or r["body"] is None or r["size"] > 60_000:
            continue
        judge = Draft202012Validator({**schema, "components": spec["components"]})
        for body in [r["body"]] + [score.plant(r["body"], c, rng) for c in score.CHANGES for _ in range(rounds)]:
            if body is None:
                continue
            theirs = not judge.is_valid(body)
            ours = any(k[0] in HARD for k in score.problems(spec, {**r, "body": body}))
            compared, bad, differ = compared + 1, bad + theirs, differ + (theirs != ours)
    return compared, bad, differ


def test_made_up_answers_that_match_give_no_findings():
    assert [f for f in compare(SPEC, answers())[0] if f.kind != "never seen"] == []


def test_same_verdict_as_jsonschema_on_made_up_answers():
    compared, bad, differ = verdicts(SPEC, answers(), rounds=5)
    assert compared > 1500 and bad > 500 and differ == 0


@pytest.mark.skipif(not (DATA / "responses.jsonl").exists(), reason="no recording in data/")
def test_same_verdict_as_jsonschema_on_the_recording():
    compared, bad, differ = verdicts(load_spec(DATA / "openapi.json"), load_responses(DATA / "responses.jsonl"), rounds=1)
    print(f"\nverdicts compared {compared}, bad {bad}, different {differ}")
    assert compared > 300 and differ == 0


@pytest.mark.parametrize("f", RESULTS["entries"], ids=lambda f: f["label"])
def test_every_stored_snippet_still_shows_its_difference(f):
    assert recheck(f["kind"], f["label"], f["snippet"])
    assert len(json.dumps(f["snippet"])) < 2500


def test_a_repaired_snippet_is_not_reported():
    schema = {"type": ["string", "null"], "enum": ["up", "down"]}
    assert recheck("null", "x", {"schema": schema, "value": None})
    assert not recheck("null", "x", {"schema": {**schema, "enum": ["up", "down", None]}, "value": None})


def test_stored_results_hold_no_contact_details():
    text = json.dumps(RESULTS)
    assert not re.search(r"[\w.]+@[\w.]+\.\w+|\d{3}[-.) ]+\d{3}[-. ]+\d{4}|telephone\W+\+?\d", text)


def test_summary_of_a_made_up_run(tmp_path, capsys):
    bad = answers()
    bad[1]["body"]["trend"] = None
    bad[1]["body"]["extra"] = "someone@example.com"
    spec, rec, out = tmp_path / "s.json", tmp_path / "r.jsonl", tmp_path / "o.json"
    spec.write_text(json.dumps(SPEC))
    rec.write_text("\n".join(map(json.dumps, bad)))
    assert cli.main(["check", str(spec), str(rec)]) == 1
    assert "NULL" in capsys.readouterr().out
    assert cli.main(["summarise", str(spec), str(rec), "--out", str(out)]) == 2     # the address stops it
    assert not out.exists()
    bad[1]["body"]["extra"] = 1
    rec.write_text("\n".join(map(json.dumps, bad)))
    assert cli.main(["summarise", str(spec), str(rec), "--out", str(out)]) == 0
    s = json.loads(out.read_text())
    assert [(f["kind"], f["label"]) for f in s["entries"]] == [("null", "Order.trend"), ("undocumented field", "Order")]
    assert s["endpoints"] == {"/orders": "ok", "/orders/{id}": "bad", "/payments/{id}": "ok", "/stock": "ok"}


def test_demo_needs_no_network(tmp_path, monkeypatch, capsys):
    def refuse(*a, **k):
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", refuse)
    page = tmp_path / "index.html"
    assert cli.main(["demo", "--out", str(page)]) == 0
    text = page.read_text()
    assert "{{" not in text and "src=" not in text and "@import" not in text
    assert "Checked now, offline" in capsys.readouterr().out


def test_recorder_is_slow_and_repeats_nothing(tmp_path, monkeypatch):
    asked, naps = [], []
    monkeypatch.setattr(record, "fetch", lambda base, url, accept: asked.append(url) or {"status": 503 if url == "/b" else 200, "type": "", "size": 0, "body": None})
    monkeypatch.setattr(record.time, "sleep", naps.append)
    plan, out = [{"path": "/a"}, {"path": "/b"}], tmp_path / "r.jsonl"
    assert record.run(plan, "", out) == (2, True) and record.run(plan, "", out) == (0, True)
    assert asked == ["/a", "/b"] and naps == [1.0, 6.0]


def test_plan_steps_expand_from_earlier_answers():
    seen = [{"path": "/a", "status": 200, "body": {"x": [{"id": "https://h/t/K1/9"}, {"id": "https://h/t/K2/8"}]}}]
    step = {"path": "/t/{s}/{n}", "params": {"s,n": {"from": "/a", "at": "x.*.id|2", "take": 5}}}
    assert list(record.expand(step, seen)) == ["/t/K1/9", "/t/K2/8"]
    assert list(record.expand({"path": "/p/{la},{lo}", "params": {"la,lo": ["39.7,-97.1"]}}, [])) == ["/p/39.7,-97.1"]


def test_bad_input_is_a_clear_error(tmp_path, capsys):
    f = tmp_path / "x.json"
    f.write_text('{"swagger": "2.0"}')
    assert cli.main(["check", str(f), str(f)]) == 2
    assert "not an OpenAPI 3 document" in capsys.readouterr().err
