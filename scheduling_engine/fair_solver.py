"""Five sequential objectives for the specialist school, scoring revision squared_v1."""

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
    workers: Literal[1]
    max_consecutive: Literal[2]
    max_span_minutes: Literal[360]

    @field_validator("version", "seed", "workers", "max_consecutive", "max_span_minutes", mode="before")
    @classmethod
    def strict_policy_integer(cls, value):
        if type(value) is not int:
            raise ValueError("policy settings must be integers")
        return value


DEMO_POLICY = Policy(policyId="specialist", version=1, accessLossBps=0,
                     scoringRevision="squared_v1", seed=1, workers=1,
                     maxConsecutive=2, maxSpanMinutes=360)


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
    """No partial timetable is returned if any objective lacks a proof."""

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
    """Linearize the incremental cost of losing the first, second, ... lesson."""
    terms = []
    for k in range(1, limit + 1):
        reached = model.new_bool_var(f"{label}:at_least:{k}")
        model.add(loss >= k).only_enforce_if(reached)
        model.add(loss < k).only_enforce_if(~reached)
        terms.append((_square_cost(old, k, divisor) - _square_cost(old, k - 1, divisor)) * reached)
    return sum(terms)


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
               budget_ms: int = 15_000) -> FairResult:
    """Run all five objectives within one deadline. Only ACCESS may relax to a floor."""
    if not isinstance(policy, Policy) or type(budget_ms) is not int or not 0 <= budget_ms <= 15_000:
        raise StageFailure("ACCESS", "INVALID", "expected a supported policy and a valid time budget")
    deadline = monotonic() + budget_ms / 1000
    try:
        problem = AccessModel(day)
        prior = summarize(day, tuple(history))
    except (ValueError, AccessFailure) as exc:
        raise StageFailure("ACCESS", "INVALID", str(exc)) from exc
    model = problem.model
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = policy.workers
    solver.parameters.random_seed = policy.seed
    stages = []

    def run(name, expression, maximize=False):
        if maximize:
            model.maximize(expression)
        else:
            model.minimize(expression)
        start = monotonic()
        if start >= deadline:
            raise StageFailure(name, "TIMEOUT", "shared deadline expired", stages)
        solver.parameters.max_time_in_seconds = deadline - start
        status = solver.solve(model)
        end = monotonic()
        optimum = solver.value(expression) if status == cp.OPTIMAL else None
        stages.append(Stage(name=name, solverStatus=status.name, optimum=optimum,
                            elapsedMs=round((end - start) * 1000)))
        if status == cp.MODEL_INVALID:
            raise StageFailure(name, "INVALID", "invalid solver model", stages)
        if status == cp.INFEASIBLE:
            code = "INFEASIBLE" if name == "ACCESS" else "INVALID"
            raise StageFailure(name, code, "no feasible solution for this stage", stages)
        if end > deadline or (status != cp.OPTIMAL and deadline - end < 0.001):
            raise StageFailure(name, "TIMEOUT", "shared deadline expired", stages)
        if status != cp.OPTIMAL:
            raise StageFailure(name, "INCOMPLETE", f"no proof of optimality ({status.name})", stages)
        if name != "MOVES":
            model.clear_hints()
            for variables in (problem.x, problem.selected):
                for var in variables.values():
                    model.add_hint(var, solver.value(var))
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
