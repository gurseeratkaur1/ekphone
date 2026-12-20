"""Real Store, API and demo paths against scripted DynamoDB replies (botocore Stubber)."""
import json
from itertools import chain, repeat
from datetime import datetime, timezone

import pytest
from botocore.stub import ANY, Stubber

import demo
from backend import api, store as storage
from backend.store import Conflict, Store, pack, run_pk

DATASET, DAY = "D1", "2026-12-21"
EVENING = datetime(2026, 12, 20, 14, 30, tzinfo=timezone.utc)  # 20:00 IST
RUN = dict(datasetId=DATASET, date=DAY, runId="r1", state="RUNNING", workerId=None,
           startedAt="2026-12-20T14:00:00.000Z", expiresAt="2026-12-20T14:03:00.000Z",
           finishedAt=None, failureReason=None, priorPublishedRuns=[], placements=[], totals=None)


@pytest.fixture
def db(monkeypatch):
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    monkeypatch.setattr(storage, "now", lambda: EVENING)  # after RUN's deadline
    s = Store("table")
    with Stubber(s.reader) as reader, Stubber(s.db) as writer:
        yield s, reader, writer
        reader.assert_no_pending_responses()
        writer.assert_no_pending_responses()


def row(pk, sk, **fields):
    return pack({"PK": pk, "SK": sk, **fields})


def day_row(run_id=None):
    return {"Item": row(f"DAYS#{DATASET}", DAY, datasetId=DATASET, date=DAY, runId=run_id)}


def canceled():
    return dict(service_error_code="TransactionCanceledException", service_message="condition")


def test_query_follows_every_page(db):
    s, reader, _ = db
    reader.add_response("query", {"Items": [row("P", "A#1", n=1)], "LastEvaluatedKey": row("P", "A#1")})
    reader.add_response("query", {"Items": [row("P", "A#2", n=2)]},
                        {"TableName": "table", "KeyConditionExpression": ANY, "ExpressionAttributeValues": ANY,
                         "ConsistentRead": True, "ScanIndexForward": True, "ExclusiveStartKey": row("P", "A#1")})
    assert list(s.query("P")) == [("A#1", {"n": 1}), ("A#2", {"n": 2})]


def test_stage_resends_unprocessed_writes_and_verifies_all_rows(db, monkeypatch):
    s, reader, writer = db
    monkeypatch.setattr(storage.time, "sleep", lambda _: None)
    pk = run_pk(DATASET, "r1")
    expected = {f"H{i:03}": {"householdId": f"H{i:03}", "runId": "r1"} for i in range(30)}
    first = [{"PutRequest": {"Item": row(pk, "HOUSEHOLD#" + h, **r)}} for h, r in expected.items()]
    writer.add_response("batch_write_item", {"UnprocessedItems": {"table": first[3:5]}},
                        {"RequestItems": {"table": first[:25]}})
    writer.add_response("batch_write_item", {}, {"RequestItems": {"table": first[3:5]}})
    writer.add_response("batch_write_item", {}, {"RequestItems": {"table": first[25:]}})
    items = [row(pk, "HOUSEHOLD#" + h, **r) for h, r in expected.items()]
    reader.add_response("query", {"Items": items[:20], "LastEvaluatedKey": items[19]})
    reader.add_response("query", {"Items": items[20:]})
    assert s.stage(RUN, expected, lambda: 10) > 0


def test_stage_rejects_a_missing_household(db):
    s, reader, writer = db
    expected = {h: {"householdId": h, "runId": "r1"} for h in ("H1", "H2")}
    writer.add_response("batch_write_item", {})
    reader.add_response("query", {"Items": [row(run_pk(DATASET, "r1"), "HOUSEHOLD#H1", **expected["H1"])]})
    with pytest.raises(ValueError):
        s.stage(RUN, expected, lambda: 10)


def test_stage_stops_when_time_runs_out(db, monkeypatch):
    s, _, writer = db
    monkeypatch.setattr(storage.time, "sleep", lambda _: None)
    clock = chain([10], repeat(0))
    item = row(run_pk(DATASET, "r1"), "HOUSEHOLD#H1", householdId="H1")
    writer.add_response("batch_write_item", {"UnprocessedItems": {"table": [{"PutRequest": {"Item": item}}]}})
    with pytest.raises(TimeoutError):
        s.stage(RUN, {"H1": {"householdId": "H1"}}, lambda: next(clock))


