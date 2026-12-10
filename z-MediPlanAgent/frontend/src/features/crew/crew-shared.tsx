import type { ExecutionIconName } from '../execution/tool-registry'

export type CrewStatus = "dispatched" | "received" | "active" | "idle" | "paused" | "waiting" | "done" | "failed" | "partial" | "stopped" | "stale" | "cancelled";

export type CrewAgent = {
  id: string;
  name: string;
  toolId?: string;
  toolIcon?: ExecutionIconName;
  status: CrewStatus;
  model?: string;
  activity?: string;
  context?: number;
  contextLimit?: number;
  task?: string;
  color: string;
  children?: CrewAgent[];
  decisionId?: string;
};

export type CrewHandoff = { id: string; from: string; to: string; label?: string };



export const used = (a: { context?: number; contextLimit?: number }) => Math.min(1, Math.max(0, Number.isFinite(a.context) ? (a.context as number) : 0)) * (a.contextLimit ?? 0);
export const STATUS: Record<CrewStatus, string> = {
  dispatched: "已委派", received: "已接收", active: "执行中", idle: "待执行", paused: "已暂停",
  waiting: "等待输入", done: "已完成", failed: "失败", partial: "部分完成", stopped: "已停止", stale: "已失效", cancelled: "已取消",
};
export const resting = (s: CrewStatus) => s === "idle" || s === "done" || s === "paused" || s === "stopped" || s === "cancelled";
export const walk = (a: CrewAgent): CrewAgent[] => [a, ...(a.children ?? []).flatMap(walk)];
// Tool cards fit within their parent column and do not widen it.
export const depthOf = (a: CrewAgent): number => Math.max(0, ...(a.children ?? []).filter(k => k.toolId === undefined).map(k => depthOf(k) + 1));
export const pct = (v?: number) => Math.round(Math.min(1, Math.max(0, Number.isFinite(v) ? (v as number) : 0)) * 100);
export const kTokens = (n: number) => (n >= 1_000_000 ? `${+(n / 1_000_000).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}k` : `${Math.round(n)}`);
export const reduced = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Twinkle order of a pixel mark – a diagonal wave */
export const WAVE = [0, 120, 240, 120, 240, 360, 240, 360, 480];
// Pixel grids from the legacy agent-marks.svg, in role order.
const marks: Record<string, string> = {
  Lead: "111111101",
  Analyst: "101010111",
  Topology: "111111010",
  Layout: "101111010",
  Reviewer: "101101101",
};
export const pattern = (id: string) => [...(marks[id] ?? "101010101")].map(cell => cell === "1");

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
  if (status === "cancelled")
    return (
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
        <path d="M7 7l10 10M17 7 7 17" stroke="currentColor" strokeLinecap="round" strokeWidth="2.4" />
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
export type Side = "top" | "bottom" | "left";
export type Link = { id: string; d: string; dot: [number, number]; rest: boolean; color?: string };
export type Pulse = { key: string; hops: { id: string; back: boolean }[]; to: string };
