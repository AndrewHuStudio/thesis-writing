import React, { useState } from "react";
import "./case-list.css";

function CaseCover({ imageUrl }) {
  const [status, setStatus] = useState(imageUrl ? "loading" : "missing");
  return <div className="reply-case__cover">
    {status !== "missing" && <img src={imageUrl} alt="" referrerPolicy="no-referrer" data-ready={status === "ready"}
      onLoad={() => setStatus("ready")} onError={() => setStatus("missing")}/>}
  </div>;
}

export function CaseList({ items }) {
  return <section className="reply-cases" aria-label="参考案例">
    <h2>参考案例</h2>
    {items.map((item, index) => <article className="reply-case" data-cover={!!item.image_url} key={item.url || index}>
      {item.image_url && <CaseCover key={item.image_url} imageUrl={item.image_url}/>}
      <div className="reply-case__info">
        <h3>{/^https:\/\//i.test(item.url || "") ? <a href={item.url} target="_blank" rel="noopener noreferrer">
          {item.name}<span aria-hidden="true"> ↗</span></a> : item.name}</h3>
        <p>{item.summary}</p>
      </div>
    </article>)}
  </section>;
}
