"""Demo only: give every household that has not answered random busy times for one school date.

python3 demo.py D1 2026-12-21 --stack ekphone

Each write shares the day record with real saves and plan starts, so the fill is paced
and retries on contention. Run it before real families start using the day.
"""
import argparse
import random
import time

import boto3

from backend.domain import SLOTS, instant, now, valid_date, valid_id
from backend.store import STORAGE_ERRORS, Conflict, Store

PACE = 0.05     # seconds between households: leaves room for real saves on the day record
ATTEMPTS = 4    # per household, with doubling backoff


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset")
    parser.add_argument("date")
    parser.add_argument("--stack", required=True)
    args = parser.parse_args()
    if not valid_id(args.dataset) or not valid_date(args.date):
        parser.error("Expected a valid dataset ID and a real date in YYYY-MM-DD format.")
    outputs = boto3.client("cloudformation").describe_stacks(StackName=args.stack)["Stacks"][0]["Outputs"]
    table = next(o["OutputValue"] for o in outputs if o["OutputKey"] == "TableName")
    store = Store(table)
    day = store.day(args.dataset, args.date) or store.open_day(args.dataset, args.date)
    if day["runId"] is not None:
        raise SystemExit("A plan was already started: inputs are frozen.")
    pk = f"INPUT#{args.dataset}#{args.date}"
    answered = {sk for sk, _ in store.query(pk, "PHONE#")}  # family answers only
    homes = [row["householdId"] for _, row in store.query("CONFIG#" + args.dataset, "HOUSEHOLD#")
             if "PHONE#" + row["householdId"] not in answered]
    stamp = instant(now())
    print(fill(store, args.dataset, args.date, homes, stamp, len(answered)))


def fill(store, dataset, date, homes, stamp, kept=0):
    """Each write checks that the day is still unlocked and the household has not answered.

    A conflict is not proof of an answer: throttling and colliding transactions cancel too.
    So after a conflict, read the answer back and retry the write if it is still missing.
    """
    filled = skipped = 0
    for home in homes:
        busy = sorted(random.sample(SLOTS, random.randint(0, 4)))
        row = {"householdId": home, "blockedSlots": busy, "updatedAt": stamp}
        for attempt in range(ATTEMPTS):
            try:
                store.save(dataset, date, "PHONE#" + home, row, only_new=True)
                filled += 1
                break
            except Conflict:
                if store.day(dataset, date)["runId"] is not None:
                    return f"Planning started after {filled} households: inputs are frozen, stopped."
                if store.get(f"INPUT#{dataset}#{date}", "PHONE#" + home) is not None:
                    skipped += 1  # The family answered during the fill; keep their answer.
                    break
            except STORAGE_ERRORS:
                pass  # Throttled or a transient DynamoDB error: back off and retry.
            time.sleep(0.2 * 2 ** attempt)
        else:
            return (f"Stopped at {home}: DynamoDB kept failing. "
                    f"Filled {filled} households; kept {kept + skipped} existing answers.")
        time.sleep(PACE)
    return f"Filled {filled} households; kept {kept + skipped} existing answers."


if __name__ == "__main__":
    main()
