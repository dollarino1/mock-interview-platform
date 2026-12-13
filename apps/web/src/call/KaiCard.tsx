import {
  type AgentState,
  BarVisualizer,
  useTranscriptions,
  useVoiceAssistant,
} from "@livekit/components-react";
import { KaiFox } from "../ui";

export function statusLabel(state: AgentState): string {
  switch (state) {
    case "disconnected":
      return "Disconnected";
    case "failed":
      return "Connection failed";
    case "connecting":
    case "pre-connect-buffering":
    case "initializing":
      return "Joining";
    case "idle":
    case "listening":
      return "Listening";
    case "thinking":
      return "Thinking";
    case "speaking":
      return "Speaking";
  }
}

/**
 * Kai on the canvas (mock `.pet-interviewer`): the fox, a status pill, Kai's latest line, and wave
 * bars that follow Kai's real audio level, so everything stops the moment speech is interrupted.
 */
export function KaiCard() {
  const { state, audioTrack, agent } = useVoiceAssistant();
  const transcriptions = useTranscriptions();
  const speaking = state === "speaking";
  const lastLine = [...transcriptions]
    .reverse()
    .find((t) => t.participantInfo.identity === agent?.identity)?.text;

  return (
    <section
      className="absolute top-5 right-5 z-[25] flex w-[316px] flex-col gap-3 rounded-panel border border-line bg-navy p-3.5"
      aria-label="Kai"
    >
      <div className="flex items-center gap-3">
        <div className="flex h-[68px] w-[68px] shrink-0 items-center justify-center overflow-hidden rounded-card border border-line bg-page">
          <KaiFox speaking={speaking} />
        </div>
        <div className="min-w-0 flex-1">
          <div className="mb-1 flex items-center justify-between gap-2">
            <span className="text-[15px] font-bold text-white">Kai</span>
            <span
              className={`rounded-pill border px-2 py-0.5 font-mono text-[10px] leading-[14px] tracking-[0.4px] uppercase ${
                speaking
                  ? "border-geo-blue bg-geo-blue/20 text-white"
                  : "border-line bg-surface text-ink-muted"
              }`}
              aria-live="polite"
            >
              {statusLabel(state)}
            </span>
          </div>
          <p className="font-mono text-[11px] leading-[15px] text-ink-eyebrow">Principal Interviewer</p>
        </div>
      </div>

      <div className="min-h-[76px] rounded-[10px] border border-line bg-panel p-3 text-sm leading-5" aria-live="polite">
        {lastLine ?? <span className="text-ink-subtle">Kai will greet you in a moment…</span>}
        {speaking && <span className="stream-cursor" aria-hidden />}
      </div>

      <BarVisualizer
        state={state}
        trackRef={audioTrack}
        barCount={5}
        className="flex h-4 items-center gap-[3px] [&>span]:min-h-1 [&>span]:w-[3px] [&>span]:rounded-sm [&>span]:bg-geo-purple [&>span[data-lk-highlighted=true]]:bg-geo-blue"
      />
    </section>
  );
}
