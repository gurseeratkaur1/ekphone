"""Rehearse daily submissions in memory for the six-child example."""

import argparse
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from .common import SLOT_IDS
from .daily import DailyInputs, Duty, Phone, prepare_day
from .school import School, load_school

IST = ZoneInfo("Asia/Kolkata")


class InputError(ValueError):
    def __init__(self, code: str, status: int):
        self.code, self.status = code, status
        super().__init__(code)


def _unique_ids(values, code):
    if (not isinstance(values, (tuple, list)) or any(not isinstance(i, str) for i in values)
            or len(set(values)) != len(values)):
        raise InputError(code, 422)
    return tuple(sorted(values))


class LocalDay:
    """In-memory rehearsal with versioned submissions and a fixed 08:00–09:00 freeze window."""

    def __init__(self, school: School, day: date, *, clock: Callable[[], datetime] | None = None):
        self.school, self.date = school, day
        self._clock = clock or (lambda: datetime.now(IST))
        midnight = datetime.combine(day, time(), IST)
        self._parent_open = midnight - timedelta(hours=6)
        self._teacher_open = midnight
        self._cutoff = midnight + timedelta(hours=8)
        self._phones: dict[str, Phone] = {}
        self._duties: dict[str, Duty] = {}
        self._receipts = {}
        self._frozen = None

    def _now(self):
        now = self._clock()
        if now.utcoffset() is None:
            raise ValueError("the service clock must be timezone-aware")
        return now.astimezone(IST)

    def _save(self, owner, request_id, expected_version, body, records, opens, create):
        if type(expected_version) is not int or expected_version < 0 or not isinstance(request_id, UUID):
            raise InputError("INVALID_REQUEST", 400)
        operation = "availability" if records is self._phones else "attendance"
        key = operation, owner, request_id
        payload = (expected_version, body)
        if key in self._receipts:
            original, saved = self._receipts[key]
            if original != payload:
                raise InputError("KEY_REUSED", 409)
            return saved
        now = self._now()
        if now < opens:
            raise InputError("TOO_EARLY", 409)
        if now >= self._cutoff or self._frozen is not None:
            raise InputError("WINDOW_CLOSED", 409)
        current = records.get(owner)
        if expected_version != (current.version if current else 0):
            raise InputError("STALE_VERSION", 409)
        saved = create(expected_version + 1)
        records[owner] = saved
        self._receipts[key] = (payload, saved)
        return saved

    def save_availability(self, household_id: str, *, confirmed_child_ids, blocked_slots,
                          expected_version: int, request_id: UUID) -> Phone:
        linked = tuple(p.child_id for p in self.school.pupils_on(self.date)
                       if p.household_id == household_id)
        if not linked:
            raise InputError("NOT_FOUND", 404)
        children = _unique_ids(confirmed_child_ids, "INVALID_CHILD_SET")
        if children != linked:
            raise InputError("INVALID_CHILD_SET", 422)
        blocks = _unique_ids(blocked_slots, "INVALID_BLOCKS")
        if not set(blocks).issubset(SLOT_IDS):
            raise InputError("INVALID_BLOCKS", 422)
        return self._save(household_id, request_id, expected_version, (children, blocks),
                          self._phones, self._parent_open,
                          lambda v: Phone(householdId=household_id, blockedSlots=blocks,
                                          source="SUBMITTED", version=v))

    def save_attendance(self, teacher_id: str, *, mark: str, expected_version: int,
                        request_id: UUID) -> Duty:
        teacher = next((t for t in self.school.teachers if t.teacher_id == teacher_id), None)
        if teacher is None:
            raise InputError("NOT_FOUND", 404)
        if mark not in ("PRESENT", "ABSENT"):
            raise InputError("INVALID_MARK", 422)
        return self._save(teacher_id, request_id, expected_version, mark,
                          self._duties, self._teacher_open,
                          lambda v: Duty(teacherId=teacher_id, subject=teacher.subject,
                                         officialMark=mark, scheduled=mark == "PRESENT", version=v))

    def freeze(self) -> DailyInputs:
        """Accept a local generation start only from 08:00 until just before 09:00 IST."""
        now = self._now()
        if now < self._cutoff:
            raise InputError("TOO_EARLY", 409)
        if now >= self._cutoff + timedelta(hours=1):
            raise InputError("WINDOW_CLOSED", 409)
        if self._frozen is None:
            self._frozen = prepare_day(self.school, self.date, self._phones.values(), self._duties.values())
        return self._frozen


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
