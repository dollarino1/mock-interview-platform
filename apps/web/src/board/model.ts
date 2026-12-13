import type { Edge, Node } from "@xyflow/react";
import type { BoardUpdated, Component, DesignGraph } from "../generated/contracts";

export type ComponentKind = Component["kind"];

export type ComponentNode = Node<{ kind: ComponentKind; label: string; tags: string[] }, "component">;
export type NoteNode = Node<{ text: string }, "note">;
export type BoardNode = ComponentNode | NoteNode;
export type BoardEdge = Edge<{ label: string }>;

// Mirrors the caps in packages/core graph.py. The agent drops boards over them, so the UI stops
// the candidate from getting there instead of failing silently.
export const LIMITS = {
  components: 60,
  connections: 120,
  notes: 20,
  label: 60,
  tags: 6,
  tag: 30,
  note: 300,
} as const;

type KindMeta = { label: string; swatch: string; top: string; glyph: string };

// Colours from docs/DESIGN.md (kind → theme token).
export const KINDS: Record<ComponentKind, KindMeta> = {
  client: { label: "Client", swatch: "bg-geo-yellow", top: "bg-geo-yellow", glyph: "◧" },
  gateway: { label: "Gateway", swatch: "bg-geo-blue", top: "bg-geo-blue", glyph: "⇥" },
  load_balancer: { label: "Load balancer", swatch: "bg-geo-blue", top: "bg-geo-blue", glyph: "⑃" },
  service: { label: "Service", swatch: "bg-geo-purple", top: "bg-geo-purple", glyph: "◆" },
  cache: { label: "Cache", swatch: "bg-geo-orange", top: "bg-geo-orange", glyph: "ϟ" },
  database: { label: "Database", swatch: "bg-geo-green", top: "bg-geo-green", glyph: "⛁" },
  queue: { label: "Queue", swatch: "bg-geo-pink", top: "bg-geo-pink", glyph: "≡" },
  blob_store: { label: "Blob store", swatch: "bg-geo-cream", top: "bg-geo-cream", glyph: "▣" },
  cdn: { label: "CDN", swatch: "bg-geo-yellow", top: "bg-geo-yellow", glyph: "◎" },
  box: { label: "Box", swatch: "bg-geo-cream", top: "bg-geo-cream", glyph: "□" },
};

export const KIND_ORDER = Object.keys(KINDS) as ComponentKind[];

const clip = (s: string, max: number) => s.trim().slice(0, max);

/** The board as the models see it: React Flow state with positions dropped. */
export function toDesignGraph(nodes: BoardNode[], edges: BoardEdge[]): DesignGraph {
  const components: Component[] = [];
  const notes: DesignGraph["notes"] = [];
  for (const n of nodes) {
    if (n.type === "component") {
      components.push({
        id: n.id,
        kind: n.data.kind,
        label: clip(n.data.label, LIMITS.label),
        tags: n.data.tags
          .map((t) => clip(t, LIMITS.tag))
          .filter(Boolean)
          .slice(0, LIMITS.tags),
      });
    } else {
      notes.push({ id: n.id, text: clip(n.data.text, LIMITS.note) });
    }
  }
  const ids = new Set(components.map((c) => c.id));
  const connections = edges
    .filter((e) => ids.has(e.source) && ids.has(e.target))
    .map((e) => ({ source: e.source, target: e.target, label: clip(e.data?.label ?? "", LIMITS.label) }));
  return { components, connections, notes };
}

export function toLayout(nodes: BoardNode[]): BoardUpdated["layout"] {
  return Object.fromEntries(
    nodes.map((n) => [n.id, { x: Math.round(n.position.x), y: Math.round(n.position.y) }]),
  );
}

export function parseTags(text: string): string[] {
  return text
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean)
    .slice(0, LIMITS.tags);
}
