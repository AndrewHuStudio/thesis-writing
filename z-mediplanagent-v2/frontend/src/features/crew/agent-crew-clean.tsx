import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode } from "react";
import { STATUS, resting, walk, depthOf, pct, kTokens, used, reduced, StatusIcon } from "./crew-shared";
import { AgentMark } from "./AgentMark";
import type { CrewAgent, CrewHandoff, Side, Link, Pulse } from "./crew-shared";
import { ExecutionIcon } from "../execution/ExecutionIcon";
import { Light, HandoffHighlight } from "./crew-effects";
import { CrewDetails } from "./CrewDetails";
import { css } from "./crew-styles";
export type { CrewAgent, CrewHandoff, CrewStatus } from "./crew-shared";

const minimumZoom = 0.85;

export function AgentCrew({ root, handoffs, suspended, renderToolReceipt, onDecision }: {
  root: CrewAgent;
  handoffs: CrewHandoff[];
  suspended: boolean;
  renderToolReceipt: (id: string) => ReactNode;
  onDecision: (id: string) => void;
}) {
  const viewportRef = useRef<HTMLDivElement>(null);
  const boxRef = useRef<HTMLDivElement>(null);
  const all = walk(root);
  const colorOf = new Map(all.map(a => [a.id, a.color]));
  const parentOf = new Map<string, string>();
  all.forEach((a) => (a.children ?? []).forEach((k) => parentOf.set(k.id, a.id)));

  const kids = root.children ?? [];
  const [zoom, setZoom] = useState(1);
  const overflowed = useRef(false);

  /* ----- The connectors, measured from the cards ----- */
  const nodes = useRef(new Map<string, HTMLElement>());
  const [links, setLinks] = useState<Link[]>([]);
  const [size, setSize] = useState({ w: 0, h: 0 });
  const drawn = useRef("");
  const measure = () => {
    const box = boxRef.current;
    if (!box) return;
    const outer = box.getBoundingClientRect();
    const scale = box.offsetWidth ? outer.width / box.offsetWidth : 1;
    const at = (el: HTMLElement) => {
      const r = el.getBoundingClientRect();
      return { x: (r.left - outer.left) / scale, y: (r.top - outer.top) / scale, w: r.width / scale, h: r.height / scale };
    };
    const R = 8;
    const next: Link[] = [];
    const row = box.querySelector<HTMLElement>(":scope > .ui-acrc__level");
    const rowTop = row ? at(row).y : null;
    const visit = (a: CrewAgent, depth: number) => {
      const pe = nodes.current.get(a.id);
      for (const k of a.children ?? []) {
        const ce = nodes.current.get(k.id);
        if (pe && ce) {
          const p = at(pe);
          const q = at(ce);
          const id = `${a.id}>${k.id}`;
          const rest = resting(k.status);
          if (depth === 0) {
            // Down from the lead, along a bar, and into each card – both bends rounded
            const x1 = p.x + p.w / 2;
            const y1 = p.y + p.h;
            const x2 = q.x + q.w / 2;
            const y2 = q.y;
            const mid = Math.round(y1 + ((rowTop ?? y2) - y1) / 2);
            const dx = x2 - x1;
            const sg = Math.sign(dx);
            const r = Math.max(0, Math.min(R, Math.abs(dx) / 2, (y2 - mid) / 2));
            const r1 = Math.max(0, Math.min(R, Math.abs(dx) / 2 - r, (mid - y1) / 2));
            const d = Math.abs(dx) < 12 ? `M${x1} ${y1}V${y2}` : `M${x1} ${y1}V${mid - r1}Q${x1} ${mid} ${x1 + sg * r1} ${mid}H${x2 - sg * r}Q${x2} ${mid} ${x2} ${mid + r}V${y2}`;
            next.push({ id, d, dot: [x1, y1], rest, color: colorOf.get(a.id) });
          } else {
            // Hanging below: down along the parent's left edge, then into the card's side
            const x1 = p.x + 21;
            const y1 = p.y + p.h;
            const x2 = q.x;
            const y2 = q.y + 21;
            const r = Math.max(0, Math.min(R, (x2 - x1) / 2, (y2 - y1) / 2));
            const d = x2 - x1 < 2 ? `M${x1} ${y1}V${q.y}` : `M${x1} ${y1}V${y2 - r}Q${x1} ${y2} ${x1 + r} ${y2}H${x2}`;
            next.push({ id, d, dot: [x1, y1], rest, color: colorOf.get(a.id) });
          }
        }
        visit(k, depth + 1);
      }
    };
    visit(root, 0);
    const w = box.offsetWidth;
    const h = box.offsetHeight;
    const key = JSON.stringify([next, w, h]);
    if (key === drawn.current) return;
    drawn.current = key;
    setLinks(next);
    setSize({ w, h });
  };
  const latest = useRef(measure);
  latest.current = measure;
  useLayoutEffect(() => {
    latest.current();
    const viewport = viewportRef.current;
    if (!viewport) return;
    const overflow = viewport.scrollWidth - viewport.clientWidth;
    const needsScroll = zoom === minimumZoom && overflow > 1;
    if (needsScroll && !overflowed.current) viewport.scrollLeft = overflow / 2;
    overflowed.current = needsScroll;
  });
  useLayoutEffect(() => {
    const box = boxRef.current;
    const viewport = viewportRef.current;
    if (!box || !viewport) return;
    const fit = () => {
      if (box.offsetWidth > 0 && viewport.clientWidth > 0) {
        setZoom(Math.min(1, Math.max(minimumZoom, viewport.clientWidth / box.offsetWidth)));
      }
      latest.current();
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(viewport);
    observer.observe(box);
    document.fonts?.ready.then(() => latest.current());
    return () => observer.disconnect();
  }, []);

  /* ----- Handoffs: a light along the connectors, up to where the two meet, then down ----- */
  const seen = useRef<Set<string> | null>(null);
  const [pulses, setPulses] = useState<Pulse[]>([]);
  const [rang, setRang] = useState<Record<string, { n: number; side: Side }>>({});
  useEffect(() => {
    if (!seen.current) {
      seen.current = new Set(handoffs.map((h) => h.id));
      setPulses([]);
      setRang({});
      return;
    }
    const fresh = handoffs.filter((h) => !seen.current!.has(h.id));
    if (!fresh.length) return;
    fresh.forEach((h) => seen.current!.add(h.id));
    const chain = (id: string) => {
      const list = [id];
      for (let p = parentOf.get(id); p; p = parentOf.get(p)) list.push(p);
      return list;
    };
    const add: Pulse[] = [];
    for (const h of fresh) {
      if (!colorOf.has(h.from) || !colorOf.has(h.to)) continue;
      const up = chain(h.from);
      const down = chain(h.to);
      const meet = up.find((id) => down.includes(id)) ?? root.id;
      const hops: Pulse["hops"] = [];
      for (let i = 0; up[i] !== meet; i++) hops.push({ id: `${up[i + 1]}>${up[i]}`, back: true });
      const downPath = down.slice(0, down.indexOf(meet)).reverse();
      let from = meet;
      for (const id of downPath) {
        hops.push({ id: `${from}>${id}`, back: false });
        from = id;
      }
      add.push({ key: h.id, hops, to: h.to });
    }
    if (!suspended && !reduced()) setPulses((list) => [...list, ...add]);
  }, [handoffs, suspended]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (suspended) setPulses([]); }, [suspended]);
  // Where the light enters the card: from above into a sub-agent side by side, into the side of one hanging below,
  // and up into its parent where the connector leaves it
  const entry = (p: Pulse): Side => {
    const hop = p.hops[p.hops.length - 1];
    if (!hop || hop.back) return "bottom";
    const [from] = hop.id.split(">");
    return from === root.id ? "top" : "left";
  };
  const arrived = (p: Pulse) => setRang((r) => ({ ...r, [p.to]: { n: (r[p.to]?.n ?? 0) + 1, side: entry(p) } }));
  const finished = (p: Pulse) => setPulses((list) => list.filter((x) => x.key !== p.key));

  /* ----- Details: a click on a card opens what else there is to know, under it ----- */
  const [openId, setOpenId] = useState<string | null>(null);
  const open = openId ? all.find((a) => a.id === openId) : undefined;
  const panelRef = useRef<HTMLDivElement>(null);
  const [panelAt, setPanelAt] = useState<{ x: number; y: number; w: number; up: boolean } | null>(null);
  const pick = (a: CrewAgent) => {
    if (a.decisionId) {
      setOpenId(null);
      onDecision(a.decisionId);
      return;
    }
    setOpenId((o) => (o === a.id ? null : a.id));
  };
  const close = () => {
    const id = openId;
    setOpenId(null);
    if (id) nodes.current.get(id)?.focus();
  };
  // The details sit in the top layer, fixed to the screen under their card (above it when the screen ends too soon) –
  // so they never push the page around or get cut off by what holds the crew, and follow the card on scroll
  const place = () => {
    const el = openId ? nodes.current.get(openId) : undefined;
    const panel = panelRef.current;
    const viewport = viewportRef.current;
    if (!el || !panel || !viewport) return;
    const r = el.getBoundingClientRect();
    const view = viewport.getBoundingClientRect();
    if (r.right <= view.left || r.left >= view.right) {
      if (panel.contains(document.activeElement)) viewport.focus({ preventScroll: true });
      setOpenId(null);
      return;
    }
    if (!panel.matches(":popover-open")) {
      panel.showPopover();
      panel.querySelector("button")?.focus({ preventScroll: true });
    }
    const width = Math.round(Math.min(window.innerWidth - 16, Math.max(el.offsetWidth, el.dataset.kind === "tool" ? 244 : 0)));
    panel.style.width = `${width}px`;
    const h = panel.offsetHeight;
    // It stays inside the crew where it can: under the card while there's room, else above it; if neither fits, under
    // the card (reaching a little past the crew) as long as the screen has room
    const box = boxRef.current?.closest(".ui-acrc")?.getBoundingClientRect();
    const floor = Math.min(window.innerHeight - 8, box ? box.bottom : Infinity);
    const ceil = Math.max(8, box ? box.top : -Infinity);
    const fitsBelow = r.bottom + 6 + h <= floor;
    const fitsAbove = r.top - 6 - h >= ceil;
    const up = !fitsBelow && (fitsAbove || r.bottom + 6 + h > window.innerHeight - 8);
    const next = { x: Math.round(Math.max(8, Math.min(Math.max(r.left, view.left), window.innerWidth - width - 8))), y: Math.round(Math.max(8, Math.min(window.innerHeight - h - 8, up ? r.top - 6 - h : r.bottom + 6))), w: width, up };
    setPanelAt((p) => (p && p.x === next.x && p.y === next.y && p.w === next.w && p.up === next.up ? p : next));
  };
  const placeRef = useRef(place);
  placeRef.current = place;
  useLayoutEffect(() => placeRef.current());
  useEffect(() => {
    if (!openId) return setPanelAt(null);
    const on = () => placeRef.current();
    window.addEventListener("scroll", on, true);
    window.addEventListener("resize", on);
    return () => {
      window.removeEventListener("scroll", on, true);
      window.removeEventListener("resize", on);
    };
  }, [openId]);
  useEffect(() => {
    if (!openId) return;
    const away = (e: PointerEvent) => {
      const t = e.target as Node;
      if (panelRef.current?.contains(t) || nodes.current.get(openId)?.contains(t)) return;
      setOpenId(null);
    };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [openId]);

  /* ----- Keyboard: one tab stop, the arrows walk the cards ----- */
  const [focusId, setFocusId] = useState(root.id);
  const current = all.some((a) => a.id === focusId) ? focusId : root.id;
  const onKey = (e: KeyboardEvent<HTMLDivElement>, a: CrewAgent) => {
    if (e.target !== e.currentTarget) return;
    const i = all.findIndex((x) => x.id === a.id);
    const go = (j: number) => {
      const next = all[(j + all.length) % all.length];
      setFocusId(next.id);
      nodes.current.get(next.id)?.focus();
    };
    if (e.key === "ArrowRight" || e.key === "ArrowDown") go(i + 1);
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") go(i - 1);
    else if (e.key === "Home") go(0);
    else if (e.key === "End") go(all.length - 1);
    else if (e.key === "Enter" || e.key === " ") pick(a);
    else if (e.key === "Escape" && openId) close();
    else return;
    e.preventDefault();
  };

  /* ----- One agent ----- */
  const card = (a: CrewAgent) => {
    const c = pct(a.context);
    const tone = c >= 95 ? "red" : c >= 80 ? "orange" : undefined;
    const isTool = a.toolId !== undefined;
    return (
      <div
        className="ui-acrc__node"
        data-status={a.status}
        data-rest={resting(a.status) ? "" : undefined}
        data-kind={isTool ? "tool" : "agent"}
        data-call-id={a.toolId}
        data-open={openId === a.id ? "" : undefined}
        role="button"
        aria-expanded={a.decisionId ? undefined : openId === a.id}
        aria-haspopup={a.decisionId ? undefined : "dialog"}
        style={{ "--ui-acrc-c": colorOf.get(a.id) } as CSSProperties}
        ref={(el) => {
          if (el) nodes.current.set(a.id, el);
          else nodes.current.delete(a.id);
        }}
        tabIndex={a.id === current ? 0 : -1}
        aria-label={`${a.name}: ${STATUS[a.status]}${a.activity ? `, ${a.activity}` : ""}${a.context !== undefined ? `, 上下文使用量 ${c}%` : ""}`}
        onFocus={(e) => e.target === e.currentTarget && setFocusId(a.id)}
        onKeyDown={(e) => onKey(e, a)}
        onClick={() => pick(a)}
      >
        {rang[a.id] ? (
          <HandoffHighlight key={rang[a.id].n} side={rang[a.id].side} />
        ) : null}
        <div className="ui-acrc__top">
          <span className="ui-acrc__avatar" aria-hidden="true">
            {a.toolIcon ? <ExecutionIcon name={a.toolIcon} /> : (
              <AgentMark name={a.name} busy={!suspended && a.status === "active"} />
            )}
          </span>
          <span className="ui-acrc__who">
            <span className="ui-acrc__name" dir="auto" title={a.name}>
              {a.name}
            </span>
            {a.model && !isTool && (
              <span className="ui-acrc__model" title={a.model}>
                {a.model}
              </span>
            )}
          </span>
          <span className="ui-acrc__status" data-status={a.status} title={STATUS[a.status]}>
            <StatusIcon status={a.status} />
            <span className={isTool ? "ui-acrc__tool-status-label" : undefined}>{STATUS[a.status]}</span>
          </span>
        </div>
        <p className="ui-acrc__act" dir="auto" data-live={!suspended && a.status === "active" ? "" : undefined} title={a.activity}>
          {a.activity ?? " "}
        </p>
        {!isTool && a.context !== undefined && (
          <div className="ui-acrc__ctx" data-tone={tone}>
            <span className="ui-acrc__meter" aria-hidden="true">
              <i style={{ width: `${c}%` }} />
            </span>
            <span className="ui-acrc__num">{a.contextLimit ? `${kTokens(used(a))} / ${kTokens(a.contextLimit)}` : `${c}%`}</span>
          </div>
        )}
      </div>
    );
  };
  const hang = (a: CrewAgent, depth: number): ReactNode => (
    <div className="ui-acrc__hang" key={a.id} role="treeitem" aria-label={a.name} style={depth === 1 ? ({ "--ui-acrc-col": depthOf(a) } as CSSProperties) : undefined}>
      {card(a)}
      {!!a.children?.length && (
        <div className="ui-acrc__below" role="group">
          {a.children.map((k) => hang(k, depth + 1))}
        </div>
      )}
    </div>
  );

  const dots = new Map<string, { at: [number, number]; rest: boolean; color?: string }>();
  for (const l of links) {
    const k = l.dot.join(",");
    const d = dots.get(k);
    dots.set(k, { at: l.dot, rest: d ? d.rest && l.rest : l.rest, color: l.color });
  }
  const byLink = new Map(links.map((l) => [l.id, l]));

  return (
    <section className="ui-acrc" aria-label="本轮协作">
      <style href="ui-agent-crew-clean" precedence="default">
        {css}
      </style>
      <div ref={viewportRef} className="ui-acrc__viewport" tabIndex={-1}>
        <div ref={boxRef} className="ui-acrc__tree" style={{ zoom }} role="tree" aria-label="本轮协作">
          <svg className="ui-acrc__links" width={size.w} height={size.h} aria-hidden="true">
            {links.map((l) => (
              <path key={l.id} d={l.d} pathLength={1} className="ui-acrc__link" data-rest={l.rest ? "" : undefined} style={{ "--ui-acrc-lc": l.color } as CSSProperties} />
            ))}
            {pulses.map((p) => (
              <Light key={p.key} hops={p.hops.map((h) => ({
                d: byLink.get(h.id)?.d, back: h.back, color: colorOf.get(h.id.split(">")[h.back ? 1 : 0])
              }))} onArrive={() => arrived(p)} onDone={() => finished(p)} />
            ))}
          </svg>
          <svg className="ui-acrc__links ui-acrc__dots" width={size.w} height={size.h} aria-hidden="true">
            {[...dots.values()].map((d) => (
              <circle key={d.at.join(",")} cx={d.at[0]} cy={d.at[1]} r="3" className="ui-acrc__dot" data-rest={d.rest ? "" : undefined} style={{ "--ui-acrc-lc": d.color } as CSSProperties} />
            ))}
          </svg>

          <div className="ui-acrc__root" role="treeitem" aria-label={root.name}>
            {card(root)}
          </div>
          {kids.length > 0 && (
            <div className="ui-acrc__level" role="group">
              {kids.map((k) => hang(k, 1))}
            </div>
          )}
        </div>
      </div>
      {open && <CrewDetails ref={panelRef} agent={open} at={panelAt} onClose={close}
        toolReceipt={open.toolId === undefined ? undefined : renderToolReceipt(open.toolId)} />}
    </section>
  );
}
