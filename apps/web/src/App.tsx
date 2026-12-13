import { lazy, Suspense, useEffect, useState } from "react";
import { createSession, getMe, listProblems, logout } from "./api";
import type { CreateSessionResponse, Level, ProblemPublic, UserPublic } from "./generated/contracts";
import { History } from "./History";
import { SignIn } from "./SignIn";

const LEVELS: { id: Level; label: string; blurb: string }[] = [
  { id: "easy", label: "Easy", blurb: "35 min · scale given · supportive hints" },
  { id: "medium", label: "Medium", blurb: "45 min · ask for scale · hints when stuck" },
  { id: "hard", label: "Hard", blurb: "60 min · vague scope · skeptical interviewer" },
];

// The call screen pulls in WebRTC + React Flow; the level picker shouldn't wait for them.
const Interview = lazy(() => import("./Interview").then((m) => ({ default: m.Interview })));
const Debrief = lazy(() => import("./Debrief").then((m) => ({ default: m.Debrief })));

type Problems =
  | { state: "loading" }
  | { state: "ready"; items: ProblemPublic[] }
  | { state: "error"; message: string };

type Start =
  | { state: "idle" }
  | { state: "starting" }
  | { state: "started"; session: CreateSessionResponse }
  | { state: "debrief"; sessionId: string }
  | { state: "error"; message: string };

function initialStart(): Start {
  const sessionId = new URLSearchParams(window.location.search).get("debrief");
  return sessionId ? { state: "debrief", sessionId } : { state: "idle" };
}

type Auth =
  | { state: "loading" }
  | { state: "signed_out" }
  | { state: "signed_in"; user: UserPublic }
  | { state: "error"; message: string };

/** Everything needs a signed-in user (interviews and debriefs are per account). */
export function App() {
  const [auth, setAuth] = useState<Auth>({ state: "loading" });

  function refresh() {
    getMe()
      .then((user) => setAuth(user ? { state: "signed_in", user } : { state: "signed_out" }))
      .catch((e: unknown) => setAuth({ state: "error", message: String(e) }));
  }

  useEffect(refresh, []);

  async function signOut() {
    await logout().catch(() => undefined); // signed out locally either way
    setAuth({ state: "signed_out" });
  }

  switch (auth.state) {
    case "loading":
      return null;
    case "error":
      return <p className="px-6 py-10 text-geo-red">Couldn't reach the server: {auth.message}</p>;
    case "signed_out":
      return <SignIn onSignedIn={refresh} />;
    case "signed_in":
      return <Workspace user={auth.user} onSignOut={() => void signOut()} />;
  }
}

function Workspace({ user, onSignOut }: { user: UserPublic; onSignOut: () => void }) {
  const [level, setLevel] = useState<Level>("easy");
  const [problemId, setProblemId] = useState<string>(""); // "" = random
  const [problems, setProblems] = useState<Problems>({ state: "loading" });
  const [start, setStart] = useState<Start>(initialStart);

  // The debrief has a URL (?debrief=<session id>), so a reload or a bookmark finds it again.
  useEffect(() => {
    const url = new URL(window.location.href);
    if (start.state === "debrief") url.searchParams.set("debrief", start.sessionId);
    else url.searchParams.delete("debrief");
    window.history.replaceState(null, "", url);
  }, [start]);

  useEffect(() => {
    const ctrl = new AbortController();
    listProblems(level, ctrl.signal)
      .then((items) => setProblems({ state: "ready", items }))
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted) setProblems({ state: "error", message: String(e) });
      });
    return () => ctrl.abort();
  }, [level]);

  function selectLevel(next: Level) {
    if (next === level) return;
    setLevel(next);
    setProblemId("");
    setProblems({ state: "loading" });
  }

  async function onStart() {
    setStart({ state: "starting" });
    try {
      const session = await createSession({ level, problem_id: problemId || null });
      setStart({ state: "started", session });
    } catch (e) {
      setStart({ state: "error", message: e instanceof Error ? e.message : String(e) });
    }
  }

  const header = (
    <header className="flex h-14 items-center justify-between gap-4 border-b border-hairline px-6">
      <span>
        <span className="font-bold">System Design Mock</span>
        <span className="ml-3 text-sm text-ink-muted">with Kai</span>
      </span>
      <span className="flex min-w-0 items-center gap-3 text-sm">
        {user.avatar_url && <img src={user.avatar_url} alt="" className="h-7 w-7 rounded-full" />}
        <span className="truncate text-ink-muted">{user.name || user.email}</span>
        <button
          type="button"
          onClick={onSignOut}
          className="shrink-0 rounded-pill border border-line px-3 py-1 text-ink-muted hover:border-btn hover:text-ink"
        >
          Sign out
        </button>
      </span>
    </header>
  );

  if (start.state === "started") {
    return (
      // The call screen has its own top bar (title, timer, End) and fills the viewport.
      <div className="h-full overflow-hidden">
        <Suspense fallback={<p className="px-6 py-10 text-ink-muted">Connecting…</p>}>
          <Interview
            session={start.session}
            onLeave={() => setStart({ state: "debrief", sessionId: start.session.session_id })}
          />
        </Suspense>
      </div>
    );
  }

  if (start.state === "debrief") {
    return (
      <Suspense fallback={<p className="px-6 py-10 text-ink-muted">Loading your debrief…</p>}>
        <Debrief sessionId={start.sessionId} onDone={() => setStart({ state: "idle" })} />
      </Suspense>
    );
  }

  return (
    <div className="min-h-full">
      {header}

      <main className="mx-auto max-w-3xl px-4 py-10">
        <p className="font-mono text-xs uppercase tracking-widest text-ink-eyebrow">New interview</p>
        <h1 className="mt-2 text-3xl font-bold">Choose your level</h1>

        <div className="mt-6 grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Level">
          {LEVELS.map((l) => (
            <button
              key={l.id}
              role="radio"
              aria-checked={level === l.id}
              onClick={() => selectLevel(l.id)}
              className={`rounded-card border p-4 text-left transition-colors ${
                level === l.id ? "border-btn bg-navy" : "border-line bg-panel hover:border-line-input"
              }`}
            >
              <div className="font-bold">{l.label}</div>
              <div className="mt-1 text-sm text-ink-muted">{l.blurb}</div>
            </button>
          ))}
        </div>

        <label className="mt-6 block text-sm text-ink-muted" htmlFor="problem">
          Problem
        </label>
        <select
          id="problem"
          value={problemId}
          onChange={(e) => setProblemId(e.target.value)}
          disabled={problems.state !== "ready"}
          className="mt-2 w-full rounded-sm border border-line-input bg-field px-3 py-2"
        >
          <option value="">Surprise me</option>
          {problems.state === "ready" &&
            problems.items.map((p) => (
              <option key={p.id} value={p.id}>
                {p.title}
              </option>
            ))}
        </select>
        {problems.state === "error" && (
          <p className="mt-2 text-sm text-geo-red">Couldn't load problems: {problems.message}</p>
        )}

        <button
          onClick={onStart}
          disabled={start.state === "starting"}
          className="mt-8 rounded-pill bg-btn px-6 py-3 font-bold transition-colors hover:bg-btn-hover disabled:opacity-60"
        >
          {start.state === "starting" ? "Starting…" : "Start interview"}
        </button>

        {start.state === "error" && <p className="mt-4 text-geo-red">{start.message}</p>}

        <History onOpen={(sessionId) => setStart({ state: "debrief", sessionId })} />
      </main>
    </div>
  );
}
