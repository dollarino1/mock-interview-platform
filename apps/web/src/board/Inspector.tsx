import type { Dispatch, SetStateAction } from "react";
import { useState } from "react";
import {
  type BoardEdge,
  type BoardNode,
  type ComponentNode,
  KIND_ORDER,
  KINDS,
  LIMITS,
  parseTags,
} from "./model";

type Props = {
  nodes: BoardNode[];
  edges: BoardEdge[];
  setNodes: Dispatch<SetStateAction<BoardNode[]>>;
  setEdges: Dispatch<SetStateAction<BoardEdge[]>>;
};

const field = "w-full rounded-sm border border-line-input bg-field px-2.5 py-1.5 text-sm outline-none focus:border-btn";
const caption = "font-mono text-[11px] uppercase tracking-[0.3px] text-ink-eyebrow";

/** Edits the single selected node or edge. Hidden when nothing (or several things) is selected. */
export function Inspector({ nodes, edges, setNodes, setEdges }: Props) {
  const selectedNodes = nodes.filter((n) => n.selected);
  const selectedEdges = edges.filter((e) => e.selected);
  if (selectedNodes.length + selectedEdges.length !== 1) return null;

  const patchComponent = (id: string, data: Partial<ComponentNode["data"]>) =>
    setNodes((nds) =>
      nds.map((n) => (n.id === id && n.type === "component" ? { ...n, data: { ...n.data, ...data } } : n)),
    );
  const setNoteText = (id: string, text: string) =>
    setNodes((nds) => nds.map((n) => (n.id === id && n.type === "note" ? { ...n, data: { text } } : n)));

  const node = selectedNodes[0];
  const edge = selectedEdges[0];
  return (
    <section
      className="absolute top-[248px] right-5 z-10 max-h-[calc(100%-268px)] w-64 space-y-3 overflow-y-auto rounded-card border border-line bg-panel p-4"
      aria-label="Edit selection"
      // Typing Backspace in a field must not delete the selected node.
      onKeyDown={(e) => e.stopPropagation()}
    >
      {node?.type === "component" && (
        // key: reset the local tag text when another node gets selected
        <ComponentFields key={node.id} node={node} onChange={(data) => patchComponent(node.id, data)} />
      )}
      {node?.type === "note" && (
        <label className="block space-y-1">
          <span className={caption}>Note</span>
          <textarea
            autoFocus
            rows={4}
            maxLength={LIMITS.note}
            value={node.data.text}
            onChange={(e) => setNoteText(node.id, e.target.value)}
            className={field}
          />
        </label>
      )}
      {edge && (
        <label className="block space-y-1">
          <span className={caption}>Connection label</span>
          <input
            autoFocus
            maxLength={LIMITS.label}
            placeholder="e.g. HTTPS, async, writes"
            value={edge.data?.label ?? ""}
            onChange={(e) => {
              const label = e.target.value;
              setEdges((eds) => eds.map((x) => (x.id === edge.id ? { ...x, label, data: { label } } : x)));
            }}
            className={field}
          />
        </label>
      )}
      <p className="text-xs text-ink-subtle">Delete or Backspace on the board removes it.</p>
    </section>
  );
}

function ComponentFields({
  node,
  onChange,
}: {
  node: ComponentNode;
  onChange: (data: Partial<ComponentNode["data"]>) => void;
}) {
  // Tags are edited as text so a trailing comma survives while typing.
  const [tagText, setTagText] = useState(node.data.tags.join(", "));
  return (
    <>
      <label className="block space-y-1">
        <span className={caption}>Name</span>
        <input
          autoFocus
          maxLength={LIMITS.label}
          placeholder={KINDS[node.data.kind].label}
          value={node.data.label}
          onChange={(e) => onChange({ label: e.target.value })}
          className={field}
        />
      </label>
      <label className="block space-y-1">
        <span className={caption}>Type</span>
        <select
          value={node.data.kind}
          onChange={(e) => {
            const kind = KIND_ORDER.find((k) => k === e.target.value);
            if (kind) onChange({ kind });
          }}
          className={field}
        >
          {KIND_ORDER.map((k) => (
            <option key={k} value={k}>
              {KINDS[k].label}
            </option>
          ))}
        </select>
      </label>
      <label className="block space-y-1">
        <span className={caption}>Tags (comma separated)</span>
        <input
          placeholder="Redis, TTL 5 min"
          value={tagText}
          onChange={(e) => {
            setTagText(e.target.value);
            onChange({ tags: parseTags(e.target.value) });
          }}
          className={field}
        />
      </label>
    </>
  );
}
