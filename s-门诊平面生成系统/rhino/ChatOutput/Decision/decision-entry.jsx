import { useEffect, useLayoutEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { DecisionCard } from "./DecisionCard";
import "./decision.css";

const bridge = window.chrome.webview;
const root = document.getElementById("root");
const measure = () => Math.ceil(root.getBoundingClientRect().height);
const labels = {
  needsYou: "需要你的决定", later: "稍后", show: "查看", recommended: "建议",
  approve: "同意", decline: "拒绝", own: "自行补充…", send: "提交答复",
  previous: "上一个问题", next: "下一个问题",
  waiting: (count) => `${count} 项待决定`, of: (index, count) => `${index} / ${count}`,
};
const tasks = {
  propose: "拟定空间清单", revise: "调整空间清单",
  confirm_topology: "平面拓扑交接", generate_plan: "生成平面",
};

function App() {
  const [state, setState] = useState({ decision: null, folded: false, draft: "", busy: false, reveal: 0 });
  useEffect(() => {
    const receive = ({ data }) => setState(data);
    bridge.addEventListener("message", receive);
    let lastHeight;
    const observer = new ResizeObserver(() => {
      const height = measure();
      if (height === lastHeight) return;
      lastHeight = height;
      bridge.postMessage({ type: "height", height });
    });
    observer.observe(root);
    bridge.postMessage({ type: "ready" });
    return () => {
      observer.disconnect();
      bridge.removeEventListener("message", receive);
    };
  }, []);

  const decision = state.decision;
  useLayoutEffect(() => {
    if (decision) bridge.postMessage({ type: "height", height: measure() });
  }, [decision?.id, state.folded, state.message]);
  useEffect(() => {
    if (decision) return;
    let cancelled = false;
    const frame = requestAnimationFrame(() => {
      const wrap = root.querySelector(".ui-dcc__wrap");
      const transitions = wrap?.getAnimations() ?? [];
      Promise.allSettled(transitions.map((animation) => animation.finished)).then(() => {
        if (!cancelled) bridge.postMessage({ type: "closed" });
      });
    });
    return () => {
      cancelled = true;
      cancelAnimationFrame(frame);
    };
  }, [decision?.id]);

  const options = decision?.options.map(({ id, label, effect }) => ({ id, title: label, summary: effect }));
  return <DecisionCard
    decisions={decision ? [{ ...decision, task: tasks[decision.blocked_action], options }] : []}
    folded={state.folded}
    draft={state.draft}
    busy={state.busy}
    message={state.message}
    reveal={state.reveal}
    labels={labels}
    onFold={(id, folded) => bridge.postMessage({ type: "fold", id, folded })}
    onDraft={(id, text) => {
      setState((previous) => ({ ...previous, draft: text }));
      bridge.postMessage({ type: "draft", id, text });
    }}
    onDecide={(id, answer) => {
      if (typeof answer === "object") bridge.postMessage({ type: "answer", id, ...answer });
    }}
  />;
}

createRoot(root).render(<App />);
