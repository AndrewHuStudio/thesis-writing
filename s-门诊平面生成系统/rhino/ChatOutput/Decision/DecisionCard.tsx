import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";

/*
 * Decision Card – a question from an agent presented above the chat composer.
 * It sits just above your chat composer as a card of its own: the composer stays for new prompts, the card takes the answer.
 * Clean style: one white card with a hairline edge and a soft lift – no gray layer around it.
 *   · the question, then three to five numbered rows – a title and one line each, one may be Recommended
 *   · approval: two or three facts (To, Subject, …), then Approve and Decline · pick: small preview tiles
 *   · the last row takes your own words – a round send arrow shows once you type, Enter sends
 *   · a click or 1–5 answers at once; ↑ ↓ move, ↓ from the last row goes into the field; Esc or Later folds it to one line
 *   · after the last answer it folds away smoothly
 */

export type DecisionKind = "decision" | "pick" | "approval";
/** A gray block of a preview tile, on a 120 × 80 grid */
export type DecisionBlock = { x: number; y: number; w: number; h: number; r?: number; tone?: "ink" | "mid" | "soft" };
export type DecisionOption = {
  id: string;
  title: string;
  /** One line – it ends in … when it doesn't fit */
  summary?: string;
  /** A small gray Recommended tag – the row is also where the focus starts */
  recommended?: boolean;
  /** pick: what the tile shows – your own node, or gray blocks on a 120 × 80 grid */
  preview?: ReactNode;
  blocks?: DecisionBlock[];
};
export type Decision = {
  id: string;
  question: string;
  reason?: string;
  /** The task it belongs to – shown muted in the head */
  task?: string;
  /** decision: rows to pick from · pick: preview tiles · approval: facts, then Approve / Decline (default: decision) */
  kind?: DecisionKind;
  /** decision and pick – three to five */
  options?: DecisionOption[];
  /** approval – two or three lines of what it will do */
  facts?: { label: string; value: string }[];
  content?: ReactNode;
  headerActions?: ReactNode;
  foldedActions?: ReactNode;
};
/** What you answered: an option or your own words – or approve / decline */
export type DecisionAnswer = { option?: string; text?: string } | "approve" | "decline";

export type DecisionCardLabels = {
  later: string;
  show: string;
  recommended: string;
  approve: string;
  decline: string;
  own: string;
  send: string;
  previous: string;
  next: string;
  waiting: (n: number) => string;
  of: (i: number, n: number) => string;
};

export type DecisionCardProps = {
  /** The host removes a decision only after its answer is accepted. */
  decisions: Decision[];
  onDecide?: (id: string, answer: DecisionAnswer) => void;
  onFold?: (id: string, folded: boolean) => void;
  onDraft?: (id: string, text: string) => void;
  folded: boolean;
  draft: string;
  drafts?: Record<string, string>;
  busy?: boolean;
  submitting?: boolean;
  message?: string;
  /** Change it (e.g. a counter) to bring the card up from elsewhere – it unfolds, pulses gray once and takes the focus */
  reveal?: number;
  labels?: Partial<DecisionCardLabels>;
  className?: string;
};

const LABELS: DecisionCardLabels = {
  later: "Later",
  show: "Show",
  recommended: "Recommended",
  approve: "Approve",
  decline: "Decline",
  own: "Something else…",
  send: "Send",
  previous: "Previous decision",
  next: "Next decision",
  waiting: (n) => (n === 1 ? "1 decision waiting" : `${n.toLocaleString("en-US")} decisions waiting`),
  of: (i, n) => `${i} of ${n}`,
};

type Row = { id: string; title: string; summary?: string; recommended?: boolean; preview?: ReactNode; blocks?: DecisionBlock[]; answer: DecisionAnswer };

const rowsOf = (d: Decision, L: DecisionCardLabels): Row[] =>
  d.kind === "approval"
    ? [
        { id: "approve", title: L.approve, answer: "approve" },
        { id: "decline", title: L.decline, answer: "decline" },
      ]
    : (d.options ?? []).slice(0, 5).map((o) => ({ ...o, answer: { option: o.id } }));

/* ---------- Icons: Hugeicons Free (MIT, © Hugeicons, hugeicons.com) ---------- */

