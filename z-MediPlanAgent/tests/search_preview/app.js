"use strict";

const kinds = {
  clause: "规范条文", room: "功能房间", drawing: "图纸", table: "表格",
  section: "章节", page_context: "页内说明",
};
const samples = {
  room: { source: "local", q: "双入口急诊诊室的平面布局详图", kind: "drawing" },
  clause: { source: "local", q: "综合医院门诊入口附近的预检分诊 5.2.2A", kind: "clause" },
  shenzhen: { source: "web", q: "深圳市儿童医院及科教综合楼 B+H 华东院 中标 垂直花园", site: "bharchitects.com" },
  singapore: { source: "web", q: "Khoo Teck Puat Hospital CPG central courtyard landscape daylight", site: "cpgconsultants.com.sg" },
};
const params = new URLSearchParams(location.search);
const read = (id) => document.getElementById(id);
const queryInput = read("query");
const kindInput = read("kind");
const siteInput = read("site");
const dialog = read("evidence-dialog");
const dialogBody = read("dialog-body");
const states = { local: {}, web: {} };
const featured = read("featured");
let featuredHit = null;
let detailRequest;
let view = ["both", "local", "web"].includes(params.get("view")) ? params.get("view") : "both";
let submitted = params.get("q") || "";
queryInput.value = submitted;
kindInput.value = Object.hasOwn(kinds, params.get("kind")) ? params.get("kind") : "";
siteInput.value = params.get("site") || "";
let filters = { kind: kindInput.value, site: siteInput.value };

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function assetUrl(asset, page) {
  return asset?.available ? "/evidence-file?" + new URLSearchParams({ path: asset.path })
    + (page ? "#page=" + page : "") : "";
}

function webUrl(value) {
  try {
    const url = new URL(value);
    return ["https:", "http:"].includes(url.protocol) && !url.username && !url.password ? url.href : "";
  } catch {
    return "";
  }
}

function link(label, href) {
  if (!href) return null;
  const anchor = element("a", label);
  anchor.href = href;
  anchor.target = "_blank";
  anchor.rel = "noopener noreferrer";
  return anchor;
}

function button(label, action, className) {
  const control = element("button", label, className);
  control.type = "button";
  control.addEventListener("click", action);
  return control;
}

function pagesText(pages) {
  return pages?.length ? "PDF 第 " + pages.join("、") + " 页" : "";
}

function readable(value) {
  const entities = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: " " };
  return (value || "").replace(/&(?:amp|lt|gt|quot|apos|nbsp|#\d{1,7}|#x[\da-f]{1,6});/gi, (entity) => {
    const code = entity.slice(1, -1).toLowerCase();
    if (code[0] !== "#") return entities[code];
    const point = code[1] === "x" ? parseInt(code.slice(2), 16) : Number(code.slice(1));
    return point > 0 && point <= 0x10ffff ? String.fromCodePoint(point) : entity;
  });
}

function previewText(hit) {
  const lines = hit.content?.split("\n").filter(Boolean) || [];
  if (lines[0]?.includes("｜")) lines.shift();
  const firstLong = lines.findIndex((line) => line.length > 38);
  return firstLong > 0 ? lines.slice(firstLong).join(" ") : lines.join(" ");
}

function put(container, ...items) {
  container.append(...items.filter(Boolean));
}

function saveUrl() {
  const next = new URLSearchParams();
  if (submitted) next.set("q", submitted);
  if (view !== "both") next.set("view", view);
  if (filters.kind) next.set("kind", filters.kind);
  if (filters.site) next.set("site", filters.site);
  history.replaceState(null, "", location.pathname + (next.size ? "?" + next : ""));
}

function showView() {
  for (const control of document.querySelectorAll("[data-view]")) {
    control.setAttribute("aria-pressed", String(view === control.dataset.view));
  }
  for (const stream of document.querySelectorAll("[data-stream]")) {
    stream.hidden = view !== "both" && view !== stream.dataset.stream;
  }
}

async function getJson(path, signal) {
  const response = await fetch(path, { signal });
  return response.json();
}

function searchSpec(source) {
  if (!submitted) {
    return { ...(source === "local" ? samples.room : samples.shenzhen), example: "1" };
  }
  return source === "local" ? { q: submitted, kind: filters.kind } : { q: submitted, site: filters.site };
}

function searchVisible(force) {
  read("view-description").textContent = submitted ? "当前查询" : "示例查询";
  for (const source of view === "both" ? ["local", "web"] : [view]) {
    runSource(source, searchSpec(source), force);
  }
}

function skeletons(list) {
  list.replaceChildren();
  for (let i = 0; i < 3; i += 1) {
    const row = element("div", "", "skeleton");
    row.setAttribute("aria-hidden", "true");
    row.append(element("span"), element("span"), element("span"));
    list.append(row);
  }
}

