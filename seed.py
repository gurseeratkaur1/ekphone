"""Explicit, additive AWS setup. Never overwrite a fixture, account or Day."""
import argparse
import json
from getpass import getpass
from pathlib import Path

import boto3

from backend.domain import require, valid_date
from backend.store import Store, item
from fixtures import IDS, build


def load(path):
    return json.loads(Path(path).read_text())


def config_rows(school):
    rows = {"SETTINGS": school["SETTINGS"]}
    for kind, key in IDS.items():
        for row in school[kind]:
            rows[kind + "#" + row[key]] = row
    return rows


def create_missing(store, pk, rows, existing):
    actions = []
    largest = 0
    for sk, row in rows.items():
        if sk in existing:
            continue
        data, size = item(pk, sk, row)
        largest = max(largest, size)
        actions.append({"Put": {"TableName": store.table, "Item": data,
                                "ConditionExpression": "attribute_not_exists(PK)"}})
    for start in range(0, len(actions), 100):
        store.transact(actions[start:start + 100])
    return len(actions), largest


def accounts(config, school):
    homes = {r["householdId"] for r in school["HOUSEHOLD"]}
    teachers = {r["teacherId"] for r in school["TEACHER"]}
    seen = set()
    for user in config.get("accounts", []):
        role = user["role"]
        home, teacher = user.get("householdId"), user.get("teacherId")
        require((role == "PARENT" and home in homes and teacher is None)
                or (role == "TEACHER" and teacher in teachers and home is None)
                or (role == "COORDINATOR" and home is None and teacher is None))
        identity = user["username"]
        require(isinstance(identity, str) and identity not in seen)
        seen.add(identity)
        yield user, dict(role=role, datasetId=config["datasetId"], householdId=home, teacherId=teacher)


def provision(client, pool, username):
    args = dict(UserPoolId=pool, Username=username)
    try:
        user = client.admin_get_user(**args)
    except client.exceptions.UserNotFoundException:
        client.admin_create_user(**args, MessageAction="SUPPRESS")
        user = client.admin_get_user(**args)
    if user["UserStatus"] == "FORCE_CHANGE_PASSWORD":
        password = getpass("Set a permanent password for " + username + ": ")
        client.admin_set_user_password(**args, Password=password, Permanent=True)
    return next(a["Value"] for a in user["UserAttributes"] if a["Name"] == "sub")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    parser.add_argument("--stack", required=True)
    parser.add_argument("--apply", required=True, action="store_true",
                        help="Create missing records and configured Cognito users in AWS")
    args = parser.parse_args()
    config = load(args.config)
    if not config.get("joinHost") or config["joinHost"].endswith(".invalid"):
        raise SystemExit("Set joinHost to the school's meeting hostname before seeding.")
    if config["fixture"] == "small" and not config.get("demoInput"):
        raise SystemExit("Set demoInput to the solver team's small SolveInput v1 JSON file.")
    demo = load(config["demoInput"]) if config["fixture"] == "small" else None
    school = build(config, demo)
    users = list(accounts(config, school))
    dataset = config["datasetId"]
    dates = config["schoolDates"]
    require(dates and all(map(valid_date, dates)) and len(set(dates)) == len(dates))

    stack = boto3.client("cloudformation").describe_stacks(StackName=args.stack)["Stacks"][0]
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
    store = Store(outputs["TableName"])
    pk = "CONFIG#" + dataset
    rows = config_rows(school)
    existing = dict(store.query(pk))
    if any(rows.get(key) != value for key, value in existing.items()):
        raise SystemExit("Fixture differs. Choose a new datasetId.")
    count, largest = create_missing(store, pk, rows, existing)
    print(f"Created {count} school records, largest new item {largest} bytes")
    calendar = "DAYS#" + dataset
    days = {d: dict(datasetId=dataset, date=d, runId=None) for d in dates}
    added, _ = create_missing(store, calendar, days, dict(store.query(calendar)))
    print(f"Created {added} school dates")
    cognito = boto3.client("cognito-idp")
    for source, account in users:
        sub = provision(cognito, outputs["UserPoolId"], source["username"])
        account["subject"] = sub
        pk = "ACCOUNT#" + sub
        existing = store.get(pk, "ACCESS")
        if existing is None:
            create_missing(store, pk, {"ACCESS": account}, {})
        elif existing != account:
            raise SystemExit("Existing account has a different mapping. Use a distinct username.")
    print(f"Configured {len(users)} accounts")


if __name__ == "__main__":
    main()
