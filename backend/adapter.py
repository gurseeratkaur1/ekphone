"""Integration boundary for the teammate-owned v1 contracts."""
from copy import deepcopy

from .domain import normalize_numbers


def build_request(run, dataset, children, teachers, lessons, availability, attendance, history, budget_ms):
    from scheduling_engine.wire import input_digest

    dataset = normalize_numbers(dataset)
    history = normalize_numbers(history)
    date = run["date"]
    pupils = sorted(({k: c[k] for k in ("childId", "householdId", "sectionId", "joinedOn")}
                     for c in children if c["joinedOn"] <= date), key=lambda p: p["childId"])
    homes = sorted({p["householdId"] for p in pupils})
    phones = [{"householdId": h, "blockedSlots": sorted(availability[h]), "source": "SUBMITTED", "version": 1}
              if h in availability else
              {"householdId": h, "blockedSlots": [], "source": "DEFAULT", "version": 0} for h in homes]
    duties = [{"teacherId": t["teacherId"], "subject": t["subject"],
               "officialMark": attendance.get(t["teacherId"], "UNCONFIRMED"),
               "scheduled": attendance.get(t["teacherId"]) != "ABSENT",
               "version": 1 if t["teacherId"] in attendance else 0}
              for t in sorted(teachers, key=lambda t: t["teacherId"])]
    absent = {t for t, mark in attendance.items() if mark == "ABSENT"}
    tasks = [{k: l[k] for k in ("lessonId", "sectionId", "teacherId", "subject", "originalSlot")}
             | {"cancelled": l["teacherId"] in absent}
             for l in sorted(lessons, key=lambda l: l["lessonId"])]
    p = dataset["policy"]
    request = {
        "schemaVersion": 1, "runId": run["runId"], "date": date, "revision": 1,
        "scope": {"schoolId": dataset["datasetId"], "copyId": dataset["datasetId"]},
        "blocks": [{"slotId": b["slotId"], "startMinute": b["startMinute"],
                    "liveEndMinute": b["startMinute"] + 30, "reservedEndMinute": b["endMinute"]}
                   for b in dataset["blocks"]],
        "pupils": pupils, "phones": phones, "teachers": duties, "lessons": tasks, "history": history,
        "policy": {"policyId": "specialist", "version": 1, "accessLossBps": p["accessLossBps"],
                   "scoringRevision": "squared_v1", "seed": 1, "workers": 1,
                   "maxConsecutive": p["maxConsecutive"], "maxSpanMinutes": 360},
        "budgetMs": budget_ms}
    request["inputDigest"] = input_digest(request)
    return request


def validate(request, output):
    from scheduling_engine.exchange import SolveInput, check_and_prepare
    from checker import check

    def independent_check(payload, candidate):
        return check(deepcopy(payload), deepcopy(candidate))

    check_and_prepare(SolveInput.model_validate(request), output, independent_check)
