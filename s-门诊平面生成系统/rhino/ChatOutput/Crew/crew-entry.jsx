import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AgentCrew } from "./agent-crew-clean";
import { forwardTranscriptWheel } from "../Shared/transcript-wheel";
import markSheet from "../Icons/agent-marks.svg";
import "./crew.css";

const paths = new DOMParser().parseFromString(markSheet, "image/svg+xml");
function withMarks(node) {
  const path = paths.getElementById(node.id);
  return {
    ...node,
    children: node.children.map(withMarks),
    ...(path && { color: path.getAttribute("fill"), logo:
      <svg viewBox="0 0 32 32" data-agent={node.id} aria-hidden="true">
        <path fill={path.getAttribute("fill")} d={path.getAttribute("d")} />
      </svg> }),
  };
}

const bridge = window.chrome.webview;

function App() {
  const [state, setState] = useState(null);
  const [expanded, setExpanded] = useState(false);
  const [handoffs, setHandoffs] = useState([]);
  const initialized = useRef(false);
  const seen = useRef(new Set());

  useEffect(() => {
    const receive = ({ data }) => {
      if (!initialized.current) {
        initialized.current = true;
        setExpanded(Boolean(data.expanded));
      }
      setState({ ...data, root: withMarks(data.root) });
      if (!data.pulse || seen.current.has(data.pulse.id)) return;
      seen.current.add(data.pulse.id);
      if (data.animate) setHandoffs(previous => [...previous, data.pulse]);
    };
    bridge.addEventListener("message", receive);
    const element = document.getElementById("root");
    let lastHeight = -1;
    const observer = new ResizeObserver(() => {
      const height = Math.ceil(element.getBoundingClientRect().height);
      if (lastHeight === height) return;
      lastHeight = height;
      bridge.postMessage({ type: "height", height });
    });
    observer.observe(element);
    const wheel = (event) => forwardTranscriptWheel(event, (delta) => bridge.postMessage({ type: "scroll", delta }));
    document.addEventListener("wheel", wheel, { passive: false });
    bridge.postMessage({ type: "ready" });
    return () => {
      observer.disconnect();
      document.removeEventListener("wheel", wheel);
      bridge.removeEventListener("message", receive);
    };
  }, []);

  const [displayHandoffs, setDisplayHandoffs] = useState([]);
  useEffect(() => { setDisplayHandoffs(handoffs); }, [handoffs]);

  if (!state) return null;
  const toggle = () => {
    const next = !expanded;
    setExpanded(next);
    bridge.postMessage({ type: "details", expanded: next });
  };
  return <div className="crew-pulse" data-compact={!expanded}>
    <button type="button" className="crew-toggle" aria-expanded={expanded} aria-controls="crew-graph" onClick={toggle}>
      <span>{expanded ? "收起交接详情" : "展开交接详情"}</span>
      <svg viewBox="0 0 16 16" width="14" height="14" fill="none" aria-hidden="true">
        <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" />
      </svg>
    </button>
    <div className="crew-area" id="crew-graph">
      <AgentCrew root={state.root} handoffs={displayHandoffs} title=""
        onSelect={() => bridge.postMessage({ type: "reading" })} />
    </div>
  </div>;
}

createRoot(document.getElementById("root")).render(<App />);
