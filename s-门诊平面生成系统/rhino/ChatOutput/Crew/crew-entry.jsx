import { useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { AgentCrew } from "./agent-crew-clean";
import { STATUS } from "./crew-shared";
import { forwardTranscriptWheel } from "../Shared/transcript-wheel";
import markSheet from "../Icons/agent-marks.svg";
import "./crew.css";

const paths = new DOMParser().parseFromString(markSheet, "image/svg+xml");
const roles = {
  mediplan: "Lead", requirements: "Analyst", topology: "Topology", generation: "Builder",
  evaluation: "Reviewer", rhino: "Rhino", plan_workflow: "Plan Workflow", gcn: "GCN",
};
function withMarks(node, parentColor) {
  const role = node.role ?? node.id;
  const path = paths.getElementById(role);
  const name = roles[role] ?? node.name;
  const color = path?.getAttribute("data-crew-color") ?? parentColor;
  return {
    ...node, name, color,
    children: (node.children ?? []).map(child => withMarks(child, color)),
    ...(node.kind === "tool" && { logo: <svg viewBox="0 0 16 16" aria-hidden="true">
      <path d="M9.6 2.2a4 4 0 0 0-4.4 5.2L2 10.7a2 2 0 0 0 2.8 2.8l3.3-3.3a4 4 0 0 0 5.2-4.4l-2 2-2.4-.6-.6-2.4z"
        fill="none" stroke="currentColor" strokeWidth="1.3" strokeLinejoin="round" />
    </svg> }),
    ...(path && { logo:
      <svg viewBox="0 0 32 32" data-agent={role} aria-hidden="true">
        <path fill={color} d={path.getAttribute("d")} />
      </svg> }),
  };
}

const bridge = window.chrome.webview;

function App() {
  const [state, setState] = useState(null);
  const [expanded, setExpanded] = useState(false);
  const [handoffs, setHandoffs] = useState([]);
  const [suspended, setSuspended] = useState(document.hidden);
  const hostVisible = useRef(true);
  const initialized = useRef(false);
  const seen = useRef(new Set());

  useEffect(() => {
    const visibility = () => setSuspended(document.hidden || !hostVisible.current);
    const receive = ({ data }) => {
      if (typeof data.visible === "boolean") {
        hostVisible.current = data.visible;
        visibility();
        return;
      }
      if (!initialized.current) {
        initialized.current = true;
        setExpanded(Boolean(data.expanded));
      }
      setState({ ...data, root: withMarks(data.root) });
      const fresh = (data.handoffs ?? []).filter(edge => !seen.current.has(edge.id));
      fresh.forEach(edge => seen.current.add(edge.id));
      if (fresh.length && hostVisible.current && !document.hidden)
        setHandoffs(previous => [...previous, ...fresh]);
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
    document.addEventListener("visibilitychange", visibility);
    bridge.postMessage({ type: "ready" });
    return () => {
      observer.disconnect();
      document.removeEventListener("wheel", wheel);
      document.removeEventListener("visibilitychange", visibility);
      bridge.removeEventListener("message", receive);
    };
  }, []);

  const [displayHandoffs, setDisplayHandoffs] = useState([]);
  useEffect(() => { setDisplayHandoffs(handoffs); }, [handoffs]);

  if (!state) return null;
  const names = {};
  const index = node => {
    names[node.id] = node.name;
    node.children.forEach(index);
  };
  index(state.root);
  const toggle = () => {
    const next = !expanded;
    setExpanded(next);
    bridge.postMessage({ type: "details", expanded: next });
  };
  return <div className="crew-pulse" data-compact={!expanded} data-suspended={suspended}>
    <button type="button" className="crew-toggle" aria-expanded={expanded} aria-controls="crew-graph" onClick={toggle}>
      <span>{expanded ? "收起交接详情" : "展开交接详情"}</span>
      <svg viewBox="0 0 16 16" width="14" height="14" fill="none" aria-hidden="true">
        <path d="m4 6 4 4 4-4" stroke="currentColor" strokeWidth="1.5" />
      </svg>
    </button>
    <div className="crew-area" id="crew-graph">
      <AgentCrew root={state.root} handoffs={displayHandoffs} suspended={suspended} title=""
        onSelect={() => bridge.postMessage({ type: "reading" })} />
      {expanded && !!state.transfers?.length && <ul className="crew-transfers" aria-label="本轮交接记录">
        {state.transfers.map(edge => <li key={edge.id}>
          <strong>{names[edge.from]} → {names[edge.to]}</strong>
          <span>{edge.label} · {STATUS[edge.status] ?? edge.status}</span>
        </li>)}
      </ul>}
    </div>
  </div>;
}

createRoot(document.getElementById("root")).render(<App />);
