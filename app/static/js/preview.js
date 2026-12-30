import { $, api, brk, esc, fmt, splitPath, state, when } from "./base.js";
import { tr } from "./i18n.js";
import { ask, guard, hideTip, sentence } from "./ui.js";

const EYE = `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7-10-7-10-7z"/><circle cx="12" cy="12" r="3"/></svg>`;
const fileUrl = (p, download) => `/api/file?path=${encodeURIComponent(p)}${download ? "&download=1" : ""}`;
export const thumbUrl = p => `/api/thumb?path=${encodeURIComponent(p)}`;
export const eye = p =>
  (state.appStatus.clouds || []).includes(p.split("/")[0])
    ? ""
    : `<a class="eye" href="${esc(fileUrl(p))}" target="_blank" rel="noopener" data-p="${esc(p)}" aria-label="${tr("preview.preview", { file: esc(splitPath(p)[1]) })}" data-tip="${tr("common.preview")}">${EYE}</a>`;
const pvPanes = new Map();
let pvOn = "",
  pvFrom = null;
export const setPreview = async on => {
  await api("/api/settings", { method: "PUT", body: { preview: on ? "1" : "" } });
  state.appStatus.preview = on;
  if (!on) pvClose();
};
export const askPreview = async () => {
  if (!state.appStatus.preview && (await ask(tr("preview.turn_preview_everyone_who"), tr("common.turn")))) await setPreview(true);
  return state.appStatus.preview;
};
document.addEventListener("click", e => {
  const a = e.target.closest("a.eye");
  if (!a || (state.appStatus.preview && (e.ctrlKey || e.metaKey || e.shiftKey))) return;
  e.preventDefault();
  guard(async () => {
    if (!(await askPreview())) return;
    pvFrom = a;
    if (pvPanes.get(a.dataset.p)?.dataset.failed) pvDrop(a.dataset.p);
    pvDrop(a.dataset.p);
    pvShow(a.dataset.p);
  });
});
function pvShow(path) {
  if (!pvOn) {
    try {
      history.pushState({ preview: 1 }, "");
    } catch {}
    $("#preview").classList.remove("hidden");
    document.body.classList.add("previewing");
    dispatchEvent(new Event("resize"));
  }
  pvOn = path;
  pvCover();
  if (!pvPanes.has(path)) {
    const pane = document.createElement("div");
    pane.className = "pane";
    pane.tabIndex = 0;
    pane.setAttribute("role", "tabpanel");
    pane.setAttribute("aria-label", splitPath(path)[1]);
    pvPanes.set(path, pane);
    $("#pvBody").append(pane);
    pvLoad(path, pane);
  }
  pvPanes.forEach((pane, p) => {
    pane.hidden = p !== path;
    if (pane.hidden) pane.querySelectorAll("video, audio").forEach(m => m.pause());
  });
  pvTabs();
  $("#pvOn").focus();
  hideTip();
}
function pvTabs() {
  $("#pvTabs").innerHTML = [...pvPanes.keys()]
    .map(p => {
      const on = p === pvOn;
      return (
        `<button role="tab" ${on ? `id="pvOn"` : ""} data-p="${esc(p)}" aria-selected="${on}" tabindex="${on ? 0 : -1}" aria-keyshortcuts="Delete" data-tip="${esc(p)}">` +
        `<span>${esc(splitPath(p)[1])}</span><span class="x" aria-hidden="true">✕</span></button>`
      );
    })
    .join("");
  $("#pvOn").scrollIntoView({ block: "nearest", inline: "nearest" });
}
async function pvLoad(path, pane) {
  const name = esc(splitPath(path)[1]),
    url = esc(fileUrl(path)),
    link = (text, more) => `<a class="button" ${more}>${text}</a>`,
    say = text => `<p class="muted">${esc(text)}</p>`,
    cant = say(tr("preview.file_cant_shown_may"));
  pane.innerHTML = `<div class="show">${say(tr("preview.opening"))}</div>`;
  let d;
  try {
    d = await api("/api/preview?path=" + encodeURIComponent(path));
  } catch (e) {
    pane.dataset.failed = 1;
    pane.innerHTML = `<div class="show"><p class="form-error" role="alert">${esc(sentence(e.message))}</p></div>`;
    return;
  }
  const media = {
    image: `<img src="${url}" alt="${name}">`,
    pdf: navigator.pdfViewerEnabled === false ? cant : `<iframe src="${url}#navpanes=0" title="${name}"></iframe>`,
    video: `<video src="${url}" controls preload="metadata"></video>`,
    audio: `<audio src="${url}" controls preload="metadata"></audio>`,
  }[d.type];
  const only =
    d.only_text === "words"
      ? tr("preview.only_words_cells_shown")
      : d.only_text
        ? tr("preview.only_text_shown_without")
        : d.cut
          ? tr("preview.only_beginning_shown")
          : "";
  pane.innerHTML =
    `<div class="show ${d.type}">` +
    (media ||
      (d.type === "text"
        ? `${only ? `<p class="muted small">${only}</p>` : ""}<pre>${esc(d.text)}</pre>`
        : say(d.why || tr("preview.no_preview_type_file")))) +
    `</div><div class="foot"><span class="grow small"><b>${brk(path)}</b><br><span class="muted">${fmt(d.size)} · ${when(d.mtime)}</span></span>` +
    (media ? link(tr("preview.open_new_tab"), `href="${url}" target="_blank" rel="noopener"`) : "") +
    link(tr("common.download"), `href="${esc(fileUrl(path, true))}" download`) +
    `</div>`;
  const m = pane.querySelector("img, video, audio"),
    fail = () => (pane.querySelector(".show").innerHTML = cant);
  m?.addEventListener("error", fail);
  if (d.type === "video") m.addEventListener("loadedmetadata", () => m.videoWidth || fail());
}
const small = matchMedia("(max-width: 1100px)"),
  pvCover = () => ["#main", ".side"].forEach(x => ($(x).inert = !!pvOn && small.matches));
