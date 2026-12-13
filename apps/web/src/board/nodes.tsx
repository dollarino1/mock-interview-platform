import { Handle, type NodeProps, Position } from "@xyflow/react";
import { type ComponentNode, KINDS, type NoteNode } from "./model";

// Loose connection mode: every handle can start or end an edge, so four "source" handles suffice.
const SIDES = [Position.Top, Position.Right, Position.Bottom, Position.Left];
const handleClass = "!h-2.5 !w-2.5 !border-2 !border-[#111] !bg-ink-subtle";

function Handles() {
  return SIDES.map((side) => (
    <Handle key={side} id={side} type="source" position={side} className={handleClass} />
  ));
}

/** The mock's `geo-node`: coloured title bar with a glyph, mono tag bar underneath. */
export function ComponentNodeView({ data, selected }: NodeProps<ComponentNode>) {
  const meta = KINDS[data.kind];
  const [first, ...rest] = data.tags;
  return (
    <div
      className={`min-w-[148px] overflow-hidden rounded-[10px] border-2 border-[#111] ${
        selected ? "outline-2 outline-offset-[3px] outline-white" : ""
      }`}
    >
      <Handles />
      <div className={`flex items-center justify-between gap-2.5 px-3 py-2.5 ${meta.top}`}>
        <span className="text-sm leading-[18px] font-bold text-[#111]">
          {data.label || <span className="opacity-60">{meta.label}</span>}
        </span>
        <span
          className="flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-[5px] bg-black/15 text-[#111]"
          aria-hidden
        >
          {meta.glyph}
        </span>
      </div>
      <div className="flex justify-between gap-3 border-t-2 border-[#111] bg-panel px-3 py-[5px] font-mono text-[11px] leading-[14px] text-ink-muted">
        <span>{first ?? meta.label}</span>
        <span className="text-ink">{rest.join(" · ")}</span>
      </div>
    </div>
  );
}

export function NoteNodeView({ data, selected }: NodeProps<NoteNode>) {
  return (
    <div
      className={`max-w-[220px] rounded-sm border border-dashed border-line-input bg-card px-3 py-2 text-[13px] leading-[18px] whitespace-pre-wrap text-ink-muted ${
        selected ? "outline-2 outline-offset-[3px] outline-white" : ""
      }`}
    >
      {data.text || <span className="text-ink-subtle">Empty note</span>}
    </div>
  );
}

export const nodeTypes = { component: ComponentNodeView, note: NoteNodeView };
