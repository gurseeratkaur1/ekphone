"""Map checked results and reconstruct history from published household rows."""
from collections import defaultdict

from .domain import OUTCOMES, SLOTS, SUBJECTS, active, fields, require, valid_date

TOTALS = {"required": "required", "offered": "accessible", "blocked": "blocked",
          "clashes": "clashLosses", "cancelledLessons": "cancelledLessons",
          "movedLessons": "movedLessons"}


def check_totals(totals):
    require(totals and totals.keys() == TOTALS.keys())
    require(all(type(v) is int and v >= 0 for v in totals.values()))
    require(totals["required"] == totals["offered"] + totals["blocked"] + totals["clashes"])


def by_section(lessons):
    sections = defaultdict(dict)
    for lesson in lessons:
        group = sections[lesson["sectionId"]]
        require(lesson["lessonId"] not in group and lesson["subject"] in SUBJECTS)
        group[lesson["lessonId"]] = lesson["subject"]
    for group in sections.values():
        require(sorted(group.values()) == sorted(SUBJECTS))
    return sections


def check_household(row, home, run_id, children, sections):
    require(row and row["runId"] == run_id and row["householdId"] == home)
    expected = {(child["childId"], lesson)
                for child in children for lesson in sections[child["sectionId"]]}
    require(len(expected) == 4 * len(children))
    for result in row["outcomes"]:
        key = result["childId"], result["lessonId"]
        require(key in expected and result["outcome"] in OUTCOMES)
        expected.remove(key)
    require(not expected)


def prepare(request, output):
    result = output.model_dump(mode="json", by_alias=True)
    run_id = request["runId"]
    lessons = request["lessons"]
    sections = by_section(lessons)
    slots = {p["lessonId"]: p["slotId"] for p in result["placements"]}
    require(len(slots) == len(result["placements"]))
    require(set(slots) == {l["lessonId"] for l in lessons if not l["cancelled"]})
    require(all(slot in SLOTS for slot in slots.values()))
    placements = [{"lessonId": lesson["lessonId"], "slotId": slots.get(lesson["lessonId"])}
                  for lesson in lessons]
    totals = {key: result["totals"][source] for key, source in TOTALS.items()}
    check_totals(totals)

    homes = defaultdict(list)
    owners = {}
    for pupil in request["pupils"]:
        home = pupil["householdId"]
        homes[home].append(pupil)
        owners[pupil["childId"]] = home
    rows = {h: {"householdId": h, "runId": run_id, "outcomes": []} for h in homes}
    for entry in result["outcomes"]:
        home = owners[entry["childId"]]
        rows[home]["outcomes"].append(fields(entry, "childId", "lessonId", "outcome"))
    for home, row in rows.items():
        row["outcomes"].sort(key=lambda x: (x["childId"], x["lessonId"]))
        check_household(row, home, run_id, homes[home], sections)
    return placements, totals, rows


def history(store, run, school):
    dataset = run["datasetId"]
    sections = by_section(school["LESSON"])
    subjects = {l["lessonId"]: l["subject"] for l in school["LESSON"]}
    previous = run["date"]
    seen = set()
    days = []
    require(len(run["priorPublishedRuns"]) <= 4)
    for ref in run["priorPublishedRuns"]:
        day, run_id = ref["date"], ref["runId"]
        require(valid_date(day) and day < previous and run_id not in seen)
        previous = day
        seen.add(run_id)  # Frozen refs were PUBLISHED when the run started; publications never change.
        expected = defaultdict(list)
        for child in active(school["CHILD"], day):
            expected[child["householdId"]].append(child)
        children = {}
        for row in store.results(dataset, run_id):
            home = row["householdId"]
            require(home in expected)
            pupils = expected.pop(home)
            check_household(row, home, run_id, pupils, sections)
            for pupil in pupils:
                child_id = pupil["childId"]
                require(child_id not in children)
                outcomes = {subjects[o["lessonId"]]: o["outcome"] for o in row["outcomes"]
                            if o["childId"] == child_id}
                children[child_id] = {
                    "householdId": home, "outcomes": dict(sorted(outcomes.items())),
                    "required": sum(o != "CANCELLED" for o in outcomes.values()),
                    "suggested": sum(o == "OFFERED" for o in outcomes.values())}
        require(not expected)
        days.append({"date": day, "publishedRunId": run_id, "children": dict(sorted(children.items()))})
    return days
