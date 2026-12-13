import { Background, BackgroundVariant, ConnectionMode, Controls, ReactFlow } from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Fragment, type ReactNode, useEffect, useMemo, useState } from "react";
import { getDebrief } from "./api";
import { defaultEdgeOptions, EdgeMarkerDefs } from "./board/edgeStyle";
import { fromDesignGraph } from "./board/model";
import { nodeTypes } from "./board/nodes";
import type { DebriefView, Evidence, PhaseRecord } from "./generated/contracts";
import { phaseLabel } from "./phases";

const POLL_MS = 3000;
/** The agent reports the session finished a few seconds after the call ends; past this, say so. */
const SLOW_AFTER_MS = 3 * 60 * 1000;

type Load = { state: "loading" } | { state: "ready"; view: DebriefView } | { state: "error"; message: string };

function mmss(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

const titleCase = (id: string) => id.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

/** Polls the debrief until it is scored (or failed): the record shows at once, scores later. */
function useDebrief(sessionId: string): { load: Load; slow: boolean } {
  const [load, setLoad] = useState<Load>({ state: "loading" });
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const ctrl = new AbortController();
    const started = Date.now();
    let timer = 0;
    const tick = async () => {
      try {
        const view = await getDebrief(sessionId, ctrl.signal);
        setLoad({ state: "ready", view });
        if (view.status === "done" || view.status === "failed") return;
      } catch (e) {
        if (ctrl.signal.aborted) return;
        setLoad({ state: "error", message: e instanceof Error ? e.message : String(e) });
      }
      setSlow(Date.now() - started > SLOW_AFTER_MS);
      timer = window.setTimeout(() => void tick(), POLL_MS);
    };
    void tick();
    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
    };
  }, [sessionId]);
  return { load, slow };
}

