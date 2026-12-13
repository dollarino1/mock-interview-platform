import {
  DisconnectButton,
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  useVoiceAssistant,
} from "@livekit/components-react";
import { useState } from "react";
import { type PhaseClock, useAgentEvents, useNow } from "./agentEvents";
import { Board } from "./board/Board";
import { ChatDrawer } from "./call/ChatDrawer";
import { KaiCard } from "./call/KaiCard";
import { VoiceDock } from "./call/VoiceDock";
import type { CreateSessionResponse, ProblemPublic } from "./generated/contracts";
import { phaseLabel } from "./phases";
import { Brand, Eyebrow, panel, pill } from "./ui";

export function Interview({
  session,
  onLeave,
}: {
  session: CreateSessionResponse;
  onLeave: () => void;
}) {
  return (
    <LiveKitRoom
      serverUrl={session.livekit_url}
      token={session.token}
      connect
      audio
      video={false}
      onDisconnected={onLeave}
      className="flex h-full flex-col"
    >
      {/* Plays Kai's audio. StartAudio appears only if the browser blocked autoplay. */}
      <RoomAudioRenderer />
      <CallScreen problem={session.problem} />
    </LiveKitRoom>
  );
}

type Tab = "whiteboard" | "requirements";

/** The call screen, laid out like docs/design/reference-mock.html. */
function CallScreen({ problem }: { problem: ProblemPublic }) {
  const { agent } = useVoiceAssistant();
  const { clock, revealed } = useAgentEvents();
  const [tab, setTab] = useState<Tab>("whiteboard");
  const [chatOpen, setChatOpen] = useState(true);
  const [startedAt] = useState(() => Date.now());

  return (
    <>
      <header className="z-30 flex h-[60px] shrink-0 items-center justify-between gap-4 border-b border-hairline bg-page px-5">
        <div className="flex min-w-0 items-center gap-4">
          <Brand />
          <span className="h-5 w-px bg-line" />
          <span className="truncate text-[15px] font-bold">{problem.title}</span>
          <Timer durationMin={problem.duration_min} clock={clock} />
        </div>
        <nav
          className="flex items-center gap-1.5 rounded-pill border border-hairline bg-card p-1"
          aria-label="Workspace views"
        >
          {(["whiteboard", "requirements"] as const).map((t) => (
            <button
              key={t}
              type="button"
              onClick={() => setTab(t)}
              aria-pressed={tab === t}
              className={`rounded-pill px-3.5 py-1.5 text-sm transition-colors ${
                tab === t ? "bg-surface font-bold text-white" : "text-ink-muted hover:text-white"
              }`}
            >
              {t === "whiteboard" ? "Whiteboard" : "Requirements"}
            </button>
          ))}
        </nav>
        <div className="flex items-center gap-2.5">
          <StartAudio label="Click to hear Kai" className={pill.primary} />
          <button
            type="button"
            onClick={() => setChatOpen((o) => !o)}
            aria-expanded={chatOpen}
            className={chatOpen ? pill.outlineActive : pill.outline}
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
            </svg>
            Chat
          </button>
          <DisconnectButton className={pill.danger}>End</DisconnectButton>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <Board
          agentIdentity={agent?.identity}
          overlay={
            <>
              {tab === "requirements" ? (
                <RequirementsPanel problem={problem} revealed={revealed} />
              ) : (
                <PromptChip problem={problem} />
              )}
              <KaiCard />
              <VoiceDock />
            </>
          }
        />
        {chatOpen && <ChatDrawer startedAt={startedAt} onClose={() => setChatOpen(false)} />}
      </div>
    </>
  );
}

function mmss(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/**
 * Session countdown and current phase (mock `.timer-badge`), driven by Kai's `phase.updated`
 * messages. Until Kai's first update the full duration is shown, paused. The dot turns yellow when
 * a phase runs over its soft budget (Kai will move on shortly).
 */
function Timer({ durationMin, clock }: { durationMin: number; clock: PhaseClock | null }) {
  const now = useNow();
  let text = `${durationMin}:00`;
  let dot = "bg-ink-subtle";
  let title = "Starts when Kai joins";
  if (clock?.finished) {
    text = "Time's up";
    title = "The interview is over";
  } else if (clock) {
    const elapsed = (now - clock.receivedAt) / 1000;
    text = `${phaseLabel(clock.phase)} · ${mmss(clock.session_remaining_s - elapsed)}`;
    const over = clock.phase_remaining_s - elapsed <= 0;
    dot = over ? "bg-geo-yellow" : "bg-geo-green";
    title = `Step ${clock.step} of ${clock.steps}${over ? " · over its time, moving on soon" : ""}`;
  }
  return (
    <span
      className="inline-flex shrink-0 items-center gap-1.5 rounded-pill border border-line bg-card px-2.5 py-1 font-mono text-xs leading-4 text-ink-eyebrow"
      title={title}
      role="timer"
    >
      <span className={`h-[7px] w-[7px] rounded-full ${dot}`} />
      {text}
    </span>
  );
}

const REQ_ROW =
  "flex items-center justify-between gap-3 rounded-sm border border-hairline bg-card px-2.5 py-2 text-[13px]";

/**
 * Requirements tab (mock `.tab-panel`): the scale numbers the level gives, then the hidden
 * requirements Kai has told the candidate (all of them from the start on easy).
 */
function RequirementsPanel({ problem, revealed }: { problem: ProblemPublic; revealed: string[] }) {
  const scale = Object.entries(problem.scale);
  return (
    <div className={`absolute top-5 left-5 z-[16] max-h-[calc(100%-40px)] w-[340px] overflow-y-auto p-4 ${panel}`}>
      <Eyebrow>Scale &amp; Constraints</Eyebrow>
      {scale.length === 0 && revealed.length === 0 ? (
        <p className="mt-2.5 text-[13px] leading-[18px] text-ink-muted">
          No numbers given at this level. Ask Kai about scale and constraints; what you learn
          shows up here.
        </p>
      ) : (
        <ul className="mt-2.5 flex flex-col gap-2">
          {scale.map(([k, v]) => (
            <li key={k} className={REQ_ROW}>
              <span>{k.replaceAll("_", " ")}</span>
              <span className="font-mono text-[11px] text-geo-green">{v}</span>
            </li>
          ))}
          {revealed.map((r) => (
            <li key={r} className={REQ_ROW}>
              <span>{r}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** Mock `.prompt-chip`: the problem, collapsible so it doesn't cover the board. */
function PromptChip({ problem }: { problem: ProblemPublic }) {
  const [open, setOpen] = useState(true);
  return (
    <div className="absolute top-5 left-5 z-[15] max-w-[340px] rounded-card border border-line bg-panel px-3.5 py-2.5">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3"
      >
        <Eyebrow>Active problem · {problem.level}</Eyebrow>
        <span aria-hidden className="font-mono text-xs text-ink-eyebrow">
          {open ? "−" : "+"}
        </span>
      </button>
      {open && <p className="mt-1 text-[13px] leading-[18px]">{problem.prompt}</p>}
    </div>
  );
}
