"""Step 3 of the specialist model: place lessons and prove maximum access."""

from collections import Counter, defaultdict
from itertools import combinations
from functools import lru_cache
from time import monotonic
from typing import Literal

from ortools.sat.python import cp_model as cp

from .daily import DailyInputs
from .slot_bound import strengthen
from .access_bounds import demand_groups, placement_access, placement_hint
from .common import Record, SLOT_IDS, SLOT_STARTS, SlotId
from .school import SUBJECTS, SchoolId


class Placement(Record):
    lesson_id: SchoolId
    slot_id: SlotId


class Allocation(Placement):
    household_id: SchoolId
    child_ids: tuple[SchoolId, ...]


class ChildOutcome(Record):
    child_id: SchoolId
    lesson_id: SchoolId
    outcome: Literal["OFFERED", "CLASH", "BLOCKED", "CANCELLED"]
    reason_code: Literal["PRIOR_CLASH", "SUBJECT_HISTORY", "SHARED_LESSON", "TIE"] | None


class Schedule(Record):
    placements: tuple[Placement, ...]
    allocations: tuple[Allocation, ...]
    outcomes: tuple[ChildOutcome, ...]
    required: int
    accessible: int
    blocked: int
    clash_losses: int
    cancelled_lessons: int
    moved_lessons: int


class AccessResult(Schedule):
    """Local ACCESS-stage evidence, never a completed five-stage publication."""

    stage: Literal["ACCESS"] = "ACCESS"
    solver_status: Literal["OPTIMAL"] = "OPTIMAL"


class AccessFailure(RuntimeError):
    def __init__(self, status: str, message: str):
        self.status = status
        super().__init__(f"ACCESS {status}: {message}")


def _validate(day: DailyInputs):
    """Protect the solver against inconsistent daily JSON from outside prepare_day."""
    grid = [(b.slot_id, b.start_minute, b.live_end_minute, b.reserved_end_minute) for b in day.blocks]
    if grid != [(sid, t, t + 30, t + 45) for sid, t in zip(SLOT_IDS, SLOT_STARTS)]:
        raise AccessFailure("INVALID", "invalid block times or lunch gap")
    for records, key in ((day.pupils, "child_id"), (day.phones, "household_id"),
                         (day.teachers, "teacher_id"), (day.lessons, "lesson_id")):
        if len({getattr(r, key) for r in records}) != len(records):
            raise AccessFailure("INVALID", f"duplicate {key}")
    if {p.household_id for p in day.pupils} != {h.household_id for h in day.phones}:
        raise AccessFailure("INVALID", "active pupils and phones disagree")
    teachers = {t.teacher_id: t for t in day.teachers}
    if {t.subject for t in day.teachers} != set(SUBJECTS):
        raise AccessFailure("INVALID", "expected at least one specialist per subject")
    sections = {l.section_id for l in day.lessons}
    if any(p.joined_on > day.date or p.section_id not in sections for p in day.pupils):
        raise AccessFailure("INVALID", "inactive pupil or unknown section")
    pairs = {(l.section_id, l.subject) for l in day.lessons}
    if not sections or len(pairs) != len(day.lessons) or len(pairs) != len(sections) * len(SUBJECTS):
        raise AccessFailure("INVALID", "expected one task per section and subject")
    for task in day.lessons:
        teacher = teachers.get(task.teacher_id)
        if not teacher or teacher.subject != task.subject or task.cancelled == teacher.scheduled:
            raise AccessFailure("INVALID", f"inconsistent assignment or cancellation for {task.lesson_id}")


def _teacher_limits(model, blocks, busy):
    """Two consecutive reservations maximum, eight hours from first start to last end."""
    for i in range(len(blocks) - 2):
        a, b, c = blocks[i:i + 3]
        if a.reserved_end_minute == b.start_minute and b.reserved_end_minute == c.start_minute:
            model.add(sum(busy[i:i + 3]) <= 2)
    for i, j in combinations(range(len(blocks)), 2):
        if blocks[j].reserved_end_minute - blocks[i].start_minute > 480:
            model.add(busy[i] + busy[j] <= 1)


@lru_cache(maxsize=8)
def _assignment_groups(assignments):
    sections, teachers = defaultdict(list), defaultdict(list)
    for lid, section, teacher in assignments:
        sections[section].append(lid)
        teachers[teacher].append(lid)
    return (tuple(tuple(v) for v in sections.values()),
            {k: tuple(v) for k, v in teachers.items()})


def assignment_groups(tasks):
    # Key on all active assignments. Absences or reassignment bypass old data.
    return _assignment_groups(tuple((t.lesson_id, t.section_id, t.teacher_id) for t in tasks))