const ArrowLeft = () => (
  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M15 6C15 6 9 10.42 9 12C9 13.58 15 18 15 18" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" />
  </svg>
);
const ArrowRight = () => (
  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M9 6C9 6 15 10.42 15 12C15 13.58 9 18 9 18" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" />
  </svg>
);
const ArrowUp = () => (
  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" aria-hidden="true">
    <path d="M12 5.5V19" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" />
    <path d="M18 11C18 11 13.58 5 12 5C10.42 5 6 11 6 11" stroke="currentColor" strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.2" />
  </svg>
);

/** A pick's preview: gray blocks on a small white page */
const Blocks = ({ blocks }: { blocks: DecisionBlock[] }) => (
  <svg className="ui-dcc__wire" viewBox="0 0 120 80" preserveAspectRatio="xMidYMid meet" aria-hidden="true">
    <rect className="ui-dcc__wire-page" x="0.5" y="0.5" width="119" height="79" rx="6" />
    {blocks.map((b, i) => (
      <rect key={i} data-tone={b.tone ?? "soft"} x={b.x} y={b.y} width={b.w} height={b.h} rx={b.r ?? 2} />
    ))}
  </svg>
);

/* ---------- The card ---------- */

export function DecisionCard({ decisions: open, onDecide, onFold, onDraft, folded, draft, drafts, busy, submitting, message, reveal, labels, className }: DecisionCardProps) {
  const L: DecisionCardLabels = { ...LABELS, ...labels };
  const [curId, setCurId] = useState<string | null>(null);
  const [pulse, setPulse] = useState(false);
  const [say, setSay] = useState("");
  const index = Math.max(0, open.findIndex((d) => d.id === curId));
  const current = open[index] ?? null;
  const mode = !current || submitting ? "none" : folded ? "min" : "full";
  const root = useRef<HTMLDivElement>(null);
  const want = useRef<"row" | "show" | "prev" | "next" | null>(null);
  // Was the focus inside the card while it rendered? If the focused row or button then leaves the page (an answer,
  // the pager, a decision dropped by your array), the focus moves to the next one instead of falling back to <body>
  const focusIn = useRef(false);
  focusIn.current = typeof document !== "undefined" && !!root.current?.contains(document.activeElement);

  const announce = (text: string) => setSay((s) => (s === text ? `${text} ` : text));

  // Focus moves once the next decision (or the folded line) is on screen
  useLayoutEffect(() => {
    const lost = focusIn.current && mode !== "none" && (!document.activeElement || document.activeElement === document.body);
    const w = want.current ?? (lost ? (mode === "min" ? "show" : "row") : null);
    want.current = null;
    if (!w) return;
    const box = root.current;
    const el =
      (w === "show" && box?.querySelector<HTMLElement>(".ui-dcc__show")) ||
      ((w === "prev" || w === "next") && box?.querySelector<HTMLElement>(`.ui-dcc__page[data-step="${w}"]`)) ||
      // No options: the field for your own words takes the focus
      box?.querySelector<HTMLElement>('[role="option"][tabindex="0"], .ui-dcc__input, .ui-dcc__entry input, .ui-dcc__operation button');
    el?.focus({ preventScroll: true });
  });

  // Brought up from elsewhere: unfold, a short gray pulse, and the focus
  const firstReveal = useRef(reveal);
  useEffect(() => {
    if (reveal === firstReveal.current) return;
    firstReveal.current = reveal;
    want.current = "row";
    setPulse(true);
    const t = window.setTimeout(() => setPulse(false), 700);
    return () => window.clearTimeout(t);
  }, [reveal]);

  const answer = (d: Decision, a: DecisionAnswer) => {
    if (!busy) onDecide?.(d.id, a);
  };
  const later = () => {
    if (!current || busy) return;
    want.current = "show";
    announce(`${L.later} – ${L.waiting(open.length)}`);
    onFold?.(current.id, true);
  };
  const show = () => {
    if (!current || busy) return;
    want.current = "row";
    onFold?.(current.id, false);
  };
  const page = (step: number) => {
    if (open.length < 2) return;
    // The same arrow keeps the focus once the next decision is on screen
    if (root.current?.contains(document.activeElement)) want.current = step < 0 ? "prev" : "next";
    setCurId(open[(index + step + open.length) % open.length].id);
  };

  return (
    <div ref={root} className={["ui-dcc", className].filter(Boolean).join(" ")} data-mode={mode}>
      <span className="ui-dcc__sr" role="status" aria-live="polite">
        {say}
      </span>
      <div className="ui-dcc__wrap" inert={mode === "none"}>
        <div className="ui-dcc__inner">
          {mode === "min" ? (
            <div className="ui-dcc__box ui-dcc__box--min">
              <div className="ui-dcc__head">
                <span className="ui-dcc__task ui-dcc__num">{open.length === 1 ? current?.question : L.waiting(open.length)}</span>
                <span className="ui-dcc__tools">
                  <button type="button" className="ui-dcc__link ui-dcc__show" onClick={show} disabled={busy}>
                    {L.show}
                  </button>
                  {current?.foldedActions}
                </span>
              </div>
            </div>
          ) : mode === "full" && current ? (
            <Card
              key={current.id}
              d={current}
              L={L}
              count={open.length}
              index={index}
              pulse={pulse}
              draft={drafts?.[current.id] ?? draft}
              busy={!!busy}
              message={message}
              onDraft={(text) => onDraft?.(current.id, text)}
              onAnswer={(a) => answer(current, a)}
              onLater={later}
              onPage={page}
            />
          ) : null}
        </div>
      </div>
    </div>
  );
}

