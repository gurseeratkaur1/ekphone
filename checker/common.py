"""School calendar and validation primitives common to both scheduling contracts."""

from collections import defaultdict
from datetime import date
import json

STARTS = dict(zip(
    (f"S{i:02}" for i in range(1, 11)),
    (540, 585, 630, 675, 720, 795, 840, 885, 930, 975),
))
BLOCKS = [
    {"slotId": slot, "startMinute": start, "liveEndMinute": start + 30,
     "reservedEndMinute": start + 45}
    for slot, start in STARTS.items()
]


class Violation(ValueError):
    def __init__(self, rule, message, *, ids=(), slots=(), actual=None, limit=None):
        super().__init__(message)
        self.rule = rule
        self.ids = list(ids)
        self.slots = list(slots)
        self.actual = actual
        self.limit = limit


def require(condition, rule, message, **details):
    if not condition:
        raise Violation(rule, message, **details)


def canonical(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def unique(rows, key):
    index = {}
    if not isinstance(rows, list):
        raise TypeError("Expected a list of records")
    for row in rows:
        value = row[key]
        require(isinstance(value, str) and value and value not in index,
                "DUPLICATE_ID", "Each record needs a unique identifier.")
        index[value] = row
    return index


def count(value):
    if type(value) is not int or value < 0:
        raise ValueError("Expected a nonnegative integer")
    return value


def day(value):
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("Expected YYYY-MM-DD")
    return parsed


def slots(values):
    if not isinstance(values, list) or len(set(values)) != len(values) or not set(values) <= STARTS.keys():
        raise ValueError("Invalid block list")
    return set(values)


def check_calendar(lessons, plan, *, daily_limit=None):
    require(lessons.keys() == plan.keys(), "LESSON_SET",
            "Schedule every active lesson exactly once.")
    sections = set()
    teaching = defaultdict(list)
    for lid, lesson in lessons.items():
        slot = plan[lid]
        require(slot in STARTS, "INVALID_SLOT", "A lesson has an unknown time.")
        section_slot = (lesson["sectionId"], slot)
        require(section_slot not in sections, "SECTION_OVERLAP",
                "A class has two lessons at once.", ids=[lid], slots=[slot])
        sections.add(section_slot)
        teaching[lesson["teacherId"]].append(slot)

    for teacher, times in teaching.items():
        times.sort()
        require(len(times) == len(set(times)), "TEACHER_OVERLAP",
                "A teacher has two lessons at once.", ids=[teacher], slots=times)
        if daily_limit is not None:
            require(len(times) <= daily_limit, "DAILY_LIMIT", "A teacher has too many lessons.",
                    ids=[teacher], actual=len(times), limit=daily_limit)
        previous_end = None
        consecutive = 0
        for slot in times:
            start = STARTS[slot]
            consecutive = consecutive + 1 if start == previous_end else 1
            require(consecutive <= 2, "CONSECUTIVE_LIMIT", "A teacher has three lessons in a row.",
                    ids=[teacher], slots=times, actual=consecutive, limit=2)
            previous_end = start + 45