def test_second_worker_claim_is_refused(db):
    s, _, writer = db
    writer.add_response("update_item", {})
    writer.add_client_error("update_item", "ConditionalCheckFailedException")
    assert s.claim(dict(RUN, expiresAt="2999-01-01T00:00:00.000Z"), "w1") is True
    assert s.claim(dict(RUN, expiresAt="2999-01-01T00:00:00.000Z"), "w2") is False


def test_publish_after_deadline_expires_instead(db):
    s, _, writer = db
    writer.add_response("update_item", {}, {
        "TableName": "table", "Key": ANY, "ConditionExpression": "#state = :running AND expiresAt <= :now",
        "UpdateExpression": ANY, "ExpressionAttributeNames": ANY, "ExpressionAttributeValues": ANY})
    assert s.publish(RUN, "w1", [], {}) is False


def test_uncertain_publication_is_resolved_by_reading_the_run(db):
    s, reader, writer = db
    live = dict(RUN, expiresAt="2999-01-01T00:00:00.000Z", workerId="w1")
    writer.add_client_error("update_item", "InternalServerError")
    reader.add_response("get_item", {"Item": row(run_pk(DATASET, "r1"), "RUN", **dict(live, state="PUBLISHED"))})
    assert s.publish(live, "w1", [], {}) is True


def test_save_conflict_is_reported(db):
    s, _, writer = db
    writer.add_client_error("transact_write_items", **canceled())
    with pytest.raises(Conflict):
        s.save(DATASET, DAY, "PHONE#H1", {"householdId": "H1"}, only_new=True)


STAMP = "2026-12-20T14:30:00.000Z"


def only_new(home):
    """The exact transaction for a conditional answer: day unlocked, answer absent."""
    answer = {"householdId": home, "blockedSlots": [], "updatedAt": STAMP}
    return {"ClientRequestToken": ANY, "TransactItems": [
        {"ConditionCheck": {"TableName": "table", "Key": pack({"PK": f"DAYS#{DATASET}", "SK": DAY}),
                            "ConditionExpression": "attribute_exists(PK) AND runId = :expected",
                            "ExpressionAttributeValues": pack({":expected": None})}},
        {"Put": {"TableName": "table", "ConditionExpression": "attribute_not_exists(PK)",
                 "Item": row(f"INPUT#{DATASET}#{DAY}", "PHONE#" + home, **answer)}}]}


def test_only_new_save_sends_both_conditions(db):
    s, _, writer = db
    writer.add_response("transact_write_items", {}, only_new("H1"))
    s.save(DATASET, DAY, "PHONE#H1", {"householdId": "H1", "blockedSlots": [], "updatedAt": STAMP},
           only_new=True)


@pytest.fixture
def quiet_fill(monkeypatch):
    monkeypatch.setattr(demo.random, "randint", lambda a, b: 0)  # no busy slots: exact items
    monkeypatch.setattr(demo.time, "sleep", lambda _: None)


def answer_row(home):
    return {"Item": row(f"INPUT#{DATASET}#{DAY}", "PHONE#" + home, householdId=home)}


def test_demo_fill_keeps_real_answers_retries_missing_ones_and_stops_when_frozen(db, quiet_fill):
    s, reader, writer = db
    writer.add_response("transact_write_items", {}, only_new("H1"))                 # H1 filled
    writer.add_client_error("transact_write_items", **canceled(), expected_params=only_new("H2"))
    reader.add_response("get_item", day_row())
    reader.add_response("get_item", answer_row("H2"))                                # H2 answered: kept
    writer.add_client_error("transact_write_items", **canceled(), expected_params=only_new("H3"))
    reader.add_response("get_item", day_row())
    reader.add_response("get_item", {})                                             # H3 not answered:
    writer.add_response("transact_write_items", {}, only_new("H3"))                 # retried, filled
    writer.add_client_error("transact_write_items", **canceled(), expected_params=only_new("H4"))
    reader.add_response("get_item", day_row("r1"))                                  # planning started
    message = demo.fill(s, DATASET, DAY, ["H1", "H2", "H3", "H4", "H5"], STAMP)
    assert message == "Planning started after 2 households: inputs are frozen, stopped."


