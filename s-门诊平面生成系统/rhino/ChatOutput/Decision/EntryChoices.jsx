import { useEffect, useLayoutEffect, useRef } from "react";

function EntryCheck() {
  return <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor"
    strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <circle cx="8" cy="8" r="6.6"/>
    <path d="m5 8 2 2 4-4"/>
  </svg>;
}

export function EntryProgress({ entries, busy, onAction }) {
  return <EntryChoices options={entries} busy={busy} onStart={onAction} legacy />;
}

export function EntryChoices({ options, busy, onStart, legacy = false, editingName, name, onName, onEditName, onCancelName, onSaveName }) {
  const strip = useRef(null);
  const nameField = useRef(null);
  useLayoutEffect(() => {
    if (editingName) nameField.current?.focus();
  }, [editingName]);
  const positions = useRef(new Map());
  useEffect(() => {
    const list = strip.current;
    const wheel = event => {
      if (event.ctrlKey || event.deltaX || !event.deltaY || list.scrollWidth <= list.clientWidth) return;
      const step = event.deltaY * (event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? list.clientWidth : 1);
      if (step < 0 && list.scrollLeft <= 0 || step > 0 && list.scrollLeft >= list.scrollWidth - list.clientWidth - 1) return;
      event.preventDefault();
      list.scrollLeft += step;
    };
    list.addEventListener("wheel", wheel, { passive: false });
    return () => list.removeEventListener("wheel", wheel);
  }, []);
  useLayoutEffect(() => {
    const rail = strip.current;
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const next = new Map();
    for (const tile of rail.querySelectorAll("[data-entry-id]")) {
      const previous = positions.current.get(tile.dataset.entryId);
      const selected = tile.dataset.selected === "true";
      const left = tile.offsetLeft;
      next.set(tile.dataset.entryId, { left, selected });
      if (!previous) continue;
      if (!reduceMotion && previous.left !== left) {
        for (const animation of tile.getAnimations()) animation.cancel();
        tile.animate([{ transform: `translateX(${previous.left - left}px)` }, { transform: "translateX(0)" }],
          { duration: 240, easing: "cubic-bezier(.2,.7,.3,1)" });
      }
      if (selected && !previous.selected) {
        if (left < rail.scrollLeft || left + tile.offsetWidth > rail.scrollLeft + rail.clientWidth)
          rail.scrollTo({ left, behavior: reduceMotion ? "instant" : "smooth" });
      }
    }
    positions.current = next;
  }, [options]);

  return <div className="ui-dcc__entry">
    <div ref={strip} className="ui-dcc__entry-strip" role="group" aria-label="入口类型，可横向滚动" tabIndex={0}>
      {options.map(row => {
        const pick = (row.marked ? "重选" : "设置") + row.name + "的位置";
        const remove = "取消" + row.name;
        return <div key={row.id} className="ui-dcc__entry-tile" data-entry-id={row.id} data-selected={row.marked}>
          <button type="button" className="ui-dcc__entry-name" disabled={busy} aria-label={pick}
            title={pick} aria-pressed={row.marked}
            onClick={() => onStart({ option: legacy ? "mark" : "adopt", entry: row.id })}>{row.name}</button>
          {row.marked && (legacy ? <span className="ui-dcc__entry-check"><EntryCheck/></span> :
            <button type="button" className="ui-dcc__entry-check" disabled={busy} aria-label={remove} title={remove}
              onClick={() => onStart({ option: "decline", entry: row.id })}><EntryCheck/></button>)}
        </div>;
      })}
      {!legacy && (editingName
        ? <form className="ui-dcc__entry-name-form" onSubmit={event => { event.preventDefault(); onSaveName(); }}>
            <input ref={nameField} value={name} onChange={event => onName(event.target.value)}
              aria-label="入口名称" placeholder="入口名称" maxLength={80} disabled={busy}
              onKeyDown={event => {
                if (event.key !== "Escape" || event.nativeEvent.isComposing) return;
                event.stopPropagation();
                event.preventDefault();
                onCancelName();
              }}/>
          </form>
        : <button type="button" className="ui-dcc__entry-plus" disabled={busy} onClick={onEditName}>
            <span aria-hidden="true">+</span>新建入口
          </button>)}
    </div>
  </div>;
}