small.addEventListener("change", pvCover);
function pvDrop(path) {
  pvPanes.get(path)?.remove();
  pvPanes.delete(path);
}
export function pvClose() {
  if (!pvOn) return;
  [...pvPanes.keys()].forEach(pvDrop);
  pvOn = "";
  $("#preview").classList.add("hidden");
  document.body.classList.remove("previewing");
  pvCover();
  dispatchEvent(new Event("resize"));
  if (history.state?.preview) history.back();
  (pvFrom?.isConnected && pvFrom.offsetParent ? pvFrom : $("#main")).focus({ preventScroll: true });
}
history.scrollRestoration = "manual";
window.addEventListener("popstate", () => {
  if (location.hash === state.here && !history.state?.preview) pvClose();
  state.here = location.hash;
});
function pvCloseTab(path) {
  const all = [...pvPanes.keys()],
    next = all[all.indexOf(path) + 1] || all[all.indexOf(path) - 1];
  if (!next) return pvClose();
  pvDrop(path);
  if (path === pvOn) return pvShow(next);
  pvTabs();
  $("#pvOn").focus();
  hideTip();
}
$("#pvTabs").onclick = e => {
  const t = e.target.closest("[role=tab]");
  if (t) e.target.closest(".x") ? pvCloseTab(t.dataset.p) : pvShow(t.dataset.p);
};
$("#pvTabs").onauxclick = e =>
  e.button === 1 && e.target.closest("[role=tab]") && pvCloseTab(e.target.closest("[role=tab]").dataset.p);
$("#pvTabs").onkeydown = e => {
  const all = [...pvPanes.keys()],
    n = all.length,
    i = all.indexOf(pvOn),
    to = { ArrowRight: (i + 1) % n, ArrowLeft: (i + n - 1) % n, Home: 0, End: n - 1 }[e.key];
  if (to === undefined && e.key !== "Delete") return;
  e.preventDefault();
  e.key === "Delete" ? pvCloseTab(pvOn) : pvShow(all[to]);
};
$("#pvClose").onclick = pvClose;
document.addEventListener("keydown", e => {
  if (
    e.key === "Escape" &&
    !document.querySelector("dialog[open]") &&
    !e.target.closest("#main input, #main textarea, #main select")
  )
    pvClose();
});
