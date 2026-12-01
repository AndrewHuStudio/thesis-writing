import React, { useEffect, useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Streamdown } from "streamdown";
import "streamdown/styles.css";
import "./reply-layout.css";

const bridge = window.chrome.webview;
// Streamdown's word separator also splits Han characters and keeps joined emoji together.
const ink = { animation: "fadeIn", sep: "word", duration: 110, stagger: 6, maxBacklogMs: 80, easing: "ease-out" };
const components = {
  strong: ({ children }) => <strong>{children}</strong>,
  pre: ({ children }) => <pre>{children}</pre>,
  code: ({ children }) => <code>{children}</code>,
  table: ({ children }) => <div className="table-scroll"><table>{children}</table></div>,
  a: ({ href, children }) => /^https?:\/\//i.test(href || "")
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  img: ({ alt }) => <span>{alt}</span>
};

function Reply() {
  const [frame, setFrame] = useState(null);
  const [settled, setSettled] = useState(false);
  const root = document.getElementById("root");
  useEffect(() => {
    function receive({ data }) {
      if (typeof data.text !== "string") return;
      setSettled(false);
      setFrame(data);
    }
    bridge.addEventListener("message", receive);
    bridge.postMessage("ready");
    return () => bridge.removeEventListener("message", receive);
  }, []);
  // A slow WebView must get a frame to present this prefix before the host sends another.
  useLayoutEffect(() => {
    if (!frame) return;
    const paint = requestAnimationFrame(() => bridge.postMessage("shown"));
    return () => cancelAnimationFrame(paint);
  }, [frame]);
  useEffect(() => {
    if (!frame?.done) return;
    const tail = setTimeout(() => setSettled(true), ink.maxBacklogMs + ink.duration + 32);
    return () => clearTimeout(tail);
  }, [frame]);
  useLayoutEffect(() => {
    if (!settled || !frame?.done) return;
    const paint = requestAnimationFrame(() => bridge.postMessage("settled:" + frame.id));
    return () => cancelAnimationFrame(paint);
  }, [frame, settled]);
  useLayoutEffect(() => {
    const measure = () => bridge.postMessage("height:" + Math.ceil(root.getBoundingClientRect().height));
    const observer = new ResizeObserver(measure);
    observer.observe(root);
    return () => observer.disconnect();
  }, [root]);
  return <Streamdown mode="streaming" animated={ink} isAnimating={!!frame && !settled} controls={false}
    components={components} lineNumbers={false} skipHtml>{frame?.text ?? ""}</Streamdown>;
}

// The Rhino transcript owns vertical scrolling, including over a reply.
window.addEventListener("wheel", (event) => {
  if (event.ctrlKey || event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) return;
  event.preventDefault();
  const unit = event.deltaMode === 1 ? 20 : event.deltaMode === 2 ? window.innerHeight : 1;
  bridge.postMessage("scroll:" + event.deltaY * unit);
}, { passive: false });
createRoot(document.getElementById("root")).render(<Reply />);
