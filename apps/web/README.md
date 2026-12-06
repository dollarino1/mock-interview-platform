# apps/web — Vite + React + TypeScript (static build)

Whiteboard (React Flow, typed nodes — see `docs/DESIGN.md`), voice call UI (`livekit-client` /
`@livekit/components-react`), transcript/chat drawer, Requirements tab, debrief page.

Node is used only for `vite dev` / `vite build`. `dist/` is served by `apps/api` in production.

Planned layout:
```
src/
  routes/            setup, session/:id, debrief/:id
  board/             React Flow nodes/edges, tool rail, toGraph.ts (state → design graph)
  call/              LiveKit room, Kai card (audio-level-driven avatar), captions
  generated/         TS types generated from packages/core (do not edit)
  styles/tokens.css  design tokens ported from docs/design/reference-mock.html
```
