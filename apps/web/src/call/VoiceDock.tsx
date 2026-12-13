import { BarVisualizer, useLocalParticipant, useTrackToggle } from "@livekit/components-react";
import { Track } from "livekit-client";

/** Bottom-centre microphone dock (mock `.voice-dock`): your level, mic state, mute toggle. */
export function VoiceDock() {
  const { buttonProps, enabled } = useTrackToggle({ source: Track.Source.Microphone });
  const { localParticipant, microphoneTrack } = useLocalParticipant();
  const micRef = microphoneTrack
    ? { participant: localParticipant, source: Track.Source.Microphone, publication: microphoneTrack }
    : undefined;

  return (
    <div className="absolute bottom-[22px] left-1/2 z-20 flex -translate-x-1/2 items-center gap-3.5 rounded-pill border border-line bg-panel py-2 pr-3 pl-4">
      {micRef && enabled ? (
        <BarVisualizer
          trackRef={micRef}
          barCount={7}
          className="flex h-[22px] w-[54px] items-center gap-[3px] [&>span]:min-h-1 [&>span]:w-[3px] [&>span]:rounded-sm [&>span]:bg-geo-green"
        />
      ) : (
        <span className="flex h-[22px] w-[54px] items-center gap-[3px]" aria-hidden>
          {Array.from({ length: 7 }, (_, i) => (
            <span key={i} className="h-[3px] w-[3px] rounded-sm bg-line-input" />
          ))}
        </span>
      )}
      <span className="min-w-24 font-mono text-xs">{enabled ? "Mic live" : "Mic off"}</span>
      <button
        {...buttonProps}
        type="button"
        aria-label={enabled ? "Mute microphone" : "Unmute microphone"}
        className={`flex h-10 w-10 items-center justify-center rounded-full transition-[background-color,transform] duration-150 active:scale-95 ${
          enabled
            ? "bg-btn text-white hover:bg-btn-hover"
            : "border border-line-input bg-surface text-geo-red"
        }`}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <rect x="9" y="3" width="6" height="11" rx="3" />
          <path d="M5 11a7 7 0 0 0 14 0" />
          <line x1="12" y1="18" x2="12" y2="21" />
          {!enabled && <line x1="4" y1="4" x2="20" y2="20" />}
        </svg>
      </button>
    </div>
  );
}
