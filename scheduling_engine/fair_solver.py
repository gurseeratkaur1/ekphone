"""Five sequential objectives for the specialist school, scoring revision squared_v1."""

import os
from collections import defaultdict
from time import monotonic
from typing import Annotated, Literal

from ortools.sat.python import cp_model as cp
from pydantic import Field, StrictInt, field_validator

from .daily import DailyInputs
from .common import Count, Record
from .specialist import AccessFailure, AccessModel, Schedule
from .subject_history import HistoryDay, counts_for_day, summarize


class Policy(Record):
    policy_id: Literal["specialist"]
    version: Literal[1]
    access_loss_bps: Annotated[StrictInt, Field(ge=0, le=10_000)]
    scoring_revision: Literal["squared_v1"]
    seed: Literal[1]
    max_consecutive: Literal[2]

    @field_validator("version", "seed", "max_consecutive", mode="before")
    @classmethod
    def strict_policy_integer(cls, value):
        if type(value) is not int:
            raise ValueError("policy settings must be integers")
        return value


class Stage(Record):
    name: Literal["ACCESS", "FAIRNESS", "SUBJECT", "RECOVER", "MOVES"]
    solver_status: Literal["OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "MODEL_INVALID"]
    optimum: Count | None
    elapsed_ms: Count


class FairResult(Schedule):
    stages: tuple[Stage, ...]
    max_accessible: Count
    min_accessible: Count
    fairness_penalty: Count
    subject_penalty: Count
    scoring_revision: str


class StageFailure(RuntimeError):
    """No partial timetable is returned when a stage fails."""

    def __init__(self, phase, status, detail, stages=()):
        self.phase, self.status = phase, status
        self.stages = tuple(stages)
        super().__init__(f"{phase} {status}: {detail}")


def access_floor(required: int, maximum: int, policy: Policy) -> int:
    return max(0, maximum - required * policy.access_loss_bps // 10_000)


def _square_cost(old, new, divisor=1):
    # Increment over the previous dates. Nonnegative and rounded half up.
    change = (old + new) ** 2 - old ** 2
    return (100 * change + divisor // 2) // divisor


def _cost_terms(model, loss, limit, old, divisor, label):
    """Convex cost as the maximum of its segments: exact at integer losses, with a tight LP bound."""
    points = [_square_cost(old, k, divisor) for k in range(limit + 1)]
    steps = [b - a for a, b in zip(points, points[1:])]
    if steps != sorted(steps):
        raise ValueError("squared_v1 cost must be convex")
    cost = model.new_int_var(0, points[-1], label)
    # Later stages can change the losses even when the fairness score is locked.
    if steps:
        model.add_max_equality(cost, [points[k] + step * (loss - k)
                                      for k, step in enumerate(steps, 1)])
    return cost


def _penalties(problem, prior):
    model = problem.model
    watches = defaultdict(list)
    for (home, lid, _), var in problem.selected.items():
        watches[home, lid].append(var)
    losses = defaultdict(list)
    subjects = []
    for task in problem.tasks:
        for phone in sorted(problem.day.phones, key=lambda p: p.household_id):
            home = phone.household_id
            members = problem.members.get((home, task.section_id))
            if not members:
                continue
            # Both CLASH and BLOCKED mean no offer today. Changing the type
            # of loss cannot improve the fairness or subject objective.
            missed = model.new_bool_var(f"miss:{home}:{task.lesson_id}")
            model.add(missed + sum(watches[home, task.lesson_id]) == 1)
            for child in members:
                losses[child].append(missed)
                subjects.append((2 * prior[child].clashes[task.subject] + 1) * missed)

    fairness = []
    groups = defaultdict(list)
    for pupil in sorted(problem.day.pupils, key=lambda p: p.child_id):
        cid = pupil.child_id
        groups[pupil.household_id].append(cid)
        fairness.append(_cost_terms(model, sum(losses[cid]), len(losses[cid]),
                                    prior[cid].lost, 1, f"pupil:{cid}"))
    for home, children in sorted(groups.items()):
        total = sum(len(losses[c]) for c in children)
        lost = total - problem.home_credits.get(home, 0)
        model.add(lost == sum(v for c in children for v in losses[c]))
        fairness.append(_cost_terms(model, lost, total, sum(prior[c].lost for c in children),
                                    len(children), f"home:{home}"))
    return sum(fairness), sum(subjects)


def _recount(day, plan, prior):
    counts = counts_for_day(day, plan.outcomes)
    penalty = subject = 0
    homes = defaultdict(list)
    for child, row in counts.items():
        missed = row.required - row.suggested
        penalty += _square_cost(prior[child].lost, missed)
        homes[row.household_id].append((prior[child].lost, missed))
        for name, outcome in row.outcomes.items():
            if outcome in ("BLOCKED", "CLASH"):
                subject += 2 * prior[child].clashes[name] + 1
    for rows in homes.values():
        penalty += _square_cost(sum(old for old, _ in rows), sum(new for _, new in rows), len(rows))
    return penalty, subject


def solve_fair(day: DailyInputs, *, history: tuple[HistoryDay, ...], policy: Policy,
               budget_ms: int = 120_000) -> FairResult:
    """Run all five objectives within one deadline. Only ACCESS may relax to a floor.

    Each stage is proven OPTIMAL when its time slice allows, else it reports FEASIBLE with its best value."""
    if not isinstance(policy, Policy) or type(budget_ms) is not int or not 0 <= budget_ms <= 120_000:
        raise StageFailure("ACCESS", "INVALID", "expected a supported policy and a valid time budget")
    deadline = monotonic() + budget_ms / 1000
    try:
        problem = AccessModel(day)
        prior = summarize(day, tuple(history))
    except (ValueError, AccessFailure) as exc:
        raise StageFailure("ACCESS", "INVALID", str(exc)) from exc
    model = problem.model
    solver = cp.CpSolver()
    # One search thread per CPU the machine (or Lambda's memory setting) provides.
    solver.parameters.num_workers = os.cpu_count() or 1
    solver.parameters.random_seed = policy.seed
    # Presolve breaks the complete warm-start hint and costs seconds at 1,000 pupils.
    solver.parameters.cp_model_presolve = False
    # Full linear relaxation proves the convex fairness bound in seconds instead of minutes.
    solver.parameters.linearization_level = 2
    stages = []

    solution = []
    # Share of the remaining budget per stage. A stage proven early leaves its time to the rest.
    weights = {"ACCESS": 4, "FAIRNESS": 3, "SUBJECT": 1, "RECOVER": 1, "MOVES": 1}

    def run(name, expression, maximize=False):
        nonlocal solution
        if maximize:
            model.maximize(expression)
        else:
            model.minimize(expression)
        start = monotonic()
        if start >= deadline:
            raise StageFailure(name, "TIMEOUT", "shared deadline expired", stages)
        left = sum(w for stage, w in weights.items() if stage not in {s.name for s in stages})
        stage_end = start + (deadline - start) * weights[name] / left
        # Start from the previous stage's full solution, or complete its timetable (the
        # reference one for ACCESS) when this stage added variables.
        if len(solution) == len(model.proto.variables):
            problem.hint(solution)
        else:
            problem.warm_start(solver, stage_end - start, solution)
        solver.parameters.max_time_in_seconds = max(0.0, stage_end - monotonic())
        status = solver.solve(model)
        end = monotonic()
        # Keep the best solution if this stage has not proven optimality.
        found = status in (cp.OPTIMAL, cp.FEASIBLE)
        optimum = solver.value(expression) if found else None
        stages.append(Stage(name=name, solverStatus=status.name, optimum=optimum,
                            elapsedMs=round((end - start) * 1000)))
        if status == cp.MODEL_INVALID:
            raise StageFailure(name, "INVALID", "invalid solver model", stages)
        if status == cp.INFEASIBLE:
            code = "INFEASIBLE" if name == "ACCESS" else "INVALID"
            raise StageFailure(name, code, "no feasible solution for this stage", stages)
        # Multi-threaded CP-SAT can stop a little after its time limit. The worker keeps
        # 60 s (RESERVE_MS) after the budget, so a few seconds over is safe.
        if end > deadline + 5 or not found:
            raise StageFailure(name, "TIMEOUT", "shared deadline expired", stages)
        solution = list(solver.response_proto.solution)
        return optimum

    maximum = run("ACCESS", problem.access, maximize=True)
    floor = access_floor(len(day.required_pairs), maximum, policy)
    model.add(problem.access >= floor)
    model.add(problem.access <= maximum)
    fairness, subject = _penalties(problem, prior)
    best_fairness = run("FAIRNESS", fairness)
    model.add(fairness == best_fairness)
    best_subject = run("SUBJECT", subject)
    model.add(subject == best_subject)
    recovered = run("RECOVER", problem.access, maximize=True)
    model.add(problem.access == recovered)
    moves = run("MOVES", problem.moves)
    try:
        plan = problem.extract(solver)
    except AccessFailure as exc:
        raise StageFailure("MOVES", "INVALID", str(exc), stages) from exc
    if (plan.accessible != recovered or plan.moved_lessons != moves
            or _recount(day, plan, prior) != (best_fairness, best_subject)):
        raise StageFailure("MOVES", "INVALID", "recount disagrees with stage optima", stages)
    return FairResult(**plan.model_dump(by_alias=True), stages=tuple(stages),
                      maxAccessible=maximum, minAccessible=floor, fairnessPenalty=best_fairness,
                      subjectPenalty=best_subject, scoringRevision=policy.scoring_revision)
