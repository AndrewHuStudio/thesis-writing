import { useState } from "react";
import { DecisionCard, type Decision, type DecisionAnswer, type DecisionCardProps } from "./DecisionCard";

type Props = Omit<DecisionCardProps, "decisions" | "draft" | "onDraft"> & { items: Decision[] };

export function DecisionInbox({ items, ...card }: Props) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  return <section aria-label="待决事项">
    <DecisionCard {...card} decisions={items} draft="" drafts={drafts}
      onDraft={(id, text) => setDrafts(previous => ({ ...previous, [id]: text }))} />
  </section>;
}

type SiteAnswer = { item_id: string; option?: string; text?: string };
type SiteProps = Omit<Props, "onDecide"> & { onSubmit: (answers: SiteAnswer[]) => void };

export function SiteIntakeInbox({ items, onSubmit, ...card }: SiteProps) {
  const [step, setStep] = useState(0);
  const [answers, setAnswers] = useState<SiteAnswer[]>([]);
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const item = items[step];
  const last = step === items.length - 1;
  const busy = card.busy || card.submitting;
  const answer = (id: string, value: DecisionAnswer) => {
    if (busy || typeof value !== "object") return;
    const next = answers.slice();
    next[step] = { item_id: id, ...value };
    setAnswers(next);
    if (last) onSubmit(next);
    else setStep(step + 1);
  };
  const headerActions = <>
    <span className="ui-dcc__num ui-dcc__count">{step + 1} / {items.length}</span>
    {step > 0 && <button type="button" className="ui-dcc__link" disabled={busy}
      onClick={() => setStep(step - 1)}>上一步</button>}
    <button type="button" className="ui-dcc__link" disabled={busy} aria-keyshortcuts="Escape"
      onClick={() => card.onFold?.(item.id, true)}>稍后</button>
  </>;
  return <DecisionCard {...card} decisions={[{ ...item, headerActions }]}
    draft={drafts[item.id] ?? ""} labels={{ ...card.labels, send: last ? "提交全部答复" : "下一题" }}
    onDraft={(id, text) => setDrafts(previous => ({ ...previous, [id]: text }))}
    onDecide={answer} />;
}
