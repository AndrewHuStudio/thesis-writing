import { useEffect, useRef, type CSSProperties } from "react";
import { HOP, type Side } from "./crew-shared";

const LIGHT = 24;
export function Light({ hops, onArrive, onDone }: { hops: { d?: string; back: boolean; color?: string }[]; onArrive: () => void; onDone: () => void }) {
  const refs = useRef<(SVGPathElement | null)[]>([]);
  const done = useRef(onDone);
  done.current = onDone;
  const arrive = useRef(onArrive);
  arrive.current = onArrive;
  useEffect(() => {
    let delay = 0;
    const anims: Animation[] = [];
    hops.forEach((h, i) => {
      const line = refs.current[i];
      if (!line) return;
      const length = line.getTotalLength();
      const duration = Math.max(220, Math.min(430, HOP * (length / 180)));
      line.style.strokeDasharray = LIGHT + " " + (length + LIGHT * 2);
      const start = LIGHT;
      const end = -length;
      anims.push(line.animate([
        { strokeDashoffset: h.back ? end : start, opacity: 1 },
        { strokeDashoffset: h.back ? start : end, opacity: 1 },
      ], { duration, delay, easing: "ease-in-out" }));
      delay += duration;
    });
    const last = anims[anims.length - 1];
    if (!last) {
      arrive.current();
      done.current();
      return;
    }
    // The card lights up as the light's middle reaches it; the light itself runs on and out
    const t = window.setTimeout(() => arrive.current(), Math.max(0, delay - 70));
    last.onfinish = () => done.current();
    return () => {
      window.clearTimeout(t);
      anims.forEach((a) => a.cancel());
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <g className="ui-acrc__light">
      {hops.map((hop, index) => hop.d && (
        <path key={index} ref={element => { refs.current[index] = element; }}
          d={hop.d} style={{ "--ui-acrc-lc": hop.color } as CSSProperties} />
      ))}
    </g>
  );
}

export function HandoffHighlight({ side }: { side: Side }) {
  return <span className="ui-acrc__got" data-side={side} aria-hidden="true" />;
}
