# UI design

The source of truth for look and layout is the reference mock [`docs/design/reference-mock.html`](design/reference-mock.html).
This doc says how that mock maps to components and tech.

> The mock carries "Interview Cake" branding. Replace the name/logo before shipping unless you own that brand.

## Layout

```
┌ topbar ───────────────────────────────────────────────────────────────────────────────┐
│ brand │ problem title · ⏱ timer badge │ [Whiteboard] [Requirements] │ [Chat] [End]    │
├──────┬────────────────────────────────────────────────────────────┬───────────────────┤
│ tool │  canvas stage                                              │ chat drawer       │
│ rail │   prompt chip ("Active Problem")                           │ (toggle; Kai/You  │
│      │   nodes layer + connectors layer                           │  bubbles w/ time; │
│      │                                                            │  text input)      │
│      │                      ┌ Kai card ─────────────────────────┐ │                   │
│      │                      │ fox avatar · status pill · caption │ │                   │
│      │                      │ wave bars · "Next question"        │ │                   │
│      │                      └────────────────────────────────────┘ │                   │
│      │  voice dock: mic toggle · "Mic live" · level bars           │                   │
└──────┴────────────────────────────────────────────────────────────┴───────────────────┘
```

Requirements tab = panel with "Scale & Constraints" rows (`req-item`: label + mono value).
It replaces the prompt chip when active.

## Whiteboard → React Flow

The mock is a **typed node-and-edge editor**, not a freehand canvas. That's why the stack uses
**React Flow (@xyflow/react)** rather than Excalidraw:

| Mock element | React Flow mapping |
|---|---|
| `geo-node` (glyph, title, tag bar e.g. "Redis Geo · 5km TTL") | custom node type `component`, `data: {kind, label, tags[]}` |
| `theme-*` colour per block | derived from `kind` (see table below) |
| Orthogonal connector + end dot | `smoothstep` / `step` edge + custom marker |
| Tool rail "Add Service/Cache/Database/Queue" | palette that inserts a node at the viewport centre |
| Select & Drag | React Flow default interaction |

Kind → theme (from the mock; extend for LB, CDN, blob store, etc.):

| kind | theme token |
|---|---|
| client | `--geo-yellow` |
| gateway / load_balancer | `--geo-blue` |
| service | `--geo-purple` (palette button uses blue; unify during build) |
| cache | `--geo-orange` |
| database | `--geo-green` |
| queue | `--geo-pink` |

Because nodes are typed, the **design graph the LLM sees is just the React Flow state** with
positions dropped (`{id, kind, label, tags}` + `{source, target, label}`). No geometry heuristics needed.
Free-text notes are a separate `note` node type.

## Kai (interviewer card)

- Geometric fox SVG with `is-speaking` state: head bob, open/closed mouth swap, wave bars, streaming caption with cursor.
- Status pill states needed in the real app: **Listening · Thinking · Speaking** (+ **Reconnecting**).
  These are driven by the LiveKit agent state (`lk.agent.state` participant attribute).
- Mouth/wave animation should follow the agent's **audio level** (LiveKit `useTrackVolume` or similar),
  not a fixed CSS loop, so it stops exactly when the speech stops or is interrupted.
- Caption text comes from LiveKit transcription segments for the agent track. The mock's word-by-word
  streaming becomes real streaming text synced to audio.
- "Next question" button: dev/demo only. Hide it in production, or map it to "Skip / move on" (sends a data message).

## Design tokens

Dark theme only (mock defines no light theme). Port the mock's `:root` variables as-is into
Tailwind theme config / CSS variables:

- Grounds: `--bg-page #020002`, `--bg-navy #061120`, `--bg-panel #111111`, `--bg-chat`, `--bg-card`, `--bg-surface`, `--bg-input`
- Ink: `--ink-primary #f8f8f8`, `--ink-accent #6394d7`, `--ink-eyebrow #9882b5`, muted/subtle greys
- Buttons/borders: `--btn-primary #4982e8`, `--btn-outline #355277`, `--hairline`, `--border-panel`
- Geo palette: blue `#587feb`, purple `#9965d9`, orange `#ed874f`, cream, yellow `#f3d96a`, green `#62bd89`, pink `#d964c4`, red `#df7365`
- Type: **Arimo** (UI), **Roboto Mono** (values, timer, tags)
- Radii: pill 40px, panel 15px, card 12px, sm 8px
