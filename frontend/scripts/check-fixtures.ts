// Asserts the mock solver reproduces LLD §10 expected scores. Run: npm run check:fixtures
import { compare, type Inputs } from "../src/api/mock/solver";
import { COPY_SEEDS, H2_BLOCKED, RULES_A, RULES_B } from "../src/api/mock/fixtures";

const prior = (t: Record<string, number>) => Object.fromEntries(Object.entries(t).map(([k, v]) => [k, { required: 8, suggested: v }]));
const row = (inp: Inputs) => Object.fromEntries(compare(inp).map((v) => [v.variant, v.available ? `${v.access}/${v.required}/${v.shortfall}/${v.moved.length}` : "n/a"]));
let fail = 0;
function expect(name: string, got: unknown, want: unknown) {
  const ok = JSON.stringify(got) === JSON.stringify(want);
  if (!ok) fail++;
  console.log(ok ? "PASS" : "FAIL", name, ok ? "" : `got ${JSON.stringify(got)} want ${JSON.stringify(want)}`);
}
const noEx = { T1: [], T2: [], T3: [] };
const A: Inputs = { rules: RULES_A, blocked: { H1: ["S03", "S04", "S05", "S08"] }, excluded: noEx, prior: prior(COPY_SEEDS.A.priorTotals) };
expect("A", row(A), { original: "2/6/0/0", stagger: "6/6/0/4", optimized: "6/6/0/4" });
const optA = compare(A).find((v) => v.variant === "optimized")!;
expect("A handovers", optA.turns.map((t) => `${t.childId}@${t.slot}`), ["meera@S01", "meera@S02", "ananya@S06", "ananya@S07", "kabir@S09", "kabir@S10"]);
expect("A all blocked", row({ ...A, blocked: { H1: ["S01","S02","S03","S04","S05","S06","S07","S08","S09","S10"] } }).optimized, "0/6/0/0");
const B = (copy: "B1" | "B2", h2 = H2_BLOCKED): Inputs => ({ rules: RULES_B, blocked: { H1: [], H2: h2 }, excluded: noEx, prior: prior(COPY_SEEDS[copy].priorTotals) });
expect("B1", row(B("B1")), { original: "7/8/2/0", stagger: "7/8/3/1", optimized: "7/8/2/0" });
expect("B1 kabir at S01", compare(B("B1")).find((v) => v.variant === "optimized")!.clashes[0].suggestedChildId, "kabir");
expect("B2", row(B("B2")), { original: "7/8/3/0", stagger: "7/8/2/1", optimized: "7/8/2/1" });
expect("B1 S09 free", row(B("B1", ["S08", "S10"])).optimized, "8/8/2/1");
expect("B2 S09 free", row(B("B2", ["S08", "S10"])).optimized, "8/8/2/1");
// C: after publishing B1 early (meera 1, others 2) the next day reads 19,16,12,7
const c = { meera: 2 + 2 + 2 + 1, ananya: 8, kabir: 2 + 1 + 1 + 2, riya: 1 + 1 + 1 + 2 };
expect("C prior totals", c, { meera: 7, ananya: 8, kabir: 6, riya: 5 });
process.exit(fail ? 1 : 0);
