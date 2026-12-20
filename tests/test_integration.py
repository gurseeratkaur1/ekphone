"""Backend, solver, checker and public walkthrough contract tests."""
from collections import Counter
from datetime import timedelta
import json
from uuid import uuid4


from backend import results, views, worker
from backend.domain import instant, now
from checker import check, independent_checker
from checker.specialist import independent_checker as legacy_check
from fixtures import build
from scheduling_engine import exchange
from scheduling_engine.checker import check as t2_check
from showcase import TARGET, example_school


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
                   expiresAt=instant(now()+timedelta(minutes=14)), failureReason=None)
        status = worker.execute(self, run, "worker", {})
        assert status == run.get("failureReason") or status == run["state"]
        return run


def test_history_and_authorized_views_across_weekend():
    assert check is independent_checker is legacy_check is t2_check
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
        return views.day_view(db, account, run["date"], run, now())["data"]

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


def test_legacy_large_school():
    db = MemorySchool(build(dict(fixture="full", joinedOn="2026-12-01", datasetId="full",
                                 joinHost="meet.example.com")))
    run = db.execute("2026-12-20")
    assert run["state"] == "PUBLISHED"
    assert run["totals"]["required"] == 3000 and run["totals"]["offered"] >= 2914
    assert len(db.rows[run["runId"]]) == 453


def test_walkthrough():
    data = json.loads(TARGET.read_text())
    assert len(data["cases"]) == 32
    for key, case in data["cases"].items():
        assert len(key) == 5 and set(key) <= {"0", "1"}
        assert case["required"] == (18 if key[3] == "1" else 24)
        assert case["accessible"] == sum(map(len, case["offered"].values()))
        for i, (home, blocks) in enumerate(data["busy"].items()):
            streams = {case["slots"][lid] for lid in case["offered"][home]}
            assert len(streams) == len(set(case["offered"][home]))
            if key[i] == "1":
                assert streams.isdisjoint(blocks)
    assert data["cases"]["00001"]["accessible"] == 22
    assert data["cases"]["10011"]["accessible"] == 17
