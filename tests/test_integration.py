"""Backend, solver, checker and public walkthrough contract tests."""
from collections import Counter
import json
from pathlib import Path
from uuid import uuid4

import pytest


from backend import adapter, results, views, worker
from backend.domain import RUN_LIFETIME, instant, now
from fixtures import build
from scheduling_engine import exchange
from showcase import TARGET, example_school, generate


class MemorySchool:
    def __init__(self, school):
        self.school = school
        self.phones, self.marks, self.rows = {}, {}, {}
        self.previous = []

    def config(self, dataset):
        return self.school

    def inputs(self, dataset, date):
        return self.phones, self.marks

    def results(self, dataset, run_id):
        return self.rows[run_id].values()

    def get(self, pk, sk):
        if sk.startswith("HOUSEHOLD#"):
            return self.rows[pk.split("#")[-1]][sk.split("#")[-1]]
        if sk.startswith("MARK#") and sk[5:] in self.marks:
            return {"teacherId": sk[5:], "mark": self.marks[sk[5:]]}

    def stage(self, run, rows, remaining):
        self.rows[run["runId"]] = rows
        return 0

    def publish(self, run, worker_id, placements, totals):
        run.update(state="PUBLISHED", placements=placements, totals=totals)
        self.previous.insert(0, dict(date=run["date"], runId=run["runId"]))
        return True

    def fail(self, run, worker_id, reason):
        run.update(state="FAILED", failureReason=reason)

    def execute(self, day):
        run = dict(date=day, datasetId=self.school["SETTINGS"]["datasetId"], runId=str(uuid4()),
                   priorPublishedRuns=self.previous[:4], startedAt=instant(now()), finishedAt=None,
                   expiresAt=instant(now() + RUN_LIFETIME), failureReason=None)
        status = worker.execute(self, run, "worker", {})
        assert status == run.get("failureReason") or status == run["state"]
        return run


def test_history_and_authorized_views_across_weekend():
    db = MemorySchool(example_school())
    for day in ["2026-12-18", "2026-12-19", "2026-12-20"]:
        run = db.execute(day)
        assert run["state"] == "PUBLISHED"
        assert run["totals"]["offered"] == 22
    history = results.history(db, dict(date="2026-12-21", datasetId="three_families",
                                      priorPublishedRuns=db.previous), db.school)
    for cid in ("ananya", "meera", "kabir"):
        assert sum(list(h["children"][cid]["outcomes"].values()).count("CLASH") for h in history) == 2
    db.phones, db.marks = {"H1": ["S03", "S08"]}, {"T3": "ABSENT"}
    run = db.execute("2026-12-21")
    assert run["totals"]["offered"] == 17 and run["totals"]["required"] == 18

    def view(role, **keys):
        account = dict(datasetId="three_families", role=role, **keys)
        return views.day_view(db, account, run["date"], run)["data"]

    parent = view("PARENT", householdId="H2")
    assert {c["displayName"] for c in parent["children"]} == {"Arjun", "Isha"}
    assert Counter(l["outcome"] for l in parent["lessons"]) == {"CANCELLED": 2, "OFFERED": 6}
    assert all(bool(l["joinUrl"]) == bool(l["slotId"]) for l in parent["lessons"])
    assert all(l["status"] == "CANCELLED" for l in view("TEACHER", teacherId="T3")["lessons"])
    school = view("COORDINATOR")
    assert school["totalHouseholds"] == 3 and school["totals"] == run["totals"]
    assert "joinUrl" not in json.dumps(school)


def test_checker_blocks_corruption_before_staging(monkeypatch):
    db = MemorySchool(example_school())
    solve = exchange.solve

    def corrupt(request):
        output = solve(request)
        return output.model_copy(update={"placements": output.placements[:-1]})

    monkeypatch.setattr(exchange, "solve", corrupt)
    assert db.execute("2026-12-19")["failureReason"] == "VALIDATION_FAILED"
    assert not db.rows and not db.previous


def test_full_benchmark_inputs():
    from scheduling_engine.school_benchmark import full_request
    from scheduling_engine.wire import BackendPolicy, SolveInput

    request = SolveInput.model_validate(full_request())
    assert isinstance(request.policy, BackendPolicy)
    assert len(request.pupils) == 750 and len(request.phones) == 453
    assert len(request.required_pairs) == 3000
    assert any(p.blocked_slots for p in request.phones)
    assert request.input_digest == full_request()["inputDigest"]


def test_full_school_publication():
    db = MemorySchool(build(dict(fixture="full", joinedOn="2026-12-01", datasetId="full",
                                 joinHost="meet.example.com")))
    run = db.execute("2026-12-20")
    assert run["state"] == "PUBLISHED"
    assert run["totals"]["required"] == 3000 and run["totals"]["offered"] >= 2914
    assert len(db.rows[run["runId"]]) == 453


