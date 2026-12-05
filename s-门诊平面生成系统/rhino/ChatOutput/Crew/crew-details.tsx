import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { CrewStatus, CrewAgent, CrewProject, CrewSteer, CrewHandoff, AgentCrewProps, dollars, took, used, realCost, STATUS, resting, walk, depthOf, pct, kTokens, reduced, WAVE, pattern, COLORS, HOP, StatusIcon, InArrow, FolderIcon, Chevron, Check, Side, Link, Pulse } from "./crew-shared";
/** The details of one agent, as wide as its card: what it was asked, its model, how long and how much, and its tools */
export type DetailsProps = {
  agent: CrewAgent;
  color?: string;
  formatCost: (n: number) => string;
  at: { x: number; y: number; w: number; up: boolean } | null;
  onClose: () => void;
  onSteer?: (action: CrewSteer, message?: string) => void;
  ref: Ref<HTMLDivElement>;
};
/** The live region's words for each steering action */
export const STEER_SAID: Record<CrewSteer, string> = { pause: "Paused", resume: "Resumed", stop: "Stopped", retry: "Retrying", message: "Sent to", approve: "Approved for", decline: "Declined for" };
export function Details({ agent: a, color, formatCost, at, onClose, onSteer, ref }: DetailsProps) {
  const [composing, setComposing] = useState(false);
  const [text, setText] = useState("");
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    if (composing) input.current?.focus();
  }, [composing]);
  // What fits the agent's state: approve or decline when it waits, pause or resume, stop, retry, and always a message
  const acts: { action: CrewSteer; label: string; primary?: boolean }[] =
    a.status === "waiting"
      ? [
          { action: "decline", label: "Decline" },
          { action: "approve", label: "Approve", primary: true },
        ]
      : a.status === "active"
        ? [
            { action: "pause", label: "Pause" },
            { action: "stop", label: "Stop" },
          ]
        : a.status === "paused"
          ? [
              { action: "stop", label: "Stop" },
              { action: "resume", label: "Resume", primary: true },
            ]
          : a.status === "failed"
            ? [{ action: "retry", label: "Retry", primary: true }]
            : [];
  const running = a.started !== undefined && a.ended === undefined && !resting(a.status);
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    const id = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(id);
  }, [running]);
  const cost = realCost(a.cost);
  const time = a.started !== undefined ? took((a.ended ?? (running ? now : a.started)) - a.started) : undefined;
  return (
    <div
      ref={ref}
      className="ui-acrc__panel"
      popover="manual"
      role="dialog"
      aria-label={`${a.name} – details`}
      data-up={at?.up ? "" : undefined}
      style={{ left: at?.x ?? 0, top: at?.y ?? 0, width: at?.w, visibility: at ? undefined : "hidden", "--ui-acrc-c": color } as CSSProperties}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onClose();
        }
      }}
    >
      <div className="ui-acrc__panel-head">
        <span className="ui-acrc__panel-name" dir="auto">
          {a.name}
        </span>
        <button type="button" className="ui-acrc__panel-close" aria-label="Close" onClick={onClose}>
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
            <path d="M18 6L6 18M6 6L18 18" stroke="currentColor" strokeLinecap="round" strokeWidth="2" />
          </svg>
        </button>
      </div>
      {a.task && (
        <p className="ui-acrc__panel-task" dir="auto" title={a.task}>
          {a.task}
        </p>
      )}
      {a.kind === "tool" && a.activity && <p className="ui-acrc__panel-task">{a.activity}</p>}
      {!!a.toolReceipts?.length && (
        <ul className="ui-acrc__receipts" aria-label="工具回执">
          {a.toolReceipts.map((tool) => <li key={tool.id}>
            <b>{tool.name} · {STATUS[tool.status]}</b>
            {tool.activity && <span>{tool.activity}</span>}
          </li>)}
        </ul>
      )}
      {a.model && (
        <div className="ui-acrc__panel-tools">
          <span className="ui-acrc__chip" title={a.model}>
            {a.modelLogo && (
              <span className="ui-acrc__chip-logo" aria-hidden="true">
                {a.modelLogo}
              </span>
            )}
            <span dir="auto">{a.model}</span>
          </span>
        </div>
      )}
      {(time || cost !== undefined || a.context !== undefined) && (
        <dl className="ui-acrc__usage">
          {time && (
            <div>
              <dt>{running ? "Running" : "Time"}</dt>
              <dd>{time}</dd>
            </div>
          )}
          {cost !== undefined && (
            <div>
              <dt>Cost</dt>
              <dd>{formatCost(cost)}</dd>
            </div>
          )}
          {a.context !== undefined && (
            <div>
              <dt>Tokens</dt>
              <dd>{a.contextLimit ? kTokens(used(a)) : `${pct(a.context)}%`}</dd>
            </div>
          )}
        </dl>
      )}
      {!!a.tools?.length && (
        <div className="ui-acrc__panel-tools">
          {a.tools.map((t) => (
            <span key={t.name} className="ui-acrc__chip">
              <span className="ui-acrc__chip-logo" aria-hidden="true">
                {t.logo}
              </span>
              <span dir="auto">{t.name}</span>
            </span>
          ))}
        </div>
      )}
      {a.last && (
        <p className="ui-acrc__panel-last" dir="auto">
          <InArrow />
          <span>
            <b>{a.last.from}</b> {a.last.text}
          </span>
        </p>
      )}
      {onSteer &&
        (composing ? (
          <form
            className="ui-acrc__say"
            onSubmit={(e) => {
              e.preventDefault();
              if (!text.trim()) return;
              onSteer("message", text.trim());
              setText("");
              setComposing(false);
            }}
          >
            <input
              ref={input}
              className="ui-acrc__say-input"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder={`Tell ${a.name}…`}
              aria-label={`Message to ${a.name}`}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.stopPropagation();
                  setComposing(false);
                }
              }}
            />
            <button type="submit" className="ui-acrc__btn" data-primary="" data-icon="" aria-label="Send" disabled={!text.trim()}>
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
                <path d="M12 19V5M12 5L6 11M12 5L18 11" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" />
              </svg>
            </button>
          </form>
        ) : (
          <div className="ui-acrc__acts">
            <button type="button" className="ui-acrc__btn" onClick={() => setComposing(true)}>
              Message
            </button>
            {acts.map((x) => (
              <button key={x.action} type="button" className="ui-acrc__btn" data-primary={x.primary ? "" : undefined} onClick={() => onSteer(x.action)}>
                {x.label}
              </button>
            ))}
          </div>
        ))}
    </div>
  );
}

