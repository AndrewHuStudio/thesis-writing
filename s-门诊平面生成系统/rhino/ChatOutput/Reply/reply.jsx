import React, { useEffect, useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { forwardTranscriptWheel } from "../Shared/transcript-wheel";
import { ReplyContent } from "./ReplyContent";
import { replyAnimationTailMs } from "./ReplyMarkdown";
import "./reply-layout.css";

const bridge = window.chrome.webview;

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
    const tail = setTimeout(() => setSettled(true), replyAnimationTailMs);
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
  return <ReplyContent text={frame?.text ?? ""} isAnimating={!!frame && !settled}
    cases={frame?.done ? frame.cases : undefined}/>;
}

// The Rhino transcript owns vertical scrolling, including over a reply.
window.addEventListener("wheel", event => forwardTranscriptWheel(event, scroll => bridge.postMessage("scroll:" + scroll)),
  { passive: false });
createRoot(document.getElementById("root")).render(<Reply />);
