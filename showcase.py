"""Build the public three-family walkthrough from checked, synthetic T2 plans."""
from itertools import product
import json
from pathlib import Path
from uuid import UUID

from backend import adapter, results
from fixtures import build
from scheduling_engine.exchange import solve
from scheduling_engine.wire import wire_dict

ROOT = Path(__file__).parent
TARGET = ROOT / "frontend/src/showcase.json"
# A parent's work calls, a shared school run and a lunch delivery.
BUSY = {"H1": ["S03", "S08"], "H2": ["S01"], "H3": ["S05"]}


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
    output = solve(request)
    checked = adapter.validate(request, output)
    if not output.proven_optimal:
        raise ValueError("Only use proven results in the worked examples")
    placements, totals, rows = results.prepare(request, output)
    return {
        "slots": {p["lessonId"]: p["slotId"] for p in placements if p["slotId"]},
        "offered": {home: [o["lessonId"] for o in row["outcomes"] if o["outcome"] == "OFFERED"]
                    for home, row in rows.items()},
        "required": totals["required"], "accessible": totals["offered"], "moved": totals["movedLessons"],
    }, wire_dict(checked)


def generate():
    school = example_school()
    free = {h: [] for h in BUSY}
    first, day1 = plan(school, 1, "2026-12-18", free, False, [])
    _, day2 = plan(school, 2, "2026-12-19", free, False, [day1])
    cases = {}
    for number, flags in enumerate(product([False, True], repeat=5), 3):
        *busy, absent, remember = flags
        phones = {h: BUSY[h] if on else [] for h, on in zip(BUSY, busy)}
        key = "".join(str(int(on)) for on in flags)
        if key == "00000":
            # Use the identical first-day tie break when replaying without history.
            cases[key] = first
        else:
            cases[key], _ = plan(school, number, "2026-12-20", phones, absent,
                                 [day2, day1] if remember else [])
    return {
        "children": [{k: c[k] for k in ("childId", "displayName", "sectionId", "householdId")}
                     for c in school["CHILD"]],
        "lessons": [{k: l[k] for k in ("lessonId", "sectionId", "originalSlot", "subject")}
                    for l in school["LESSON"]],
        "busy": BUSY,
        "history": [{cid: [s for s, result in c["outcomes"].items() if result == "CLASH"]
                     for cid, c in day["children"].items()} for day in (day1, day2)],
        "cases": cases,
    }


if __name__ == "__main__":
    data = generate()
    TARGET.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Wrote {len(data['cases'])} checked scenarios to {TARGET.name}")
