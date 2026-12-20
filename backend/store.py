"""One DynamoDB table. All reads are strongly consistent."""
import os
import time
from uuid import uuid4

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .domain import encode, instant, normalize_numbers, now, require, valid_date, valid_id

SER = TypeSerializer()
DES = TypeDeserializer()
STORAGE_ERRORS = (ClientError, BotoCoreError)
TARGET = 350 * 1024


def pack(row):
    return {k: SER.serialize(v) for k, v in row.items()}


def unpack(item):
    return normalize_numbers({k: DES.deserialize(v) for k, v in item.items()})


def item(pk, sk, row):
    data = pack({"PK": pk, "SK": sk, **row})
    # The typed JSON representation includes key names and wire overhead.
    size = len(encode(data).encode())
    require(size < TARGET)
    return data, size


def run_pk(dataset, run_id):
    return f"RUN#{dataset}#{run_id}"


# School configuration is immutable per dataset ID across warm invocations.
_CONFIG = {}


class Conflict(Exception):
    pass


class PublicationUnknown(Exception):
    pass


class Store:
    def __init__(self, table=None):
        self.table = table or os.environ["TABLE_NAME"]
        # Reads use default retries. Writes never replay with a stale school-clock window or deadline.
        self.reader = boto3.client("dynamodb", config=Config(connect_timeout=2, read_timeout=5))
        self.db = boto3.client("dynamodb", config=Config(
            connect_timeout=2, read_timeout=5, retries={"total_max_attempts": 1}))

    def key(self, pk, sk):
        return {"TableName": self.table, "Key": pack({"PK": pk, "SK": sk})}

    def get(self, pk, sk):
        raw = self.reader.get_item(**self.key(pk, sk), ConsistentRead=True).get("Item")
        if raw is None:
            return None
        row = unpack(raw)
        del row["PK"], row["SK"]
        return row

    def query(self, pk, prefix=None, before=None):
        values = {":pk": pk}
        condition = "PK = :pk"
        if prefix:
            condition += " AND begins_with(SK, :prefix)"
            values[":prefix"] = prefix
        if before:
            condition += " AND SK < :date"
            values[":date"] = before
        args = dict(TableName=self.table, KeyConditionExpression=condition,
                    ExpressionAttributeValues=pack(values), ConsistentRead=True,
                    ScanIndexForward=before is None)
        while True:
            page = self.reader.query(**args)
            for raw in page["Items"]:
                row = unpack(raw)
                del row["PK"]
                yield row.pop("SK"), row
            if not page.get("LastEvaluatedKey"):
                return
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def config(self, dataset):
        if dataset not in _CONFIG:
            _CONFIG[dataset] = self._config(dataset)
        return _CONFIG[dataset]

    def _config(self, dataset):
        school = {"SECTION": [], "HOUSEHOLD": [], "CHILD": [], "TEACHER": [], "LESSON": []}
        for sk, row in self.query(f"CONFIG#{dataset}"):
            if sk == "SETTINGS":
                require(row["datasetId"] == dataset)
                school[sk] = row
            else:
                kind, identifier = sk.split("#", 1)
                require(valid_id(identifier) and identifier == row[kind.lower() + "Id"])
                school[kind].append(row)
        require("SETTINGS" in school and school["LESSON"] and school["TEACHER"])
        return school

    def inputs(self, dataset, day):
        phones, marks = {}, {}
        for sk, row in self.query(f"INPUT#{dataset}#{day}"):
            if sk.startswith("PHONE#"):
                require(sk == "PHONE#" + row["householdId"])
                phones[row["householdId"]] = row["blockedSlots"]
            else:
                require(sk == "MARK#" + row["teacherId"] and row["mark"] in ("PRESENT", "ABSENT"))
                marks[row["teacherId"]] = row["mark"]
        return phones, marks

    def day(self, dataset, day):
        row = self.get(f"DAYS#{dataset}", day)
        if row is not None:
            require(row["datasetId"] == dataset and row["date"] == day)
        return row

    def open_day(self, dataset, day):
        require(valid_id(dataset) and valid_date(day))
        row = dict(datasetId=dataset, date=day, runId=None)
        try:
            self.db.put_item(TableName=self.table, Item=item(f"DAYS#{dataset}", day, row)[0],
                             ConditionExpression="attribute_not_exists(PK)")
        except self.db.exceptions.ConditionalCheckFailedException:
            return self.day(dataset, day)  # A concurrent request opened it first.
        return row

    def run(self, dataset, day, run_id):
        require(valid_id(run_id))
        row = self.get(run_pk(dataset, run_id), "RUN")
        require(row and row["datasetId"] == dataset and row["date"] == day
                and row["runId"] == run_id and row["state"] in ("RUNNING", "FAILED", "PUBLISHED"))
        return row

    def prior(self, dataset, day):
        refs = []
        for previous, row in self.query(f"DAYS#{dataset}", before=day):
            require(valid_date(previous) and row["date"] == previous and row["datasetId"] == dataset)
            if row["runId"] is None:
                continue
            run = self.run(dataset, previous, row["runId"])
            if run["state"] == "PUBLISHED":
                refs.append({"date": previous, "runId": run["runId"]})
                if len(refs) == 4:
                    break
        return refs

    def results(self, dataset, run_id):
        for sk, row in self.query(run_pk(dataset, run_id), "HOUSEHOLD#"):
            require(sk == "HOUSEHOLD#" + row["householdId"] and row["runId"] == run_id)
            yield row

    def transact(self, actions):
        try:
            self.db.transact_write_items(TransactItems=actions, ClientRequestToken=str(uuid4()))
        except ClientError as exc:
            if exc.response["Error"]["Code"] in ("TransactionCanceledException", "TransactionConflictException"):
                raise Conflict from exc
            raise

    def save(self, dataset, day, sk, row, only_new=False, *, failed_run=None):
        put = {"TableName": self.table, "Item": item(f"INPUT#{dataset}#{day}", sk, row)[0]}
        if only_new:
            put["ConditionExpression"] = "attribute_not_exists(PK)"
        self.transact([
            {"ConditionCheck": {
                **self.key(f"DAYS#{dataset}", day),
                "ConditionExpression": "attribute_exists(PK) AND runId = :expected",
                "ExpressionAttributeValues": pack({":expected": failed_run})}},
            {"Put": put},
        ])

    def start(self, run, previous):
        dataset, run_id = run["datasetId"], run["runId"]
        actions = [
            {"Put": {"TableName": self.table, "Item": item(run_pk(dataset, run_id), "RUN", run)[0],
                     "ConditionExpression": "attribute_not_exists(PK)"}},
            {"Update": {**self.key(f"DAYS#{dataset}", run["date"]),
                        "ConditionExpression": "attribute_exists(PK) AND runId = :old",
                        "UpdateExpression": "SET runId = :new",
                        "ExpressionAttributeValues": pack({":old": previous, ":new": run_id})}},
        ]
        if previous is not None:
            actions.append({"ConditionCheck": {
                **self.key(run_pk(dataset, previous), "RUN"),
                "ConditionExpression": "#state = :failed",
                "ExpressionAttributeNames": {"#state": "state"},
                "ExpressionAttributeValues": pack({":failed": "FAILED"})}})
        self.transact(actions)

    def update(self, run, condition, values, changes):
        names = {"#state": "state"}
        params = {":running": "RUNNING", **values}
        parts = []
        for field, value in changes.items():
            names["#" + field] = field
            params[":" + field] = value
            parts.append(f"#{field} = :{field}")
        try:
            self.db.update_item(
                **self.key(run_pk(run["datasetId"], run["runId"]), "RUN"),
                ConditionExpression="#state = :running AND " + condition,
                UpdateExpression="SET " + ", ".join(parts),
                ExpressionAttributeNames=names, ExpressionAttributeValues=pack(params))
            return True
        except self.db.exceptions.ConditionalCheckFailedException:
            return False

    def expire(self, run, stamp):
        return self.update(run, "expiresAt <= :now", {":now": stamp},
                           dict(state="FAILED", failureReason="EXPIRED", finishedAt=stamp))

    def claim(self, run, worker):
        return self.update(run, "workerId = :empty AND expiresAt > :now",
                           {":empty": None, ":now": instant(now())}, {"workerId": worker})

    def fail(self, run, worker, reason):
        stamp = instant(now())
        if stamp >= run["expiresAt"]:
            return self.expire(run, stamp)
        return self.update(run, "workerId = :owner AND expiresAt > :now",
                           {":owner": worker, ":now": stamp},
                           dict(state="FAILED", finishedAt=stamp, failureReason=reason))

    def stage(self, run, expected, remaining):
        pk = run_pk(run["datasetId"], run["runId"])
        writes, largest = [], 0
        for home, row in expected.items():
            data, size = item(pk, "HOUSEHOLD#" + home, row)
            largest = max(largest, size)
            writes.append({"PutRequest": {"Item": data}})
        for start in range(0, len(writes), 25):
            pending = writes[start:start + 25]
            delay = 0.05
            while pending:
                if remaining() <= 0:
                    raise TimeoutError
                reply = self.db.batch_write_item(RequestItems={self.table: pending})
                pending = reply.get("UnprocessedItems", {}).get(self.table, [])
                if pending:
                    time.sleep(min(delay, max(0, remaining())))
                    delay = min(delay * 2, 1)
        unseen = set(expected)
        for row in self.results(run["datasetId"], run["runId"]):
            home = row["householdId"]
            require(home in unseen and row == expected[home])
            unseen.remove(home)
        require(not unseen)
        return largest

    def publish(self, run, worker, placements, totals):
        stamp = instant(now())
        if stamp >= run["expiresAt"]:
            self.expire(run, stamp)
            return False
        changes = dict(state="PUBLISHED", placements=placements, totals=totals, finishedAt=stamp)
        try:
            if self.update(run, "workerId = :owner AND expiresAt > :now",
                           {":owner": worker, ":now": stamp}, changes):
                return True
        except STORAGE_ERRORS:
            pass
        try:
            current = self.run(run["datasetId"], run["date"], run["runId"])
        except STORAGE_ERRORS as exc:
            raise PublicationUnknown from exc
        if current["state"] == "RUNNING":
            raise RuntimeError("Publication unconfirmed")
        return current["state"] == "PUBLISHED"
