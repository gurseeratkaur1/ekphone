"""Independent CheckReport callback for the solver's v1 contract.

T1/T2 validate the wire schemas before invoking this function. Reconstruct the
business result here using only the two JSON dictionaries and the standard library.
"""

from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from .common import BLOCKS, STARTS, Violation, canonical, check_calendar, count, day, require, slots, unique

SUBJECTS = {"ENGLISH", "HINDI", "MATHS", "ENVIRONMENTAL_STUDIES"}
STAGES = ("ACCESS", "FAIRNESS", "SUBJECT", "RECOVER", "MOVES")
REVISION = "t4_specialist_v1"


def _ordered(rows, key):
    index = unique(rows, key)
    require(list(index) == sorted(index), "RECORD_ORDER", "Expected records in ID order.")
    return index


def _identity(request, output):
    business = {k: v for k, v in request.items() if k not in {"runId", "budgetMs", "inputDigest"}}
    require(count(request["schemaVersion"]) == count(output["schemaVersion"]) == 1
            and str(UUID(request["runId"])) == output["runId"] == request["runId"]
            and sha256(canonical(business)).hexdigest() == request["inputDigest"] == output["inputDigest"],
            "RUN_IDENTITY", "The input or run identifier changed.")
    require(output["status"] == "OPTIMAL" and output["failure"] is None
            and 0 < count(request["budgetMs"]) <= 120000, "INCOMPLETE", "The run did not finish.")
    policy = request["policy"]
    expected = {"policyId": "specialist", "version": 1, "scoringRevision": "squared_v1",
                "seed": 1, "maxConsecutive": 2,
                "accessLossBps": count(policy["accessLossBps"])}
    require(canonical(policy) == canonical(expected) and policy["accessLossBps"] <= 10000
            and output["scoringRevision"] == policy["scoringRevision"],
            "POLICY", "Unsupported scheduling policy.")
    stages = output["stages"]
    require([row["name"] for row in stages] == list(STAGES)
            and all(row["solverStatus"] in {"OPTIMAL", "FEASIBLE"} for row in stages),
            "STAGE_STATUS", "Every stage must return a solution.")
    for row in stages:
        count(row["elapsedMs"])
    return [count(row["optimum"]) for row in stages]


def _roster(request):
    require(canonical(request["blocks"]) == canonical(BLOCKS), "BLOCKS", "Check the school clock.")
    teachers = _ordered(request["teachers"], "teacherId")
    tasks = _ordered(request["lessons"], "lessonId")
    pupils = _ordered(request["pupils"], "childId")
    phones = _ordered(request["phones"], "householdId")
    require({t["subject"] for t in teachers.values()} == SUBJECTS,
            "SPECIALISTS", "Expected specialists for every subject.")
    for teacher in teachers.values():
        mark = teacher["officialMark"]
        require(mark in {"PRESENT", "ABSENT", "UNCONFIRMED"}
                and teacher["scheduled"] is (mark != "ABSENT")
                and (count(teacher["version"]) == 0) == (mark == "UNCONFIRMED"),
                "TEACHER_DUTY", "Teacher status and duty disagree.")
    sections = {task["sectionId"] for task in tasks.values()}
    pairs = {(task["sectionId"], task["subject"]) for task in tasks.values()}
    require(sections and len(pairs) == len(tasks) == len(sections) * len(SUBJECTS),
            "SUBJECT_SET", "Every section needs one lesson per subject.")
    for lid, task in tasks.items():
        teacher = teachers[task["teacherId"]]
        require(task["subject"] == teacher["subject"] and task["originalSlot"] in STARTS
                and task["cancelled"] is (not teacher["scheduled"]),
                "LESSON_DUTY", "Check the specialist assignment and cancellation.", ids=[lid])
    today = day(request["date"])
    require(all(p["sectionId"] in sections and day(p["joinedOn"]) <= today for p in pupils.values())
            and {p["householdId"] for p in pupils.values()} == phones.keys(),
            "ROSTER", "The frozen roster and phone records disagree.")
    blocked = {}
    for hid, phone in phones.items():
        values = phone["blockedSlots"]
        blocked[hid] = slots(values)
        version = count(phone["version"])
        default = phone["source"] == "DEFAULT" and version == 0 and not values
        submitted = phone["source"] == "SUBMITTED" and version > 0
        require(values == sorted(values) and (default or submitted), "PHONE_SOURCE",
                "Check the household response.")
    return tasks, pupils, blocked


def _prior_clashes(request, pupils):
    prior = defaultdict(Counter)
    before = day(request["date"])
    history = request["history"]
    require(isinstance(history, list) and len(history) <= 4, "HISTORY_WINDOW", "Too many days.")
    sources = set()
    for row in history:
        date = day(row["date"])
        source = UUID(row["publishedRunId"])
        expected = {cid for cid, p in pupils.items() if day(p["joinedOn"]) <= date}
        require(date < before and source not in sources and row["children"].keys() == expected,
                "HISTORY_SCOPE", "Check earlier publication dates and enrollment.")
        sources.add(source)
        before = date
        for cid, child in row["children"].items():
            outcomes = child["outcomes"]
            counts = Counter(outcomes.values())
            require(child["householdId"] == pupils[cid]["householdId"] and outcomes.keys() == SUBJECTS
                    and counts.keys() <= {"CANCELLED", "CLASH", "OFFERED", "BLOCKED"}
                    and count(child["suggested"]) == counts["OFFERED"]
                    and count(child["required"]) == len(SUBJECTS) - counts["CANCELLED"],
                    "HISTORY_COUNT", "Earlier counts disagree with subject outcomes.", ids=[cid])
            prior[cid].update(subject for subject, result in outcomes.items() if result == "CLASH")
    return prior


