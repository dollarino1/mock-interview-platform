/* Generated from packages/core (Pydantic). Do not edit: npm run gen:types */

export type Phase = "intro" | "requirements" | "estimation" | "high_level" | "deep_dive" | "wrap_up";
export type Level = "easy" | "medium" | "hard";

/**
 * Wrapper so json-schema-to-typescript emits one file with every contract type.
 */
export interface Contracts {
  agent_message: PhaseUpdated | RequirementsUpdated;
  agent_topic: "kai.events";
  create_session_request: CreateSessionRequest;
  create_session_response: CreateSessionResponse;
  data_message: BoardUpdated | ChatMessage;
  data_topic: "kai.data";
  level: Level;
  problem: ProblemPublic;
}
/**
 * Agent -> browser: the interview phase and the clock. Sent on every phase change, at the end,
 * and when the browser (re)joins.
 *
 * Times are durations, not timestamps, so browser and agent clocks needn't agree: the browser
 * counts down from when it receives the message, and each update corrects any drift.
 */
export interface PhaseUpdated {
  finished: boolean;
  phase: Phase;
  phase_remaining_s: number;
  session_remaining_s: number;
  step: number;
  steps: number;
  type: "phase.updated";
  v: 1;
}
/**
 * Agent -> browser: the hidden requirements the candidate has learned so far, in reveal order.
 * The full list every time (idempotent, safe to resend when the browser rejoins).
 */
export interface RequirementsUpdated {
  /**
   * @maxItems 50
   */
  revealed: string[];
  type: "requirements.updated";
  v: 1;
}
export interface CreateSessionRequest {
  level: Level;
  problem_id?: string | null;
}
export interface CreateSessionResponse {
  livekit_url: string;
  problem: ProblemPublic;
  room: string;
  session_id: string;
  token: string;
}
/**
 * The part of a problem that may be shown to the candidate.
 */
export interface ProblemPublic {
  duration_min: number;
  id: string;
  level: Level;
  prompt: string;
  scale: {
    [k: string]: string | number;
  };
  title: string;
}
/**
 * Browser -> agent: the board changed (debounced). `rev` increases monotonically.
 */
export interface BoardUpdated {
  graph: DesignGraph;
  layout: {
    [k: string]: Point;
  };
  rev: number;
  type: "board.updated";
  v: 1;
}
export interface DesignGraph {
  /**
   * @maxItems 60
   */
  components: Component[];
  /**
   * @maxItems 120
   */
  connections: Connection[];
  /**
   * @maxItems 20
   */
  notes: Note[];
}
export interface Component {
  id: string;
  kind:
    "client" | "gateway" | "load_balancer" | "service" | "cache" | "database" | "queue" | "blob_store" | "cdn" | "box";
  label: string;
  /**
   * @maxItems 6
   */
  tags: string[];
}
/**
 * Edge between components. Field names match React Flow edges.
 */
export interface Connection {
  label: string;
  source: string;
  target: string;
}
/**
 * Free text on the board (a `note` node). Has an id so an edit is a change, not remove+add.
 */
export interface Note {
  id: string;
  text: string;
}
export interface Point {
  x: number;
  y: number;
}
/**
 * Browser -> agent: the candidate typed instead of speaking.
 */
export interface ChatMessage {
  text: string;
  type: "chat.message";
  v: 1;
}