class AccessModel:
    """Keep the placement and phone decisions available for later objective stages."""

    def __init__(self, day: DailyInputs, *, fixed_reference: bool = False,
                 placement_only: bool = False, hint_until: float = 0, workers: int = 1):
        _validate(day)
        self.day = day
        self.model = cp.CpModel()
        # x[lesson, slot] sets one common time for the whole class.
        self.x = {}
        # selected[home, lesson, slot] uses ONE phone regardless of sibling count.
        self.selected = {}
        self.home_credits = {}
        self.balance_streams = False
        self.home_sections = defaultdict(set)
        self.members = defaultdict(list)
        for pupil in sorted(day.pupils, key=lambda p: p.child_id):
            self.members[pupil.household_id, pupil.section_id].append(pupil.child_id)
            self.home_sections[pupil.household_id].add(pupil.section_id)
        self.tasks = sorted(day.active_lessons, key=lambda t: t.lesson_id)
        self._place(fixed_reference)
        self.placement_only = placement_only
        if placement_only:
            groups = demand_groups(day)
            self.access = placement_access(self, groups)
            if self.tasks and not fixed_reference and hint_until > monotonic():
                hint = strengthen(self, groups, hint_until, workers)
                if not hint:
                    hint = placement_hint(self.tasks, groups, min(hint_until, monotonic() + 1))
                for (lid, slot), var in self.x.items():
                    if lid in hint:
                        self.model.add_hint(var, int(hint[lid] == slot))
        else:
            self.access = self._allocate()
        self.moves = sum(1 - self.x[t.lesson_id, t.original_slot] for t in self.tasks)

    def _place(self, fixed_reference):
        model = self.model
        by_section, by_teacher = assignment_groups(self.tasks)
        for task in self.tasks:
            lid = task.lesson_id
            for slot in SLOT_IDS:
                var = model.new_bool_var(f"place:{lid}:{slot}")
                self.x[lid, slot] = var
            model.add_exactly_one(self.x[lid, s] for s in SLOT_IDS)
            if fixed_reference:
                model.add(self.x[lid, task.original_slot] == 1)
        for group in by_section:
            for slot in SLOT_IDS:
                model.add_at_most_one(self.x[lid, slot] for lid in group)
        for teacher in sorted(self.day.teachers, key=lambda t: t.teacher_id):
            if not teacher.scheduled:
                continue
            busy = []
            for slot in SLOT_IDS:
                occupied = model.new_bool_var(f"busy:{teacher.teacher_id}:{slot}")
                # The Boolean equality also prevents simultaneous assignments.
                model.add(occupied == sum(self.x[lid, slot]
                                          for lid in by_teacher.get(teacher.teacher_id, ())))
                busy.append(occupied)
            _teacher_limits(model, self.day.blocks, busy)

    def _allocate(self):
        credits = []
        for phone in sorted(self.day.phones, key=lambda p: p.household_id):
            home = phone.household_id
            relevant = [(t.lesson_id, self.members[home, t.section_id]) for t in self.tasks
                        if (home, t.section_id) in self.members]
            if not relevant:
                continue
            # A single section cannot conflict with itself. Its placements
            # directly determine every free stream, including shared ones.
            if len({tuple(children) for _, children in relevant}) == 1:
                for slot in phone.free_slots:
                    for lid, _ in relevant:
                        self.selected[home, lid, slot] = self.x[lid, slot]
                self.home_credits[home] = sum(len(children) * self.x[lid, slot]
                                              for lid, children in relevant
                                              for slot in phone.free_slots)
                credits.append(self.home_credits[home])
                continue
            home_credits = []
            for slot in phone.free_slots:
                choices = []
                used = self.model.new_bool_var(f"used:{home}:{slot}")
                for lid, children in relevant:
                    selected = self.model.new_bool_var(f"watch:{home}:{lid}:{slot}")
                    self.selected[home, lid, slot] = selected
                    self.model.add(selected <= self.x[lid, slot])
                    self.model.add(used >= self.x[lid, slot])
                    choices.append(selected)
                    home_credits.append(len(children) * selected)
                # A free phone must stream a lesson whenever one is available.
                # Keep this true even under a later objective other than access.
                self.model.add(sum(choices) == used)
            # At most one distinct lesson per free slot, each lesson at most once.
            # Even with ideal timing, only the k largest sibling groups can fit.
            sizes = sorted((len(ids) for _, ids in relevant), reverse=True)
            upper = sum(sizes[:len(phone.free_slots)])
            total = self.model.new_int_var(0, upper, f"credits:{home}")
            self.model.add(total == sum(home_credits))
            self.home_credits[home] = total
            credits.append(total)
        return sum(credits)

    def _streams(self, solver, slots):
        if self.balance_streams:
            from .free_day import balanced_streams
            yield from balanced_streams(self, slots)
            return
        if not self.placement_only:
            for key, var in self.selected.items():
                if solver.value(var):
                    yield key
            return
        by_slot = defaultdict(list)
        for t in self.tasks:
            by_slot[slots[t.lesson_id]].append(t)
        for phone in sorted(self.day.phones, key=lambda p: p.household_id):
            home = phone.household_id
            for slot in phone.free_slots:
                choices = [(len(self.members.get((home, t.section_id), ())), t.lesson_id)
                           for t in by_slot[slot]]
                count, lid = max(choices, default=(0, None))
                if count:
                    yield home, lid, slot

    def extract(self, solver: cp.CpSolver) -> Schedule:
        slots = {lid: sid for (lid, sid), var in self.x.items() if solver.value(var)}
        placements = tuple(Placement(lessonId=lid, slotId=sid) for lid, sid in slots.items())
        sections = {t.lesson_id: t.section_id for t in self.tasks}
        allocations = []
        offered = {}
        for home, lid, slot in self._streams(solver, slots):
            children = tuple(self.members[home, sections[lid]])
            allocations.append(Allocation(householdId=home, lessonId=lid, slotId=slot,
                                          childIds=children))
            for child in children:
                offered[child, lid] = len(children)

        blocked = {h.household_id: h.blocked_slots for h in self.day.phones}
        outcomes = []
        for pupil in sorted(self.day.pupils, key=lambda p: p.child_id):
            for task in sorted(self.day.lessons, key=lambda t: t.lesson_id):
                if task.section_id != pupil.section_id:
                    continue
                lid = task.lesson_id
                group_size = offered.get((pupil.child_id, lid), 0)
                if task.cancelled:
                    outcome = "CANCELLED"
                elif slots[lid] in blocked[pupil.household_id]:
                    outcome = "BLOCKED"
                elif group_size:
                    outcome = "OFFERED"
                else:
                    outcome = "CLASH"
                outcomes.append(ChildOutcome(childId=pupil.child_id, lessonId=lid, outcome=outcome,
                                             reasonCode="SHARED_LESSON" if group_size > 1 else None))
        counts = Counter(r.outcome for r in outcomes)
        required = len(self.day.required_pairs)
        if (counts["OFFERED"] != solver.value(self.access)
                or required != counts["OFFERED"] + counts["BLOCKED"] + counts["CLASH"]):
            raise AccessFailure("INVALID", "access and outcome counts disagree")
        return Schedule(placements=placements, allocations=tuple(allocations), outcomes=tuple(outcomes),
                        required=required, accessible=counts["OFFERED"], blocked=counts["BLOCKED"],
                        clashLosses=counts["CLASH"], cancelledLessons=len(self.day.lessons) - len(slots),
                        movedLessons=solver.value(self.moves))