async function runSource(source, search, force = false) {
  const spec = new URLSearchParams(search);
  spec.delete("source");
  const state = states[source];
  const key = spec.toString();
  if (!force && state.key === key) return;
  state.key = key;
  state.controller?.abort();
  const controller = new AbortController();
  state.controller = controller;
  const list = read(source + "-results");
  const line = read(source + "-line");
  const receipt = read(source + "-receipt");
  line.textContent = "正在检索 · " + search.q;
  list.setAttribute("aria-busy", "true");
  receipt.hidden = true;
  skeletons(list);
  try {
    const data = await getJson("/api/search/" + source + "?" + spec, controller.signal);
    if (!controller.signal.aborted) renderResponse(source, search, data);
  } catch (error) {
    if (error.name !== "AbortError") renderResponse(source, search, { status: "unavailable" });
  }
}

function renderResponse(source, search, data) {
  const list = read(source + "-results");
  const line = read(source + "-line");
  const results = data.results || [];
  list.replaceChildren();
  list.setAttribute("aria-busy", "false");
  const mode = source === "local" ? (data.retrieval_mode === "bm25" ? "BM25" : "混合检索")
    : (data.service_tier === "flagship" ? "旗舰版" : data.service_tier);
  const scope = source === "local" ? kinds[search.kind] : (search.site ? "限 " + search.site : "");
  const suffix = data.status === "ok" ? [`${results.length} 条`, mode, scope].filter(Boolean).join(" · ")
    : data.status === "no_match" ? "0 条" : "检索未完成";
  line.replaceChildren(element("span", search.q, "run-query"), " · " + suffix);
  for (const hit of results) list.append(resultCard(source, hit, data));
  if (!results.length) {
    const status = element("div", "", "state");
    const note = data.status === "no_match" ? "没有找到匹配结果。可以换一个关键词或减少筛选条件。"
      : data.error_code === "invalid_search_site" ? "限站点请输入一个域名，例如 bharchitects.com。"
      : "暂时无法连接此检索来源。" + (data.error_code ? " 回执代码 " + data.error_code : "");
    status.append(element("p", note));
    if (data.status === "unavailable") status.append(button("重新检索", () => runSource(source, search, true), "retry"));
    list.append(status);
  }
  const receipt = read(source + "-receipt");
  const { results: ignored, ...meta } = data;
  receipt.hidden = !(data.query || data.request_id);
  receipt.querySelector("pre").textContent = JSON.stringify(meta, null, 2);
  if (source === "local" && !featuredHit) {
    const hit = results.find((row) => row.kind === "drawing" && row.locations?.some((loc) => loc.crop?.available));
    if (hit) showFeatured(hit, data);
  }
}

function resultCard(source, hit, data) {
  const local = source === "local";
  const card = element("article", "", "hit");
  const heading = element("div", "", "hit-top");
  const title = element("h4");
  title.append((!local && link(readable(hit.title) || "网页来源", webUrl(hit.url))) || element("span", hit.title || "原件证据"));
  heading.append(element("span", local ? kinds[hit.kind] || "本地证据" : "公开网页", local ? "tag" : "tag tag-web"), title);
  const meta = local ? [hit.source.title, pagesText(hit.pages)] : [hit.site || new URL(hit.url).hostname, hit.date?.split(" ")[0]];
  const actions = element("div", "", "result-actions");
  const open = local ? () => openLocal(hit, data) : () => openWeb(hit, data);
  put(actions, button(local ? "查看证据" : "查看片段", open),
    local ? link("原件 PDF", assetUrl(hit.source.original_pdf, hit.pages?.[0])) : link("来源网页", webUrl(hit.url)));
  if (!local && hit.images?.length) actions.append(element("small", hit.images.length + " 张关联图"));
  card.append(heading, element("small", meta.filter(Boolean).join(" · ")),
    element("p", (local ? previewText(hit) : readable(hit.summary || hit.content_excerpt)) || "当前结果未返回文本片段。", "excerpt"), actions);
  return card;
}

function showFeatured(hit, data) {
  const region = hit.locations.find((loc) => loc.crop?.available);
  featuredHit = { hit, data };
  featured.disabled = false;
  const image = element("img");
  image.src = assetUrl(region.crop);
  image.alt = hit.title;
  read("featured-image").replaceChildren(image);
  read("featured-title").textContent = hit.title;
  read("featured-page").textContent = pagesText([region.page]);
}

function beginDetail(label, title) {
  detailRequest?.abort();
  read("dialog-label").textContent = label;
  read("dialog-title").textContent = title;
  dialogBody.replaceChildren();
  if (!dialog.open) dialog.showModal();
}

function figureList(links) {
  const group = element("div", "", "image-list");
  for (const { url, caption } of links) {
    const anchor = link("", url);
    if (!anchor) continue;
    const img = element("img");
    img.src = url;
    img.alt = caption || "原图";
    img.loading = "lazy";
    img.referrerPolicy = "no-referrer";
    img.addEventListener("error", () => anchor.replaceChildren(element("span", "图片预览暂不可用，打开原始链接", "missing-image")), { once: true });
    anchor.append(img);
    group.append(anchor);
  }
  return group.childElementCount ? group : null;
}

function block(label, text) {
  const node = element("div", "", "evidence-block");
  node.append(element("strong", label), element("p", text));
  return node;
}

