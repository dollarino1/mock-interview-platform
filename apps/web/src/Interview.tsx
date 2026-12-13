import {
  type AgentState,
  BarVisualizer,
  DisconnectButton,
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  TrackToggle,
  useRoomContext,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { Track } from "livekit-client";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { Board } from "./board/Board";
import { DATA_TOPIC } from "./board/usePublishBoard";
import type { ChatMessage, CreateSessionResponse, ProblemPublic } from "./generated/contracts";
import { type PhaseClock, useAgentEvents, useNow } from "./agentEvents";
import { phaseLabel } from "./phases";

/** Within this distance of the bottom, the captions keep following new lines. */
const PIN_SLACK_PX = 40;

type Caption = { id: string; at: number; who: "kai" | "you"; text: string };

type Status = { label: string; dot: string };

function statusOf(state: AgentState): Status {
  switch (state) {
    case "disconnected":
      return { label: "Disconnected", dot: "bg-ink-subtle" };
    case "failed":
      return { label: "Connection failed", dot: "bg-geo-red" };
    case "connecting":
    case "pre-connect-buffering":
    case "initializing":
      return { label: "Joining…", dot: "bg-geo-yellow" };
    case "idle":
    case "listening":
      return { label: "Listening", dot: "bg-geo-green" };
    case "thinking":
      return { label: "Thinking", dot: "bg-geo-purple" };
    case "speaking":
      return { label: "Speaking", dot: "bg-geo-blue" };
  }
}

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

function CallScreen({ problem }: { problem: ProblemPublic }) {
  const { agent } = useVoiceAssistant();
  const { clock, revealed } = useAgentEvents();
  const [tab, setTab] = useState<Tab>("whiteboard");
  return (
    <>
      <header className="z-30 flex h-[60px] shrink-0 items-center justify-between gap-4 border-b border-hairline bg-page px-5">
        <div className="flex min-w-0 items-center gap-4">
          <span className="text-lg font-bold tracking-tight">System Design Mock</span>
          <span className="h-5 w-px bg-hairline" />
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
                tab === t ? "bg-surface font-bold text-ink" : "text-ink-muted hover:text-ink"
              }`}
            >
              {t === "whiteboard" ? "Whiteboard" : "Requirements"}
            </button>
          ))}
        </nav>
        <div className="flex items-center gap-2.5">
          <StartAudio
            label="Click to hear Kai"
            className="h-[38px] rounded-pill bg-btn px-[18px] text-sm font-bold"
          />
          <DisconnectButton className="h-[38px] rounded-pill border border-line px-[18px] text-sm text-ink-muted transition-colors hover:border-geo-red hover:text-geo-red">
            End
          </DisconnectButton>
        </div>
      </header>

      <div className="flex min-h-0 flex-1">
        <Board
          agentIdentity={agent?.identity}
          overlay={
            tab === "requirements" ? (
              <RequirementsPanel problem={problem} revealed={revealed} />
            ) : (
              <PromptChip problem={problem} />
            )
          }
        />
        <KaiPanel />
      </div>
    </>
  );
}

function mmss(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/**
 * Session countdown and current phase, driven by Kai's `phase.updated` messages. Until Kai's first
 * update the full duration is shown, paused. The dot turns yellow when a phase runs over its soft
 * budget (Kai will move on shortly).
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
      className="inline-flex shrink-0 items-center gap-1.5 rounded-pill border border-line bg-card px-2.5 py-1 font-mono text-xs text-ink-eyebrow"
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
 * Requirements tab (docs/DESIGN.md): the scale numbers the level gives, then the hidden
 * requirements Kai has told the candidate (all of them from the start on easy).
 */
function RequirementsPanel({ problem, revealed }: { problem: ProblemPublic; revealed: string[] }) {
  const scale = Object.entries(problem.scale);
  return (
    <div className="absolute top-5 left-5 z-[5] max-h-[calc(100%-40px)] w-[340px] overflow-y-auto rounded-panel border border-line bg-panel p-4">
      <p className="font-mono text-[11px] tracking-[0.3px] text-ink-eyebrow uppercase">
        Scale &amp; Constraints
      </p>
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

function PromptChip({ problem }: { problem: ProblemPublic }) {
  const [open, setOpen] = useState(true);
  const scale = Object.entries(problem.scale);
  return (
    <div className="absolute top-5 left-5 z-[5] max-w-[340px] rounded-card border border-line bg-panel px-3.5 py-2.5">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 font-mono text-[11px] tracking-[0.3px] text-ink-eyebrow uppercase"
      >
        Active problem · {problem.level}
        <span aria-hidden>{open ? "−" : "+"}</span>
      </button>
      {open && (
        <>
          <p className="mt-1 text-[13px] leading-[18px]">{problem.prompt}</p>
          {scale.length > 0 && (
            <ul className="mt-2 space-y-0.5 font-mono text-[11px] text-ink-muted">
              {scale.map(([k, v]) => (
                <li key={k}>
                  {k.replaceAll("_", " ")}: <span className="text-ink">{v}</span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  );
}

function KaiPanel() {
  const { state, audioTrack, agent } = useVoiceAssistant();
  const transcriptions = useTranscriptions();
  const [typed, setTyped] = useState<Caption[]>([]);
  const status = statusOf(state);

  // Spoken captions and typed replies, oldest first. The whole session stays scrollable.
  const captions: Caption[] = [
    ...transcriptions.map(
      (t): Caption => ({
        id: t.streamInfo.id,
        at: t.streamInfo.timestamp,
        who: t.participantInfo.identity === agent?.identity ? "kai" : "you",
        text: t.text,
      }),
    ),
    ...typed,
  ].sort((a, b) => a.at - b.at);

  // Follow new lines only while the reader is at the bottom; don't yank them back mid-scroll.
  const captionsBox = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useEffect(() => {
    const box = captionsBox.current;
    if (box && pinned.current) box.scrollTop = box.scrollHeight;
  }, [transcriptions, typed]);

  return (
    <aside className="flex w-80 shrink-0 flex-col border-l border-hairline bg-card" aria-label="Kai">
      <div className="flex items-center justify-between px-5 pt-5">
        <div>
          <p className="font-bold">Kai</p>
          <p className="text-xs text-ink-subtle">Principal interviewer</p>
        </div>
        <span
          className="flex items-center gap-2 rounded-pill bg-surface px-3 py-1 text-sm"
          aria-live="polite"
        >
          <span className={`h-2 w-2 rounded-full ${status.dot}`} />
          {status.label}
        </span>
      </div>

      {/* Bars follow Kai's real audio level, so they stop the instant speech is interrupted. */}
      <BarVisualizer
        state={state}
        trackRef={audioTrack}
        barCount={7}
        className="mx-5 mt-4 flex h-12 items-center justify-center gap-1.5 [&>span]:w-2 [&>span]:rounded-full [&>span]:bg-surface [&>span[data-lk-highlighted=true]]:bg-geo-blue"
      />

      <div
        ref={captionsBox}
        onScroll={(e) => {
          const box = e.currentTarget;
          pinned.current = box.scrollHeight - box.scrollTop - box.clientHeight < PIN_SLACK_PX;
        }}
        className="mx-5 mt-4 min-h-0 flex-1 space-y-2 overflow-y-auto rounded-sm bg-chat p-4 text-sm"
        aria-label="Captions"
      >
        {captions.length === 0 && <p className="text-ink-subtle">Captions appear here.</p>}
        {captions.map((c) => (
          <p key={c.id}>
            <span className={`font-bold ${c.who === "kai" ? "text-ink-accent" : "text-ink-eyebrow"}`}>
              {c.who === "kai" ? "Kai" : "You"}:
            </span>{" "}
            {c.text}
          </p>
        ))}
      </div>

      <TypeInstead
        agentIdentity={agent?.identity}
        onSent={(text) =>
          setTyped((prev) => [...prev, { id: crypto.randomUUID(), at: Date.now(), who: "you", text }])
        }
      />

      <div className="flex items-center gap-3 border-t border-hairline px-5 py-4">
        <TrackToggle
          source={Track.Source.Microphone}
          className="rounded-pill border border-btn-outline px-4 py-2 text-sm font-bold hover:border-btn [&>svg]:mr-2 [&>svg]:inline"
        >
          Mic
        </TrackToggle>
        <span className="text-xs text-ink-subtle">Speak any time; Kai stops when you talk.</span>
      </div>
    </aside>
  );
}

/** Typed reply, for when speaking isn't an option. Sent as `chat.message` on the data topic. */
function TypeInstead({
  agentIdentity,
  onSent,
}: {
  agentIdentity: string | undefined;
  onSent: (text: string) => void;
}) {
  const room = useRoomContext();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function send(e: FormEvent) {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || !agentIdentity) return;
    const msg: ChatMessage = { v: 1, type: "chat.message", text: trimmed.slice(0, 4000) };
    try {
      await room.localParticipant.sendText(JSON.stringify(msg), {
        topic: DATA_TOPIC,
        destinationIdentities: [agentIdentity],
      });
      setText("");
      setError(null);
      onSent(msg.text);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <form onSubmit={send} className="mx-5 mt-3">
      <input
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder={agentIdentity ? "Type to Kai…" : "Waiting for Kai…"}
        disabled={!agentIdentity}
        maxLength={4000}
        className="w-full rounded-pill border border-line-input bg-field px-4 py-2 text-sm outline-none focus:border-btn disabled:opacity-50"
        aria-label="Type a reply to Kai"
      />
      {error && <p className="mt-1 text-xs text-geo-red">Not sent: {error}</p>}
    </form>
  );
}
