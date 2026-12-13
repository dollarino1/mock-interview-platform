import { useRoomContext } from "@livekit/components-react";
import { useEffect, useState } from "react";
import type { Contracts, Phase, PhaseUpdated, RequirementsUpdated } from "./generated/contracts";

/** Typed by the generated contracts, so a rename on the Python side fails the TS build. */
export const AGENT_TOPIC: Contracts["agent_topic"] = "kai.events";

/** Latest phase status plus the local time it arrived: countdowns run from there. */
export type PhaseClock = PhaseUpdated & { receivedAt: number };

export type AgentEvents = {
  /** Null until Kai's first phase update. */
  clock: PhaseClock | null;
  /** Hidden requirements the candidate has been told, in reveal order. */
  revealed: string[];
};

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
  const m = value as Record<string, unknown>;
  return (
    m.type === "phase.updated" &&
    typeof m.phase === "string" &&
    m.phase in PHASE_LABELS &&
    typeof m.session_remaining_s === "number" &&
    typeof m.phase_remaining_s === "number"
  );
}

function isRequirementsUpdated(value: unknown): value is RequirementsUpdated {
  const m = value as Record<string, unknown>;
  return (
    m.type === "requirements.updated" &&
    Array.isArray(m.revealed) &&
    m.revealed.every((r) => typeof r === "string")
  );
}

/** Everything Kai sends on `kai.events` (one handler per topic is allowed, so one hook). */
export function useAgentEvents(): AgentEvents {
  const room = useRoomContext();
  const [events, setEvents] = useState<AgentEvents>({ clock: null, revealed: [] });

  useEffect(() => {
    room.registerTextStreamHandler(AGENT_TOPIC, (reader) => {
      void reader.readAll().then((text) => {
        let parsed: unknown;
        try {
          parsed = JSON.parse(text);
        } catch {
          return;
        }
        if (typeof parsed !== "object" || parsed === null) return;
        if ((parsed as { v?: unknown }).v !== 1) return;
        if (isPhaseUpdated(parsed)) {
          const clock = { ...parsed, receivedAt: Date.now() };
          setEvents((e) => ({ ...e, clock }));
        } else if (isRequirementsUpdated(parsed)) {
          const { revealed } = parsed;
          setEvents((e) => ({ ...e, revealed }));
        }
      });
    });
    return () => room.unregisterTextStreamHandler(AGENT_TOPIC);
  }, [room]);

  return events;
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