/** The project switcher, top left: the project's name with a chevron, and a list of the others with what's going on in them */
export function ProjectSwitch({ projects, value, onChange }: { projects: CrewProject[]; value: string; onChange: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [hi, setHi] = useState(0);
  const btn = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const uid = useId();
  const byKey = useRef(false);
  const cur = projects.find((p) => p.id === value) ?? projects[0];
  useEffect(() => {
    if (!open) return;
    setHi(Math.max(0, projects.findIndex((p) => p.id === cur.id)));
    // Opened by a click, the list takes the focus without a ring; by the keyboard, with one
    list.current?.focus({ focusVisible: byKey.current } as FocusOptions);
    const away = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!list.current?.contains(t) && !btn.current?.contains(t)) setOpen(false);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const choose = (p: CrewProject, key = false) => {
    setOpen(false);
    btn.current?.focus({ focusVisible: key } as FocusOptions);
    if (p.id !== value) onChange(p.id);
  };
  return (
    <div className="ui-acrc__proj">
      <button
        ref={btn}
        type="button"
        className="ui-acrc__proj-btn"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={(e) => {
          byKey.current = e.detail === 0;
          setOpen((o) => !o);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            byKey.current = true;
            setOpen(true);
          }
        }}
      >
        <FolderIcon />
        <span className="ui-acrc__proj-name" dir="auto">
          {cur.name}
        </span>
        <Chevron />
      </button>
      {open && (
        <div
          ref={list}
          className="ui-acrc__proj-menu"
          role="listbox"
          tabIndex={-1}
          aria-label="Projects"
          aria-activedescendant={`${uid}-${hi}`}
          onKeyDown={(e) => {
            const n = projects.length;
            if (e.key === "ArrowDown") setHi((h) => (h + 1) % n);
            else if (e.key === "ArrowUp") setHi((h) => (h - 1 + n) % n);
            else if (e.key === "Home") setHi(0);
            else if (e.key === "End") setHi(n - 1);
            else if (e.key === "Enter" || e.key === " ") choose(projects[hi], true);
            else if (e.key === "Escape") {
              setOpen(false);
              btn.current?.focus();
            } else if (e.key === "Tab") setOpen(false);
            else return;
            if (e.key !== "Tab") e.preventDefault();
          }}
        >
          {projects.map((p, i) => (
            <div
              key={p.id}
              id={`${uid}-${i}`}
              role="option"
              aria-selected={p.id === cur.id}
              className="ui-acrc__proj-item"
              data-hi={i === hi ? "" : undefined}
              onPointerMove={() => setHi(i)}
              onClick={() => choose(p)}
            >
              <FolderIcon />
              <span className="ui-acrc__proj-label" dir="auto" title={p.name}>
                {p.name}
              </span>
              {p.needsYou ? (
                <span className="ui-acrc__proj-meta" data-wait="">
                  {p.needsYou} needs you
                </span>
              ) : p.working ? (
                <span className="ui-acrc__proj-meta">{p.working} working</span>
              ) : null}
              <span className="ui-acrc__proj-check">{p.id === cur.id && <Check />}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
