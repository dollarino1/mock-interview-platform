import {
  type AgentState,
  BarVisualizer,
  DisconnectButton,
  LiveKitRoom,
  RoomAudioRenderer,
  StartAudio,
  TrackToggle,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { Track } from "livekit-client";
import { useEffect, useRef } from "react";
import type { CreateSessionResponse, ProblemPublic } from "./generated/contracts";

const CAPTION_LINES = 6;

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
      return { label: "Kai is joining…", dot: "bg-geo-yellow" };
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
      className="mx-auto max-w-3xl px-4 py-10"
    >
      {/* Plays Kai's audio. StartAudio appears only if the browser blocked autoplay. */}
      <RoomAudioRenderer />
      <StartAudio
        label="Click to hear Kai"
        className="mb-4 rounded-pill bg-btn px-5 py-2 font-bold"
      />
      <CallPanel problem={session.problem} />
    </LiveKitRoom>
  );
}

function CallPanel({ problem }: { problem: ProblemPublic }) {
  const { state, audioTrack, agent } = useVoiceAssistant();
  const transcriptions = useTranscriptions();
  const status = statusOf(state);

  const captionsEnd = useRef<HTMLDivElement>(null);
  useEffect(() => {
    captionsEnd.current?.scrollIntoView({ block: "nearest" });
  }, [transcriptions]);

  return (
    <>
      <section className="rounded-panel border border-line bg-panel p-6">
        <p className="font-mono text-xs uppercase tracking-widest text-ink-eyebrow">
          {problem.level} · {problem.duration_min} min
        </p>
        <h1 className="mt-2 text-2xl font-bold">{problem.title}</h1>
        <p className="mt-2 text-ink-muted">{problem.prompt}</p>
      </section>

      <section className="mt-4 rounded-panel border border-line bg-card p-6">
        <div className="flex items-center justify-between">
          <span className="font-bold">Kai</span>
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
          className="mt-4 flex h-16 items-center justify-center gap-1.5 [&>span]:w-2 [&>span]:rounded-full [&>span]:bg-surface [&>span[data-lk-highlighted=true]]:bg-geo-blue"
        />

        <div
          className="mt-4 max-h-56 space-y-2 overflow-y-auto rounded-sm bg-chat p-4 text-sm"
          aria-label="Captions"
        >
          {transcriptions.length === 0 && <p className="text-ink-subtle">Captions appear here.</p>}
          {transcriptions.slice(-CAPTION_LINES).map((t) => {
            const isKai = t.participantInfo.identity === agent?.identity;
            return (
              <p key={t.streamInfo.id}>
                <span className={`font-bold ${isKai ? "text-ink-accent" : "text-ink-eyebrow"}`}>
                  {isKai ? "Kai" : "You"}:
                </span>{" "}
                {t.text}
              </p>
            );
          })}
          <div ref={captionsEnd} />
        </div>
      </section>

      <div className="mt-6 flex gap-3">
        <TrackToggle
          source={Track.Source.Microphone}
          className="rounded-pill border border-btn-outline px-5 py-2 font-bold hover:border-btn [&>svg]:mr-2 [&>svg]:inline"
        >
          Mic
        </TrackToggle>
        <DisconnectButton className="rounded-pill bg-geo-red/80 px-5 py-2 font-bold hover:bg-geo-red">
          End interview
        </DisconnectButton>
      </div>
    </>
  );
}
