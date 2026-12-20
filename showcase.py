"""Build the public three-family walkthrough from checked, synthetic plans."""
import json
from pathlib import Path
from uuid import UUID

from backend import adapter, results
from fixtures import build
from scheduling_engine.exchange import solve
from scheduling_engine.subject_demo import demo_history
from scheduling_engine.wire import input_digest, wire_dict

ROOT = Path(__file__).parent
TARGET = ROOT / "frontend/src/showcase.json"
CALLS = ["S03", "S08"]


def example_school():
    source = json.loads((ROOT / "scheduling_engine/fixtures/school.json").read_text())
    config = dict(fixture="small", datasetId="three_families", joinHost="meet.example.com",
                  teacherNames={t["teacherId"]: t["displayName"] for t in source["teachers"]})
    school = build(config, dict(schemaVersion=1, pupils=source["children"],
                                lessons=source["lessons"], teachers=source["teachers"]))
    names = {p["childId"]: p["displayName"] for p in source["children"]}
    for child in school["CHILD"]:
        child["displayName"] = names[child["childId"]]
    return school


def plan(school, number, day, phones, absent, history):
    run = dict(runId=str(UUID(int=number)), date=day)
    marks = {t["teacherId"]: "ABSENT" if absent and t["subject"] == "MATHS" else "PRESENT"
             for t in school["TEACHER"]}
    request = adapter.build_request(run, school["SETTINGS"], school["CHILD"], school["TEACHER"],
                                    school["LESSON"], phones, marks, history, 15_000)
    request["policy"].update(workers=1, maxSpanMinutes=480)
    request["inputDigest"] = input_digest(request)
    output = solve(request)
    adapter.validate(request, output)
    if not output.proven_optimal:
        raise ValueError("Only use proven results in the worked examples")
    placements, totals, rows = results.prepare(request, output)
    return {
        "slots": {p["lessonId"]: p["slotId"] for p in placements if p["slotId"]},
        "offered": {home: [o["lessonId"] for o in row["outcomes"] if o["outcome"] == "OFFERED"]
                    for home, row in rows.items()},
        "required": totals["required"], "accessible": totals["offered"], "moved": totals["movedLessons"],
    }


def generate():
    school = example_school()
    free = {h["householdId"]: [] for h in school["HOUSEHOLD"]}
    history = [dict(wire_dict(row), date=date) for row, date in
               zip(demo_history()[:2], ("2026-12-19", "2026-12-18"))]
    first = plan(school, 1, "2026-12-20", free, False, [])
    usual = plan(school, 3, "2026-12-20", free, False, history)
    calls = plan(school, 4, "2026-12-20", dict(free, H1=CALLS), False, history)
    absent = plan(school, 5, "2026-12-20", free, True, history)
    return {
        "children": [{k: c[k] for k in ("childId", "displayName", "sectionId", "householdId")}
                     for c in school["CHILD"]],
        "lessons": [{k: l[k] for k in ("lessonId", "sectionId", "originalSlot", "subject")}
                    for l in school["LESSON"]],
        "calls": CALLS,
        "history": [{cid: [s for s, result in c["outcomes"].items() if result == "CLASH"]
                     for cid, c in day["children"].items()} for day in reversed(history)],
        "cases": {"withoutHistory": first, "withHistory": usual, "calls": calls, "absent": absent},
    }


if __name__ == "__main__":
    data = generate()
    TARGET.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Wrote {len(data['cases'])} checked scenarios to {TARGET.name}")
