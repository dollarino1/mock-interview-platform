import {
  addEdge,
  Background,
  BackgroundVariant,
  type Connection,
  ConnectionMode,
  Controls,
  type OnConnect,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { type ReactNode, useCallback, useMemo, useRef } from "react";
import { defaultEdgeOptions, EdgeMarkerDefs } from "./edgeStyle";
import { Inspector } from "./Inspector";
import {
  type BoardEdge,
  type BoardNode,
  type ComponentKind,
  KIND_ORDER,
  KINDS,
  LIMITS,
  toDesignGraph,
  toLayout,
} from "./model";
import { nodeTypes } from "./nodes";
import { type PublishState, usePublishBoard } from "./usePublishBoard";

const GRID_ORDER = [4, 5, 3, 7, 1, 8, 0, 2, 6];

export function Board(props: { agentIdentity: string | undefined; overlay: ReactNode }) {
  return (
    <ReactFlowProvider>
      <BoardInner {...props} />
    </ReactFlowProvider>
  );
}

function BoardInner({ agentIdentity, overlay }: { agentIdentity: string | undefined; overlay: ReactNode }) {
  const [nodes, setNodes, onNodesChange] = useNodesState<BoardNode>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<BoardEdge>([]);
  const { screenToFlowPosition } = useReactFlow();
  const stage = useRef<HTMLDivElement>(null);
  const added = useRef(0);

  const board = useMemo(
    () => ({ graph: toDesignGraph(nodes, edges), layout: toLayout(nodes) }),
    [nodes, edges],
  );
  const publish = usePublishBoard(board, agentIdentity);

  const componentCount = board.graph.components.length;
  const noteCount = board.graph.notes.length;

  const addNode = useCallback(
    (make: (id: string, position: { x: number; y: number }) => BoardNode) => {
      const rect = stage.current?.getBoundingClientRect();
      if (!rect) return;
      // Around the viewport centre on a 3x3 grid (centre first), so consecutive adds don't
      // cover each other.
      const slot = GRID_ORDER[added.current++ % GRID_ORDER.length] ?? 4;
      const position = screenToFlowPosition({
        x: rect.left + rect.width / 2 - 74 + ((slot % 3) - 1) * 200,
        y: rect.top + rect.height / 2 - 30 + (Math.floor(slot / 3) - 1) * 120,
      });
      const node = make(crypto.randomUUID().slice(0, 8), position);
      setNodes((nds) => [...nds.map((n) => ({ ...n, selected: false })), { ...node, selected: true }]);
    },
    [screenToFlowPosition, setNodes],
  );

  const addComponent = (kind: ComponentKind) =>
    addNode((id, position) => ({ id, type: "component", position, data: { kind, label: "", tags: [] } }));
  const addNote = () => addNode((id, position) => ({ id, type: "note", position, data: { text: "" } }));

  const onConnect: OnConnect = useCallback(
    (c: Connection) =>
      setEdges((eds) => (eds.length >= LIMITS.connections ? eds : addEdge({ ...c, data: { label: "" } }, eds))),
    [setEdges],
  );

  const isComponent = useCallback(
    (id: string) => nodes.some((n) => n.id === id && n.type === "component"),
    [nodes],
  );

  return (
    <div className="flex min-h-0 flex-1">
      <aside
        className="z-20 flex w-[60px] shrink-0 flex-col items-center gap-1.5 overflow-y-auto border-r border-hairline bg-card py-3 [scrollbar-width:none]"
        aria-label="Whiteboard tools"
      >
        {/* Mock: the select tool leads the rail. Select & drag is the board's only mode. */}
        <span
          title="Select & drag"
          className="flex h-10 w-10 items-center justify-center rounded-sm border border-btn bg-navy text-ink-accent"
        >
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
            <path d="M4 3l7 17 2.5-7.5L21 10z" />
          </svg>
        </span>
        <div className="my-1 h-px w-6 bg-hairline" />
        {KIND_ORDER.map((kind) => (
          <RailButton
            key={kind}
            title={`Add ${KINDS[kind].label}`}
            disabled={componentCount >= LIMITS.components}
            onClick={() => addComponent(kind)}
          >
            <span className={`h-3.5 w-3.5 rounded-[3px] border-[1.5px] border-[#111] ${KINDS[kind].swatch}`} />
          </RailButton>
        ))}
        <div className="my-1 h-px w-6 bg-hairline" />
        <RailButton title="Add note" disabled={noteCount >= LIMITS.notes} onClick={addNote}>
          <span className="font-mono text-xs">Aa</span>
        </RailButton>
      </aside>

      <div ref={stage} className="relative min-w-0 flex-1 bg-page">
        <EdgeMarkerDefs />
        <ReactFlow<BoardNode, BoardEdge>
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={onConnect}
          nodeTypes={nodeTypes}
          defaultEdgeOptions={defaultEdgeOptions}
          connectionMode={ConnectionMode.Loose}
          isValidConnection={(c) => c.source !== c.target && isComponent(c.source) && isComponent(c.target)}
          deleteKeyCode={["Backspace", "Delete"]}
          colorMode="dark"
          fitViewOptions={{ maxZoom: 1 }}
          proOptions={{ hideAttribution: true }}
          aria-label="Whiteboard"
        >
          <Background variant={BackgroundVariant.Dots} gap={24} size={1.25} color="#242124" bgColor="#020002" />
          <Controls showInteractive={false} position="bottom-left" />
        </ReactFlow>
        {overlay}
        <Inspector nodes={nodes} edges={edges} setNodes={setNodes} setEdges={setEdges} />
        <SyncBadge publish={publish} hasAgent={agentIdentity !== undefined} />
        {nodes.length === 0 && (
          <p className="pointer-events-none absolute inset-x-0 top-1/2 text-center text-sm text-ink-subtle">
            Add components from the left rail. Drag between the dots on two boxes to connect them.
          </p>
        )}
      </div>
    </div>
  );
}

function RailButton(props: { title: string; disabled: boolean; onClick: () => void; children: ReactNode }) {
  return (
    <button
      type="button"
      title={props.title}
      aria-label={props.title}
      disabled={props.disabled}
      onClick={props.onClick}
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] border border-transparent text-ink-muted transition-colors hover:bg-surface hover:text-white disabled:opacity-40"
    >
      {props.children}
    </button>
  );
}

function SyncBadge({ publish, hasAgent }: { publish: PublishState; hasAgent: boolean }) {
  const text =
    publish.state === "error"
      ? `Board not synced: ${publish.message}`
      : !hasAgent
        ? "Board syncs once Kai joins"
        : publish.state === "sent"
          ? `Kai sees revision ${publish.rev}`
          : "Kai sees the board";
  return (
    <span
      className={`absolute right-4 bottom-4 rounded-pill border border-line bg-card px-3 py-1 font-mono text-[11px] ${
        publish.state === "error" ? "text-geo-red" : "text-ink-subtle"
      }`}
      aria-live="polite"
    >
      {text}
    </span>
  );
}
