/**
 * Shared look, ported from docs/design/reference-mock.html: pill buttons, panels, mono eyebrows and
 * the brand mark. Every screen uses these so the app reads as one product.
 */
import type { ButtonHTMLAttributes, ReactNode } from "react";

const PILL =
  "inline-flex h-[38px] items-center justify-center gap-2 rounded-pill px-[18px] text-sm transition-[background-color,border-color,color,transform] duration-150 active:scale-[0.98] disabled:pointer-events-none disabled:opacity-50";

/** Mock `.pill-btn-*`. */
export const pill = {
  primary: `${PILL} border border-btn bg-btn font-bold text-white hover:border-btn-hover hover:bg-btn-hover`,
  outline: `${PILL} border border-btn-outline text-white hover:border-ink-accent`,
  outlineActive: `${PILL} border border-btn bg-navy text-white`,
  danger: `${PILL} border border-line text-ink-muted hover:border-geo-red hover:text-geo-red`,
} as const;

export function PillButton({
  variant = "outline",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: keyof typeof pill }) {
  return <button type="button" {...props} className={`${pill[variant]} ${className}`} />;
}

/** Mock `.prompt-eyebrow` / `.chat-title`: mono, uppercase, violet. */
export function Eyebrow({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <p className={`font-mono text-[11px] tracking-[0.3px] text-ink-eyebrow uppercase ${className}`}>
      {children}
    </p>
  );
}

/** Mock panels: #111 ground, #333 border, 15 px radius. */
export const panel = "rounded-panel border border-line bg-panel";

/** The speech-bubble mark from the mock's brand, with our own name (DESIGN.md: rebrand). */
export function Brand() {
  return (
    <span className="flex items-center gap-2.5 text-lg font-bold tracking-tight">
      <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden>
        <path
          d="M12 3C7.03 3 3 6.58 3 11C3 13.02 3.84 14.87 5.23 16.28L4 20.5L8.65 18.42C9.7 18.79 10.82 19 12 19C16.97 19 21 15.42 21 11C21 6.58 16.97 3 12 3Z"
          fill="#f8f8f8"
        />
        <circle cx="12" cy="11" r="2.6" fill="#020002" />
      </svg>
      System Design Mock
    </span>
  );
}

/** The geometric fox from the mock. `speaking` drives the head bob, mouth and blink (styles.css). */
export function KaiFox({ speaking, size = 58 }: { speaking: boolean; size?: number }) {
  return (
    <svg
      className={`kai-fox ${speaking ? "is-speaking" : ""}`}
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      role="img"
      aria-label="Kai, your interviewer"
    >
      <polygon points="14,58 50,58 44,47 20,47" fill="#587feb" stroke="#111111" strokeWidth="2" strokeLinejoin="round" />
      <rect x="27" y="48" width="10" height="5" rx="2" fill="#f3d96a" stroke="#111111" strokeWidth="1.5" />
      <g className="kai-fox-head">
        <polygon points="15,27 12,10 26,19" fill="#ed874f" stroke="#111111" strokeWidth="2" strokeLinejoin="round" />
        <polygon points="16,23 15,14 23,19" fill="#fff9e9" />
        <polygon points="49,27 52,10 38,19" fill="#ed874f" stroke="#111111" strokeWidth="2" strokeLinejoin="round" />
        <polygon points="48,23 49,14 41,19" fill="#fff9e9" />
        <polygon points="32,16 50,26 46,45 32,50 18,45 14,26" fill="#ed874f" stroke="#111111" strokeWidth="2" strokeLinejoin="round" />
        <polygon points="32,33 46,37 44,45 32,49 20,45 18,37" fill="#fff9e9" stroke="#111111" strokeWidth="1.5" strokeLinejoin="round" />
        <g className="kai-fox-eyes">
          <rect x="21" y="28" width="5" height="5" rx="1.5" fill="#111111" />
          <rect x="38" y="28" width="5" height="5" rx="1.5" fill="#111111" />
          <rect x="22" y="29" width="2" height="2" fill="#fff9e9" />
          <rect x="39" y="29" width="2" height="2" fill="#fff9e9" />
        </g>
        <polygon points="29,35 35,35 32,38.5" fill="#111111" />
        <line className="kai-fox-mouth-closed" x1="29" y1="42" x2="35" y2="42" stroke="#111111" strokeWidth="2" strokeLinecap="round" />
        <rect className="kai-fox-mouth-open" x="28.5" y="40" width="7" height="5" rx="2.5" fill="#df7365" stroke="#111111" strokeWidth="1.5" />
        <path d="M50,27 C54,27 54,39 43,41" stroke="#9965d9" strokeWidth="2.5" strokeLinecap="round" />
        <circle cx="42" cy="41" r="2.2" fill="#587feb" stroke="#111111" strokeWidth="1.2" />
      </g>
    </svg>
  );
}
