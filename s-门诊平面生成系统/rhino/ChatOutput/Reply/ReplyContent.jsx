import React from "react";
import { CaseList } from "./CaseList";
import { ReplyMarkdown } from "./ReplyMarkdown";

export function ReplyContent({ text, isAnimating, cases }) {
  return <>
    {text && <ReplyMarkdown text={text} isAnimating={isAnimating}/>}
    {!!cases?.length && <CaseList items={cases}/>}
  </>;
}
