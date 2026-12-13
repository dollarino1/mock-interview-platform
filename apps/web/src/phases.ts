import type { Phase } from "./generated/contracts";

/** Display names for interview phases (no LiveKit import: the debrief page uses these too). */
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

export function isPhase(value: unknown): value is Phase {
  return typeof value === "string" && value in PHASE_LABELS;
}