async function openLocal(hit, data) {
  beginDetail("本地证据", hit.title);
  const locationText = [hit.source.title, hit.source.edition?.label, pagesText(hit.pages)].filter(Boolean).join(" · ");
  const controls = element("div", "", "result-actions");
  for (const page of hit.pages?.slice(0, 8) || []) {
    put(controls, link("打开 PDF 第 " + page + " 页", assetUrl(hit.source.original_pdf, page)));
  }
  put(dialogBody, element("small", locationText), controls);
  const loading = element("p", "正在读取证据…", "state");
  const snippet = element("details", "", "evidence-detail");
  snippet.append(element("summary", "查看检索片段"), element("p", hit.content));
  dialogBody.append(loading, snippet);
  const controller = new AbortController();
  detailRequest = controller;
  const options = new URLSearchParams({ record: hit.record_id, generation: data.index_generation });
  try {
    const result = await getJson("/api/evidence?" + options, controller.signal);
    if (controller.signal.aborted) return;
    loading.remove();
    const locators = result.locations || [];
    const chosen = new Map();
    for (const loc of locators) {
      const asset = loc.crop?.available ? loc.crop : loc.page_image;
      if (asset?.available && (!chosen.has(loc.page) || loc.crop?.available)) chosen.set(loc.page, asset);
    }
    const images = [...chosen].slice(0, 4).map(([page, asset]) => ({ url: assetUrl(asset), caption: pagesText([page]) }));
    put(dialogBody, figureList(images));
    for (const excerpt of result.source_excerpts || []) {
      put(dialogBody, block(pagesText([excerpt.page]) + (excerpt.origin === "source_transcription" ? " · 原文转录" : " · 资料片段"),
        [excerpt.text, ...(excerpt.captions || [])].filter(Boolean).join("\n")));
    }
    if (result.visual_observations?.length) {
      put(dialogBody, block("图面观察 · 供复核", result.visual_observations.map((item) => item.statement).join("\n")));
    }
    if (result.status !== "ok") {
      put(dialogBody, element("small", result.status === "partial" ? "部分证据文件不可用。" : "未能读取关联证据，可通过原件链接核对。"));
    }
    dialogBody.append(snippet);
  } catch (error) {
    if (error.name !== "AbortError") loading.textContent = "暂时无法加载关联证据。";
  }
}

function openWeb(hit, data) {
  beginDetail("公开网页", readable(hit.title) || "来源网页");
  put(dialogBody, element("small", [hit.site, hit.date].filter(Boolean).join(" · ")),
    link("打开来源网页", webUrl(hit.url)),
    hit.summary ? block("元宝摘要", readable(hit.summary)) : null,
    block("正文片段", readable(hit.content_excerpt) || "此来源未返回正文片段。"),
    figureList((hit.images || []).map((img) => ({ url: webUrl(img.url), caption: img.caption })).filter((img) => img.url)),
    element("small", [hit.images?.length ? "关联图片来自搜索回执，点击可打开原图。" : "此来源未返回图片链接。",
      data.request_id ? "请求 ID " + data.request_id : ""].filter(Boolean).join(" ")));
}

read("search-form").addEventListener("submit", (event) => {
  event.preventDefault();
  if (!queryInput.value.trim()) return;
  submitted = queryInput.value.trim();
  filters = { kind: kindInput.value, site: siteInput.value.trim() };
  saveUrl();
  searchVisible(true);
});
for (const [input, source, key] of [[kindInput, "local", "kind"], [siteInput, "web", "site"]]) {
  input.addEventListener("change", () => {
    const line = read(source + "-line");
    line.querySelector(".filter-notice")?.remove();
    if (input.value.trim() !== filters[key]) {
      line.append(element("span", queryInput.value.trim()
        ? " · 筛选已修改，点击检索应用。" : " · 筛选已修改，输入问题后点击检索。", "filter-notice"));
    }
  });
}
for (const control of document.querySelectorAll("[data-view]")) {
  control.addEventListener("click", () => {
    view = control.dataset.view;
    saveUrl();
    showView();
    searchVisible(false);
  });
}
for (const control of document.querySelectorAll("[data-sample]")) {
  control.addEventListener("click", () => {
    const sample = samples[control.dataset.sample];
    view = sample.source;
    queryInput.value = submitted = sample.q;
    kindInput.value = sample.kind || "";
    siteInput.value = sample.site || "";
    filters = { kind: kindInput.value, site: siteInput.value };
    saveUrl();
    showView();
    read("view-description").textContent = "示例查询";
    runSource(view, { ...sample, example: "1" });
  });
}
featured.addEventListener("click", () => {
  if (featuredHit) openLocal(featuredHit.hit, featuredHit.data);
});
dialog.addEventListener("close", () => detailRequest?.abort());
getJson("/api/index").then((data) => {
  if (data.status === "ok") {
    const label = read("index-status");
    label.dataset.ready = "true";
    label.textContent = "已索引 " + data.records.toLocaleString("zh-CN") + " 条知识记录";
  }
}).catch(() => {});
showView();
searchVisible(false);