def test_demo_fill_retries_transient_errors_then_stops_with_a_summary(db, quiet_fill):
    s, _, writer = db
    writer.add_response("transact_write_items", {}, only_new("H1"))
    writer.add_client_error("transact_write_items", "ThrottlingException", expected_params=only_new("H2"))
    writer.add_response("transact_write_items", {}, only_new("H2"))                 # retry succeeds
    for _ in range(demo.ATTEMPTS):
        writer.add_client_error("transact_write_items", "InternalServerError", expected_params=only_new("H3"))
    message = demo.fill(s, DATASET, DAY, ["H1", "H2", "H3", "H4"], STAMP, kept=3)
    assert message == "Stopped at H3: DynamoDB kept failing. Filled 2 households; kept 3 existing answers."


def _event(route, body=None):
    return {"routeKey": route, "pathParameters": {"date": DAY}, "body": body,
            "requestContext": {"authorizer": {"jwt": {"claims": {"sub": "u1", "token_use": "access"}}}}}


def _account(role, home=None, teacher=None):
    return {"Item": row("ACCOUNT#u1", "ACCESS", subject="u1", role=role, datasetId=DATASET,
                        householdId=home, teacherId=teacher)}


@pytest.fixture
def server(db, monkeypatch):
    s, reader, writer = db
    monkeypatch.setitem(storage._CONFIG, DATASET, {
        "CHILD": [dict(childId="c1", displayName="A", sectionId="1A", householdId="H1", joinedOn="2026-01-01")],
        "LESSON": [], "TEACHER": []})
    monkeypatch.setattr(api, "Store", lambda: s)
    monkeypatch.setattr(api, "now", lambda: EVENING)
    return reader, writer


def test_api_save_racing_a_run_start_reports_window_closed(server):
    reader, writer = server
    reader.add_response("get_item", _account("PARENT", home="H1"))
    reader.add_response("get_item", day_row())
    writer.add_client_error("transact_write_items", **canceled())
    reader.add_response("get_item", day_row("r1"))
    reader.add_response("get_item", {"Item": row(run_pk(DATASET, "r1"), "RUN", **RUN)})
    reply = api.api(_event(api.PHONE, body=json.dumps({"blockedSlots": ["S01"]})), None)
    assert reply["statusCode"] == 409 and json.loads(reply["body"])["code"] == "WINDOW_CLOSED"


def test_api_duplicate_start_reports_the_winning_run(server):
    reader, writer = server
    reader.add_response("get_item", _account("COORDINATOR"))
    reader.add_response("get_item", day_row())
    reader.add_response("query", {"Items": []})  # no earlier published days
    writer.add_client_error("transact_write_items", **canceled())
    reader.add_response("get_item", day_row("r1"))
    reader.add_response("get_item", {"Item": row(run_pk(DATASET, "r1"), "RUN",
                                                 **dict(RUN, expiresAt="2999-01-01T00:00:00.000Z"))})
    reply = api.api(_event(api.START), None)
    body = json.loads(reply["body"])
    assert reply["statusCode"] == 409 and body["code"] == "RUN_ACTIVE" and body["runId"] == "r1"


def test_api_storage_failure_is_temporary(server):
    reader, _ = server
    reader.add_client_error("get_item", "ProvisionedThroughputExceededException")
    reply = api.api(_event(api.GET), None)
    assert reply["statusCode"] == 503 and json.loads(reply["body"])["code"] == "TEMPORARY_FAILURE"


def test_any_date_opens_as_a_school_day(db):
    s, reader, writer = db
    writer.add_response("put_item", {}, {"TableName": "table", "Item": day_row()["Item"],
                                         "ConditionExpression": "attribute_not_exists(PK)"})
    assert s.open_day(DATASET, DAY) == {"datasetId": DATASET, "date": DAY, "runId": None}


def test_opening_a_day_twice_keeps_the_first_record(db):
    s, reader, writer = db
    writer.add_client_error("put_item", "ConditionalCheckFailedException")
    reader.add_response("get_item", day_row("r1"))
    assert s.open_day(DATASET, DAY)["runId"] == "r1"


