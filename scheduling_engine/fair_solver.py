"""Five sequential objectives for the specialist school, scoring revision squared_v1."""

from collections import Counter, defaultdict
import logging
from time import monotonic
from typing import Annotated, Literal

from ortools.sat.python import cp_model as cp
from pydantic import Field, StrictInt, field_validator

from . import free_day
from .daily import DailyInputs
from .common import Count, Record
from .specialist import AccessFailure, AccessModel, Schedule
from .subject_history import HistoryDay, counts_for_day, summarize

log = logging.getLogger(__name__)


class Policy(Record):
    policy_id: Literal["specialist"]
    version: Literal[1]
    access_loss_bps: Annotated[StrictInt, Field(ge=0, le=10_000)]
    scoring_revision: Literal["squared_v1"]
    seed: Literal[1]
    workers: Annotated[StrictInt, Field(ge=1, le=6)]
    max_consecutive: Literal[2]
    max_span_minutes: Literal[480]

    @field_validator("version", "seed", "workers", "max_consecutive", "max_span_minutes", mode="before")
    @classmethod
    def strict_policy_integer(cls, value):
        if type(value) is not int:
            raise ValueError("policy settings must be integers")
        return value


DEMO_POLICY = Policy(policyId="specialist", version=1, accessLossBps=0,
                     scoringRevision="squared_v1", seed=1, workers=1,
                     maxConsecutive=2, maxSpanMinutes=480)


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
    """No timetable is returned without a complete feasible assignment."""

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


def _complete_hint(problem, deadline):
    """Verify the ACCESS timetable on the full model before optimizing losses."""
    if monotonic() >= deadline:
        return None
    check = cp.CpSolver()
    check.parameters.num_search_workers = 1
    check.parameters.fix_variables_to_their_hinted_value = True
    check.parameters.max_time_in_seconds = max(0.001, deadline - monotonic())
    if check.solve(problem.model) not in (cp.OPTIMAL, cp.FEASIBLE):
        return None
    problem.model.clear_hints()
    for i, value in enumerate(check.response_proto.solution):
        problem.model.add_hint(problem.model.get_int_var_from_proto_index(i), value)
    return check


