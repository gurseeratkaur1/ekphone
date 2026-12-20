"""HTTP API v2 Lambda entry point. Only API Gateway may supply JWT context."""
import base64
import json
import os
from datetime import timedelta
from uuid import uuid4

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .domain import (SLOTS, encode, fields, instant, now,
                     run_status, valid_date, valid_id, window)
from .store import STORAGE_ERRORS, Conflict, Store
from .views import day_view, phone, teacher_mark

GET = "GET /v1/days/{date}"
PHONE = "PUT /v1/days/{date}/availability"
MARK = "PUT /v1/days/{date}/attendance"
START = "POST /v1/days/{date}/runs"
ROLES = {GET: None, PHONE: "PARENT", MARK: "TEACHER", START: "COORDINATOR"}
ERRORS = {
    "INVALID_INPUT": (400, "Check the school date and request fields."),
    "UNAUTHENTICATED": (401, "Sign in with a valid access token."),
    "FORBIDDEN": (403, "This account cannot perform that action."),
    "NOT_FOUND": (404, "School day or route not found."),
    "WINDOW_CLOSED": (409, "The window is closed. Refresh the school day."),
    "TOO_EARLY": (409, "The window has not opened yet."),
    "RUN_ACTIVE": (409, "A run is in progress. Refresh the school day."),
    "ALREADY_PUBLISHED": (409, "The schedule has already been published."),
    "TEMPORARY_FAILURE": (503, "Refresh the school day before retrying."),
    "INTEGRITY_ERROR": (500, "School data is inconsistent. Contact the coordinator."),
}


class Problem(Exception):
    def __init__(self, code, run_id=None):
        self.code = code
        self.run_id = run_id


def reply(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json",
            "Cache-Control": "no-store"}, "body": encode(body)}


def authorize(store, event, role):
    claims = event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {})
    subject = claims.get("sub")
    # The gateway validates signature, issuer, client, scope and real-time expiry.
    if not isinstance(subject, str) or not subject or claims.get("token_use") != "access":
        raise Problem("UNAUTHENTICATED")
    account = store.get(f"ACCOUNT#{subject}", "ACCESS")
    if not account or account["subject"] != subject or (role and account["role"] != role):
        raise Problem("FORBIDDEN")
    actual, home, teacher = account["role"], account["householdId"], account["teacherId"]
    if not (valid_id(account["datasetId"]) and (
            (actual == "PARENT" and valid_id(home) and teacher is None)
            or (actual == "TEACHER" and valid_id(teacher) and home is None)
            or (actual == "COORDINATOR" and home is None and teacher is None))):
        raise Problem("FORBIDDEN")
    return account


def body_for(event, route):
    body = event.get("body")
    if route in (GET, START):
        if body not in (None, ""):
            raise Problem("INVALID_INPUT")
        return None
    try:
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body, validate=True).decode("utf-8")
        data = json.loads(body)
        if not isinstance(data, dict):
            raise ValueError
        if route == MARK and set(data) == {"mark"} and data["mark"] in ("PRESENT", "ABSENT"):
            return data
        if route == PHONE and set(data) == {"blockedSlots"}:
            slots = data["blockedSlots"]
            if (isinstance(slots, list) and len(slots) <= len(SLOTS)
                    and all(s in SLOTS for s in slots) and len(slots) == len(set(slots))):
                return data
    except (ValueError, TypeError, RecursionError):
        pass
    raise Problem("INVALID_INPUT")


def calendar(store, dataset, day):
    pointer = store.day(dataset, day)
    if pointer is None:
        raise Problem("NOT_FOUND")
    return pointer


def latest(store, dataset, day, pointer):
    run = store.run(dataset, day, pointer["runId"]) if pointer["runId"] is not None else None
    current = now()
    if run and run["state"] == "RUNNING" and instant(current) >= run["expiresAt"]:
        store.expire(run, instant(current))
        # Re-read: our expiry, a publication that committed first, or a newer run.
        run = store.run(dataset, day, calendar(store, dataset, day)["runId"])
    return run, current


def check_window(role, day, locked=False):
    current = now()
    error = "WINDOW_CLOSED" if locked else window(role, day, current)
    if error:
        raise Problem(error)
    return current


