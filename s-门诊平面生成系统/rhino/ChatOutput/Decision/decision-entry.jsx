import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { DecisionCard } from "./DecisionCard";
import { DecisionInbox, SiteIntakeInbox } from "./DecisionInbox";
import { EntryChoices, EntryProgress } from "./EntryChoices";
import { DecisionInbox as CleanDecisionInbox } from "./decision-inbox-clean";
import { ThreadCard } from "./ThreadCard";
import "./decision.css";

const bridge = window.chrome.webview;
const root = document.getElementById("root");
const measure = () => Math.ceil(root.getBoundingClientRect().height);
const labels = {
  later: "稍后", show: "查看", recommended: "建议",
  approve: "同意", decline: "拒绝", own: "自行补充…", send: "提交答复",
  previous: "上一个问题", next: "下一个问题",
  waiting: (count) => `${count} 项待决定`, of: (index, count) => `${index} / ${count}`,
};
const tasks = {
  propose: "拟定空间清单", revise: "调整空间清单",
  confirm_topology: "平面拓扑交接", generate_plan: "生成平面",
  review_floor_entries: "平面入口",
};

function App() {
  const [state, setState] = useState({ decision: null, folded: false, draft: "", busy: false, reveal: 0 });
  const [openingEntryName, setOpeningEntryName] = useState(false);
  const sent = useRef(null);
  useEffect(() => {
    const receive = ({ data }) => {
      sent.current = data.submitting ? data.decision?.id : null;
      document.documentElement.toggleAttribute("data-decision-footer", !data.card);
      if (!data.decision?.entry_options) setOpeningEntryName(false);
      setState(data);
    };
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
  }, [decision?.id, state.folded, state.submitting, state.message]);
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

  if (state.card) return <ThreadCard card={state.card} act={(action) =>
    bridge.postMessage({type: "thread_action", token: state.token, action})}/>;
  const post = (type, fields = {}) =>
    bridge.postMessage({ type, id: decision.id, version: state.version, ...fields });
  const optionsFor = row => row.options.map(({ id, label, effect }) => ({ id, title: label, summary: effect }));
  const submit = (id, answer) => {
    if (sent.current != null || state.busy) return;
    sent.current = id;
    post("answer", { item_id: id, ...answer });
  };
  const entryChoice = decision?.entry_options != null;
  const editingName = entryChoice && (openingEntryName || state.draft.length > 0);
  const busy = state.busy || state.submitting;
  const setDraft = (text) => {
    setState(previous => ({ ...previous, draft: text }));
    post("draft", { text });
  };
  const submitName = () => {
    const name = state.draft.trim();
    if (!name || busy) return;
    setOpeningEntryName(false);
    submit(decision.id, { option: "new_entry", text: name });
  };
  const dismiss = entryChoice && <button type="button" className="ui-dcc__link ui-dcc__entry-icon" disabled={busy}
    aria-label="关闭入口设置" title="关闭" onClick={() => submit(decision.id, { option: "close_entries" })}>
    <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
      <path d="m4 4 8 8m0-8-8 8" strokeLinecap="round"/>
    </svg>
  </button>;
  const entryActions = entryChoice && <>
    <button type="button" className="ui-dcc__link ui-dcc__entry-icon" disabled={busy}
      aria-label="折叠入口设置" aria-keyshortcuts="Escape" title="折叠" onClick={() => post("fold", { folded: true })}>
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
        <path d="m4 6 4 4 4-4" strokeLinecap="round" strokeLinejoin="round"/>
      </svg>
    </button>
    <button type="button" className="ui-dcc__link ui-dcc__entry-icon ui-dcc__entry-confirm"
      disabled={busy || (editingName && !state.draft.trim())}
      aria-label="确认" title="确认" onClick={() => editingName ? submitName() : submit(decision.id, { option: "finish_entries" })}>
      <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" aria-hidden="true">
        <path d="m3.5 8 3 3 6-6" strokeLinecap="round" strokeLinejoin="round"/>
      </svg>
    </button>
    {dismiss}
  </>;
  const content = state.savedAnswer ? <div className="ui-dcc__entry ui-dcc__operation">
    <p>已选择 {state.savedAnswer}</p>
    <button type="button" disabled={state.busy}
      onClick={() => submit(decision.id, { option: "resume_floor_decision" })}>继续应用这项决定</button>
  </div> : decision?.requirements ? <CleanDecisionInbox controlled disabled={state.busy || state.submitting}
    decisions={decision.requirements.slice(0, 5).map(row => ({
      ...row,
      detail: [row.detail, row.required && "必需要求，有疑义时需复核"].filter(Boolean).join(" · "),
      primary: "采用", secondary: "不采用",
    }))}
    onDecide={(row, answer) => submit(decision.id,
      { entry: row.id, option: answer === "primary" ? "adopt" : "decline" })}/> :
    decision?.operation ? <div className="ui-dcc__entry ui-dcc__operation">
    {decision.options.map(option => <button type="button" key={option.id} disabled={state.busy}
      onClick={() => submit(decision.id, { option: option.id })}>
      {state.message && decision.operation !== "choose_redline" && option.id !== "concept" ? "重试 · " + option.label : option.label}
    </button>)}
  </div> : decision?.entry_progress ? <EntryProgress entries={decision.entry_progress}
    busy={state.busy} onAction={answer => submit(decision.id, answer)}/> : decision?.entry_options && <EntryChoices
    options={decision.entry_options} busy={busy} editingName={editingName} name={state.draft}
    onStart={(answer) => submit(decision.id, answer)}
    onName={setDraft} onEditName={() => setOpeningEntryName(true)} onSaveName={submitName}
    onCancelName={() => { setOpeningEntryName(false); setDraft(""); }}
  />;
  const shared = {
    folded: state.folded, busy: state.busy, submitting: state.submitting, message: state.message, reveal: state.reveal,
    labels,
    onFold: (_, folded) => post("fold", { folded }),
    onDecide: (id, answer) => typeof answer === "object" && submit(id, answer),
  };
  if (decision?.site_intake && decision.items?.length) return <SiteIntakeInbox {...shared}
    key={decision.items.map(row => row.id).join("/")}
    items={decision.items.map(row => ({ ...row, options: optionsFor(row) }))}
    onSubmit={site_answers => submit(decision.id, { site_answers })} />;
  if (decision?.items) return <DecisionInbox {...shared}
    items={decision.items.map(row => ({ ...row, options: optionsFor(row) }))} />;
  return <DecisionCard
    {...shared}
    decisions={decision ? [{ ...decision, question: state.savedAnswer ? "首层需求尚未更新" : decision.question,
      reason: state.savedAnswer || entryChoice ? undefined : decision.reason,
      task: entryChoice ? undefined : tasks[decision.blocked_action], options: optionsFor(decision), content,
      headerActions: entryChoice ? entryActions : undefined, foldedActions: entryChoice ? dismiss : undefined }] : []}
    draft={state.draft}
    onDraft={(_, text) => setDraft(text)}
  />;
}

createRoot(root).render(<App />);
