// Synthetic fixtures from LLD §09. Same IDs the backend seeds, so mock and real
// data line up: meera/ananya/kabir in H1, riya in H2, teachers T1..T3.
import type { SlotId } from "../types";

export const SLOT_IDS: SlotId[] = ["S01", "S02", "S03", "S04", "S05", "S06", "S07", "S08", "S09", "S10"];
export const START_MIN = [540, 585, 630, 675, 720, 795, 840, 885, 930, 975];
export const LUNCH_AFTER = 4; // index of S05; lunch sits between S05 and S06

export const hhmm = (m: number) => `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
export const slotIndex = (s: SlotId) => SLOT_IDS.indexOf(s);
export const startOf = (s: SlotId) => START_MIN[slotIndex(s)];

export interface LessonRule {
  id: string;
  sectionId: string;
  teacherId: string;
  subject: string;
  allowed: SlotId[];
  locked?: SlotId;
  original: SlotId;
  stagger: SlotId;
}
export interface TeacherRule {
  id: string;
  name: string;
  sectionIds: string[];
  preset: SlotId[];
}
export interface ChildRule {
  id: string;
  name: string;
  sectionId: string;
  householdId: string;
}
export interface HouseholdRule {
  id: string;
  name: string;
  childIds: string[];
}
export interface Rules {
  lessons: LessonRule[];
  precedence: [string, string][];
  teachers: TeacherRule[];
  children: ChildRule[];
  households: HouseholdRule[];
}

export interface Account {
  token: string;
  label: string;
  role: "parent" | "teacher" | "coordinator";
  assignedId: string | null; // household or teacher id
  copies: string[];
}

export const SCHOOL = { id: "sch-shahdara", name: "Shahdara Primary School" };

export const ACCOUNTS: Account[] = [
  { token: "mock-parent-sharma", label: "Sharma family", role: "parent", assignedId: "H1", copies: ["A", "B1", "B2"] },
  { token: "mock-parent-verma", label: "Verma family", role: "parent", assignedId: "H2", copies: ["B1", "B2"] },
  { token: "mock-teacher-iyer", label: "Ms Iyer · 1A", role: "teacher", assignedId: "T1", copies: ["A", "B1", "B2"] },
  { token: "mock-teacher-khan", label: "Mr Khan · 3B", role: "teacher", assignedId: "T2", copies: ["A", "B1", "B2"] },
  { token: "mock-teacher-rao", label: "Ms Rao · 5C", role: "teacher", assignedId: "T3", copies: ["A", "B1", "B2"] },
  { token: "mock-coordinator", label: "Mrs Mehta · coordinator", role: "coordinator", assignedId: null, copies: ["A", "B1", "B2"] },
];

const TEACHERS_A: TeacherRule[] = [
  { id: "T1", name: "Ms Iyer", sectionIds: ["1A"], preset: ["S01", "S02"] },
  { id: "T2", name: "Mr Khan", sectionIds: ["3B"], preset: ["S01", "S02", "S06", "S07"] },
  { id: "T3", name: "Ms Rao", sectionIds: ["5C"], preset: ["S01", "S02", "S09", "S10"] },
];

const SIBLINGS: ChildRule[] = [
  { id: "meera", name: "Meera", sectionId: "1A", householdId: "H1" },
  { id: "ananya", name: "Ananya", sectionId: "3B", householdId: "H1" },
  { id: "kabir", name: "Kabir", sectionId: "5C", householdId: "H1" },
];

export const RULES_A: Rules = {
  lessons: [
    { id: "1A-ENG", sectionId: "1A", teacherId: "T1", subject: "English", allowed: ["S01", "S02"], original: "S01", stagger: "S01" },
    { id: "1A-MAT", sectionId: "1A", teacherId: "T1", subject: "Maths", allowed: ["S01", "S02"], original: "S02", stagger: "S02" },
    { id: "3B-MAT", sectionId: "3B", teacherId: "T2", subject: "Maths", allowed: ["S01", "S02", "S06", "S07"], original: "S01", stagger: "S06" },
    { id: "3B-ENG", sectionId: "3B", teacherId: "T2", subject: "English", allowed: ["S01", "S02", "S06", "S07"], original: "S02", stagger: "S07" },
    { id: "5C-MAT", sectionId: "5C", teacherId: "T3", subject: "Maths", allowed: ["S01", "S02", "S09", "S10"], original: "S01", stagger: "S09" },
    { id: "5C-EVS", sectionId: "5C", teacherId: "T3", subject: "Environmental Studies", allowed: ["S01", "S02", "S09", "S10"], original: "S02", stagger: "S10" },
  ],
  precedence: [
    ["1A-ENG", "1A-MAT"],
    ["3B-MAT", "3B-ENG"],
    ["5C-MAT", "5C-EVS"],
  ],
  teachers: TEACHERS_A,
  children: SIBLINGS,
  households: [{ id: "H1", name: "Sharma family", childIds: ["meera", "ananya", "kabir"] }],
};

export const RULES_B: Rules = {
  lessons: [
    { id: "1A-ENG", sectionId: "1A", teacherId: "T1", subject: "English", allowed: ["S01"], locked: "S01", original: "S01", stagger: "S01" },
    { id: "1A-MAT", sectionId: "1A", teacherId: "T1", subject: "Maths", allowed: ["S02"], locked: "S02", original: "S02", stagger: "S02" },
    { id: "3B-MAT", sectionId: "3B", teacherId: "T2", subject: "Maths", allowed: ["S06"], locked: "S06", original: "S06", stagger: "S06" },
    { id: "3B-ENG", sectionId: "3B", teacherId: "T2", subject: "English", allowed: ["S07"], locked: "S07", original: "S07", stagger: "S07" },
    { id: "5C-MAT", sectionId: "5C", teacherId: "T3", subject: "Maths", allowed: ["S01", "S09"], original: "S01", stagger: "S09" },
    { id: "5C-EVS", sectionId: "5C", teacherId: "T3", subject: "Environmental Studies", allowed: ["S05"], locked: "S05", original: "S05", stagger: "S05" },
  ],
  precedence: [
    ["1A-ENG", "1A-MAT"],
    ["3B-MAT", "3B-ENG"],
  ],
  teachers: [
    { id: "T1", name: "Ms Iyer", sectionIds: ["1A"], preset: ["S01", "S02"] },
    { id: "T2", name: "Mr Khan", sectionIds: ["3B"], preset: ["S06", "S07"] },
    { id: "T3", name: "Ms Rao", sectionIds: ["5C"], preset: ["S01", "S05", "S09"] },
  ],
  children: [...SIBLINGS, { id: "riya", name: "Riya", sectionId: "5C", householdId: "H2" }],
  households: [
    { id: "H1", name: "Sharma family", childIds: ["meera", "ananya", "kabir"] },
    { id: "H2", name: "Verma family", childIds: ["riya"] },
  ],
};

/** Prior history rows, oldest first. Each child has two required lessons per date. */
export const HISTORY_DATES = ["2026-01-05", "2026-01-07", "2026-01-12", "2026-01-16"];
export const DAILY: Record<number, number[]> = { 8: [2, 2, 2, 2], 6: [2, 2, 1, 1], 4: [1, 1, 1, 1] };

export const COPY_SEEDS: Record<string, { rules: Rules; priorTotals: Record<string, number>; h1Confirmed: boolean }> = {
  A: { rules: RULES_A, priorTotals: { meera: 8, ananya: 8, kabir: 8 }, h1Confirmed: false },
  B1: { rules: RULES_B, priorTotals: { meera: 8, ananya: 8, kabir: 6, riya: 4 }, h1Confirmed: true },
  B2: { rules: RULES_B, priorTotals: { meera: 4, ananya: 8, kabir: 6, riya: 8 }, h1Confirmed: true },
};

/** Riya's phone is free only S01–S07 (15:00 cutoff). */
export const H2_BLOCKED: SlotId[] = ["S08", "S09", "S10"];
