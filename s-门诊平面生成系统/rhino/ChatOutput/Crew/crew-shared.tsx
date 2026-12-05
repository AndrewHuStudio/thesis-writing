// components/ui/agent-crew-clean.tsx
"use client";

import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type Ref } from "react";

/*
 * Agent Crew – a lead and its sub-agents as one live tree of cards, in a single self-contained file.
 * Every agent stays on screen the whole run: the ones at work are clear, the ones resting fade back. Each card says
 * what the agent does right now, how full its context window is, what it works with and what it heard last.
 *   · the lead on top, its sub-agents side by side below, their helpers hanging under them – joined by thin blue
 *     connectors with rounded corners and a hollow dot where they leave the parent
 *   · a handoff runs as a short blue light along the connectors – through the lead when two sub-agents talk –
 *     and a soft floor of light spreads from where it enters the card it reaches, and fades
 *   · while an agent works its pixel mark twinkles and its line shimmers; its context bar fills, orange from 80%
 * Wide containers lay the sub-agents out side by side; narrow ones indent every level.
 * The styles are injected below, so no extra files are needed.
 */

export type CrewStatus = "dispatched" | "received" | "active" | "idle" | "paused" | "waiting" | "done" | "failed" | "partial" | "stopped" | "stale";

export type CrewAgent = {
  id: string;
  name: string;
  kind?: "tool";
  toolReceipts?: { id: string; name: string; status: CrewStatus; activity?: string }[];
  /** active works – its mark twinkles; idle, paused and done rest; waiting needs you; failed stopped with an error */
  status: CrewStatus;
  /** The model, under the name */
  model?: string;
  /** What it is doing right now – or, resting, the last thing it did */
  activity?: string;
  /** How full its context window is, 0–1 */
  context?: number;
  /** The size of its context window in tokens – the bar then reads "136k / 200k" */
  contextLimit?: number;
  /** The tools it works with – small overlapping tiles on the card, by name in its details */
  tools?: { logo: ReactNode; name: string }[];
  /** The last thing it was handed – "Lead: Guard empty carts" */
  last?: { from: string; text: string };
  /** What it was asked to do – in its details */
  task?: string;
  /** When it started and, once it rests, when it stopped (ms) – its details count the time */
  started?: number;
  ended?: number;
  /** What it cost so far – in its details */
  cost?: number;
  /** The model maker's logo, before the model in its details */
  modelLogo?: ReactNode;
  /** A mark instead of its pixel pattern, e.g. a logo */
  logo?: ReactNode;
  /** Stable role color for the handoff light. */
  color?: string;
  /** Sub-agents of the lead, or helpers of a sub-agent */
  children?: CrewAgent[];
};

/** A project in the switcher – its counts show next to its name */
export type CrewProject = { id: string; name: string; working?: number; needsYou?: number };

/** What you can tell an agent from its details */
export type CrewSteer = "pause" | "resume" | "stop" | "retry" | "message" | "approve" | "decline";

/** Work handed from one agent to another – each new id runs a light along the connectors */
export type CrewHandoff = { id: string; from: string; to: string; label?: string };

export type AgentCrewProps = {
  /** The lead, with its sub-agents as children and their helpers as theirs */
  root: CrewAgent;
  /** Handoffs so far – each new id runs once; the ones there on mount don't */
  handoffs?: CrewHandoff[];
  suspended?: boolean;
  title?: string;
  /** Projects to switch between – a switcher takes the title's place, top left */
  projects?: CrewProject[];
  /** The project shown – pass its crew as root */
  project?: string;
  onProjectChange?: (id: string) => void;
  /** Steering from a card's details: pause, resume, stop, retry, a message, or approve / decline when it needs you */
  onSteer?: (agent: CrewAgent, action: CrewSteer, message?: string) => void;
  /** A click or Enter on a card – it also opens the card's details */
  onSelect?: (agent: CrewAgent) => void;
  /** Formats every cost – defaults to dollars, e.g. "$0.42" */
  formatCost?: (amount: number) => string;
  className?: string;
};

/* ---------- Helpers ---------- */

