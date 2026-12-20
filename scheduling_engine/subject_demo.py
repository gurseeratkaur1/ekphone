"""Run the specialist solver with the same roster and different published histories."""

import argparse
import json
from pathlib import Path

from .access_demo import all_present
from .daily_demo import example
from .fair_solver import DEMO_POLICY, StageFailure, solve_fair
from .subject_history import HistoryDay, counts_for_day, summarize


def demo_history() -> tuple[HistoryDay, ...]:
    path = Path(__file__).parent / "fixtures" / "subject_history.json"
    return tuple(HistoryDay.model_validate(row) for row in json.loads(path.read_bytes()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--daily", action="store_true", help="include the Maths teacher’s absence")
    parser.add_argument("--json", action="store_true", help="print the result with history")
    args = parser.parse_args()
    day = example() if args.daily else all_present()
    history = demo_history()
    try:
        result = solve_fair(day, history=history, policy=DEMO_POLICY)
        if args.json:
            print(result.model_dump_json(by_alias=True, indent=2))
            return
        fresh = solve_fair(day, history=(), policy=DEMO_POLICY)
    except StageFailure as exc:
        parser.error(str(exc))
    print("Local specialist demo | access loss allowed: 0")
    print(f"Maximum {result.max_accessible}/{result.required} | Final {result.accessible}/{result.required}"
          f" | Lessons moved {result.moved_lessons}")
    for stage in result.stages:
        print(f"{stage.name:10} {stage.solver_status}  {stage.optimum:5}  {stage.elapsed_ms:5} ms")
    print("Historical clashes by child and subject")
    for child, totals in summarize(day, history).items():
        missed = {s: n for s, n in totals.clashes.items() if n}
        if missed:
            print(child, missed)
    for label, plan in (("Without history", fresh), ("With history", result)):
        print(label)
        counts = counts_for_day(day, plan.outcomes)
        for child, record in counts.items():
            for subject, outcome in record.outcomes.items():
                if outcome in ("CLASH", "BLOCKED"):
                    print(f"  {child}: {subject} ({outcome})")


if __name__ == "__main__":
    main()
