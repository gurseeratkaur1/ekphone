"""School calendar, service clock and common contract checks."""
import json
import os
import re
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
OFFSET = timedelta(seconds=int(os.getenv("DEMO_OFFSET_SECONDS", "0")))
MIN_RUN_MS = 180_000
RESERVE_MS = 60_000
SOLVER_MAX_BUDGET_MS = 15_000
SLOTS = tuple(f"S{i:02}" for i in range(1, 11))
SUBJECTS = ("ENGLISH", "HINDI", "MATHS", "ENVIRONMENTAL_STUDIES")
OUTCOMES = ("CANCELLED", "BLOCKED", "OFFERED", "CLASH")
POLICY = {"maxConsecutive": 2, "accessLossBps": 100}
BLOCKS = [
    {"slotId": slot, "startMinute": start, "endMinute": start + 45}
    for slot, start in zip(SLOTS, (540, 585, 630, 675, 720, 795, 840, 885, 930, 975))
]


def now():
    current = datetime.now(timezone.utc) + OFFSET
    return current.replace(microsecond=current.microsecond // 1000 * 1000)


def instant(value):
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def parse(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def valid_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def valid_id(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", value))


def nine(day):
    return datetime.combine(date.fromisoformat(day), time(9), IST)


def window(role, day, current):
    until = nine(day) - current
    if role == "COORDINATOR":
        if until > timedelta(hours=1):
            return "TOO_EARLY"
        if until < timedelta(milliseconds=MIN_RUN_MS):
            return "WINDOW_CLOSED"
    else:
        if until > timedelta(hours=15 if role == "PARENT" else 9):
            return "TOO_EARLY"
        if until <= timedelta(hours=1):
            return "WINDOW_CLOSED"
    return None


def normalize_numbers(value):
    if isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            raise ValueError("Expected a whole DynamoDB number")
        return int(value)
    if isinstance(value, float):
        raise ValueError("Expected an integer, received a float")
    if isinstance(value, dict):
        return {k: normalize_numbers(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_numbers(v) for v in value]
    return value


def encode(value):
    return json.dumps(normalize_numbers(value), separators=(",", ":"), allow_nan=False)


def require(condition):
    if not condition:
        raise ValueError("Inconsistent school data")


def fields(row, *keys):
    return {key: row[key] for key in keys}


def active(children, day):
    return [child for child in children if child["joinedOn"] <= day]


def run_status(run):
    if run is None:
        return None
    return fields(run, "runId", "state", "startedAt", "finishedAt", "failureReason")