def test_walkthrough():
    data = generate()
    assert json.dumps(data, indent=2) + "\n" == TARGET.read_text()
    cases = data["cases"]
    assert set(cases) == {"withoutHistory", "withHistory", "calls", "absent"}
    assert len(data["history"]) == 2
    for key, case in cases.items():
        assert case["required"] == (18 if key == "absent" else 24)
        assert case["accessible"] == sum(map(len, case["offered"].values()))
        for home, offers in case["offered"].items():
            streams = {case["slots"][lid] for lid in offers}
            assert len(streams) == len(set(offers))
            if key == "calls" and home == "H1":
                assert streams.isdisjoint(data["calls"])
        assert len(case["offered"]["H1"]) == {"calls": 8, "absent": 9}.get(key, 10)
    assert cases["withHistory"]["moved"] == 6
    assert cases["withHistory"]["accessible"] == cases["withoutHistory"]["accessible"] == 22
    assert cases["absent"]["accessible"] == 18
    kids = [c for c in data["children"] if c["householdId"] == "H1"]
    for key, expected in (("withoutHistory", [1, 2, 3]), ("withHistory", [2, 2, 2])):
        offers = data["cases"][key]["offered"]["H1"]
        losses = [sum(len(d[c["childId"]]) for d in data["history"]) +
                  sum(l["sectionId"] == c["sectionId"] and l["lessonId"] not in offers
                      for l in data["lessons"]) for c in kids]
        assert losses == expected


def test_answers_stay_open_until_a_plan_starts_and_no_lessons_show_before_publication():
    db = MemorySchool(example_school())
    running = dict(datasetId="three_families", date="2026-12-21", runId="r1", state="RUNNING", totals=None,
                   startedAt="2026-12-21T10:50:00.000Z", finishedAt=None, failureReason=None)

    def view(role, run, **keys):
        return views.day_view(db, dict(datasetId="three_families", role=role, **keys), "2026-12-21", run)

    parent, teacher = view("PARENT", None, householdId="H2"), view("TEACHER", None, teacherId="T3")
    assert parent["phase"] == "OPEN" and parent["data"]["phone"]["editable"] and parent["data"]["lessons"] == []
    assert teacher["data"]["attendance"]["editable"] and teacher["data"]["lessons"] == []
    parent, teacher = view("PARENT", running, householdId="H2"), view("TEACHER", running, teacherId="T3")
    assert parent["phase"] == "GENERATING" and not parent["data"]["phone"]["editable"]
    assert parent["data"]["lessons"] == [] and not teacher["data"]["attendance"]["editable"]
    failed = dict(running, state="FAILED", failureReason="SOLVER_TIMEOUT")
    assert view("PARENT", failed, householdId="H2")["data"]["phone"]["editable"]
    assert view("TEACHER", failed, teacherId="T3")["data"]["attendance"]["editable"]


def test_meeting_link_cannot_serve_two_classes_that_may_overlap():
    source = json.loads((Path(__file__).parents[1] / "scheduling_engine/fixtures/school.json").read_text())
    demo = dict(schemaVersion=1, pupils=source["children"], lessons=source["lessons"],
                teachers=source["teachers"])
    base = dict(fixture="small", datasetId="links", joinHost="meet.example.com")
    shared = "https://meet.example.com/room"
    build(dict(base, joinUrls={"1A_math": shared, "3B_math": shared}), demo)  # same teacher: fine
    with pytest.raises(ValueError):
        build(dict(base, joinUrls={"1A_math": shared, "3B_eng": shared}), demo)


def test_absences_keep_verified_schedule_when_fairness_search_stalls(monkeypatch):
    from ortools.sat.python import cp_model as cp
    from scheduling_engine.school_benchmark import full_request
    from scheduling_engine.wire import input_digest

    request = full_request()
    for teacher in request["teachers"]:
        if teacher["teacherId"] != "T11":
            teacher.update(officialMark="ABSENT", scheduled=False, version=1)
    for task in request["lessons"]:
        task["cancelled"] = task["teacherId"] != "T11"
    request["inputDigest"] = input_digest(request)
    original = cp.CpSolver.solve
    calls = []

    def interrupt(self, model):
        calls.append(self.parameters.fix_variables_to_their_hinted_value)
        return original(self, model) if len(calls) == 1 or calls[-1] else cp.UNKNOWN

    monkeypatch.setattr(cp.CpSolver, "solve", interrupt)
    output = exchange.solve(request)
    assert calls[:3] == [False, True, False]
    assert output.status == "FEASIBLE" and output.totals.cancelled_lessons == 95
    assert len(adapter.validate(request, output).children) == 750
