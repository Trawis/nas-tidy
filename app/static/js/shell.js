import { $, api, bar, loaders, out, post, saved, state } from "./base.js";
import { tr } from "./i18n.js";
import { guard, lock, sentence, setQName, toast } from "./ui.js";

$(".skip").onclick = e => {
  e.preventDefault();
  $("#main").focus();
};
document.querySelectorAll("#tabs button").forEach(b => (b.onclick = () => show(b.dataset.tab)));
export const setHash = (h, replace) => {
  if (location.hash !== "#" + h) history[replace ? "replaceState" : "pushState"](null, "", "#" + h);
  state.here = location.hash;
};
export function route(initial) {
  const raw = location.hash.slice(1),
    h = /%(?![\da-f]{2})/i.test(raw) ? "" : decodeURIComponent(raw),
    i = h.indexOf("/"),
    tab = i < 0 ? h : h.slice(0, i),
    arg = i < 0 ? "" : h.slice(i + 1);
  if (tab === "plans" && +arg) state.selPlan = +arg;
  if (tab === "space") state.curFolder = arg;
  return show(tab, initial, raw);
}
export function show(tab, initial, hash) {
  if (!loaders[tab]) hash = tab = "overview";
  state.dirty = false;
  if (!out) bar("");
  if ($("#toast.err")) $("#toast").className = "hidden";
  document.title = `${tab === "setup" ? tr("app.set_up") : $(`#tabs [data-tab=${tab}]`).textContent.replace(/\d+$/, "").trim()} · NAS Tidy`;
  document.body.classList.toggle("setup", tab === "setup");
  document.querySelectorAll("#tabs button").forEach(b => {
    const on = b.dataset.tab === tab;
    b.classList.toggle("on", on);
    if (on) {
      b.setAttribute("aria-current", "page");
      b.scrollIntoView({ block: "nearest", inline: "nearest" });
    } else b.removeAttribute("aria-current");
  });
  document.querySelectorAll(".tab").forEach(s => s.classList.toggle("on", s.id === tab));
  menu(false);
  setHash(hash || (tab === "space" && state.curFolder ? "space/" + encodeURI(state.curFolder) : tab), initial);
  if (!initial) {
    scrollTo(0, 0);
    $("#main").focus({ preventScroll: true });
  }
  return load();
}
const menu = open => $("#menu").setAttribute("aria-expanded", open);
$("#menu").onclick = () => menu($("#menu").getAttribute("aria-expanded") !== "true");
for (const e of ["click", "focusin"]) document.addEventListener(e, x => x.target.closest(".side") || menu(false));
document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || $("#menu").getAttribute("aria-expanded") !== "true") return;
  menu(false);
  $("#menu").focus();
});
let failed = false;
document.addEventListener("change", e => {
  if (e.target.closest("#dupes, #space")) state.dirty = true;
});
export async function load() {
  try {
    await loaders[document.querySelector(".tab.on").id]();
    failed = false;
  } catch (e) {
    failed = !!e.offline;
    if (!out) toast(sentence(e.message), true);
  }
}
let lastFinished;
let pollT;
let jobPace = {};
function timeLeft(j) {
  const now = performance.now();
  if (!j.running || !j.total) return ((jobPace = {}), "");
  if (jobPace.name !== j.name || jobPace.total !== j.total || j.done < jobPace.last)
    jobPace = { name: j.name, total: j.total, done: j.done, at: now };
  jobPace.last = j.done;
  const spent = now - jobPace.at,
    did = j.done - jobPace.done;
  if (spent < 10000 || !did) return "";
  const minutes = ((spent / did) * (j.total - j.done)) / 60000;
  return minutes < 1
    ? " · " + tr("app.less_than_minute_left")
    : " · " +
        (minutes < 90
          ? tr("app.about_minutes_left", { n: Math.round(minutes) })
          : tr("app.about_hours_left", { n: Math.round(minutes / 60) }));
}
export async function poll() {
  clearTimeout(pollT);
  if (out || document.hidden) return;
  const asked = performance.now();
  try {
    const s = await api("/api/status", { signal: AbortSignal.timeout?.(15000) });
    if (asked < state.jobStarted) return;
    const j = s.job;
    $("#jobbar").classList.toggle("hidden", !j.running);
    $("#jobbar").classList.remove("lost");
    $("#jobtext").textContent = j.running && j.cancel ? tr("app.stopping") : j.message + timeLeft(j);
    if (j.running && j.name === "duplicates") $("#dupSummary").textContent = tr("common.searching");
    if (failed || $("#toast").dataset.offline) {
      toast(tr("app.connected_again"));
      if (failed) load();
    }
    $("#jobfill").style.width = j.total ? Math.min(100, (100 * j.done) / j.total) + "%" : j.running ? "15%" : "100%";
    jobButtons(j.running);
    $("#jobStop").classList.toggle("hidden", !(j.running && j.cancellable));
    const ended = !j.running && (state.lastJobRunning || (lastFinished !== undefined && j.finished !== lastFinished));
    const saw = state.lastJobRunning;
    state.lastJobRunning = j.running;
    lastFinished = j.finished;
    state.appStatus = s;
    const update = state.lastJob === "update";
    state.lastJob = j.name;
    if (state.version && s.version !== state.version) {
      if (state.mine) return location.reload();
      if ($("#notebar").classList.contains("hidden"))
        bar(tr("updates.is_running", { version: s.version }), tr("updates.reload"), () => location.reload());
    } else state.version = s.version;
    if (ended) {
      if (j.name === "plan");
      else if (saw && !j.finished && update) {
        const { result: r } = await api("/api/updates");
        toast(r.error || tr("updates.is_running", { version: s.version }), !!r.error);
      } else if (saw && !j.finished) toast(tr("app.nas_tidy_restarted_while"), true);
      else if (saw) toast(j.error ? sentence(j.error) : j.message, !!j.error, j.warn);
      await jobEnded(j.name);
    }
    setQName(s.quarantine);
    document.querySelectorAll(".version").forEach(e => (e.textContent = tr("app.version", { version: s.version })));
    document.querySelectorAll(".update").forEach(e => {
      e.classList.toggle("hidden", !s.update);
      e.textContent = tr("app.update_available", { version: s.update });
    });
    document.querySelectorAll(".logout").forEach(e => e.classList.toggle("hidden", !s.login));
  } catch (e) {
    if (out) return;
    $("#jobbar").classList.remove("hidden");
    $("#jobbar").classList.add("lost");
    $("#jobtext").textContent = sentence(e.message);
    $("#jobStop").classList.add("hidden");
  }
  clearTimeout(pollT);
  pollT = setTimeout(poll, state.lastJobRunning ? 1000 : 4000);
}
document.addEventListener("visibilitychange", poll);
export function jobButtons(running) {
  document.querySelectorAll("#planDetail input").forEach(i => (i.disabled = running));
  document.querySelectorAll("button[data-job]").forEach(b => lock(b, running));
}
async function jobEnded(name) {
  const t = document.querySelector(".tab.on").id,
    own = state.mine;
  state.mine = false;
  drafts();
  if (name === "plan" && t !== "plans") return;
  if (t === "settings") return load();
  if (
    ["overview", "plans", "ai", "media", "setup"].includes(t) ||
    (["dupes", "space"].includes(t) && (!state.dirty || (own && ["duplicates", "similar", "ffmpeg"].includes(name))))
  ) {
    state.dirty = false;
    await load();
  } else if (state.dirty)
    bar(tr("app.files_changed"), tr("common.refresh"), () => {
      state.dirty = false;
      bar("");
      load();
    });
  if (own && state.jobFocus && document.activeElement === document.body)
    (state.jobFocus.isConnected && state.jobFocus.offsetParent ? state.jobFocus : $("#planDetail h2") || $("#main")).focus({
      preventScroll: true,
    });
}
export async function startJob(p, body) {
  if (state.lastJobRunning) return toast(tr("common.wait_until_current_job"), true);
  state.lastJobRunning = true;
  state.mine = true;
  state.jobStarted = Infinity;
  state.jobFocus = document.activeElement;
  jobButtons(true);
  let started = false;
  try {
    await saved();
    await post(p, body);
    started = true;
  } catch (e) {
    state.lastJobRunning = state.mine = false;
    jobButtons(false);
    toast(sentence(e.message), true);
    if ($("#plans.on")) load();
  }
  state.jobStarted = performance.now();
  await poll();
  if ($("#plans.on") && state.lastJobRunning) load();
  return started;
}
$("#jobStop").onclick = () => performance.now() - state.jobStarted > 1000 && guard(() => post("/api/job/cancel"));
export async function drafts() {
  const ps = await api("/api/plans").catch(() => []);
  const n = ps.filter(p => p.status === "draft").length;
  $("#draftCount").textContent = n;
  $("#draftCount").classList.toggle("hidden", !n);
}
