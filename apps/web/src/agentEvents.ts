import { useRoomContext } from "@livekit/components-react";
import { useEffect, useState } from "react";
import type { Contracts, PhaseUpdated, RequirementsUpdated } from "./generated/contracts";
import { isPhase } from "./phases";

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

/** The agent is trusted, but a malformed message must not crash the call screen. */
function isPhaseUpdated(value: unknown): value is PhaseUpdated {
  const m = value as Record<string, unknown>;
  return (
    m.type === "phase.updated" &&
    isPhase(m.phase) &&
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
