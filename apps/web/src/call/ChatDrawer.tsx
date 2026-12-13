import { useRoomContext, useTranscriptions, useVoiceAssistant } from "@livekit/components-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import { DATA_TOPIC } from "../board/usePublishBoard";
import type { ChatMessage } from "../generated/contracts";
import { Eyebrow } from "../ui";

/** Within this distance of the bottom, the transcript keeps following new lines. */
const PIN_SLACK_PX = 40;

type Line = { id: string; at: number; who: "kai" | "you"; text: string };

function clock(ms: number): string {
  const s = Math.max(0, Math.floor(ms / 1000));
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

/**
 * Right-hand "Transcript & chat" drawer (mock `.chat-drawer`): every spoken line and typed reply as
 * bubbles with speaker and time since the call started, and a box to type to Kai instead of
 * speaking. The whole session stays scrollable.
 */
export function ChatDrawer({ startedAt, onClose }: { startedAt: number; onClose: () => void }) {
  const { agent } = useVoiceAssistant();
  const transcriptions = useTranscriptions();
  const [typed, setTyped] = useState<Line[]>([]);

  const lines: Line[] = [
    ...transcriptions.map(
      (t): Line => ({
        id: t.streamInfo.id,
        at: t.streamInfo.timestamp,
        who: t.participantInfo.identity === agent?.identity ? "kai" : "you",
        text: t.text,
      }),
    ),
    ...typed,
  ].sort((a, b) => a.at - b.at);

  // Follow new lines only while the reader is at the bottom; don't yank them back mid-scroll.
  const box = useRef<HTMLDivElement>(null);
  const pinned = useRef(true);
  useEffect(() => {
    if (box.current && pinned.current) box.current.scrollTop = box.current.scrollHeight;
  }, [transcriptions, typed]);

  return (
    <aside className="flex w-[340px] shrink-0 flex-col border-l border-hairline bg-chat" aria-label="Transcript and chat">
      <div className="flex h-[52px] shrink-0 items-center justify-between border-b border-hairline px-4">
        <Eyebrow className="text-xs">Transcript &amp; chat</Eyebrow>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close transcript"
          className="flex h-7 w-7 items-center justify-center rounded-sm text-ink-muted hover:bg-surface hover:text-white"
        >
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden>
            <line x1="5" y1="5" x2="19" y2="19" />
            <line x1="19" y1="5" x2="5" y2="19" />
          </svg>
        </button>
      </div>

      <div
        ref={box}
        onScroll={(e) => {
          const el = e.currentTarget;
          pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < PIN_SLACK_PX;
        }}
        className="flex min-h-0 flex-1 flex-col gap-3.5 overflow-y-auto p-4"
      >
        {lines.length === 0 && <p className="text-sm text-ink-subtle">The conversation will appear here.</p>}
        {lines.map((l) => (
          <div
            key={l.id}
            className={`flex max-w-[90%] flex-col gap-1 ${l.who === "kai" ? "self-start" : "items-end self-end"}`}
          >
            <span className="font-mono text-[10px] leading-[14px] text-ink-subtle">
              {l.who === "kai" ? "Kai" : "You"} {clock(l.at - startedAt)}
            </span>
            <p
              className={`rounded-card px-3 py-2.5 text-sm leading-5 ${
                l.who === "kai" ? "rounded-tl-[4px] bg-surface text-ink" : "rounded-tr-[4px] bg-btn text-white"
              }`}
            >
              {l.text}
            </p>
          </div>
        ))}
      </div>

      <ReplyForm
        agentIdentity={agent?.identity}
        onSent={(text) =>
          setTyped((prev) => [...prev, { id: crypto.randomUUID(), at: Date.now(), who: "you", text }])
        }
      />
    </aside>
  );
}

/** Typed reply, for when speaking isn't an option. Sent as `chat.message` on the data topic. */
function ReplyForm({
  agentIdentity,
  onSent,
}: {
  agentIdentity: string | undefined;
  onSent: (text: string) => void;
}) {
  const room = useRoomContext();
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function send(e: FormEvent) {
    e.preventDefault();
    const trimmed = text.trim();
    if (!trimmed || !agentIdentity) return;
    const msg: ChatMessage = { v: 1, type: "chat.message", text: trimmed.slice(0, 4000) };
    try {
      await room.localParticipant.sendText(JSON.stringify(msg), {
        topic: DATA_TOPIC,
        destinationIdentities: [agentIdentity],
      });
      setText("");
      setError(null);
      onSent(msg.text);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <form onSubmit={send} className="shrink-0 border-t border-hairline px-3.5 py-3">
      <div className="flex gap-2">
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={agentIdentity ? "Reply to Kai…" : "Waiting for Kai…"}
          disabled={!agentIdentity}
          maxLength={4000}
          aria-label="Type a reply to Kai"
          className="h-[38px] min-w-0 flex-1 rounded-pill border border-line-input bg-field px-3.5 text-sm text-white outline-none placeholder:text-ink-subtle focus:border-ink-accent disabled:opacity-50"
        />
        <button
          type="submit"
          disabled={!agentIdentity || !text.trim()}
          aria-label="Send"
          className="flex h-[38px] w-[38px] shrink-0 items-center justify-center rounded-full bg-btn-secondary text-white hover:bg-btn-hover disabled:opacity-50"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <line x1="22" y1="2" x2="11" y2="13" />
            <polygon points="22 2 15 22 11 13 2 9 22 2" />
          </svg>
        </button>
      </div>
      {error && <p className="mt-1 text-xs text-geo-red">Not sent: {error}</p>}
    </form>
  );
}
