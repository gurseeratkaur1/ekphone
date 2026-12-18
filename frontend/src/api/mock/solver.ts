// Brute-force stand-in for the CP-SAT solver, for the mock backend only.
// The demo fixtures are tiny (6 lessons, ≤4 children) so exhaustive search is
// instant and gives the same lexicographic optimum: max access, then min
// shortfall, then min moved lessons. Mirrors verify_examples.py.
import type { ChildScore, Clash, Placement, SlotId, Variant, VariantId } from "../types";
import { LUNCH_AFTER, SLOT_IDS, START_MIN, slotIndex, startOf, type Rules } from "./fixtures";

export interface Inputs {
  rules: Rules;
  /** household → blocked slots (only confirmed households) */
  blocked: Record<string, SlotId[]>;
  /** teacher → excluded slots */
  excluded: Record<string, SlotId[]>;
  /** child → prior totals from up to four earlier published dates */
  prior: Record<string, { required: number; suggested: number }>;
}

type Plan = Record<string, SlotId>; // lessonId → slot

const RESERVE = 45;
const MAX_SPAN = 360;

export function domain(inp: Inputs, lessonId: string): SlotId[] {
  const l = inp.rules.lessons.find((x) => x.id === lessonId)!;
  const t = inp.rules.teachers.find((x) => x.id === l.teacherId)!;
  const ex = inp.excluded[t.id] ?? [];
  const base = l.locked ? [l.locked] : l.allowed;
  return base.filter((s) => t.preset.includes(s) && !ex.includes(s)).sort();
}

/** null if legal, else the first rule broken, in words. */
export function illegal(inp: Inputs, plan: Plan): string | null {
  const { rules } = inp;
  for (const l of rules.lessons) {
    const t = rules.teachers.find((x) => x.id === l.teacherId)!;
    if (!domain(inp, l.id).includes(plan[l.id])) {
      const why = (inp.excluded[t.id] ?? []).includes(plan[l.id]) ? `${t.name} excluded that time` : "outside the permitted times";
      return `${l.sectionId} ${l.subject} at ${hm(plan[l.id])}: ${why}`;
    }
  }
  const bySection = new Map<string, SlotId[]>();
  for (const l of rules.lessons) bySection.set(l.sectionId, [...(bySection.get(l.sectionId) ?? []), plan[l.id]]);
  for (const [sec, slots] of bySection) if (new Set(slots).size !== slots.length) return `${sec} has two lessons at the same time`;
  for (const [a, b] of rules.precedence) {
    if (startOf(plan[a]) >= startOf(plan[b])) {
      const la = rules.lessons.find((x) => x.id === a)!;
      const lb = rules.lessons.find((x) => x.id === b)!;
      return `${la.sectionId} ${la.subject} must come before ${lb.subject}`;
    }
  }
  for (const t of rules.teachers) {
    const idx = rules.lessons.filter((l) => l.teacherId === t.id).map((l) => slotIndex(plan[l.id])).sort((a, b) => a - b);
    if (new Set(idx).size !== idx.length) return `${t.name} has two lessons at the same time`;
    if (idx.length > 5) return `${t.name} teaches more than five blocks`;
    let run = 1;
    for (let i = 1; i < idx.length; i++) {
      const consecutive = idx[i] === idx[i - 1] + 1 && idx[i - 1] !== LUNCH_AFTER;
      run = consecutive ? run + 1 : 1;
      if (run > 2) return `${t.name} teaches three blocks in a row`;
    }
    if (idx.length) {
      const span = START_MIN[idx[idx.length - 1]] + RESERVE - START_MIN[idx[0]];
      if (span > MAX_SPAN) return `${t.name}: ${span} minutes from first start to last end (limit ${MAX_SPAN})`;
    }
  }
  return null;
}

const hm = (s: SlotId) => {
  const m = startOf(s);
  return `${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}`;
};

function* product<T>(lists: T[][]): Generator<T[]> {
  if (!lists.length) {
    yield [];
    return;
  }
  const [head, ...rest] = lists;
  for (const h of head) for (const r of product(rest)) yield [h, ...r];
}

interface Scored {
  plan: Plan;
  turns: { childId: string; lessonId: string; slot: SlotId }[];
  key: [number, number, number]; // (-access, shortfall, moves)
}

/** Best phone allocation for a fixed placement. */
function bestTurns(inp: Inputs, plan: Plan): Scored {
  const { rules } = inp;
  // (household, slot) → candidate (child, lesson) pairs
  const cells = new Map<string, { childId: string; lessonId: string; slot: SlotId }[]>();
  for (const c of rules.children) {
    const blocked = inp.blocked[c.householdId] ?? [];
    for (const l of rules.lessons.filter((x) => x.sectionId === c.sectionId)) {
      const s = plan[l.id];
      if (blocked.includes(s)) continue;
      const k = `${c.householdId}|${s}`;
      cells.set(k, [...(cells.get(k) ?? []), { childId: c.id, lessonId: l.id, slot: s }]);
    }
  }
  const moves = rules.lessons.filter((l) => plan[l.id] !== l.original).length;
  let best: Scored | null = null;
  for (const pick of product([...cells.values()])) {
    const sf = shortfallOf(inp, pick);
    const key: [number, number, number] = [-pick.length, sf, moves];
    if (!best || less(key, best.key)) best = { plan, turns: pick, key };
  }
  return best ?? { plan, turns: [], key: [0, shortfallOf(inp, []), moves] };
}

function todayRequired(rules: Rules, childId: string) {
  const c = rules.children.find((x) => x.id === childId)!;
  return rules.lessons.filter((l) => l.sectionId === c.sectionId).length;
}

