import React from "react";
import { Streamdown } from "streamdown";
import "streamdown/styles.css";
import "./reply-markdown.css";

// Streamdown's word separator also splits Han characters and keeps joined emoji together.
const ink = { animation: "fadeIn", sep: "word", duration: 110, stagger: 6, maxBacklogMs: 80, easing: "ease-out" };
export const replyAnimationTailMs = ink.maxBacklogMs + ink.duration + 32;

function ReplyTable({ children }) {
  return <div className="table-scroll"><table>{children}</table></div>;
}

const components = {
  strong: ({ children }) => <strong>{children}</strong>,
  pre: ({ children }) => <pre>{children}</pre>,
  code: ({ children }) => <code>{children}</code>,
  table: ReplyTable,
  a: ({ href, children }) => /^https?:\/\//i.test(href || "")
    ? <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>
    : <span>{children}</span>,
  img: ({ alt }) => <span>{alt}</span>
};

export function ReplyMarkdown({ text, isAnimating }) {
  return <Streamdown className="reply-markdown" mode="streaming" animated={ink} isAnimating={isAnimating}
    controls={false} components={components} lineNumbers={false} skipHtml>{text}</Streamdown>;
}
