import { lazy, Suspense, useEffect, useState } from "react";
import { ApiError, createSession, getMe, listProblems, logout } from "./api";
import type { CreateSessionResponse, Level, ProblemPublic, UserPublic } from "./generated/contracts";
import { History } from "./History";
import { SignIn } from "./SignIn";
import { Brand, Eyebrow, KaiFox, PillButton, panel, pill } from "./ui";

/** Level cards look like the mock's whiteboard blocks: coloured title bar, mono tag bar. */
const LEVELS: { id: Level; label: string; tags: [string, string]; blurb: string; bar: string }[] = [
  { id: "easy", label: "Easy", tags: ["35 min", "scale given"], blurb: "Supportive, with hints when you're stuck.", bar: "bg-geo-green text-[#111]" },
  { id: "medium", label: "Medium", tags: ["45 min", "ask for scale"], blurb: "Neutral. Hints only when you're clearly stuck.", bar: "bg-geo-blue text-white" },
  { id: "hard", label: "Hard", tags: ["60 min", "vague scope"], blurb: "Skeptical senior interviewer. No hints.", bar: "bg-geo-purple text-white" },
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
  | { state: "error"; message: string; needsSignIn: boolean };

function initialStart(): Start {
  const sessionId = new URLSearchParams(window.location.search).get("debrief");
  return sessionId ? { state: "debrief", sessionId } : { state: "idle" };
}

type Auth = { state: "loading" } | { state: "ready"; user: UserPublic | null } | { state: "error"; message: string };

/**
 * No sign-in needed to try Kai: the first interview starts as a guest. Sign-in is offered in the
 * header, and asked for once the free interview is used (the API answers 403).
 */
export function App() {
  const [auth, setAuth] = useState<Auth>({ state: "loading" });
  const [signingIn, setSigningIn] = useState(() => new URLSearchParams(window.location.search).has("auth_error"));

  function refresh() {
    getMe()
      .then((user) => setAuth({ state: "ready", user }))
      .catch((e: unknown) => setAuth({ state: "error", message: String(e) }));
  }

  useEffect(refresh, []);

  async function signOut() {
    await logout().catch(() => undefined); // signed out locally either way
    setAuth({ state: "ready", user: null });
  }

  if (auth.state === "loading") return null;
  if (auth.state === "error") {
    return <p className="px-6 py-10 text-geo-red">Couldn't reach the server: {auth.message}</p>;
  }
  if (signingIn) {
    return (
      <SignIn
        onSignedIn={() => {
          setSigningIn(false);
          refresh();
        }}
        onCancel={() => setSigningIn(false)}
      />
    );
  }
  return (
    <Workspace
      user={auth.user}
      onSignIn={() => setSigningIn(true)}
      onSignOut={() => void signOut()}
      onSessionStarted={refresh}
    />
  );
}

function Workspace(props: {
  user: UserPublic | null;
  onSignIn: () => void;
  onSignOut: () => void;
  onSessionStarted: () => void;
}) {
  const { user } = props;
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
      props.onSessionStarted(); // a first interview makes this browser a guest
      setStart({ state: "started", session });
    } catch (e) {
      const needsSignIn = e instanceof ApiError && e.status === 403;
      setStart({ state: "error", message: e instanceof Error ? e.message : String(e), needsSignIn });
    }
  }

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

  const member = user !== null && !user.is_guest;

  return (
    <div className="min-h-full">
      <header className="flex h-[60px] items-center justify-between gap-4 border-b border-hairline px-5">
        <Brand />
        <span className="flex min-w-0 items-center gap-3 text-sm">
          {member ? (
            <>
              {user.avatar_url && <img src={user.avatar_url} alt="" className="h-7 w-7 rounded-full" />}
              <span className="truncate text-ink-muted">{user.name || user.email}</span>
              <PillButton variant="danger" onClick={props.onSignOut}>
                Sign out
              </PillButton>
            </>
          ) : (
            <PillButton variant="outline" onClick={props.onSignIn}>
              Sign in
            </PillButton>
          )}
        </span>
      </header>

      <main className="mx-auto max-w-3xl px-4 py-10">
        <section className="flex items-center gap-4 rounded-panel border border-line bg-navy p-4">
          <div className="flex h-[68px] w-[68px] shrink-0 items-center justify-center rounded-card border border-line bg-page">
            <KaiFox speaking={false} />
          </div>
          <div>
            <p className="font-bold text-white">
              Kai <span className="ml-1 font-mono text-[11px] font-normal text-ink-eyebrow">Principal Interviewer</span>
            </p>
            <p className="mt-1 text-sm leading-5 text-ink-muted">
              Pick a level and a problem. I'll interview you by voice while you design on the whiteboard,
              then you get a scored debrief.
            </p>
          </div>
        </section>

        <Eyebrow className="mt-10">New interview</Eyebrow>
        <h1 className="mt-2 text-3xl font-bold">Choose your level</h1>

        <div className="mt-6 grid gap-3 sm:grid-cols-3" role="radiogroup" aria-label="Level">
          {LEVELS.map((l) => (
            <button
              key={l.id}
              role="radio"
              aria-checked={level === l.id}
              onClick={() => selectLevel(l.id)}
              className={`overflow-hidden rounded-card border-2 bg-panel text-left transition-[border-color,transform] active:scale-[0.99] ${
                level === l.id ? "border-white" : "border-transparent hover:border-line-input"
              }`}
            >
              <div className={`px-3 py-2 font-bold ${l.bar}`}>{l.label}</div>
              <div className="flex justify-between bg-card px-3 py-1.5 font-mono text-[11px] text-ink-muted">
                <span>{l.tags[0]}</span>
                <span className="text-white">{l.tags[1]}</span>
              </div>
              <p className="px-3 py-2.5 text-sm leading-5 text-ink-muted">{l.blurb}</p>
            </button>
          ))}
        </div>

        <label className="mt-6 block" htmlFor="problem">
          <Eyebrow>Problem</Eyebrow>
        </label>
        <select
          id="problem"
          value={problemId}
          onChange={(e) => setProblemId(e.target.value)}
          disabled={problems.state !== "ready"}
          className="mt-2 h-[38px] w-full rounded-pill border border-line-input bg-field px-3.5 text-sm text-white outline-none focus:border-ink-accent"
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

        <div className="mt-8 flex flex-wrap items-center gap-4">
          <button onClick={onStart} disabled={start.state === "starting"} className={`${pill.primary} h-11 px-6`}>
            {start.state === "starting" ? "Starting…" : "Start interview"}
          </button>
          {user === null && (
            <span className="text-sm text-ink-muted">No account needed for your first interview.</span>
          )}
        </div>

        {start.state === "error" && (
          <div className={`mt-4 flex flex-wrap items-center justify-between gap-3 p-4 ${panel}`} role="alert">
            <p className={`text-sm ${start.needsSignIn ? "text-white" : "text-geo-red"}`}>{start.message}</p>
            {start.needsSignIn && (
              <PillButton variant="primary" onClick={props.onSignIn}>
                Sign in
              </PillButton>
            )}
          </div>
        )}

        {user?.is_guest && start.state !== "error" && (
          <p className="mt-4 text-sm text-ink-muted">
            You're trying Kai as a guest.{" "}
            <button type="button" onClick={props.onSignIn} className="text-ink-accent hover:underline">
              Sign in
            </button>{" "}
            to keep your interviews and practise more.
          </p>
        )}

        {user !== null && (
          <History guest={user.is_guest} onOpen={(sessionId) => setStart({ state: "debrief", sessionId })} />
        )}
      </main>
    </div>
  );
}