def _streams(pupils, active, plan, blocked, allocations):
    # Group simultaneous candidates by the exact lesson. Siblings watching
    # one lesson together consume a single stream and each receive an offer.
    members = defaultdict(list)
    for cid, child in pupils.items():
        members[child["sectionId"], child["householdId"]].append(cid)
    options = defaultdict(dict)
    sizes = defaultdict(list)
    for lid, task in active.items():
        slot = plan[lid]
        for home in blocked:
            group = members.get((task["sectionId"], home))
            if group:
                sizes[home].append(len(group))
                if slot not in blocked[home]:
                    options[home, slot][lid] = group

    keys = [(row["householdId"], row["slotId"]) for row in allocations]
    require(keys == sorted(options), "PHONE_CAPACITY",
            "Each free phone with lessons needs exactly one selection.")
    selected = {}
    for key, row in zip(keys, allocations):
        lesson = row["lessonId"]
        require(lesson in options[key] and row["childIds"] == options[key][lesson],
                "STREAM_MEMBERS", "A lesson or its viewers do not match the phone.",
                ids=[key[0]], slots=[key[1]])
        selected[key] = lesson
    bound = sum(sum(sorted(groups, reverse=True)[:len(STARTS) - len(blocked[hid])])
                for hid, groups in sizes.items())
    return selected, options, bound


def _recount(pupils, tasks, plan, blocked, selected, prior, outcomes):
    expected = []
    losses = Counter()
    subject_cost = 0
    for cid, pupil in pupils.items():
        home = pupil["householdId"]
        for lid, task in tasks.items():
            if task["sectionId"] != pupil["sectionId"]:
                continue
            if task["cancelled"]:
                result = "CANCELLED"
            elif plan[lid] in blocked[home]:
                result = "BLOCKED"
            elif selected[home, plan[lid]] == lid:
                result = "OFFERED"
            else:
                result = "CLASH"
            if result in {"BLOCKED", "CLASH"}:
                losses[cid] += 1
                subject_cost += 1 + 2 * prior[cid][task["subject"]]
            expected.append({"childId": cid, "lessonId": lid, "outcome": result})
    require(expected == outcomes, "OUTCOME_MISMATCH",
            "The reported child outcomes differ from the phone assignments.")
    return Counter(row["outcome"] for row in expected), losses, subject_cost


def _fairness(pupils, prior, losses):
    homes = defaultdict(list)
    total = 0
    for cid, pupil in pupils.items():
        homes[pupil["householdId"]].append(cid)
        missing = losses[cid]
        total += 100 * missing * (2 * sum(prior[cid].values()) + missing)
    for group in homes.values():
        old = sum(sum(prior[cid].values()) for cid in group)
        missing = sum(losses[cid] for cid in group)
        numerator = 100 * missing * (2 * old + missing)
        total += (numerator + len(group) // 2) // len(group)
    return total


def _check(request, output):
    optima = _identity(request, output)
    tasks, pupils, blocked = _roster(request)
    prior = _prior_clashes(request, pupils)
    active = {lid: task for lid, task in tasks.items() if not task["cancelled"]}
    placements = _ordered(output["placements"], "lessonId")
    plan = {lid: p["slotId"] for lid, p in placements.items()}
    check_calendar(active, plan)
    selected, options, bound = _streams(pupils, active, plan, blocked, output["allocations"])
    counts, losses, subject_cost = _recount(
        pupils, tasks, plan, blocked, selected, prior, output["outcomes"])
    required = counts["OFFERED"] + counts["CLASH"] + counts["BLOCKED"]
    accessible = counts["OFFERED"]
    # ACCESS can be higher than the final allocation under a nonzero tolerance.
    # CP-SAT proves that optimum. Verify the implied floor and physical upper bound.
    maximum = optima[0]
    minimum = max(0, maximum - required * request["policy"]["accessLossBps"] // 10000)
    require(minimum <= accessible <= maximum <= bound, "ACCESS_RANGE",
            "The claimed access is outside the permitted range.", actual=accessible, limit=bound)
    moved = sum(task["originalSlot"] != plan[lid] for lid, task in active.items())
    fairness = _fairness(pupils, prior, losses)
    totals = {
        "required": required, "accessible": accessible, "maxAccessible": maximum,
        "minAccessible": minimum, "blocked": counts["BLOCKED"], "clashLosses": counts["CLASH"],
        "cancelledLessons": len(tasks) - len(active), "movedLessons": moved,
        "fairnessPenalty": fairness, "subjectPenalty": subject_cost,
    }
    require(optima == [maximum, fairness, subject_cost, accessible, moved], "STAGE_OPTIMUM",
            "The assignments do not preserve the stage optima.")
    require(canonical(totals) == canonical(output["totals"]), "TOTALS_MISMATCH",
            "The reported totals disagree with the assignments.")
    return totals


def independent_checker(request, output):
    """Trusted, side-effect-free callback for exchange.check_and_prepare."""
    digest = sha256(canonical(output)).hexdigest()
    try:
        totals = _check(request, output)
    except Violation as error:
        violation = error
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, OverflowError):
        violation = Violation("INVALID_RECORD", "Invalid solver exchange record.")
    else:
        violation = None
    issues = []
    if violation is not None:
        totals = None
        issues.append({"rule": violation.rule, "entityIds": violation.ids, "slots": violation.slots,
                       "actual": violation.actual, "limit": violation.limit})
    return {"passed": not issues, "checkerRevision": REVISION, "resultDigest": digest,
            "recounted": totals, "violations": issues,
            "checkedAt": datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")}
