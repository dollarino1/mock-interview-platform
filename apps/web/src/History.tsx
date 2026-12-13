import { useEffect, useState } from "react";
import { getHistory } from "./api";
import type { SessionHistory, SessionSummary } from "./generated/contracts";
import { panel } from "./ui";

type Load = { state: "loading" } | { state: "ready"; history: SessionHistory } | { state: "error"; message: string };

const STATUS: Record<SessionSummary["debrief_status"], string> = {
  not_started: "no debrief",
  pending: "scoring…",
  running: "scoring…",
  failed: "scoring failed",
  done: "",
};

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/** The signed-in user's past interviews (newest first) and their usage against the daily caps. */
export function History({ onOpen, guest }: { onOpen: (sessionId: string) => void; guest: boolean }) {
  const [load, setLoad] = useState<Load>({ state: "loading" });

  useEffect(() => {
    const ctrl = new AbortController();
    getHistory(ctrl.signal)
      .then((history) => setLoad({ state: "ready", history }))
      .catch((e: unknown) => {
        if (!ctrl.signal.aborted) setLoad({ state: "error", message: String(e) });
      });
    return () => ctrl.abort();
  }, []);

  if (load.state === "loading") return null;
  if (load.state === "error") {
    return <p className="mt-10 text-sm text-geo-red">Couldn't load your interviews: {load.message}</p>;
  }
  const { sessions, usage } = load.history;

  return (
    <section className="mt-12">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-xl font-bold">Your interviews</h2>
        <p className="font-mono text-[11px] text-ink-eyebrow">
          {guest
            ? `${usage.sessions} of ${usage.session_limit} free interview used`
            : `${usage.sessions} of ${usage.session_limit} interviews in the last 24 h`}
        </p>
      </div>
      {sessions.length === 0 ? (
        <p className="mt-3 text-sm text-ink-muted">No interviews yet. Your debriefs will be listed here.</p>
      ) : (
        <ul className={`mt-3 divide-y divide-hairline overflow-hidden ${panel}`}>
          {sessions.map((s) => (
            <li key={s.session_id}>
              <button
                type="button"
                onClick={() => onOpen(s.session_id)}
                className="flex w-full items-center justify-between gap-4 px-4 py-3 text-left hover:bg-card"
              >
                <span className="min-w-0">
                  <span className="block truncate font-bold">{s.problem_title}</span>
                  <span className="text-xs text-ink-muted">
                    {s.level} · {when(s.created_at)}
                  </span>
                </span>
                <span className="shrink-0 font-mono text-sm">
                  {s.overall !== null ? (
                    <>
                      {s.overall.toFixed(1)}
                      <span className="text-ink-muted"> / 5</span>
                    </>
                  ) : (
                    <span className="text-xs text-ink-muted">{STATUS[s.debrief_status]}</span>
                  )}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