// Less than a cent still cost something – "<$0.01"
export const dollars = (n: number) => (n > 0 && n < 0.005 ? "<$0.01" : `$${n < 10 ? n.toFixed(2) : Math.round(n).toLocaleString("en-US")}`);
export const took = (ms: number) => {
  const s = Math.max(0, Math.round(ms / 1000));
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m ${String(s % 60).padStart(2, "0")}s`;
  const h = Math.floor(m / 60);
  return h < 24 ? `${h}h ${String(m % 60).padStart(2, "0")}m` : `${Math.floor(h / 24)}d ${h % 24}h`;
};
/** Tokens read so far from the share of the window – not the rounded percent, so 80 of 200k reads "80", not "0" */
export const used = (a: { context?: number; contextLimit?: number }) => Math.min(1, Math.max(0, Number.isFinite(a.context) ? (a.context as number) : 0)) * (a.contextLimit ?? 0);
/** A cost that is a real number – a broken one (NaN, Infinity) is left out instead of reading "$NaN" */
export const realCost = (n?: number) => (n !== undefined && Number.isFinite(n) ? n : undefined);
export const STATUS: Record<CrewStatus, string> = {
  dispatched: "Assigned", received: "Received", active: "Working", idle: "Idle", paused: "Interrupted",
  waiting: "Needs input", done: "Done", failed: "Failed", partial: "Partial", stopped: "Stopped", stale: "Expired",
};
export const resting = (s: CrewStatus) => s === "idle" || s === "done" || s === "paused" || s === "stopped";
export const walk = (a: CrewAgent): CrewAgent[] => [a, ...(a.children ?? []).flatMap(walk)];
export const depthOf = (a: CrewAgent): number => Math.max(0, ...(a.children ?? []).map((k) => depthOf(k) + 1));
export const pct = (v?: number) => Math.round(Math.min(1, Math.max(0, Number.isFinite(v) ? (v as number) : 0)) * 100);
export const kTokens = (n: number) => (n >= 1_000_000 ? `${+(n / 1_000_000).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${Math.round(n)}`);
export const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Twinkle order of a pixel mark – a diagonal wave */
export const WAVE = [0, 120, 240, 120, 240, 360, 240, 360, 480];
/** Each agent's own pixel mark: a 3×3 pattern, mirrored left to right, from its id – never fewer than five squares */
export const pattern = (id: string) => {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  for (let k = 0; k < 64; k++) {
    const bits = (h >> (k % 26)) & 63;
    const cells = [0, 1, 2].flatMap((r) => {
      const a = (bits >> (r * 2)) & 1;
      const b = (bits >> (r * 2 + 1)) & 1;
      return [a, b, a];
    });
    if (cells.filter(Boolean).length >= 5) return cells;
    h = (h * 1103515245 + 12345) >>> 0;
  }
  return [1, 0, 1, 0, 1, 0, 1, 0, 1];
};
/** Each agent's color: the lead blue, the sub-agents the next of the palette, helpers their parent's */
export const COLORS = ["#454545", "#626262", "#525252"];

/** One light per hop, this long – a longer path runs a little longer */
export const HOP = 520;

/* Status glyphs: Hugeicons Free (MIT, © Hugeicons, hugeicons.com); the loader is a plain arc */
export const StatusIcon = ({ status }: { status: CrewStatus }) => {
  if (status === "active")
    return (
      <svg className="ui-acrc__spin" width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <circle cx="12" cy="12" r="8.5" stroke="currentColor" strokeOpacity="0.25" strokeWidth="2.5" />
        <path d="M12 3.5A8.5 8.5 0 0 1 20.5 12" stroke="currentColor" strokeLinecap="round" strokeWidth="2.5" />
      </svg>
    );
  if (status === "done")
    return (
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M5 14L8.5 17.5L19 6.5" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.4" />
      </svg>
    );
  if (status === "failed")
    return (
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M13.9248 21H10.0752C5.44476 21 3.12955 21 2.27636 19.4939C1.42317 17.9879 2.60736 15.9914 4.97574 11.9985L6.90057 8.75333C9.17559 4.91778 10.3131 3 12 3C13.6869 3 14.8244 4.91777 17.0994 8.75332L19.0243 11.9985C21.3926 15.9914 22.5768 17.9879 21.7236 19.4939C20.8704 21 18.5552 21 13.9248 21Z" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" />
        <path d="M12 9V13" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" />
        <path d="M12 16.8V17" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.6" />
      </svg>
    );
  if (status === "paused" || status === "stopped")
    return (
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M9 6.5V17.5M15 6.5V17.5" stroke="currentColor" strokeLinecap="round" strokeWidth="2.6" />
      </svg>
    );
  if (status === "waiting")
    return (
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M22 12C22 17.5228 17.5228 22 12 22C6.47715 22 2 17.5228 2 12C2 6.47715 6.47715 2 12 2C17.5228 2 22 6.47715 22 12Z" stroke="currentColor" strokeWidth="2" />
        <path d="M12 7.5V12L14.5 14.5" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" />
      </svg>
    );
  return (
    <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="3.5" fill="currentColor" />
    </svg>
  );
};
/* Arrow: Hugeicons Free (MIT) */
export const InArrow = () => (
  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M5 5V10.5C5 12.433 6.567 14 8.5 14H19M19 14L15 10M19 14L15 18" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" />
  </svg>
);

/* Folder, chevron, check: Hugeicons Free (MIT, © Hugeicons, hugeicons.com) */
export const FolderIcon = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M2.5 7.5C2.5 6.12 3.62 5 5 5H8.9C9.5 5 10.07 5.27 10.45 5.74L11.6 7.2C11.98 7.67 12.55 7.94 13.15 7.94H19C20.38 7.94 21.5 9.06 21.5 10.44V16.5C21.5 17.88 20.38 19 19 19H5C3.62 19 2.5 17.88 2.5 16.5V7.5Z" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
  </svg>
);
export const Chevron = () => (
  <svg className="ui-acrc__chev" width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M18 9C18 9 13.58 15 12 15C10.42 15 6 9 6 9" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="1.8" />
  </svg>
);
export const Check = () => (
  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M5 14L8.5 17.5L19 6.5" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" />
  </svg>
);

export type Side = "top" | "bottom" | "left";
export type Link = { id: string; d: string; dot: [number, number]; rest: boolean; color?: string };
export type Pulse = { key: string; hops: { id: string; back: boolean }[]; to: string };
