import React from "react";
import { CaseList } from "./CaseList";
import { ReplyMarkdown } from "./ReplyMarkdown";

export function ReplyContent({ text, isAnimating, cases, caseNotice }) {
  return <>
    {!!cases?.length && <CaseList items={cases}/>}
    {caseNotice && <p className="reply-case__source">{caseNotice}</p>}
    {text && <ReplyMarkdown text={text} isAnimating={isAnimating}/>}
  </>;
}
