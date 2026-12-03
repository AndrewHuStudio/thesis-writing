import React, { useState } from "react";
import "./case-list.css";

function CaseCover({ imageUrl }) {
  const [status, setStatus] = useState(imageUrl ? "loading" : "missing");
  return <div className="reply-case__cover">
    {status !== "ready" && <span>{status === "loading" ? "载入图片…" : "图片暂缺"}</span>}
    {status !== "missing" && <img src={imageUrl} alt="" referrerPolicy="no-referrer" data-ready={status === "ready"}
      onLoad={() => setStatus("ready")} onError={() => setStatus("missing")}/>}
  </div>;
}

export function CaseList({ items }) {
  return <section className="reply-cases" aria-label="参考案例">
    <h2>参考案例</h2>
    {items.map((item, index) => <article className="reply-case" key={item.url || item.id || index}>
      <CaseCover key={item.image_url} imageUrl={item.image_url}/>
      <div className="reply-case__info">
        <h3>{item.name}</h3>
        {item.highlight && <p>{item.highlight}</p>}
        {item.scale_evidence && <p className="reply-case__source">{item.scale_evidence}</p>}
        {/^https:\/\//i.test(item.url || "") && <a href={item.url} target="_blank" rel="noopener noreferrer">
          {item.source === "reviewed_catalog" ? "案例库收录 · 项目页" : "查看项目页"} ↗</a>}
      </div>
    </article>)}
  </section>;
}
