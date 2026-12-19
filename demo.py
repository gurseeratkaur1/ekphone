"""Demo only: give every household that has not answered random busy times for one school date.

python3 demo.py D1 2026-12-21 --stack ekphone
"""
import argparse
import random

import boto3

from backend.domain import SLOTS, instant, now
from backend.store import Store


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset")
    parser.add_argument("date")
    parser.add_argument("--stack", required=True)
    args = parser.parse_args()
    outputs = boto3.client("cloudformation").describe_stacks(StackName=args.stack)["Stacks"][0]["Outputs"]
    table = next(o["OutputValue"] for o in outputs if o["OutputKey"] == "TableName")
    store = Store(table)
    day = store.day(args.dataset, args.date)
    if day is None or day["runId"] is not None:
        raise SystemExit("Not a school date, or a plan was already started: inputs are frozen.")
    pk = f"INPUT#{args.dataset}#{args.date}"
    answered = {sk for sk, _ in store.query(pk)}
    homes = [row["householdId"] for _, row in store.query("CONFIG#" + args.dataset, "HOUSEHOLD#")
             if "PHONE#" + row["householdId"] not in answered]
    stamp = instant(now())
    # batch_writer resends unprocessed and throttled items itself.
    with boto3.resource("dynamodb").Table(table).batch_writer() as batch:
        for home in homes:
            busy = sorted(random.sample(SLOTS, random.randint(0, 4)))
            batch.put_item(Item={"PK": pk, "SK": "PHONE#" + home, "householdId": home,
                                 "blockedSlots": busy, "updatedAt": stamp})
    print(f"Filled {len(homes)} households; {len(answered)} inputs already there were kept.")


if __name__ == "__main__":
    main()
