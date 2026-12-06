/* Generated from packages/core (Pydantic). Do not edit: npm run gen:types */

export type Level = "easy" | "medium" | "hard";

/**
 * Wrapper so json-schema-to-typescript emits one file with every contract type.
 */
export interface Contracts {
  create_session_request: CreateSessionRequest;
  create_session_response: CreateSessionResponse;
  data_message: BoardUpdated | ChatMessage;
  level: Level;
  problem: ProblemPublic;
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
  rev: number;
  type: "board.updated";
  v: 1;
}
export interface DesignGraph {
  components: Component[];
  connections: Connection[];
  notes: string[];
}
export interface Component {
  id: string;
  kind:
    "client" | "gateway" | "load_balancer" | "service" | "cache" | "database" | "queue" | "blob_store" | "cdn" | "box";
  label: string;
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
 * Browser -> agent: the candidate typed instead of speaking.
 */
export interface ChatMessage {
  text: string;
  type: "chat.message";
  v: 1;
}
