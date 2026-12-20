"""Role projections. Only a published run or the fallback can expose lessons."""
from .domain import active, fields, nine, require, run_status, window
from .results import by_section, check_household
from .store import run_pk


def phone(row, editable):
    return {"blockedSlots": row["blockedSlots"] if row else [],
            "confirmed": row is not None, "editable": editable}


def teacher_mark(mark, editable):
    return {"mark": mark, "editable": editable}


def phase_for(day, run, current):
    if run and run["state"] == "PUBLISHED":
        return "PUBLISHED"
    if run and run["state"] == "RUNNING":
        return "GENERATING"
    if current >= nine(day):
        return "FALLBACK"
    return "OPEN"


def schedule(lessons, phase, run, marks):
    if phase == "PUBLISHED":
        # Verified before publication. A missing lesson still fails in lesson_view (KeyError -> 500).
        return {p["lessonId"]: p["slotId"] for p in run["placements"]}
    if phase == "FALLBACK":
        return {l["lessonId"]: None if marks.get(l["teacherId"]) == "ABSENT"
                else l["originalSlot"] for l in lessons}
    return {}


def lesson_view(lesson, slots, coordinator=False):
    slot = slots[lesson["lessonId"]]
    row = fields(lesson, "lessonId", "sectionId")
    row.update(slotId=slot, status="SCHEDULED" if slot else "CANCELLED")
    if coordinator:
        row.update(fields(lesson, "subject", "teacherId"))
    else:
        row["joinUrl"] = lesson["joinUrl"] if slot else None
    return row


def order(row):
    return (row["slotId"] or "Z", row["lessonId"], row.get("childId", ""))


def parent_view(store, account, day, children, lessons, slots, run, editable):
    dataset, home = account["datasetId"], account["householdId"]
    own = [c for c in children if c["householdId"] == home]
    submitted = store.get(f"INPUT#{dataset}#{day}", f"PHONE#{home}")
    if submitted:
        require(submitted["householdId"] == home)
    data = {"children": [fields(c, "childId", "displayName", "sectionId") for c in own],
            "phone": phone(submitted, bool(own) and editable), "lessons": []}
    if not slots or not own:
        return data
    outcomes = {}
    published = run and run["state"] == "PUBLISHED"
    if published:
        row = store.get(run_pk(dataset, run["runId"]), "HOUSEHOLD#" + home)
        check_household(row, home, run["runId"], own, by_section(lessons))
        outcomes = {(o["childId"], o["lessonId"]): o["outcome"] for o in row["outcomes"]}
    for child in own:
        for lesson in lessons:
            if lesson["sectionId"] != child["sectionId"]:
                continue
            entry = lesson_view(lesson, slots)
            outcome = outcomes.get((child["childId"], lesson["lessonId"]))
            if published:
                require((outcome == "CANCELLED") == (entry["slotId"] is None))
            entry.update(childId=child["childId"], subject=lesson["subject"], outcome=outcome)
            data["lessons"].append(entry)
    data["lessons"].sort(key=order)
    return data


def day_view(store, account, day, run, current):
    dataset, role = account["datasetId"], account["role"]
    school = store.config(dataset)
    children, lessons = active(school["CHILD"], day), school["LESSON"]
    teachers = {t["teacherId"]: t for t in school["TEACHER"]}
    phase = phase_for(day, run, current)
    # Families keep the usual timetable while a late plan is still being made.
    fallback = phase == "FALLBACK" or (phase == "GENERATING" and current >= nine(day))
    editable = run is None and window(role, day, current) is None
    phones, marks = {}, {}
    if role == "COORDINATOR":
        phones, marks = store.inputs(dataset, day)
    elif role == "TEACHER":
        teacher = account["teacherId"]
        row = store.get(f"INPUT#{dataset}#{day}", "MARK#" + teacher)
        if row:
            require(row["teacherId"] == teacher and row["mark"] in ("PRESENT", "ABSENT"))
            marks[teacher] = row["mark"]
    elif fallback:
        _, marks = store.inputs(dataset, day, marks_only=True)
    slots = schedule(lessons, "FALLBACK" if fallback else phase, run, marks)
    if role == "PARENT":
        data = parent_view(store, account, day, children, lessons, slots, run, editable)
    elif role == "TEACHER":
        data = {"attendance": teacher_mark(marks.get(teacher, "UNCONFIRMED"), editable),
                "subject": teachers[teacher]["subject"],
                "lessons": sorted((lesson_view(l, slots) for l in lessons
                                   if slots and l["teacherId"] == teacher), key=order)}
    else:
        homes = {c["householdId"] for c in children}
        data = {"submittedHouseholds": len(homes.intersection(phones)),
                "totalHouseholds": len(homes),
                "teacherNames": {tid: t["displayName"] for tid, t in teachers.items() if t.get("displayName")},
                "presentTeacherIds": sorted(t for t in teachers if marks.get(t) == "PRESENT"),
                "absentTeacherIds": sorted(t for t in teachers if marks.get(t) == "ABSENT"),
                "unconfirmedTeacherIds": sorted(teachers.keys() - marks.keys()),
                "timetable": sorted((lesson_view(l, slots, coordinator=True)
                                     for l in lessons if slots), key=order),
                "totals": run["totals"] if phase == "PUBLISHED" else None}
    return {"date": day, "phase": phase, "role": role, "runStatus": run_status(run), "data": data}
