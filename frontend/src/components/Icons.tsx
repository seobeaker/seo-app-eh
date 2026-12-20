import type { CSSProperties, ReactNode } from "react";

const I = ({ children, cls = "i", style }: { children: ReactNode; cls?: string; style?: CSSProperties }) => (
  <svg className={cls} viewBox="0 0 24 24" aria-hidden="true" style={style}>{children}</svg>
);

export const Flask = () => (
  <svg className="i" style={{ width: 28, height: 28 }} viewBox="0 0 24 24" aria-hidden="true">
    <path d="M9 3h6M10 3v6.5L4.6 19a1.4 1.4 0 0 0 1.2 2h12.4a1.4 1.4 0 0 0 1.2-2L14 9.5V3" /><path d="M7.5 15h9" />
  </svg>
);
export const Bars = () => <I><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /></I>;
export const History = () => <I><path d="M3 12a9 9 0 1 0 3-6.7L3 8" /><path d="M3 3v5h5M12 7v5l3 2" /></I>;
export const Moon = () => <I cls="i sm"><path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" /></I>;
export const Play = () => <I cls="i sm"><path d="M7 4v16l13-8z" /></I>;
export const Stop = () => <I cls="i sm"><rect x="6" y="6" width="12" height="12" rx="2" /></I>;
export const Upload = () => <I><path d="M12 15V4M7.5 8.5 12 4l4.5 4.5M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" /></I>;
export const Download = () => <I cls="i sm"><path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M4 19h16" /></I>;
export const Chevron = () => <I cls="i sm"><path d="m9 6 6 6-6 6" /></I>;
export const Info = () => <I cls="i sm"><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></I>;
export const Alert = () => <I cls="i sm"><circle cx="12" cy="12" r="9" /><path d="M12 8v5M12 16h.01" /></I>;
export const Check = () => <I cls="i sm" style={{ width: 12, height: 12, strokeWidth: 3 }}><path d="m5 12 5 5 9-10" /></I>;
export const Link = () => <I cls="i sm"><path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1" /><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1" /></I>;
export const Star = ({ on }: { on?: boolean }) => (
  <svg className="i sm" viewBox="0 0 24 24" aria-hidden="true" style={on ? { fill: "currentColor" } : undefined}>
    <path d="m12 3 2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z" />
  </svg>
);
export const Gear = () => (
  <I><circle cx="12" cy="12" r="3" />
    <path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z" /></I>
);
export const Lock = () => <I cls="i sm"><rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></I>;
