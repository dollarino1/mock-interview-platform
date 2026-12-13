import { useRoomContext } from "@livekit/components-react";
import { useEffect, useRef, useState } from "react";
import type { BoardUpdated, Contracts } from "../generated/contracts";

/** Typed by the generated contracts, so a rename on the Python side fails the TS build. */
export const DATA_TOPIC: Contracts["data_topic"] = "kai.data";

const DEBOUNCE_MS = 1500;

export type PublishState = { state: "idle" } | { state: "sent"; rev: number } | { state: "error"; message: string };

/**
 * Sends the board to Kai as `board.updated`, 1.5 s after the last edit.
 *
 * - `rev` only goes up, so the agent can drop anything that arrives out of order.
 * - Unchanged boards (selection clicks, re-renders) are not resent.
 * - When the agent (re)joins, the current board is sent again: it may have missed earlier ones.
 */
export function usePublishBoard(
  board: Pick<BoardUpdated, "graph" | "layout">,
  agentIdentity: string | undefined,
): PublishState {
  const room = useRoomContext();
  const rev = useRef(0);
  const lastSent = useRef<{ body: string; agent: string } | null>(null);
  const [status, setStatus] = useState<PublishState>({ state: "idle" });
  const body = JSON.stringify(board); // change detection: positions are rounded, so this is stable
  const latest = useRef(board);
  useEffect(() => {
    latest.current = board;
  });

  useEffect(() => {
    if (!agentIdentity) return; // nobody to send to yet; sent when Kai joins
    const prev = lastSent.current;
    if (prev && prev.body === body && prev.agent === agentIdentity) return;
    // First send to a newly joined agent goes out right away; edits are debounced.
    const delay = prev?.agent === agentIdentity ? DEBOUNCE_MS : 0;
    const timer = window.setTimeout(() => {
      rev.current += 1;
      const sentRev = rev.current;
      const msg: BoardUpdated = { v: 1, type: "board.updated", rev: sentRev, ...latest.current };
      lastSent.current = { body, agent: agentIdentity };
      room.localParticipant
        .sendText(JSON.stringify(msg), { topic: DATA_TOPIC, destinationIdentities: [agentIdentity] })
        .then(() => setStatus({ state: "sent", rev: sentRev }))
        .catch((e: unknown) => {
          lastSent.current = null; // retry on the next change or agent rejoin
          setStatus({ state: "error", message: e instanceof Error ? e.message : String(e) });
        });
    }, delay);
    return () => window.clearTimeout(timer);
  }, [body, agentIdentity, room]);

  return status;
}
