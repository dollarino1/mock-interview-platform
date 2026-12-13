/** Edge look shared by the live board and the debrief replay: step edges ending in a dot. */
export const EDGE_MARKER = "kai-edge-dot";

export const defaultEdgeOptions = {
  type: "step",
  markerEnd: EDGE_MARKER,
  style: { stroke: "#555", strokeWidth: 2 },
};

/** The marker referenced by `defaultEdgeOptions`; render once next to the ReactFlow canvas. */
export function EdgeMarkerDefs() {
  return (
    <svg className="absolute h-0 w-0" aria-hidden>
      <defs>
        <marker id={EDGE_MARKER} viewBox="0 0 10 10" refX="5" refY="5" markerWidth="7" markerHeight="7">
          <circle cx="5" cy="5" r="4" fill="#555" />
        </marker>
      </defs>
    </svg>
  );
}
