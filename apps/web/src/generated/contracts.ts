/* Generated from packages/core (Pydantic). Do not edit: npm run gen:types */

export type Phase = "intro" | "requirements" | "estimation" | "high_level" | "deep_dive" | "wrap_up";
export type Level = "easy" | "medium" | "hard";

/**
 * Wrapper so json-schema-to-typescript emits one file with every contract type.
 */
export interface Contracts {
  agent_message: PhaseUpdated | RequirementsUpdated;
  agent_topic: "kai.events";
  auth_config: AuthConfig;
  create_session_request: CreateSessionRequest;
  create_session_response: CreateSessionResponse;
  data_message: BoardUpdated | ChatMessage;
  data_topic: "kai.data";
  debrief_view: DebriefView;
  level: Level;
  problem: ProblemPublic;
  session_history: SessionHistory;
  user: UserPublic;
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
/**
 * GET /api/auth/config: which sign-in options this deployment offers.
 */
export interface AuthConfig {
  dev_login: boolean;
  providers: ("github" | "google")[];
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
/**
 * GET /api/sessions/{id}/debrief: everything the debrief page shows. Scores arrive once the
 * scoring job is done; the session record (transcript, board, phases) is there from the start.
 */
export interface DebriefView {
  boards: BoardRevision[];
  debrief: Debrief | null;
  dimensions: DimensionInfo[];
  error: string | null;
  overall: number | null;
  phases: PhaseRecord[];
  problem: ProblemPublic;
  requirements: RequirementOutcome[];
  status: "pending" | "running" | "done" | "failed" | "not_started";
  strong_answer_includes: string[];
  transcript: TranscriptSegment[];
}
export interface BoardRevision {
  created_ms: number;
  graph: DesignGraph;
  layout?: {
    [k: string]: Point;
  };
  rev: number;
}
export interface Debrief {
  /**
   * @maxItems 5
   */
  gaps: string[];
  /**
   * @minItems 1
   */
  scores: [DimensionScore, ...DimensionScore[]];
  /**
   * @minItems 1
   * @maxItems 5
   */
  strengths: [string, ...string[]];
  summary: string;
}
export interface DimensionScore {
  dimension: string;
  /**
   * @minItems 1
   * @maxItems 4
   */
  evidence: [Evidence, ...Evidence[]];
  rationale: string;
  score: number;
}
export interface Evidence {
  quote: string;
  ref: number;
  source: "transcript" | "board";
}
export interface DimensionInfo {
  assesses: string;
  id: string;
}
/**
 * One step of the phase timeline: the session start, each phase change, and the end.
 */
export interface PhaseRecord {
  at_ms: number;
  event: "start" | "advance" | "finish";
  phase: Phase;
  reason: "start" | "time" | "signal" | "deadline";
  seq: number;
}
/**
 * A hidden requirement, and when the candidate learned it (None: it never came up).
 */
export interface RequirementOutcome {
  number: number;
  revealed_ms: number | null;
  text: string;
}
export interface TranscriptSegment {
  created_ms: number;
  interrupted?: boolean;
  seq: number;
  speaker: "candidate" | "kai";
  text: string;
}
/**
 * GET /api/sessions: the user's interviews, newest first, and their usage.
 */
export interface SessionHistory {
  sessions: SessionSummary[];
  usage: Usage;
}
/**
 * One past interview in the history list.
 */
export interface SessionSummary {
  created_at: string;
  debrief_status: "pending" | "running" | "done" | "failed" | "not_started";
  level: Level;
  overall: number | null;
  problem_title: string;
  session_id: string;
}
/**
 * The signed-in user's use over the last 24 hours, against the deployment's caps.
 */
export interface Usage {
  cost_limit_usd: number;
  cost_usd: number;
  session_limit: number;
  sessions: number;
}
/**
 * GET /api/me: the signed-in user.
 */
export interface UserPublic {
  avatar_url: string | null;
  email: string | null;
  id: string;
  is_guest: boolean;
  name: string;
}