def solve_access(day: DailyInputs, *, budget_ms: int = 15_000, workers: int = 1,
                 fixed_reference: bool = False) -> AccessResult:
    """Prove ACCESS only. The fixed reference option is for local comparisons."""
    if type(budget_ms) is not int or budget_ms < 0 or type(workers) is not int or not 1 <= workers <= 6:
        raise AccessFailure("INVALID", "expected a nonnegative integer budget and 1 to 6 workers")
    deadline = monotonic() + budget_ms / 1000
    problem = AccessModel(day, fixed_reference=fixed_reference, placement_only=True,
                          workers=workers, hint_until=monotonic() + min(15, budget_ms * 0.00078)
                          if len(day.lessons) >= 40 else 0)
    problem.model.maximize(problem.access)
    solver = cp.CpSolver()
    solver.parameters.num_search_workers = workers
    solver.parameters.random_seed = 1
    remaining = deadline - monotonic()
    if remaining <= 0:
        raise AccessFailure("TIMEOUT", "no time remaining for ACCESS")
    solver.parameters.max_time_in_seconds = remaining
    status = solver.solve(problem.model)
    if status == cp.MODEL_INVALID:
        raise AccessFailure("INVALID", solver.solution_info())
    if monotonic() > deadline or status == cp.UNKNOWN:
        raise AccessFailure("TIMEOUT", "no proven maximum within the budget")
    if status == cp.INFEASIBLE:
        raise AccessFailure("INFEASIBLE", "no valid placements for the supplied teachers and sections")
    if status != cp.OPTIMAL:
        raise AccessFailure("INCOMPLETE", "maximum access was not proven")
    return AccessResult.model_validate(problem.extract(solver).model_dump(by_alias=True))