export function Debrief({ sessionId, onDone }: { sessionId: string; onDone: () => void }) {
  const { load, slow } = useDebrief(sessionId);
  const [boardIndex, setBoardIndex] = useState<number | null>(null);
  const [focusLine, setFocusLine] = useState<number | null>(null);

  if (load.state !== "ready") {
    return (
      <Shell onDone={onDone}>
        <p className="py-10 text-ink-muted">
          {load.state === "loading" ? "Loading your debrief…" : `Couldn't load the debrief: ${load.message}`}
        </p>
      </Shell>
    );
  }
  const view = load.view;

  function showEvidence(e: Evidence) {
    if (e.source === "board") {
      const i = view.boards.findIndex((b) => b.rev === e.ref);
      if (i >= 0) setBoardIndex(i);
      document.getElementById("board-replay")?.scrollIntoView({ behavior: "smooth", block: "start" });
    } else {
      setFocusLine(e.ref);
      document.getElementById(`t-${e.ref}`)?.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }

  return (
    <Shell onDone={onDone}>
      <section className="flex flex-wrap items-end justify-between gap-6">
        <div>
          <p className="font-mono text-xs tracking-widest text-ink-eyebrow uppercase">
            Debrief · {view.problem.level}
          </p>
          <h1 className="mt-2 text-3xl font-bold">{view.problem.title}</h1>
          <StatusLine view={view} slow={slow} />
        </div>
        {view.overall !== null && (
          <div className="text-right">
            <p className="font-mono text-xs tracking-widest text-ink-eyebrow uppercase">Overall</p>
            <p className="font-mono text-4xl font-bold">
              {view.overall.toFixed(1)}
              <span className="text-lg text-ink-muted"> / 5</span>
            </p>
          </div>
        )}
      </section>

      {view.debrief && (
        <>
          <p className="mt-6 leading-relaxed">{view.debrief.summary}</p>
          <div className="mt-6 grid gap-4 sm:grid-cols-2">
            <ListCard title="Strengths" items={view.debrief.strengths} tone="text-geo-green" />
            <ListCard title="Gaps" items={view.debrief.gaps} tone="text-geo-orange" empty="None worth noting." />
          </div>
          <h2 className="mt-10 text-xl font-bold">Scores</h2>
          <div className="mt-4 grid gap-3">
            {view.debrief.scores.map((s) => (
              <article key={s.dimension} className="rounded-card border border-line bg-panel p-4">
                <div className="flex items-baseline justify-between gap-4">
                  <div>
                    <h3 className="font-bold">{titleCase(s.dimension)}</h3>
                    <p className="text-sm text-ink-muted">
                      {view.dimensions.find((d) => d.id === s.dimension)?.assesses}
                    </p>
                  </div>
                  <Dots score={s.score} />
                </div>
                <p className="mt-3 text-[15px] leading-relaxed">{s.rationale}</p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {s.evidence.map((e, i) => (
                    <button
                      key={i}
                      type="button"
                      onClick={() => showEvidence(e)}
                      className="max-w-full truncate rounded-pill border border-line bg-card px-3 py-1 text-left text-xs text-ink-muted hover:border-btn hover:text-ink"
                      title={e.quote}
                    >
                      <span className="font-mono text-ink-accent">
                        {e.source === "board" ? "B" : "T"}
                        {e.ref}
                      </span>{" "}
                      “{e.quote}”
                    </button>
                  ))}
                </div>
              </article>
            ))}
          </div>
        </>
      )}

      <div className="mt-10 grid gap-4 sm:grid-cols-2">
        <Card title="Hidden requirements">
          <ul className="space-y-2 text-sm">
            {view.requirements.map((r) => (
              <li key={r.number} className="flex items-start justify-between gap-3">
                <span>{r.text}</span>
                <span
                  className={`shrink-0 font-mono text-xs ${r.revealed_ms === null ? "text-geo-orange" : "text-geo-green"}`}
                >
                  {r.revealed_ms === null ? "never came up" : `at ${mmss(r.revealed_ms)}`}
                </span>
              </li>
            ))}
          </ul>
        </Card>
        <ListCard title="A strong answer includes" items={view.strong_answer_includes} tone="text-ink-accent" />
      </div>

      <BoardReplay view={view} index={boardIndex} onIndex={setBoardIndex} />
      <Transcript view={view} focus={focusLine} />
    </Shell>
  );
}

function Shell({ children, onDone }: { children: ReactNode; onDone: () => void }) {
  return (
    <div className="min-h-full">
      <header className="flex h-14 items-center justify-between border-b border-hairline px-6">
        <span className="font-bold">System Design Mock</span>
        <button
          type="button"
          onClick={onDone}
          className="rounded-pill border border-line px-4 py-1.5 text-sm text-ink-muted hover:border-btn hover:text-ink"
        >
          New interview
        </button>
      </header>
      <main className="mx-auto max-w-4xl px-4 py-10">{children}</main>
    </div>
  );
}

function StatusLine({ view, slow }: { view: DebriefView; slow: boolean }) {
  const text: Record<DebriefView["status"], string> = {
    not_started: slow
      ? "The interviewer never reported this session finished, so it hasn't been scored."
      : "Wrapping up the session…",
    pending: "Scoring your interview…",
    running: "Scoring your interview… this takes about a minute.",
    done: "",
    failed: `Scoring failed: ${view.error ?? "unknown error"}. Your transcript and board are below.`,
  };
  if (!text[view.status]) return null;
  return (
    <p className={`mt-2 text-sm ${view.status === "failed" ? "text-geo-red" : "text-ink-muted"}`} role="status">
      {text[view.status]}
    </p>
  );
}

function Dots({ score }: { score: number }) {
  return (
    <span className="flex shrink-0 items-center gap-1" aria-label={`${score} out of 5`}>
      {[1, 2, 3, 4, 5].map((i) => (
        <span key={i} className={`h-2.5 w-2.5 rounded-full ${i <= score ? "bg-geo-blue" : "bg-surface"}`} />
      ))}
      <span className="ml-2 font-mono text-sm">{score}</span>
    </span>
  );
}

function Card({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-card border border-line bg-panel p-4">
      <h2 className="font-mono text-xs tracking-widest text-ink-eyebrow uppercase">{title}</h2>
      <div className="mt-3">{children}</div>
    </section>
  );
}

function ListCard(props: { title: string; items: string[]; tone: string; empty?: string }) {
  return (
    <Card title={props.title}>
      {props.items.length === 0 ? (
        <p className="text-sm text-ink-muted">{props.empty}</p>
      ) : (
        <ul className="space-y-2 text-sm">
          {props.items.map((item) => (
            <li key={item} className="flex gap-2">
              <span className={props.tone} aria-hidden>
                •
              </span>
              {item}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}

/** The whiteboard, revision by revision. */
function BoardReplay(props: { view: DebriefView; index: number | null; onIndex: (i: number) => void }) {
  const { boards } = props.view;
  const index = props.index ?? boards.length - 1; // the final board until the reader picks one
  const board = boards[index];
  const flow = useMemo(() => (board ? fromDesignGraph(board.graph, board.layout) : null), [board]);

  return (
    <section id="board-replay" className="mt-10 scroll-mt-4">
      <h2 className="text-xl font-bold">Board replay</h2>
      {!board || !flow ? (
        <p className="mt-3 text-sm text-ink-muted">Nothing was drawn on the board.</p>
      ) : (
        <>
          <div className="mt-3 flex items-center gap-4">
            <input
              type="range"
              min={0}
              max={boards.length - 1}
              value={index}
              onChange={(e) => props.onIndex(Number(e.target.value))}
              className="flex-1"
              aria-label="Board revision"
            />
            <span className="shrink-0 font-mono text-sm text-ink-muted">
              B{board.rev} · {mmss(board.created_ms)}
            </span>
          </div>
          <div className="relative mt-3 h-[420px] overflow-hidden rounded-card border border-line">
            <EdgeMarkerDefs />
            <ReactFlow
              key={board.rev} /* refit for each revision */
              nodes={flow.nodes}
              edges={flow.edges}
              nodeTypes={nodeTypes}
              defaultEdgeOptions={defaultEdgeOptions}
              connectionMode={ConnectionMode.Loose} /* every handle is a "source", as on the live board */
              nodesDraggable={false}
              nodesConnectable={false}
              elementsSelectable={false}
              fitView
              fitViewOptions={{ maxZoom: 1 }}
              colorMode="dark"
              proOptions={{ hideAttribution: true }}
              aria-label={`Board at revision ${board.rev}`}
            >
              <Background variant={BackgroundVariant.Dots} gap={24} size={1.25} color="#242124" bgColor="#020002" />
              <Controls showInteractive={false} position="bottom-left" />
            </ReactFlow>
          </div>
        </>
      )}
    </section>
  );
}

function phaseNote(p: PhaseRecord): string {
  if (p.event === "finish") return "Interview ended";
  const why = { start: "", signal: "", time: " (time ran out on the previous part)", deadline: " (interview clock)" };
  return `${phaseLabel(p.phase)}${why[p.reason]}`;
}

/** Numbered like the evidence (T12), with phase changes marked where they happened. */
function Transcript({ view, focus }: { view: DebriefView; focus: number | null }) {
  type Row = { at: number; key: string; node: ReactNode };
  const rows: Row[] = [
    ...view.phases.map((p) => ({
      at: p.at_ms,
      key: `p-${p.seq}`,
      node: (
        <li className="pt-3 font-mono text-[11px] tracking-[0.3px] text-ink-eyebrow uppercase">
          {mmss(p.at_ms)} · {phaseNote(p)}
        </li>
      ),
    })),
    ...view.transcript.map((t) => ({
      at: t.created_ms,
      key: `t-${t.seq}`,
      node: (
        <li
          id={`t-${t.seq}`}
          className={`flex gap-3 rounded-sm px-2 py-1 ${t.seq === focus ? "bg-navy" : ""}`}
        >
          <span className="w-10 shrink-0 font-mono text-xs leading-6 text-ink-subtle">T{t.seq}</span>
          <span className="leading-6">
            <span className={`font-bold ${t.speaker === "kai" ? "text-ink-accent" : "text-ink-eyebrow"}`}>
              {t.speaker === "kai" ? "Kai" : "You"}:
            </span>{" "}
            {t.text}
          </span>
        </li>
      ),
    })),
  ].sort((a, b) => a.at - b.at);

  return (
    <section className="mt-10">
      <h2 className="text-xl font-bold">Transcript</h2>
      {rows.length === 0 ? (
        <p className="mt-3 text-sm text-ink-muted">Nothing was said.</p>
      ) : (
        <ol className="mt-3 space-y-1 text-sm">
          {rows.map((r) => (
            <Fragment key={r.key}>{r.node}</Fragment>
          ))}
        </ol>
      )}
    </section>
  );
}
