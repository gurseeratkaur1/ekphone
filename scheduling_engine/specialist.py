"""Step 3 of the specialist model: place lessons and prove maximum access."""

from collections import Counter, defaultdict
from typing import Literal

from ortools.sat.python import cp_model as cp

from .daily import DailyInputs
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


class AccessFailure(RuntimeError):
    def __init__(self, status: str, message: str):
        self.status = status
        super().__init__(f"ACCESS {status}: {message}")


def _validate(day: DailyInputs):
    """Protect the solver against inconsistent daily JSON."""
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
        raise AccessFailure("INVALID", "expected specialists for every subject")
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
    """Two consecutive reservations maximum. Lunch or a free block resets the run."""
    for i in range(len(blocks) - 2):
        a, b, c = blocks[i:i + 3]
        if a.reserved_end_minute == b.start_minute and b.reserved_end_minute == c.start_minute:
            model.add(sum(busy[i:i + 3]) <= 2)


class AccessModel:
    """Keep the placement and phone decisions available for later objective stages."""

    def __init__(self, day: DailyInputs):
        _validate(day)
        self.day = day
        self.model = cp.CpModel()
        # x[lesson, slot] sets one common time for the whole class.
        self.x = {}
        # selected[home, lesson, slot] uses ONE phone regardless of sibling count.
        self.selected = {}
        self.home_credits = {}
        self.members = defaultdict(list)
        for pupil in sorted(day.pupils, key=lambda p: p.child_id):
            self.members[pupil.household_id, pupil.section_id].append(pupil.child_id)
        self.tasks = sorted(day.active_lessons, key=lambda t: t.lesson_id)
        self._place()
        self.access = self._allocate()
        self.moves = sum(1 - self.x[t.lesson_id, t.original_slot] for t in self.tasks)

    def hint(self, values):
        """Hint every variable. A complete hint survives presolve; a partial one may not."""
        self.model.clear_hints()
        for index, value in enumerate(values):
            self.model.add_hint(self.model.get_int_var_from_proto_index(index), value)

    def warm_start(self, solver: cp.CpSolver, seconds: float, previous: list[int]):
        """Complete the original timetable or fill in scores for an existing plan."""
        pinned = self.model.clone()
        if previous:
            for index, value in enumerate(previous):
                pinned.add(pinned.get_int_var_from_proto_index(index) == value)
        else:
            for t in self.tasks:
                pinned.add(pinned.get_bool_var_from_proto_index(self.x[t.lesson_id, t.original_slot].index) == 1)
        solver.parameters.max_time_in_seconds = seconds
        if solver.solve(pinned) in (cp.OPTIMAL, cp.FEASIBLE):
            self.hint(solver.response_proto.solution)

    def _place(self):
        model = self.model
        by_section = defaultdict(list)
        by_teacher = defaultdict(list)
        for task in self.tasks:
            lid = task.lesson_id
            for slot in SLOT_IDS:
                var = model.new_bool_var(f"place:{lid}:{slot}")
                self.x[lid, slot] = var
                by_section[task.section_id, slot].append(var)
                by_teacher[task.teacher_id, slot].append(var)
            model.add_exactly_one(self.x[lid, s] for s in SLOT_IDS)
        for group in by_section.values():
            model.add_at_most_one(group)
        for teacher in sorted(self.day.teachers, key=lambda t: t.teacher_id):
            if not teacher.scheduled:
                continue
            busy = []
            for slot in SLOT_IDS:
                occupied = model.new_bool_var(f"busy:{teacher.teacher_id}:{slot}")
                # The Boolean equality also prevents simultaneous assignments.
                model.add(occupied == sum(by_teacher[teacher.teacher_id, slot]))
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

    def extract(self, solver: cp.CpSolver) -> Schedule:
        slots = {lid: sid for (lid, sid), var in self.x.items() if solver.value(var)}
        placements = tuple(Placement(lessonId=lid, slotId=sid) for lid, sid in slots.items())
        sections = {t.lesson_id: t.section_id for t in self.tasks}
        allocations = []
        offered = {}
        for (home, lid, slot), var in self.selected.items():
            if solver.value(var):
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
                outcomes.append(ChildOutcome(childId=pupil.child_id, lessonId=lid, outcome=outcome))
        counts = Counter(r.outcome for r in outcomes)
        required = len(self.day.required_pairs)
        if (counts["OFFERED"] != solver.value(self.access)
                or required != counts["OFFERED"] + counts["BLOCKED"] + counts["CLASH"]):
            raise AccessFailure("INVALID", "access and outcome counts disagree")
        return Schedule(placements=placements, allocations=tuple(allocations), outcomes=tuple(outcomes),
                        required=required, accessible=counts["OFFERED"], blocked=counts["BLOCKED"],
                        clashLosses=counts["CLASH"], cancelledLessons=len(self.day.lessons) - len(slots),
                        movedLessons=solver.value(self.moves))