def test_parent_can_answer_late_on_the_day_itself(server, monkeypatch):
    reader, writer = server
    monkeypatch.setattr(api, "now", lambda: datetime(2026, 12, 21, 17, 0, tzinfo=timezone.utc))  # 22:30 IST
    reader.add_response("get_item", _account("PARENT", home="H1"))
    reader.add_response("get_item", day_row())
    writer.add_response("transact_write_items", {})
    reply = api.api(_event(api.PHONE, body=json.dumps({"blockedSlots": ["S01"]})), None)
    assert reply["statusCode"] == 200
    assert json.loads(reply["body"]) == {"blockedSlots": ["S01"], "confirmed": True, "editable": True}


def test_view_unseeded_date_does_not_write(server):
    reader, _ = server
    reader.add_response("get_item", _account("PARENT", home="H1"))
    reader.add_response("get_item", {})
    reader.add_response("get_item", {})
    reply = api.api(_event(api.GET), None)
    assert reply["statusCode"] == 200 and json.loads(reply["body"])["data"]["phone"]["editable"]


def test_invalid_or_ineligible_answer_does_not_open_day(server):
    reader, _ = server
    reader.add_response("get_item", _account("PARENT", home="H1"))
    assert api.api(_event(api.PHONE, "{}"), None)["statusCode"] == 400
    reader.add_response("get_item", _account("PARENT", home="H2"))
    assert api.api(_event(api.PHONE, '{"blockedSlots":[]}'), None)["statusCode"] == 403


@pytest.mark.parametrize("retry", [False, True])
def test_edit_failed_day_checks_pointer_against_retry(server, retry):
    reader, writer = server
    reader.add_response("get_item", _account("PARENT", home="H1"))
    reader.add_response("get_item", day_row("r1"))
    reader.add_response("get_item", {"Item": row(run_pk(DATASET, "r1"), "RUN", **dict(RUN, state="FAILED"))})
    check = only_new("H1")["TransactItems"][0]
    check["ConditionCheck"]["ExpressionAttributeValues"] = pack({":expected": "r1"})
    params = {"ClientRequestToken": ANY, "TransactItems": [check, {"Put": ANY}]}
    if retry:
        writer.add_client_error("transact_write_items", expected_params=params, **canceled())
        reader.add_response("get_item", day_row("r2"))
        reader.add_response("get_item", {"Item": row(run_pk(DATASET, "r2"), "RUN", **dict(RUN, runId="r2"))})
    else:
        writer.add_response("transact_write_items", {}, params)
    reply = api.api(_event(api.PHONE, '{"blockedSlots":[]}'), None)
    assert reply["statusCode"] == (409 if retry else 200)


def test_bad_demo_date_rejected_before_aws(db, monkeypatch):
    monkeypatch.setattr("sys.argv", ["demo.py", DATASET, "2026-02-30", "--stack", "test"])
    monkeypatch.setattr(demo.boto3, "client", lambda *_: pytest.fail("unexpected AWS call"))
    with pytest.raises(SystemExit, match="2"):
        demo.main()
    with pytest.raises(ValueError):
        db[0].open_day(DATASET, "2026-02-30")


@pytest.mark.parametrize("route", [api.GET, api.START])
@pytest.mark.parametrize("owner", [None, "crashed"])
def test_expiry_reopens_or_restarts_at_three_minutes(server, monkeypatch, route, owner):
    reader, writer = server
    monkeypatch.setattr(api, "now", lambda: datetime(2026, 12, 20, 14, 3, tzinfo=timezone.utc))
    sent = []
    monkeypatch.setattr(api, "invoke", lambda store, run: sent.append(run))
    reader.add_response("get_item", _account("COORDINATOR"))
    expired = dict(RUN, workerId=owner)
    failed = dict(expired, state="FAILED", failureReason="EXPIRED", finishedAt=RUN["expiresAt"])
    for attempt in (expired, failed):
        reader.add_response("get_item", day_row("r1"))
        reader.add_response("get_item", {"Item": row(run_pk(DATASET, "r1"), "RUN", **attempt)})
    writer.add_response("update_item", {})
    if route == api.START:
        writer.add_response("transact_write_items", {})
    else:
        reader.add_response("query", {"Items": []})
    response = api.api(_event(route), None)
    if route == api.START:
        assert response["statusCode"] == 202 and sent[0]["runId"] != "r1"
        assert sent[0]["expiresAt"] == "2026-12-20T14:06:00.000Z"
    else:
        body = json.loads(response["body"])
        assert body["phase"] == "OPEN" and body["runStatus"]["failureReason"] == "EXPIRED"
        assert not sent
