"""Run the specialist solver through ACCESS only, without publishing a timetable."""

import argparse
import json
from datetime import date
from pathlib import Path

from .daily import Duty, Phone, prepare_day
from .daily_demo import example
from .school import load_school
from .specialist import AccessFailure, solve_access


def all_present():
    school = load_school((Path(__file__).parent / "fixtures" / "school.json").read_bytes())
    duties = [Duty(teacherId=t.teacher_id, subject=t.subject, officialMark="PRESENT",
                   scheduled=True, version=1) for t in school.teachers]
    phones = [Phone(householdId=h.household_id, blockedSlots=(), source="SUBMITTED", version=1)
              for h in school.households]
    return prepare_day(school, date(2026, 12, 18), phones, duties)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", action="store_true", help="include the Maths teacher’s absence and phone blocks")
    parser.add_argument("--json", action="store_true", help="print the ACCESS result as JSON")
    args = parser.parse_args()
    day = example() if args.daily else all_present()
    try:
        result = solve_access(day)
        if args.json:
            print(json.dumps(result.model_dump(mode="json", by_alias=True), indent=2))
            return
        baseline = solve_access(day, fixed_reference=True)
    except AccessFailure as error:
        parser.error(str(error))
    print("ACCESS only | No fairness or move optimization yet")
    print(f"Reference {baseline.accessible}/{baseline.required} | "
          f"Maximum {result.accessible}/{result.required} | Lessons moved {result.moved_lessons}")
    print(f"Clashes {result.clash_losses} | Blocked {result.blocked} | "
          f"Cancelled school lessons {result.cancelled_lessons}")
    tasks = {l.lesson_id: l for l in day.lessons}
    for block in day.blocks:
        ids = [p.lesson_id for p in result.placements if p.slot_id == block.slot_id]
        clock = f"{block.start_minute // 60:02}:{block.start_minute % 60:02}"
        print(clock, " ".join(ids) or "-")
    for phone in day.phones:
        streams = [a for a in result.allocations if a.household_id == phone.household_id]
        needed = sum(1 for p in day.pupils if p.household_id == phone.household_id
                     for task in tasks.values() if task.section_id == p.section_id and not task.cancelled)
        offered = sum(len(a.child_ids) for a in streams)
        print(f"{phone.household_id}: {len(streams)} phone sessions, {offered}/{needed} offers")


if __name__ == "__main__":
    main()
