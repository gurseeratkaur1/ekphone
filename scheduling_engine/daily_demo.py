"""Reproducible December 18 school-day example, with no scheduling or publication."""

import argparse
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

from .daily import IST, DailyInputs, LocalDay
from .school import load_school


def example() -> DailyInputs:
    school = load_school((Path(__file__).parent / "fixtures" / "school.json").read_bytes())
    now = datetime(2026, 12, 17, 18, tzinfo=IST)
    day = LocalDay(school, date(2026, 12, 18), clock=lambda: now)
    day.save_availability("H1", confirmed_child_ids=["ananya", "meera", "kabir"],
                          blocked_slots=["S03", "S08"], expected_version=0, request_id=uuid4())
    day.save_availability("H2", confirmed_child_ids=["arjun", "isha"],
                          blocked_slots=[], expected_version=0, request_id=uuid4())
    now = datetime(2026, 12, 18, 7, 30, tzinfo=IST)
    for teacher, mark in (("T1", "PRESENT"), ("T2", "PRESENT"), ("T3", "ABSENT")):
        day.save_attendance(teacher, mark=mark, expected_version=0, request_id=uuid4())
    # H3 and T4 intentionally make no submission.
    now = datetime(2026, 12, 18, 8, tzinfo=IST)
    return day.freeze()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="show the daily solver inputs")
    args = parser.parse_args()
    data = example()
    if args.json:
        print(data.model_dump_json(by_alias=True, indent=2))
        return
    print(f"{data.date} | 08:00 IST | Daily inputs")
    for duty in data.teachers:
        print(duty.subject, duty.official_mark, "active" if duty.scheduled else "cancelled")
    for phone in data.phones:
        print(f"{phone.household_id} {phone.source} | {len(phone.free_slots)} free blocks")
    for task in data.lessons:
        if task.cancelled:
            print(task.lesson_id, task.reason)
    print(f"{len(data.active_lessons)} active lessons | {len(data.required_pairs)} required child-lessons")


if __name__ == "__main__":
    main()