function childScores(inp: Inputs, turns: { childId: string }[]): ChildScore[] {
  return inp.rules.children.map((c) => {
    const p = inp.prior[c.id] ?? { required: 0, suggested: 0 };
    const todayReq = todayRequired(inp.rules, c.id);
    const todayTurns = turns.filter((t) => t.childId === c.id).length;
    const target = Math.ceil((4 * (p.required + todayReq)) / 5);
    return {
      childId: c.id,
      name: c.name,
      householdId: c.householdId,
      priorRequired: p.required,
      priorTurns: p.suggested,
      todayRequired: todayReq,
      todayTurns,
      target,
      shortfall: Math.max(0, target - p.suggested - todayTurns),
    };
  });
}

const shortfallOf = (inp: Inputs, turns: { childId: string }[]) => childScores(inp, turns).reduce((a, c) => a + c.shortfall, 0);

const less = (a: number[], b: number[]) => {
  for (let i = 0; i < a.length; i++) if (a[i] !== b[i]) return a[i] < b[i];
  return false;
};

function fixedPlan(inp: Inputs, which: "original" | "stagger"): Plan {
  return Object.fromEntries(inp.rules.lessons.map((l) => [l.id, l[which]]));
}

function optimize(inp: Inputs): Scored | null {
  const ids = inp.rules.lessons.map((l) => l.id);
  let best: Scored | null = null;
  for (const slots of product(ids.map((id) => domain(inp, id)))) {
    const plan = Object.fromEntries(ids.map((id, i) => [id, slots[i]])) as Plan;
    if (illegal(inp, plan)) continue;
    const s = bestTurns(inp, plan);
    if (!best || less(s.key, best.key)) best = s;
  }
  return best;
}

export function compare(inp: Inputs): Variant[] {
  const { rules } = inp;
  const raw: { id: VariantId; scored: Scored | null; reason: string | null }[] = [];
  for (const id of ["original", "stagger"] as const) {
    const plan = fixedPlan(inp, id);
    const why = illegal(inp, plan);
    raw.push({ id, scored: why ? null : bestTurns(inp, plan), reason: why });
  }
  const opt = optimize(inp);
  raw.push({ id: "optimized", scored: opt, reason: opt ? null : "No timetable satisfies every rule. Check teacher exclusions and locks." });

  const required = rules.children.reduce((a, c) => a + todayRequired(rules, c.id), 0);
  const original = raw[0].scored;
  const turnsByHome = (turns: { childId: string }[], h: string) =>
    turns.filter((t) => rules.children.find((c) => c.id === t.childId)!.householdId === h).length;

  return raw.map(({ id, scored, reason }) => {
    if (!scored) {
      return {
        variant: id, available: false, reason, access: 0, required, shortfall: 0, moved: [], clashes: [], blockedMisses: [],
        householdDeltas: [], placements: [], turns: [], children: [], tiedWith: [],
      };
    }
    const { plan, turns } = scored;
    const placements: Placement[] = rules.lessons.map((l) => ({
      lessonId: l.id,
      sectionId: l.sectionId,
      subject: l.subject,
      teacherName: rules.teachers.find((t) => t.id === l.teacherId)!.name,
      slot: plan[l.id],
      originalSlot: l.original,
    }));
    const clashes: Clash[] = [];
    const blockedMisses: Variant["blockedMisses"] = [];
    for (const h of rules.households) {
      const blocked = inp.blocked[h.id] ?? [];
      for (const s of SLOT_IDS) {
        const here = h.childIds.filter((cid) => {
          const c = rules.children.find((x) => x.id === cid)!;
          return rules.lessons.some((l) => l.sectionId === c.sectionId && plan[l.id] === s);
        });
        if (here.length > 1) {
          clashes.push({
            householdId: h.id, householdName: h.name, slot: s, childIds: here,
            suggestedChildId: turns.find((t) => t.slot === s && here.includes(t.childId))?.childId ?? null,
          });
        }
      }
      // Every lesson in a busy block is a missed opportunity, clash or not (LLD §01).
      for (const cid of h.childIds) {
        const c = rules.children.find((x) => x.id === cid)!;
        for (const l of rules.lessons.filter((x) => x.sectionId === c.sectionId)) {
          if (blocked.includes(plan[l.id])) blockedMisses.push({ childId: cid, lessonId: l.id, slot: plan[l.id] });
        }
      }
    }
    return {
      variant: id,
      available: true,
      reason: null,
      access: turns.length,
      required,
      shortfall: scored.key[1],
      moved: rules.lessons.filter((l) => plan[l.id] !== l.original).map((l) => ({ lessonId: l.id, from: l.original, to: plan[l.id] })),
      clashes,
      blockedMisses: blockedMisses.sort((a, b) => a.slot.localeCompare(b.slot)),
      householdDeltas: rules.households.map((h) => ({
        householdId: h.id,
        name: h.name,
        delta: original ? turnsByHome(turns, h.id) - turnsByHome(original.turns, h.id) : null,
      })),
      placements,
      turns: [...turns].sort((a, b) => a.slot.localeCompare(b.slot) || a.childId.localeCompare(b.childId)),
      children: childScores(inp, turns),
      tiedWith: [],
    } satisfies Variant;
  }).map((v, _, all) => ({
    ...v,
    tiedWith: v.available
      ? all.filter((o) => o.variant !== v.variant && o.available && o.access === v.access && o.shortfall === v.shortfall && o.moved.length === v.moved.length).map((o) => o.variant)
      : [],
  }));
}
