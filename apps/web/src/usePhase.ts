import { useRoomContext } from "@livekit/components-react";
import { useEffect, useState } from "react";
import type { Contracts, Phase, PhaseUpdated } from "./generated/contracts";

/** Typed by the generated contracts, so a rename on the Python side fails the TS build. */
export const AGENT_TOPIC: Contracts["agent_topic"] = "kai.events";

/** Latest phase status plus the local time it arrived: countdowns run from there. */
export type PhaseClock = PhaseUpdated & { receivedAt: number };

const PHASE_LABELS: Record<Phase, string> = {
  intro: "Intro",
  requirements: "Requirements",
  estimation: "Estimation",
  high_level: "High-level design",
  deep_dive: "Deep dive",
  wrap_up: "Wrap-up",
};

export function phaseLabel(phase: Phase): string {
  return PHASE_LABELS[phase];
}

/** The agent is trusted, but a malformed message must not crash the call screen. */
function isPhaseUpdated(value: unknown): value is PhaseUpdated {
  if (typeof value !== "object" || value === null) return false;
  const m = value as Record<string, unknown>;
  return (
    m.v === 1 &&
    m.type === "phase.updated" &&
    typeof m.phase === "string" &&
    m.phase in PHASE_LABELS &&
    typeof m.session_remaining_s === "number" &&
    typeof m.phase_remaining_s === "number"
  );
}

/** Phase updates from Kai on `kai.events`. Null until the agent's first update arrives. */
export function usePhase(): PhaseClock | null {
  const room = useRoomContext();
  const [clock, setClock] = useState<PhaseClock | null>(null);

  useEffect(() => {
    room.registerTextStreamHandler(AGENT_TOPIC, (reader) => {
      void reader.readAll().then((text) => {
        let parsed: unknown;
        try {
          parsed = JSON.parse(text);
        } catch {
          return;
        }
        if (isPhaseUpdated(parsed)) setClock({ ...parsed, receivedAt: Date.now() });
      });
    });
    return () => room.unregisterTextStreamHandler(AGENT_TOPIC);
  }, [room]);

  return clock;
}

/** Re-renders every second while mounted. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}
