import { useState, type FormEvent } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { COPIES, lastScope, setSession } from "../api/session";
import { IS_MOCK, describe } from "../api";
import { cognitoSignIn } from "../api/cognito";
import { MOCK_ACCOUNTS, resetMock } from "../api/mock";
import { Logo } from "../components/Shell";
import { Banner, Button, useToast } from "../components/ui";
import { cx, dayLabel } from "../lib/format";
import { useSession } from "../lib/session";

const ROLE_LABEL = { parent: "Families", teacher: "Teachers", coordinator: "School office" } as const;

export function SignIn() {
  const session = useSession();
  const nav = useNavigate();
  const toast = useToast();
  const scope = lastScope();
  const [copyKey, setCopyKey] = useState(`${scope.copyId}|${scope.date}`);
  const [copyId, date] = copyKey.split("|");

  if (session) return <Navigate to="/" replace />;

  const go = (token: string, label: string) => {
    setSession({ token, label, copyId, date });
    nav("/", { replace: true });
  };

  return (
    <div className="min-h-dvh px-4 py-10 md:py-16">
      <div className="mx-auto max-w-md">
        <Logo />
        <h1 className="mt-8 text-[26px] leading-tight font-bold tracking-[-0.015em]">One phone, every lesson.</h1>
        <p className="mt-2 text-ink-2">The school moves lessons around your family's phone. You decide who uses it.</p>

        <div className="mt-8">
          <label htmlFor="copy" className="text-[13px] font-bold text-ink-2">
            Demo day
          </label>
          <select
            id="copy"
            value={copyKey}
            onChange={(e) => setCopyKey(e.target.value)}
            className="mt-1.5 h-12 w-full rounded-control border border-line-strong bg-surface px-3 text-ink"
          >
            {COPIES.flatMap((c) =>
              c.dates.map((d, i) => (
                <option key={c.copyId + d} value={`${c.copyId}|${d}`}>
                  {c.label} · {dayLabel(d)}
                  {i > 0 ? " (next closure day)" : ""}
                </option>
              )),
            )}
          </select>
        </div>

        {IS_MOCK ? <MockAccounts copyId={copyId} onPick={go} /> : <CognitoForm onSignedIn={(t, u) => go(t, u)} />}

        {IS_MOCK && (
          <button
            onClick={() => {
              resetMock();
              toast("Demo data reset");
            }}
            className="mt-8 text-[13px] text-ink-3 underline underline-offset-2 hover:text-ink"
          >
            Reset demo data
          </button>
        )}
      </div>
    </div>
  );
}

function MockAccounts({ copyId, onPick }: { copyId: string; onPick: (token: string, label: string) => void }) {
  const groups = (["parent", "teacher", "coordinator"] as const).map((role) => ({
    role,
    items: MOCK_ACCOUNTS.filter((a) => a.role === role),
  }));
  return (
    <div className="mt-8 space-y-6">
      {groups.map((g) => (
        <section key={g.role}>
          <h2 className="mb-2 text-[13px] font-bold text-ink-2">{ROLE_LABEL[g.role]}</h2>
          <ul className="divide-y divide-line overflow-hidden rounded-card border border-line bg-surface">
            {g.items.map((a) => {
              const ok = a.copies.includes(copyId);
              return (
                <li key={a.token}>
                  <button
                    disabled={!ok}
                    aria-label={ok ? `Sign in as ${a.label}` : `${a.label}, not in this example`}
                    onClick={() => onPick(a.token, a.label)}
                    className={cx("flex h-14 w-full items-center justify-between px-4 text-left", ok ? "hover:bg-subtle" : "cursor-not-allowed text-ink-3")}
                  >
                    <span className="font-medium">{a.label}</span>
                    {ok ? <ArrowRight className="size-4.5 text-ink-3" aria-hidden /> : <span className="text-[13px]">Not in this example</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}

function CognitoForm({ onSignedIn }: { onSignedIn: (token: string, username: string) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      onSignedIn(await cognitoSignIn(username.trim(), password), username.trim());
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <form onSubmit={submit} className="mt-6 space-y-4">
      {error && <Banner tone="risk" title="Couldn't sign in">{error}</Banner>}
      <div>
        <label htmlFor="u" className="text-[13px] font-bold text-ink-2">Username</label>
        <input id="u" autoComplete="username" required value={username} onChange={(e) => setUsername(e.target.value)} className="mt-1.5 h-12 w-full rounded-control border border-line-strong bg-surface px-3" />
      </div>
      <div>
        <label htmlFor="p" className="text-[13px] font-bold text-ink-2">Password</label>
        <input id="p" type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} className="mt-1.5 h-12 w-full rounded-control border border-line-strong bg-surface px-3" />
      </div>
      <Button type="submit" variant="primary" size="xl" busy={busy}>Sign in</Button>
    </form>
  );
}
