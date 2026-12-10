export function DecisionReceipt({ question, summary }: { question: string; summary: string }) {
  return <div className="chat-decision-receipt">
    <span aria-hidden="true">✓</span>
    <div><strong>{question}</strong><p>{summary}</p></div>
  </div>
}
