import { useEffect, useId, useLayoutEffect, useRef, useState, type CSSProperties, type KeyboardEvent, type ReactNode, type Ref } from "react";
import { CrewStatus, CrewAgent, CrewProject, CrewSteer, CrewHandoff, AgentCrewProps, dollars, took, used, realCost, STATUS, resting, walk, depthOf, pct, kTokens, reduced, WAVE, pattern, COLORS, HOP, StatusIcon, InArrow, FolderIcon, Chevron, Check, Side, Link, Pulse } from "./crew-shared";

/**
 * A handoff: a short light that runs along each connector on its way – up a branch backwards, down one forwards.
 * It is clear in the middle and fades to nothing at both ends: several centered dashes of falling length, each faint,
 * stack up where they overlap – so the light keeps bending with the connector's rounded corners
 */
export const LIGHT = 44;
export const LAYERS = 8;
export function Light({ hops, onArrive, onDone }: { hops: { d?: string; back: boolean; color?: string }[]; onArrive: () => void; onDone: () => void }) {
  const refs = useRef<(SVGPathElement | null)[][]>([]);
  const done = useRef(onDone);
  done.current = onDone;
  const arrive = useRef(onArrive);
  arrive.current = onArrive;
  useEffect(() => {
    let delay = 0;
    const anims: Animation[] = [];
    hops.forEach((h, i) => {
      const layer = refs.current[i]?.filter(Boolean) as SVGPathElement[] | undefined;
      if (!layer?.length) return;
      const len = layer[0].getTotalLength();
      const ms = Math.max(380, Math.min(HOP * 1.4, HOP * (len / 160)));
      layer.forEach((el, k) => {
        const l = (LIGHT * (LAYERS - k)) / LAYERS;
        el.style.strokeDasharray = `${l} ${len + LIGHT * 2}`;
        // The light's middle travels from just before the start to just past the end
        const at = (c: number) => -(c - l / 2);
        const a = -LIGHT / 2;
        const b = len + LIGHT / 2;
        anims.push(
          el.animate([{ strokeDashoffset: at(h.back ? b : a), opacity: 1 }, { strokeDashoffset: at(h.back ? a : b), opacity: 1 }], {
            duration: ms,
            delay,
            easing: "cubic-bezier(0.45, 0, 0.3, 1)",
            fill: "both",
          }),
        );
      });
      delay += ms - 80;
    });
    const last = anims[anims.length - 1];
    if (!last) {
      arrive.current();
      done.current();
      return;
    }
    // The card lights up as the light's middle reaches it; the light itself runs on and out
    const t = window.setTimeout(() => arrive.current(), Math.max(0, delay + 80 - 120));
    last.onfinish = () => done.current();
    return () => {
      window.clearTimeout(t);
      anims.forEach((a) => a.cancel());
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <g className="ui-acrc__light">
      {hops.map((h, i) =>
        h.d
          ? Array.from({ length: LAYERS }, (_, k) => (
              <path
                key={`${i}-${k}`}
                ref={(el) => {
                  (refs.current[i] ??= [])[k] = el;
                }}
                d={h.d}
                style={{ "--ui-acrc-lc": h.color } as CSSProperties}
              />
            ))
          : null,
      )}
    </g>
  );
}

/**
 * Gradient Floor from affectUI's motion library, as a one-off: the blurred two-layer floor glows up from the edge the
 * light came in by, its peaks and valleys rising and falling while it spreads across the card and fades out
 */
export const FLOOR = 950;
/** The floor is laid out this wide along whichever edge it comes in by – a card's width */
export const EDGE = 208;
export type Shape = {
  k: number;
  v1: [number, number]; c: [number, number]; l: [number, number]; bottom: number; r: [number, number];
  v4: [number, number]; v3: [number, number]; m2: [number, number]; m1: [number, number]; v2: [number, number];
};
export const GF_COLOR: Shape = {
  k: 1, v1: [926.8, 565.8], c: [302.1, 297.3], l: [291.3, 291.3], bottom: 1222.8, r: [3155.8, 361.3],
  v4: [2493.8, 565.8], v3: [2189.3, 565.8], m2: [1898.8, 428.8], m1: [1510.8, 428.8], v2: [1230.8, 565.8],
};
export const GF_LIGHT: Shape = {
  k: 0.8427, v1: [781.039, 476.815], c: [254.588, 250.543], l: [245.486, 245.486], bottom: 1030.49, r: [2659.48, 304.477],
  v4: [2101.59, 476.815], v3: [1844.98, 476.815], m2: [1600.17, 361.361], m1: [1273.19, 361.361], v2: [1037.23, 476.815],
};
export const shapePath = (p: Shape, t: number) => {
  const d = { l: 110 * Math.sin(t), m: -110 * Math.sin(t + 0.5), r: 110 * Math.sin(t + 1), vL: 80 * Math.sin(t + Math.PI / 2 + 0.25), vR: 80 * Math.sin(t - Math.PI / 2 + 0.75) };
  const y = (pt: [number, number], dy: number) => (pt[1] + dy * p.k).toFixed(1);
  return (
    `M${p.v1[0]} ${y(p.v1, d.vL)}C${p.v1[0]} ${y(p.v1, d.vL)} ${p.c[0]} ${y(p.c, d.l)} ${p.l[0]} ${y(p.l, d.l)}` +
    `V${p.bottom}H${p.r[0]}V${y(p.r, d.r)}L${p.v4[0]} ${y(p.v4, d.vR)}H${p.v3[0]}V${y(p.v3, d.vR)}` +
    `L${p.m2[0]} ${y(p.m2, d.m)}H${p.m1[0]}V${y(p.m1, d.m)}L${p.v2[0]} ${y(p.v2, d.vL)}H${p.v1[0]}V${y(p.v1, d.vL)}Z`
  );
};
let floorIds = 0;
export function Floor({ side }: { side: Side }) {
  const id = useRef(`ui-acrc-gf${++floorIds}`).current;
  const color = useRef<SVGPathElement>(null);
  const light = useRef<SVGPathElement>(null);
  // The shapes morph only while it shows – under a second
  useEffect(() => {
    let frame = 0;
    const start = performance.now();
    const tick = (now: number) => {
      const t = ((now - start) / 1100) * Math.PI * 2;
      color.current?.setAttribute("d", shapePath(GF_COLOR, t));
      light.current?.setAttribute("d", shapePath(GF_LIGHT, t));
      if (now - start < FLOOR) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, []);
  return (
    <span className="ui-acrc__got" data-side={side} aria-hidden="true">
      <span className="ui-acrc__floor">
        <span className="ui-acrc__floor-turn">
          <span className="ui-acrc__floor-rise">
          <span className="ui-acrc__gf ui-acrc__gf--color">
            <span className="ui-acrc__gf-bleed">
              <svg viewBox="0 0 3447.1 1514.1" preserveAspectRatio="none">
                <defs>
                  <linearGradient id={`${id}-fill`} x1="1723.8" y1="423.3" x2="1723.8" y2="894.3" gradientUnits="userSpaceOnUse">
                    <stop style={{ stopColor: "var(--ui-acrc-floor-1)" }} />
                    <stop offset="0.302885" style={{ stopColor: "var(--ui-acrc-floor-2)" }} />
                    <stop offset="0.673077" style={{ stopColor: "var(--ui-acrc-floor-3)" }} />
                  </linearGradient>
                </defs>
                <path ref={color} d={shapePath(GF_COLOR, 0)} fill={`url(#${id}-fill)`} />
              </svg>
            </span>
          </span>
          <span className="ui-acrc__gf ui-acrc__gf--light">
            <span className="ui-acrc__gf-bleed">
              <svg viewBox="0 0 2904.96 1275.97" preserveAspectRatio="none">
                <path ref={light} d={shapePath(GF_LIGHT, 0)} fill="#fff" fillOpacity="0.8" />
              </svg>
            </span>
          </span>
          </span>
        </span>
      </span>
    </span>
  );
}

/** A length in the Gradient Floor's 2200 wide design frame, scaled to the card's edge */
export const u = (n: number) => `calc(${n} * 100cqw / 2200)`;