def save(store, account, day, pointer, body):
    dataset, role = account["datasetId"], account["role"]
    check_window(role, day, pointer["runId"] is not None)
    if role == "PARENT":
        home = account["householdId"]
        if not any(c["householdId"] == home and c["joinedOn"] <= day
                   for _, c in store.query("CONFIG#" + dataset, "CHILD#")):
            raise Problem("FORBIDDEN")
        sk, row = "PHONE#" + home, dict(body, householdId=home)
    else:
        teacher = account["teacherId"]
        record = store.get("CONFIG#" + dataset, "TEACHER#" + teacher)
        if not record or record["teacherId"] != teacher:
            raise Problem("FORBIDDEN")
        sk, row = "MARK#" + teacher, dict(body, teacherId=teacher)
    row["updatedAt"] = instant(check_window(role, day))
    try:
        store.save(dataset, day, sk, row)
    except Conflict:
        pointer = calendar(store, dataset, day)
        check_window(role, day, pointer["runId"] is not None)
        raise Problem("TEMPORARY_FAILURE")
    editable = window(role, day, now()) is None
    return phone(row, editable) if role == "PARENT" else teacher_mark(row["mark"], editable)


def can_start(run):
    if run and run["state"] == "PUBLISHED":
        raise Problem("ALREADY_PUBLISHED", run["runId"])
    if run and run["state"] == "RUNNING":
        raise Problem("RUN_ACTIVE", run["runId"])


def invoke(store, run):
    try:
        client = boto3.client("lambda", config=Config(
            retries={"total_max_attempts": 1}, connect_timeout=2, read_timeout=5))
        client.invoke(FunctionName=os.environ["WORKER_NAME"], InvocationType="Event",
                      Payload=encode(fields(run, "datasetId", "date", "runId")).encode())
    except ClientError:
        # Lambda answered and refused the event. Fails only while still unclaimed.
        store.fail(run, None, "STAGING_FAILED")
        raise Problem("TEMPORARY_FAILURE", run["runId"])
    except BotoCoreError:
        pass  # Delivery uncertain: the worker claim or expiry recovery settles it.


def start(store, dataset, day, previous):
    can_start(previous)
    refs = previous["priorPublishedRuns"] if previous else store.prior(dataset, day)
    run_id = str(uuid4())
    current = now()
    run = dict(datasetId=dataset, date=day, runId=run_id, state="RUNNING",
               startedAt=instant(current), expiresAt=instant(current + timedelta(minutes=14)),
               finishedAt=None, failureReason=None, priorPublishedRuns=refs,
               workerId=None, placements=[], totals=None)
    try:
        store.start(run, previous["runId"] if previous else None)
    except Conflict:
        latest_run, _ = latest(store, dataset, day, calendar(store, dataset, day))
        can_start(latest_run)
        raise Problem("TEMPORARY_FAILURE", latest_run["runId"] if latest_run else None)
    invoke(store, run)
    return run_status(run)


def api(event, context):
    account = None
    dates = None
    try:
        route = event.get("routeKey")
        if route not in ROLES:
            raise Problem("NOT_FOUND")
        store = Store()
        account = authorize(store, event, ROLES[route])
        dataset = account["datasetId"]
        day = (event.get("pathParameters") or {}).get("date")
        if not valid_date(day):
            raise Problem("INVALID_INPUT")
        if route == GET and (event.get("queryStringParameters") or {}).get("calendar") == "1":
            dates = [date for date, _ in store.query(f"DAYS#{dataset}")]
        pointer = calendar(store, dataset, day)
        body = body_for(event, route)
        if route in (PHONE, MARK):
            return reply(200, save(store, account, day, pointer, body))
        run, current = latest(store, dataset, day, pointer)
        if route == START:
            return reply(202, start(store, dataset, day, run))
        view = day_view(store, account, day, run, current)
        if dates is not None:
            view["schoolDates"] = dates
        return reply(200, view)
    except Problem as error:
        code = error.code
        run_id = error.run_id if account and account["role"] == "COORDINATOR" else None
    except STORAGE_ERRORS:
        code, run_id = "TEMPORARY_FAILURE", None
    except Exception:
        code, run_id = "INTEGRITY_ERROR", None
    status, message = ERRORS[code]
    body = {"code": code, "message": message, "runId": run_id}
    if dates is not None and code == "NOT_FOUND":
        body["schoolDates"] = dates
    return reply(status, body)