def solve_fair(day: DailyInputs, *, history: tuple[HistoryDay, ...], policy: Policy,
               budget_ms: int = 60_000) -> FairResult:
    """Run all five objectives within one deadline. Only ACCESS may relax to a floor."""
    if not isinstance(policy, Policy) or type(budget_ms) is not int or budget_ms < 0:
        raise StageFailure("ACCESS", "INVALID", "expected a supported policy and a valid time budget")
    started = monotonic()
    overall = started + min(budget_ms, 120_000) / 1000
    try:
        problem = AccessModel(day, placement_only=True,
                              workers=policy.workers, hint_until=started + min(15, budget_ms * 0.00025)
                              if len(day.lessons) >= 40 else 0)
        prior = summarize(day, tuple(history))
    except (ValueError, AccessFailure) as exc:
        raise StageFailure("ACCESS", "INVALID", str(exc)) from exc
    model = problem.model
    # Allow time for worker shutdown and final validation.
    shared_deadline = overall - min(3.0, budget_ms / 20000)
    stages = []
    stage_started = started
    witness = None
    solver = None

    def run(name, expression, maximize=False, *, seed=None):
        nonlocal stage_started, solver
        if maximize:
            model.maximize(expression)
        else:
            model.minimize(expression)
        start = monotonic()
        best = seed
        bound = None
        status = cp.UNKNOWN
        search = cp.CpSolver()
        search.parameters.num_search_workers = policy.workers
        search.parameters.random_seed = policy.seed
        if name == "FAIRNESS" and witness is not None:
            from .section_solver import optimize
            status, best, bound, cuts = optimize(
                problem, fairness, maximum, floor, witness, policy.workers, deadline, bound_until)
            log.info("Teacher conflict cuts=%d", cuts)
            if status == cp.OPTIMAL and monotonic() < deadline:
                model.add(fairness >= bound)
                model.clear_hints()
                for i in range(len(model.proto.variables)):
                    var = model.get_int_var_from_proto_index(i)
                    model.add_hint(var, best.value(var))
                search.parameters.max_time_in_seconds = max(0.001, deadline-monotonic())
                status = search.solve(model)
                if status == cp.OPTIMAL:
                    best = search
            elif status == cp.OPTIMAL:
                status = cp.UNKNOWN
        elif start < deadline:
            search.parameters.max_time_in_seconds = deadline - start
            status = search.solve(model)
            if status in (cp.OPTIMAL, cp.FEASIBLE):
                # Never read a previous stage's response as this stage's solution.
                try:
                    has_solution = search.response_proto.status in (cp.OPTIMAL, cp.FEASIBLE)
                except RuntimeError:
                    has_solution = False
                if has_solution:
                    bound = int(search.best_objective_bound)
                    value = search.value(expression)
                    if best is None or (value >= best.value(expression) if maximize
                                        else value <= best.value(expression)):
                        best = search
                    elif status == cp.OPTIMAL:
                        status = cp.MODEL_INVALID
        end = monotonic()
        conditional = any(s.solver_status != "OPTIMAL" for s in stages)
        found = best is not None and status in (cp.UNKNOWN, cp.FEASIBLE, cp.OPTIMAL)
        value = best.value(expression) if found else None
        # Only complete original-model witnesses can be carried forward.
        # A proof under fixed, unproven earlier values is conditional.
        proven = found and status == cp.OPTIMAL and not conditional
        label = ("OPTIMAL" if proven else "FEASIBLE") if found else status.name
        stages.append(Stage(name=name, solverStatus=label, optimum=value,
                            elapsedMs=round((end-stage_started)*1000)))
        stage_started = end
        if status == cp.MODEL_INVALID:
            raise StageFailure(name, "INVALID", "invalid solver model", stages)
        if status == cp.INFEASIBLE:
            code = "INFEASIBLE" if name == "ACCESS" else "INVALID"
            raise StageFailure(name, code, "no feasible solution for this stage", stages)
        if end > overall or not found:
            timed_out = end >= deadline or end > overall
            raise StageFailure(name, "TIMEOUT" if timed_out else "INCOMPLETE",
                               "deadline or missing feasible assignment", stages)
        if name == "RECOVER" and not any(p.lost for p in prior.values()):
            bound = value
        if proven:
            bound = value
        log.info("%s %s candidate=%s bound=%s", name, label, value, bound,
                 extra={("conditional_stage" if conditional else "stage_name"): name,
                        "incumbent": value, "objective_bound": bound,
                        "search_status": status.name})
        solver = best
        if name not in ("ACCESS", "MOVES"):
            model.clear_hints()
            for i in range(len(model.proto.variables)):
                var = model.get_int_var_from_proto_index(i)
                model.add_hint(var, solver.value(var))
        return value

    # Reserve time for a full assignment and the remaining priorities.
    deadline = started + (shared_deadline-started)*0.4
    maximum = run("ACCESS", problem.access, maximize=True)
    deadline = min(stage_started + 14.8, stage_started + (shared_deadline-stage_started)*0.5)
    floor = access_floor(len(day.required_pairs), maximum, policy)
    compact = free_day.eligible(day, prior)
    decompose = compact and 40 <= len(day.lessons) <= 100
    if compact:
        model.clear_hints()
        for i, value in enumerate(solver.response_proto.solution):
            model.add_hint(model.get_int_var_from_proto_index(i), value)
        remaining = max(0, deadline-monotonic())
        bound_until = monotonic() + min(6.0, remaining*0.49)
        fairness, subject = free_day.penalties(
            problem, maximum, bound_until=0 if decompose else bound_until)
    else:
        # The floor may allow a different stream even if it credits fewer siblings.
        placements = {k: solver.value(v) for k, v in problem.x.items()}
        slots = {lid: slot for (lid, slot), active in placements.items() if active}
        streams = set(problem._streams(solver, slots))
        problem = AccessModel(day)
        model = problem.model
        for key, value in placements.items():
            model.add_hint(problem.x[key], value)
        for key, variable in problem.selected.items():
            if variable.index != problem.x[key[1:]].index:
                model.add_hint(variable, int(key in streams))
        fairness, subject = _penalties(problem, prior)
    # Do not spend the access tolerance against an unproven maximum.
    if stages[0].solver_status != "OPTIMAL":
        model.add(problem.access == maximum)
    model.add(problem.access >= floor)
    model.add(problem.access <= maximum)
    # Keep a full-model assignment before spending time on optional calendar search.
    seed = None
    if len(day.lessons) >= 40:
        seed = _complete_hint(problem, min(shared_deadline, monotonic()+2))
    if decompose and stages[0].solver_status == "OPTIMAL":
        from .fair_hint import improve
        from .precompute import fairness_cache
        remaining = max(0, deadline-monotonic())
        # Prepared requests can spend more of the budget finding a good
        # incumbent. No cached or heuristic solution can replace a proof.
        key = tuple(Counter(tuple(sorted(s)) for s in problem.home_sections.values()
                            if len(s) > 1).items())
        share = 0.55 if key in fairness_cache else 0.49
        witness = improve(problem, fairness, floor, policy.workers,
                          monotonic() + min(24, remaining*share))
        bound_until = min(deadline-0.5, monotonic()+min(7, (deadline-monotonic())*0.7))
        if witness is not None and seed is not None and seed.value(fairness) < witness.value(fairness):
            witness = seed
    best_fairness = run("FAIRNESS", fairness, seed=seed)
    model.add(fairness == best_fairness)

    def seed_secondary(name, expression, misses):
        if not hasattr(problem, "section_master") or deadline - monotonic() < 2:
            return solver
        from .secondary import improve_secondary
        candidate, bound = improve_secondary(
            problem, solver, best_fairness, misses, policy.workers,
            monotonic() + min(8, (deadline-monotonic())*0.3))
        if bound > candidate.value(expression):
            raise StageFailure(name, "INVALID", "bound contradicts witness", stages)
        model.add(expression >= bound)
        model.add(expression <= candidate.value(expression))
        model.clear_hints()
        for i in range(len(model.proto.variables)):
            var = model.get_int_var_from_proto_index(i)
            model.add_hint(var, candidate.value(var))

        return candidate

    history_free = not any(p.lost for p in prior.values())
    deadline = stage_started + (shared_deadline-stage_started)*(0.32 if history_free else 1/3)
    best_subject = run("SUBJECT", subject, seed=seed_secondary("SUBJECT", subject, None))
    model.add(subject == best_subject)
    if history_free:
        # Once SUBJECT is fixed, every current loss has weight one.
        model.add(problem.access == len(day.required_pairs) - best_subject)
    deadline = stage_started + (shared_deadline-stage_started)*(0.05 if history_free else 0.5)
    recovered = run("RECOVER", problem.access, maximize=True, seed=solver)
    model.add(problem.access == recovered)
    deadline = shared_deadline
    moves = run("MOVES", problem.moves, seed=seed_secondary("MOVES", problem.moves, best_subject))
    try:
        plan = problem.extract(solver)
    except AccessFailure as exc:
        raise StageFailure("MOVES", "INVALID", str(exc), stages) from exc
    if (plan.accessible != recovered or plan.moved_lessons != moves
            or _recount(day, plan, prior) != (best_fairness, best_subject)):
        raise StageFailure("MOVES", "INVALID", "recount disagrees with stage values", stages)
    if monotonic() > overall:
        raise StageFailure("MOVES", "TIMEOUT", "assignment completed after deadline", stages)
    return FairResult(**plan.model_dump(by_alias=True), stages=tuple(stages),
                      maxAccessible=maximum, minAccessible=floor, fairnessPenalty=best_fairness,
                      subjectPenalty=best_subject, scoringRevision=policy.scoring_revision)
