import { FLOOR, EDGE, u } from "./crew-effects";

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
  --ui-acrc-blue: rgba(0, 96, 226, 0.78);
  /* The connectors: Agent Tree's soft blue with hollow dots; the handoff light a deeper blue */
  --ui-acrc-link: #83c7fe;
  --ui-acrc-light: var(--aui-blue, #0190fe);
  --ui-acrc-brand-bg: #008ff519;
  --ui-acrc-brand-fg: #006dcbf2;
  --ui-acrc-ok-bg: #00a43319;
  --ui-acrc-ok-fg: #007d2ee0;
  --ui-acrc-warn-bg: #ff9c0029;
  --ui-acrc-warn-fg: var(--aui-warning, #b25e00);
  --ui-acrc-danger-bg: #f52b0018;
  --ui-acrc-danger-fg: #d72400da;
  --ui-acrc-orange: var(--aui-orange, #f28a2e);
  --ui-acrc-red: var(--aui-red, #f04438);
  --ui-acrc-focus: var(--aui-focus, #666);
  --ui-acrc-floor-veil: rgba(255, 255, 255, 0.4);
  --ui-acrc-shadow: 0 0 0 0.5px var(--aui-border, rgba(0, 0, 0, 0.06)), 0 1px 1px -1px rgba(0, 0, 0, 0.1), 0 1px 2px 0 rgba(0, 0, 0, 0.05);
  --ui-acrc-card-w: 208px;
  --ui-acrc-indent: 28px;
  --ui-acrc-ease: cubic-bezier(0.32, 0.72, 0.24, 1);
  position: relative;
  box-sizing: border-box;
  width: 100%;
  font-family: var(--aui-font, "Inter", "InterVariable", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif);
  font-size: 13px;
  line-height: 20px;
  color: var(--ui-acrc-text);
  text-align: left;
  -webkit-font-smoothing: antialiased;
}
.ui-acrc *, .ui-acrc *::before, .ui-acrc *::after { box-sizing: border-box; }
.ui-acrc p { margin: 0; }
.ui-acrc svg { display: block; flex: none; }

.ui-acrc__bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; min-width: 0; margin-bottom: 16px; }
.ui-acrc__title { flex: 1 1 0; min-width: min(160px, 100%); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; font-weight: 500; color: var(--ui-acrc-strong); }
.ui-acrc__sum { display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 4px 10px; margin-left: auto; font-size: 12px; line-height: 16px; color: var(--ui-acrc-muted); font-variant-numeric: tabular-nums; }
.ui-acrc__sum-run { color: var(--ui-acrc-brand-fg); }
.ui-acrc__sum-wait { color: var(--ui-acrc-warn-fg); }

/* ----- The tree ----- */
.ui-acrc__tree { position: relative; display: grid; justify-items: center; }
.ui-acrc__links { position: absolute; top: 0; left: 0; overflow: visible; pointer-events: none; }
/* Each connector in its parent agent's color, lightened like Agent Tree's soft blue */
.ui-acrc__link { fill: none; stroke: var(--aui-border-strong, #aaa); stroke-width: 1.5; stroke-linecap: round; transition: opacity 500ms ease; }
.ui-acrc__link[data-rest] { opacity: 0.55; }
.ui-acrc__dots { z-index: 2; }
.ui-acrc__dot { fill: var(--ui-acrc-card); stroke: var(--aui-border-strong, #aaa); stroke-width: 1.5; }
/* A handoff: a short, deeper blue light with a soft glow, running along the connector */
/* Each of the stacked dashes is faint – together they run from 0% at the ends to full in the middle */
.ui-acrc__light path { fill: none; stroke: var(--ui-acrc-lc, var(--ui-acrc-light)); filter: drop-shadow(0 0 1.5px color-mix(in srgb, var(--ui-acrc-lc, var(--ui-acrc-light)) 30%, transparent)); stroke-width: 1.5; stroke-linecap: butt; stroke-opacity: 0.2; opacity: 0; }

.ui-acrc__root { position: relative; z-index: 1; }
.ui-acrc__level { position: relative; z-index: 1; display: flex; align-items: flex-start; justify-content: center; gap: 8px; width: 100%; margin-top: 40px; }
.ui-acrc__level > .ui-acrc__hang { flex: none; width: calc(var(--ui-acrc-card-w) + var(--ui-acrc-indent) * var(--ui-acrc-col, 1)); }
.ui-acrc[data-wide] .ui-acrc__root { margin-right: var(--ui-acrc-indent); }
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
/* A handoff arrives: a soft blue floor of light starts full where the connector enters, spreads across the card and fades */
/* Affectui's Gradient Floor, turned toward the edge the light came in by: it arrives full, rises across the card and fades */
/* Its colors come from the agent it reaches: a light tint at the crest, the color itself, a deeper shade below */
.ui-acrc__got {
  --ui-acrc-floor-1: color-mix(in srgb, color-mix(in srgb, var(--ui-acrc-c) 55%, #fff) 55%, transparent);
  --ui-acrc-floor-2: color-mix(in srgb, var(--ui-acrc-c) 50%, transparent);
  --ui-acrc-floor-3: color-mix(in srgb, color-mix(in srgb, var(--ui-acrc-c) 85%, #000) 45%, transparent);
}
.ui-acrc__got { position: absolute; inset: 0; z-index: 0; overflow: hidden; border-radius: inherit; pointer-events: none; container-type: size; isolation: isolate; }
.ui-acrc__floor { position: absolute; top: 0; left: 0; width: 100cqw; height: 100cqh; container-type: inline-size; animation: ui-acrc-got ${FLOOR}ms cubic-bezier(0.22, 1, 0.36, 1) both; }
.ui-acrc__floor-turn { position: absolute; inset: 0; container-type: inline-size; }
.ui-acrc__got[data-side="top"] .ui-acrc__floor-turn { transform: rotate(180deg); }
.ui-acrc__got[data-side="left"] .ui-acrc__floor-turn { inset: auto; top: 0; left: 0; width: 100cqh; height: 100cqw; transform-origin: 0 0; transform: translateX(100cqw) rotate(90deg); }
/* One size whichever edge it comes in by – the same width along the edge, the same rise – so it looks alike from the top, the side or below */
.ui-acrc__floor-rise { position: absolute; top: 0; bottom: 0; left: 50%; width: ${EDGE}px; margin-left: -${EDGE / 2}px; container-type: inline-size; }
.ui-acrc__gf { position: absolute; pointer-events: none; }
/* A white veil over the floor – the blues come out lighter, as if seen through frosted white */
.ui-acrc__floor::after { content: ""; position: absolute; inset: 0; background: var(--ui-acrc-floor-veil); }
.ui-acrc__gf--color { left: ${u(-290)}; bottom: ${u(-484.5)}; width: ${u(2864.5)}; height: ${u(931.5)}; }
.ui-acrc__gf--light { left: ${u(-65)}; bottom: ${u(-507)}; width: ${u(2414)}; height: ${u(785)}; mix-blend-mode: plus-lighter; }
.ui-acrc__gf-bleed { position: absolute; inset: -31.27% -10.17%; transform-origin: 50% 70%; }
.ui-acrc__gf-bleed svg { position: absolute; inset: 0; display: block; width: 100%; height: 100%; overflow: visible; }
.ui-acrc__gf--color svg { filter: blur(${u(145.65)}); }
.ui-acrc__gf--light svg { filter: blur(${u(122.74)}); }
.ui-acrc__gf--color .ui-acrc__gf-bleed { animation: ui-acrc-gf-color ${FLOOR}ms ease-in-out both; }
.ui-acrc__gf--light .ui-acrc__gf-bleed { animation: ui-acrc-gf-light ${FLOOR}ms ease-in-out both; }
.ui-acrc__node > :not(.ui-acrc__got) { position: relative; z-index: 1; }

.ui-acrc__top { display: flex; align-items: center; gap: 8px; min-width: 0; }
.ui-acrc__avatar { display: grid; flex: none; place-items: center; width: 22px; height: 22px; border-radius: 6px; background: var(--ui-acrc-card); box-shadow: var(--ui-acrc-shadow); }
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
.ui-acrc__status[data-icon] { width: 18px; padding: 0; justify-content: center; align-self: center; }
.ui-acrc__status[data-status="active"] { background: var(--ui-acrc-brand-bg); color: var(--ui-acrc-brand-fg); }
.ui-acrc__status[data-status="waiting"] { background: var(--ui-acrc-warn-bg); color: var(--ui-acrc-warn-fg); }
.ui-acrc__status[data-status="done"] { background: var(--ui-acrc-ok-bg); color: var(--ui-acrc-ok-fg); }
.ui-acrc__status[data-status="failed"] { background: var(--ui-acrc-danger-bg); color: var(--ui-acrc-danger-fg); }
.ui-acrc__status[data-status="paused"] { background: var(--ui-acrc-fill); color: var(--ui-acrc-text); }
.ui-acrc__spin { animation: ui-acrc-spin 900ms linear infinite; }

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

/* Tools and the last handoff it got */
.ui-acrc__foot { display: flex; align-items: center; gap: 8px; min-width: 0; height: 18px; padding-top: 2px; }
.ui-acrc__tools { display: inline-flex; flex: none; }
.ui-acrc__tool { display: grid; flex: none; place-items: center; width: 16px; height: 16px; border-radius: 4px; background: var(--ui-acrc-card); box-shadow: var(--ui-acrc-shadow); }
.ui-acrc__tool + .ui-acrc__tool { margin-left: -4px; }
.ui-acrc__tool > svg { width: 10px; height: 10px; }
.ui-acrc__tool--more { width: auto; min-width: 16px; padding: 0 3px; font-size: 9px; font-weight: 600; line-height: 16px; color: var(--ui-acrc-muted); font-variant-numeric: tabular-nums; }
.ui-acrc__last { display: flex; flex: 1; align-items: center; gap: 4px; min-width: 0; font-size: 11px; line-height: 14px; color: var(--ui-acrc-muted); }
.ui-acrc__last > svg { width: 11px; height: 11px; color: var(--ui-acrc-muted); }
/* A long sender gives way too – it keeps at most 60% of the line, so the message still shows */
.ui-acrc__last b { flex: 0 0 auto; min-width: 0; max-width: 60%; overflow: hidden; font-weight: 500; color: var(--ui-acrc-text); white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__last span { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }

/* ----- Details under a card, as wide as the card ----- */
.ui-acrc__panel { position: fixed; inset: auto; margin: 0; border: 0; color: var(--ui-acrc-text); font-family: var(--aui-font, "Inter", "InterVariable", ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif); -webkit-font-smoothing: antialiased; overflow: visible; display: grid; gap: 8px; padding: 10px 10px 11px; border-radius: calc(var(--aui-radius-lg, 10px) - 2px); background: var(--aui-overlay, var(--ui-acrc-card)); box-shadow: var(--aui-shadow-popover, 0 0 0 0.5px rgba(0, 0, 0, 0.08), 0 12px 28px -10px rgba(0, 0, 0, 0.18), 0 1px 2px rgba(0, 0, 0, 0.05)); font-size: 12px; line-height: 16px; animation: ui-acrc-pop 200ms var(--ui-acrc-ease) both; }
.ui-acrc__panel[data-up] { animation-name: ui-acrc-pop-up; }
.ui-acrc__panel:not(:popover-open) { display: none; }
.ui-acrc__panel *, .ui-acrc__panel *::before, .ui-acrc__panel *::after { box-sizing: border-box; }
.ui-acrc__panel p { margin: 0; }
.ui-acrc__panel-head { display: flex; align-items: center; gap: 8px; min-width: 0; }
.ui-acrc__panel-name { flex: 1; min-width: 0; overflow: hidden; font-weight: 500; color: var(--ui-acrc-strong); white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__panel-close { display: grid; flex: none; place-items: center; width: 20px; height: 20px; margin: -2px -3px -2px 0; padding: 0; border: 0; border-radius: 5px; background: none; color: var(--ui-acrc-muted); cursor: pointer; transition: background-color 140ms ease, color 140ms ease; }
.ui-acrc__panel-close:hover { background: var(--ui-acrc-fill); color: var(--ui-acrc-ink); }
.ui-acrc__panel-close:focus-visible { outline: 2px solid var(--ui-acrc-focus); outline-offset: 2px; }
.ui-acrc__panel-task { display: -webkit-box; overflow: hidden; color: var(--ui-acrc-text); overflow-wrap: anywhere; -webkit-box-orient: vertical; -webkit-line-clamp: 3; }
/* Usage: time, cost and tokens side by side, a small label over each number */
.ui-acrc__usage { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin: 0; padding: 8px 0; border-block: 0.5px solid var(--ui-acrc-line); }
.ui-acrc__usage > div { display: grid; gap: 1px; min-width: 0; }
.ui-acrc__usage dt { font-size: 11px; line-height: 14px; color: var(--ui-acrc-muted); }
.ui-acrc__usage dd { margin: 0; overflow: hidden; font-weight: 500; color: var(--ui-acrc-ink); font-variant-numeric: tabular-nums; white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__panel-last { display: flex; gap: 5px; color: var(--ui-acrc-muted); overflow-wrap: anywhere; }
.ui-acrc__panel-last > svg { flex: none; width: 11px; height: 11px; margin-top: 2px; }
.ui-acrc__panel-last b { font-weight: 500; color: var(--ui-acrc-text); }
.ui-acrc__panel-tools { display: flex; flex-wrap: wrap; gap: 4px; }
/* Tags on a lighter gray than the status */
.ui-acrc__chip { display: inline-flex; align-items: center; gap: 5px; max-width: 100%; height: 22px; padding: 0 7px 0 5px; border-radius: 6px; background: var(--ui-acrc-tag); color: var(--ui-acrc-text); }
.ui-acrc__chip > span:last-child { overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__chip-logo { display: grid; flex: none; place-items: center; width: 12px; height: 12px; }
.ui-acrc__chip-logo > svg { width: 12px; height: 12px; }

/* Steering, at the foot of the details */
.ui-acrc__acts { display: flex; gap: 6px; padding-top: 2px; }
.ui-acrc__btn { display: inline-flex; flex: 1 1 0; align-items: center; justify-content: center; gap: 5px; min-width: 0; height: 26px; margin: 0; padding: 0 8px; border: 0; border-radius: calc(var(--aui-radius, 7px) - 1px); background: var(--aui-surface, var(--ui-acrc-card)); box-shadow: var(--ui-acrc-shadow); font: inherit; font-size: 12px; font-weight: 500; color: var(--ui-acrc-ink); white-space: nowrap; cursor: pointer; transition: background-color 140ms ease, opacity 140ms ease; }
.ui-acrc__btn:hover { background: var(--ui-acrc-fill); }
.ui-acrc__btn[data-primary] { background: var(--aui-primary, rgba(0, 0, 0, 0.88)); box-shadow: none; color: var(--aui-on-primary, #fcfcfc); }
.ui-acrc__btn[data-primary]:hover { opacity: 0.88; }
.ui-acrc__btn:disabled { opacity: 0.4; cursor: default; }
.ui-acrc__btn:focus-visible { outline: 2px solid var(--ui-acrc-focus); outline-offset: 2px; }
.ui-acrc__btn[data-icon] { flex: none; width: 26px; padding: 0; }
.ui-acrc__say { display: flex; gap: 6px; margin: 0; padding-top: 2px; }
.ui-acrc__say-input { flex: 1; min-width: 0; height: 26px; margin: 0; padding: 0 8px; border: 0; border-radius: calc(var(--aui-radius, 7px) - 1px); background: var(--ui-acrc-tag); box-shadow: inset 0 0 0 0.5px var(--ui-acrc-line); font: inherit; font-size: 12px; color: var(--ui-acrc-ink); outline: none; transition: box-shadow 140ms ease; }
.ui-acrc__say-input::placeholder { color: var(--ui-acrc-muted); }
.ui-acrc__say-input:focus { box-shadow: inset 0 0 0 1px var(--aui-border-strong, rgba(0, 0, 0, 0.18)); }

/* ----- The project switcher ----- */
.ui-acrc__proj { position: relative; flex: 0 1 auto; min-width: 0; margin: 0 auto 0 -8px; }
.ui-acrc__proj-btn { display: inline-flex; align-items: center; gap: 6px; max-width: 100%; height: 28px; margin: 0; padding: 0 6px 0 8px; border: 0; border-radius: calc(var(--aui-radius, 7px) - 1px); background: none; font: inherit; font-weight: 500; color: var(--ui-acrc-strong); cursor: pointer; transition: background-color 140ms ease; }
.ui-acrc__proj-btn:hover, .ui-acrc__proj-btn[aria-expanded="true"] { background: var(--ui-acrc-fill); }
.ui-acrc__proj-btn:focus-visible { outline: 2px solid var(--ui-acrc-focus); outline-offset: 2px; }
.ui-acrc__proj-btn > svg:first-child { color: var(--ui-acrc-muted); }
.ui-acrc__proj-name { min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__chev { color: var(--ui-acrc-muted); transition: transform 200ms var(--ui-acrc-ease); }
.ui-acrc__proj-btn[aria-expanded="true"] .ui-acrc__chev { transform: rotate(180deg); }
.ui-acrc__proj-menu { position: absolute; top: calc(100% + 6px); left: 0; z-index: 8; display: grid; gap: 1px; width: 300px; max-width: calc(100vw - 32px); padding: 4px; border-radius: var(--aui-radius-lg, 10px); background: var(--aui-overlay, var(--ui-acrc-card)); box-shadow: var(--aui-shadow-popover, 0 0 0 0.5px rgba(0, 0, 0, 0.08), 0 12px 28px -10px rgba(0, 0, 0, 0.18), 0 1px 2px rgba(0, 0, 0, 0.05)); outline: none; animation: ui-acrc-pop 180ms var(--ui-acrc-ease) both; }
.ui-acrc__proj-menu:focus-visible { outline: 2px solid var(--ui-acrc-focus); outline-offset: 2px; }
.ui-acrc__proj-item { display: flex; align-items: center; gap: 8px; min-width: 0; height: 32px; padding: 0 8px; border-radius: calc(var(--aui-radius-sm, 5px) + 1px); font-size: 13px; color: var(--ui-acrc-ink); cursor: pointer; }
.ui-acrc__proj-item[data-hi] { background: var(--ui-acrc-fill); }
.ui-acrc__proj-item > svg:first-child { flex: none; color: var(--ui-acrc-muted); }
.ui-acrc__proj-label { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.ui-acrc__proj-meta { flex: none; font-size: 11px; color: var(--ui-acrc-muted); font-variant-numeric: tabular-nums; }
.ui-acrc__proj-meta[data-wait] { color: var(--ui-acrc-warn-fg); }
.ui-acrc__proj-check { display: grid; flex: none; place-items: center; width: 12px; color: var(--ui-acrc-ink); }

/* A project's crew comes in: cards rise in, the connectors draw themselves */
.ui-acrc__node { animation: ui-acrc-in 380ms var(--ui-acrc-ease) both; }
.ui-acrc__link { stroke-dasharray: 1 1; animation: ui-acrc-draw 520ms var(--ui-acrc-ease) 120ms both; }

.ui-acrc__sr { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

@keyframes ui-acrc-in { from { opacity: 0; transform: translateY(6px) scale(0.98); } }
@keyframes ui-acrc-draw { from { stroke-dashoffset: 1; } to { stroke-dashoffset: 0; } }
@keyframes ui-acrc-pop { from { opacity: 0; transform: translateY(-4px) scale(0.98); } }
@keyframes ui-acrc-pop-up { from { opacity: 0; transform: translateY(4px) scale(0.98); } }
@keyframes ui-acrc-pixel { 0%, 100% { opacity: 1; } 50% { opacity: 0.2; } }
@keyframes ui-acrc-shine { from { background-position: 100% 0; } to { background-position: 0 0; } }
@keyframes ui-acrc-spin { to { transform: rotate(360deg); } }
/* Arrives at full strength at the edge, rises across the card while it fades */
@keyframes ui-acrc-got { 0%, 30% { opacity: 1; } 100% { opacity: 0; } }
@keyframes ui-acrc-gf-color { 0% { transform: translate(0, 0) scale(1, 1); } 100% { transform: translate(${u(-120)}, ${u(-860)}) scale(1.08, 2); } }
@keyframes ui-acrc-gf-light { 0% { transform: translate(0, 0) scale(1, 1); } 100% { transform: translate(${u(-100)}, ${u(-760)}) scale(1.04, 1.8); } }

/* Touch screens: buttons, the close button and the projects big enough to tap */
@media (hover: none) and (pointer: coarse) {
  .ui-acrc__btn, .ui-acrc__say-input { height: 36px; }
  .ui-acrc__btn[data-icon] { width: 36px; }
  .ui-acrc__panel-close { width: 32px; height: 32px; margin: -8px -8px -8px 0; }
  .ui-acrc__proj-btn { height: 36px; }
  .ui-acrc__proj-item { height: 44px; }
}
/* Phones: the switcher's list may use the whole width */
@media (max-width: 480px) {
  .ui-acrc__proj-menu { width: min(320px, calc(100vw - 24px)); }
}

@media (prefers-reduced-motion: reduce) {
  .ui-acrc *, .ui-acrc *::before, .ui-acrc *::after { animation: none !important; transition: none !important; }
  .ui-acrc__act[data-live] { background: none; -webkit-text-fill-color: currentColor; }
  .ui-acrc__got { display: none; }
}

/* Dark mode: follows a .dark class or data-theme="dark" on any ancestor, e.g. <html> */
:where(.dark, [data-theme="dark"]) .ui-acrc {
  --ui-acrc-card: var(--aui-surface, #1c1c1e);
  --ui-acrc-strong: var(--aui-ink, #ffffff);
  --ui-acrc-ink: var(--aui-ink, rgba(255, 255, 255, 0.9));
  --ui-acrc-text: var(--aui-muted, rgba(255, 255, 255, 0.62));
  --ui-acrc-muted: var(--aui-muted, rgba(255, 255, 255, 0.46));
  --ui-acrc-line: var(--aui-border, rgba(255, 255, 255, 0.08));
  --ui-acrc-fill: var(--aui-subtle, rgba(255, 255, 255, 0.07));
  --ui-acrc-tag: rgba(255, 255, 255, 0.05);
  --ui-acrc-blue: rgba(77, 141, 255, 0.85);
  --ui-acrc-link: rgba(79, 176, 254, 0.55);
  --ui-acrc-light: #4fb0fe;
  --ui-acrc-brand-bg: rgba(79, 176, 254, 0.14);
  --ui-acrc-brand-fg: #6cbcff;
  --ui-acrc-ok-bg: rgba(70, 200, 120, 0.14);
  --ui-acrc-ok-fg: #6fd398;
  --ui-acrc-warn-bg: rgba(255, 170, 60, 0.16);
  --ui-acrc-warn-fg: #ffb35c;
  --ui-acrc-danger-bg: rgba(255, 90, 70, 0.15);
  --ui-acrc-danger-fg: #ff7a6b;
  --ui-acrc-orange: #f2a15c;
  --ui-acrc-red: #ff6b61;
  --ui-acrc-focus: rgba(77, 141, 255, 0.8);
  --ui-acrc-shadow: 0 0 0 0.5px rgba(255, 255, 255, 0.08), 0 1px 2px rgba(0, 0, 0, 0.4);
}
/* On a dark card the white layer would wash the floor out – it only lifts it a little */
:where(.dark, [data-theme="dark"]) .ui-acrc__gf--light { opacity: 0.2; }
:where(.dark, [data-theme="dark"]) .ui-acrc { --ui-acrc-floor-veil: transparent; }
`;
