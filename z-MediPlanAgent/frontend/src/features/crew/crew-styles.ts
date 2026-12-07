/* ---------- Styles ---------- */

export const css = /* css */ `
/* Colors and motion as variables – override them on .ui-acrc */
.ui-acrc {
  --ui-acrc-card: var(--aui-surface, #ffffff);
  --ui-acrc-strong: var(--aui-ink, #000000);
  --ui-acrc-ink: var(--aui-ink, rgba(0, 0, 0, 0.88));
  --ui-acrc-text: var(--aui-muted, rgba(0, 0, 0, 0.61));
  --ui-acrc-muted: var(--aui-muted, rgba(0, 0, 0, 0.45));
  --ui-acrc-line: var(--aui-border, rgba(0, 0, 0, 0.06));
  --ui-acrc-fill: var(--aui-subtle, rgba(0, 0, 0, 0.06));
  --ui-acrc-tag: rgba(0, 0, 0, 0.035);
  --ui-acrc-blue: #3b73dc;
  --ui-acrc-link: #a6a6a6;
  --ui-acrc-light: #3b73dc;
  --ui-acrc-brand-bg: #e5e5e5;
  --ui-acrc-brand-fg: #252525;
  --ui-acrc-ok-bg: #eaf5ee;
  --ui-acrc-ok-fg: #217553;
  --ui-acrc-warn-bg: #dedede;
  --ui-acrc-warn-fg: #353535;
  --ui-acrc-danger-bg: #faedea;
  --ui-acrc-danger-fg: #a23f38;
  --ui-acrc-orange: #b76a25;
  --ui-acrc-red: #a23f38;
  --ui-acrc-focus: #3b73dc;
  --ui-acrc-shadow: 0 0 0 0.5px var(--aui-border, rgba(0, 0, 0, 0.06)), 0 1px 1px -1px rgba(0, 0, 0, 0.1), 0 1px 2px 0 rgba(0, 0, 0, 0.05);
  --ui-acrc-card-w: 185px;
  --ui-acrc-indent: 24px;
  --ui-acrc-ease: cubic-bezier(0.32, 0.72, 0.24, 1);
  position: relative;
  box-sizing: border-box;
  width: 100%;
  font-family: var(--font-family-ui);
  font-size: 13px;
  line-height: 20px;
  color: var(--ui-acrc-text);
  text-align: left;
  -webkit-font-smoothing: antialiased;
}
.ui-acrc *, .ui-acrc *::before, .ui-acrc *::after { box-sizing: border-box; }
.ui-acrc p { margin: 0; }
.ui-acrc svg { display: block; flex: none; }


/* ----- The tree ----- */
.ui-acrc__tree { position: relative; display: grid; justify-items: center; }
.ui-acrc__links { position: absolute; top: 0; left: 0; overflow: visible; pointer-events: none; }
.ui-acrc__link { fill: none; stroke: color-mix(in srgb, var(--ui-acrc-lc, #aaa) 40%, var(--ui-acrc-card)); stroke-width: 1.5; stroke-linecap: round; transition: opacity 500ms ease; }
.ui-acrc__link[data-rest] { opacity: 0.55; }
.ui-acrc__dots { z-index: 2; }
.ui-acrc__dot { fill: var(--ui-acrc-card); stroke: var(--ui-acrc-lc, #aaa); stroke-width: 1.5; }
.ui-acrc__light path { fill: none; stroke: var(--ui-acrc-lc, var(--ui-acrc-light)); stroke-width: 3; stroke-linecap: round; opacity: 0; filter: drop-shadow(0 0 4px var(--ui-acrc-lc, var(--ui-acrc-light))); }

.ui-acrc__root { position: relative; z-index: 1; }
.ui-acrc__level { position: relative; z-index: 1; display: flex; align-items: flex-start; justify-content: center; gap: 8px; width: 100%; margin-top: 40px; }
.ui-acrc__level > .ui-acrc__hang { flex: none; width: calc(var(--ui-acrc-card-w) + var(--ui-acrc-indent) * var(--ui-acrc-col, 0)); }
.ui-acrc[data-wide] .ui-acrc__root { margin-right: 0; }
.ui-acrc__hang { display: grid; align-content: start; gap: 10px; }
.ui-acrc__below { display: grid; gap: 10px; padding-left: var(--ui-acrc-indent); }
.ui-acrc__node { width: var(--ui-acrc-card-w); }
/* Narrow: every level indented under its parent, the cards as wide as there is room */
.ui-acrc:not([data-wide]) .ui-acrc__tree { justify-items: stretch; container-type: inline-size; }
.ui-acrc:not([data-wide]) .ui-acrc__level { display: grid; justify-content: stretch; gap: 10px; margin-top: 10px; padding-left: var(--ui-acrc-indent); }
.ui-acrc:not([data-wide]) .ui-acrc__level > .ui-acrc__hang { width: auto; }
.ui-acrc:not([data-wide]) .ui-acrc__node { width: auto; }

/* ----- One agent: a small white card ----- */
.ui-acrc__node { position: relative; display: grid; gap: 6px; padding: 10px 10px 9px; border-radius: calc(var(--aui-radius-lg, 10px) - 2px); background: var(--aui-surface, var(--ui-acrc-card)); box-shadow: var(--aui-shadow-card, var(--ui-acrc-shadow)); outline: none; transition: box-shadow 200ms ease; }
.ui-acrc__node:focus-visible { outline: 2px solid var(--ui-acrc-focus); outline-offset: 2px; }
.ui-acrc__node { cursor: pointer; }
.ui-acrc__node:hover, .ui-acrc__node[data-open] { box-shadow: 0 0 0 0.5px var(--aui-border-strong, rgba(0, 0, 0, 0.1)), 0 2px 6px -2px rgba(0, 0, 0, 0.12); }
.ui-acrc__got { position: absolute; inset: 0; border-radius: inherit; pointer-events: none;
  background: linear-gradient(var(--ui-acrc-entry, to top), color-mix(in srgb, var(--ui-acrc-c) 26%, transparent), transparent 68%);
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--ui-acrc-c) 58%, transparent);
  animation: ui-acrc-got 850ms ease-out both; }
.ui-acrc__got[data-side="top"] { --ui-acrc-entry: to bottom; }
.ui-acrc__got[data-side="left"] { --ui-acrc-entry: to right; }
.ui-acrc__node > :not(.ui-acrc__got) { position: relative; z-index: 1; }

.ui-acrc__top { display: flex; align-items: center; gap: 8px; min-width: 0; }
.ui-acrc__avatar { display: grid; flex: none; place-items: center; width: 22px; height: 22px; border-radius: 6px; background: color-mix(in srgb, var(--ui-acrc-c) 12%, var(--ui-acrc-card)); box-shadow: var(--ui-acrc-shadow); }
.ui-acrc__avatar > svg { width: 13px; height: 13px; }
.ui-acrc__mark { display: grid; grid-template-columns: repeat(3, 3px); grid-auto-rows: 3px; gap: 1.5px; place-content: center; width: 16px; height: 16px; }
.ui-acrc__mark i { border-radius: 0.75px; background: var(--ui-acrc-c); opacity: 0; }
.ui-acrc__mark i[data-on] { opacity: 1; }
.ui-acrc__mark[data-busy] i { animation: ui-acrc-pixel 1.2s ease-in-out infinite both; }
.ui-acrc__mark[data-busy] i:not([data-on]) { opacity: 0.16; }
.ui-acrc__who { display: grid; flex: 1; min-width: 0; }
.ui-acrc__name { overflow: hidden; font-weight: 500; line-height: 16px; color: var(--ui-acrc-strong); white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__model { overflow: hidden; font-size: 11px; line-height: 14px; color: var(--ui-acrc-muted); white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__status { display: inline-flex; flex: none; align-self: start; align-items: center; gap: 4px; height: 18px; padding: 0 6px 0 4px; border-radius: calc(var(--aui-radius-sm, 5px) - 1px); background: var(--ui-acrc-fill); font-size: 11px; font-weight: 500; line-height: 16px; color: var(--ui-acrc-text); white-space: nowrap; }
.ui-acrc__status[data-status="active"] { background: color-mix(in srgb, var(--ui-acrc-c) 14%, var(--ui-acrc-card)); color: var(--ui-acrc-strong); }
.ui-acrc__status[data-status="waiting"] { background: var(--ui-acrc-warn-bg); color: var(--ui-acrc-warn-fg); }
.ui-acrc__status[data-status="done"] { background: var(--ui-acrc-ok-bg); color: var(--ui-acrc-ok-fg); }
.ui-acrc__status[data-status="failed"] { background: var(--ui-acrc-danger-bg); color: var(--ui-acrc-danger-fg); }
.ui-acrc__status[data-status="paused"] { background: var(--ui-acrc-fill); color: var(--ui-acrc-text); }
.ui-acrc__spin { animation: ui-acrc-spin 900ms linear infinite; }

/* Tools hang inside the width of their parent's column. */
.ui-acrc__node[data-kind="tool"] { width: 100%; min-width: 0; gap: 3px; padding: 7px 8px 6px; background: #fbfbfb; }
.ui-acrc__node[data-kind="tool"] .ui-acrc__top { gap: 5px; }
.ui-acrc__node[data-kind="tool"] .ui-acrc__avatar { width: 17px; height: 17px; border-radius: 4px; color: var(--ui-acrc-c); box-shadow: none; }
.ui-acrc__node[data-kind="tool"] .ui-acrc__avatar > svg { width: 12px; height: 12px; }
.ui-acrc__node[data-kind="tool"] .ui-acrc__name { font-size: 11px; color: var(--ui-acrc-ink); }
.ui-acrc__node[data-kind="tool"] .ui-acrc__status { font-size: 10px; gap: 2px; padding-inline: 3px; }
.ui-acrc__node[data-kind="tool"] .ui-acrc__status svg { width: 10px; height: 10px; }
.ui-acrc__node[data-kind="tool"] .ui-acrc__act { font-size: 11px; }
.ui-acrc[data-wide] .ui-acrc__tool-status-label { display: none; }
.ui-acrc[data-wide] .ui-acrc__node[data-kind="tool"] .ui-acrc__status { width: 18px; padding: 0; justify-content: center; }

/* What it does: one line; while it works it shimmers */
.ui-acrc__act { overflow: hidden; font-size: 12px; line-height: 16px; color: var(--ui-acrc-text); white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__act[data-live] { background: linear-gradient(90deg, var(--ui-acrc-text) 0 35%, var(--ui-acrc-strong) 50%, var(--ui-acrc-text) 65% 100%) 100% 0 / 260% 100%; -webkit-background-clip: text; background-clip: text; -webkit-text-fill-color: transparent; animation: ui-acrc-shine 2s linear infinite; }

/* Context: a thin bar in the agent's color – orange from 80%, red from 95% */
.ui-acrc__ctx { display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center; gap: 8px; height: 14px; }
.ui-acrc__meter { overflow: hidden; height: 3px; border-radius: 2px; background: var(--ui-acrc-fill); }
.ui-acrc__meter i { display: block; height: 100%; border-radius: inherit; background: var(--ui-acrc-c); transition: width 700ms var(--ui-acrc-ease), background-color 400ms ease; }
.ui-acrc__ctx[data-tone="orange"] .ui-acrc__meter i { background: var(--ui-acrc-orange); }
.ui-acrc__ctx[data-tone="red"] .ui-acrc__meter i { background: var(--ui-acrc-red); }
.ui-acrc__num { font-size: 11px; line-height: 14px; color: var(--ui-acrc-muted); font-variant-numeric: tabular-nums; }
.ui-acrc__ctx[data-tone] .ui-acrc__num { color: var(--ui-acrc-warn-fg); }

.ui-acrc__node { animation: ui-acrc-in 380ms var(--ui-acrc-ease) both; }
.ui-acrc__link { stroke-dasharray: 1 1; animation: ui-acrc-draw 520ms var(--ui-acrc-ease) 120ms both; }


@keyframes ui-acrc-in { from { opacity: 0; } }
@keyframes ui-acrc-draw { from { stroke-dashoffset: 1; } to { stroke-dashoffset: 0; } }
@keyframes ui-acrc-pixel { 0%, 100% { opacity: 1; } 50% { opacity: 0.2; } }
@keyframes ui-acrc-shine { from { background-position: 100% 0; } to { background-position: 0 0; } }
@keyframes ui-acrc-spin { to { transform: rotate(360deg); } }
@keyframes ui-acrc-got { 0%, 30% { opacity: 1; } 100% { opacity: 0; } }

@media (prefers-reduced-motion: reduce) {
  .ui-acrc *, .ui-acrc *::before, .ui-acrc *::after { animation: none !important; transition: none !important; }
  .ui-acrc__act[data-live] { background: none; -webkit-text-fill-color: currentColor; }
  .ui-acrc__got { display: none; }
}

`;