function Card({
  d,
  L,
  count,
  index,
  pulse,
  draft,
  busy,
  message,
  onDraft,
  onAnswer,
  onLater,
  onPage,
}: {
  d: Decision;
  L: DecisionCardLabels;
  count: number;
  index: number;
  pulse: boolean;
  draft: string;
  busy: boolean;
  message?: string;
  onDraft: (text: string) => void;
  onAnswer: (a: DecisionAnswer) => void;
  onLater: () => void;
  onPage: (step: number) => void;
}) {
  const qid = `ui-dcc-q-${useId().replace(/:/g, "")}`;
  const rows = rowsOf(d, L);
  const tiles = d.kind === "pick";
  const [at, setAt] = useState(() => Math.max(0, rows.findIndex((r) => r.recommended)));
  const box = useRef<HTMLDivElement>(null);
  const own = useRef<HTMLInputElement>(null);

  const focusRow = (i: number) => {
    setAt(i);
    box.current?.querySelector<HTMLElement>(`[data-row="${i}"]`)?.focus();
  };
  const sendOwn = () => {
    if (busy) return;
    const text = draft.trim();
    if (!text) return own.current?.focus();
    onAnswer({ text });
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (busy || e.metaKey || e.ctrlKey || e.altKey || e.nativeEvent.isComposing) return;
    if (e.key === "Escape") {
      e.preventDefault();
      return onLater();
    }
    if ((e.target as HTMLElement).getAttribute("role") !== "option") return;
    const n = Number(e.key);
    if (n >= 1 && n <= rows.length) {
      e.preventDefault();
      return onAnswer(rows[n - 1].answer);
    }
    if (n === rows.length + 1 || (e.key === "ArrowDown" && at === rows.length - 1)) {
      e.preventDefault();
      return own.current?.focus();
    }
    const next = tiles ? ["ArrowRight", "ArrowDown"] : ["ArrowDown"];
    const prev = tiles ? ["ArrowLeft", "ArrowUp"] : ["ArrowUp"];
    if (next.includes(e.key)) (e.preventDefault(), focusRow(Math.min(rows.length - 1, at + 1)));
    else if (prev.includes(e.key)) (e.preventDefault(), focusRow(Math.max(0, at - 1)));
    else if (e.key === "Home") (e.preventDefault(), focusRow(0));
    else if (e.key === "End") (e.preventDefault(), focusRow(rows.length - 1));
    else if (e.key === "Enter" || e.key === " ") (e.preventDefault(), onAnswer(rows[at].answer));
  };

  return (
    <div ref={box} className="ui-dcc__box" role="group" aria-labelledby={qid} aria-busy={busy || undefined} data-pulse={pulse || undefined} onKeyDown={onKey}>
      <div className="ui-dcc__head">
        <p id={qid} className="ui-dcc__q" dir="auto">{d.question}</p>
        <span className="ui-dcc__tools">
          {count > 1 && (
            <span className="ui-dcc__pager">
              <button type="button" className="ui-dcc__page" data-step="prev" aria-label={L.previous} onClick={() => onPage(-1)}>
                <ArrowLeft />
              </button>
              {/* As wide as its longest count, so "9 of 12" → "10 of 12" doesn't shift the head */}
              <span className="ui-dcc__num ui-dcc__count" style={{ minWidth: `${L.of(count, count).length}ch` }}>
                {L.of(index + 1, count)}
              </span>
              <button type="button" className="ui-dcc__page" data-step="next" aria-label={L.next} onClick={() => onPage(1)}>
                <ArrowRight />
              </button>
            </span>
          )}
          {d.headerActions ?? <button type="button" className="ui-dcc__link" aria-keyshortcuts="Escape" onClick={onLater} disabled={busy}>
            {L.later}
          </button>}
        </span>
      </div>
      <div className="ui-dcc__body">
        {d.task && <p className="ui-dcc__task ui-dcc__context" dir="auto">{d.task}</p>}
        {d.reason && <p className="ui-dcc__reason" dir="auto">{d.reason}</p>}
        {d.facts && d.facts.length > 0 && (
          <dl className="ui-dcc__facts">
            {d.facts.slice(0, 3).map((f, i) => (
              <div key={i}>
                <dt title={f.label}>{f.label}</dt>
                <dd dir="auto">{f.value}</dd>
              </div>
            ))}
          </dl>
        )}
        {d.content ?? <>
        <div
          className={tiles ? "ui-dcc__tiles" : "ui-dcc__rows"}
          role="listbox"
          aria-labelledby={qid}
          aria-orientation={tiles ? "horizontal" : "vertical"}
          data-many={tiles && rows.length > 3 ? "" : undefined}
          style={tiles ? ({ "--ui-dcc-cols": Math.max(3, rows.length) } as CSSProperties) : undefined}
        >
          {rows.map((r, i) => (
            <button
              key={r.id}
              type="button"
              role="option"
              className={tiles ? "ui-dcc__tile" : "ui-dcc__opt"}
              data-row={i}
              aria-selected={i === at}
              aria-keyshortcuts={String(i + 1)}
              aria-disabled={busy || undefined}
              tabIndex={i === at ? 0 : -1}
              onFocus={() => setAt(i)}
              onClick={() => onAnswer(r.answer)}
            >
              {tiles && (
                <span className="ui-dcc__frame" aria-hidden="true">
                  {r.preview ?? (r.blocks ? <Blocks blocks={r.blocks} /> : null)}
                </span>
              )}
              {tiles && r.recommended && <span className="ui-dcc__tag ui-dcc__tag--tile">{L.recommended}</span>}
              <span className="ui-dcc__row">
                <span className="ui-dcc__key ui-dcc__num" aria-hidden="true">
                  {i + 1}
                </span>
                <span className="ui-dcc__text">
                  <span className="ui-dcc__title" dir="auto">
                    {r.title}
                  </span>
                  {!tiles && r.summary && (
                    <span className="ui-dcc__summary" dir="auto">
                      {r.summary}
                    </span>
                  )}
                </span>
                {r.recommended && <span className="ui-dcc__tag ui-dcc__tag--row">{L.recommended}</span>}
              </span>
            </button>
          ))}
        </div>
        <div className="ui-dcc__own" onClick={(e) => e.target === e.currentTarget && own.current?.focus()}>
          <span className="ui-dcc__key ui-dcc__num" aria-hidden="true">
            {rows.length + 1}
          </span>
          <input
            ref={own}
            className="ui-dcc__input"
            value={draft}
            readOnly={busy}
            maxLength={2000}
            placeholder={L.own}
            aria-label={`${L.own.replace(/…$/, "")}: ${d.question}`}
            aria-keyshortcuts={String(rows.length + 1)}
            dir="auto"
            onChange={(e) => onDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.nativeEvent.isComposing) return;
              if (e.key === "Enter") (e.preventDefault(), sendOwn());
              else if (e.key === "ArrowUp" && !draft) (e.preventDefault(), focusRow(rows.length - 1));
            }}
          />
          <button type="button" className="ui-dcc__send" aria-label={L.send} title={L.send} disabled={busy || !draft.trim()} data-shown={draft.trim() ? "" : undefined} tabIndex={draft.trim() ? 0 : -1} onClick={sendOwn}>
            <ArrowUp />
          </button>
        </div>
        </>}
        {message && <p className="ui-dcc__feedback" role="status">{message}</p>}
      </div>
    </div>
  );
}
