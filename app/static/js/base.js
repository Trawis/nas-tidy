import { tr } from "./i18n.js";

export const state = {
  appStatus: {},
  here: location.hash,
  dirty: false,
  lastJobRunning: false,
  jobStarted: 0,
  mine: false,
  jobFocus: null,
  curFolder: "",
  selPlan: null,
};

export const $ = s => document.querySelector(s);
export const esc = s =>
  String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
export const fmt = b => {
  b = +b || 0;
  const u = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  while (b >= 1024 && i < 4) {
    b /= 1024;
    i++;
  }
  return (i ? b.toFixed(b < 10 ? 1 : 0) : b) + " " + u[i];
};
export const day = t => (t ? new Date(t * 1000).toLocaleDateString() : "");
export const when = t => (t ? new Date(t * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "");
export const KIND_NAMES = {
  image: tr("common.images"),
  video: tr("common.videos"),
  audio: tr("common.audio"),
  document: tr("common.documents"),
  spreadsheet: tr("app.spreadsheets"),
  presentation: tr("app.presentations"),
  archive: tr("common.archives"),
  program: tr("app.programs"),
  code: tr("common.code"),
  junk: tr("common.junk"),
  other: tr("common.other"),
};
export const brk = t => esc(t).replace(/[/_]|\.(?!\w{1,5}$)/g, "$&<wbr>");
export const FOLDER = `<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/></svg>`;
export const splitPath = p => {
  const i = (p || "").lastIndexOf("/");
  return i < 0 ? ["", p || ""] : [p.slice(0, i), p.slice(i + 1)];
};
export const fileCell = p => {
  const [d, n] = splitPath(p);
  return `<span class="fname"><b>${brk(n)}</b><span>${brk(d || "/")}</span></span>`;
};
const idle = Promise.resolve(true);
export let saving = idle;
export function api(path, opts = {}) {
  if (!opts.save && !["PATCH", "PUT"].includes(opts.method)) return send(path, opts);
  const before = saving,
    mine = before.then(() => send(path, opts)),
    done = mine.then(
      () => before,
      () => false,
    );
  saving = done;
  done.then(() => saving === done && (saving = idle));
  return mine;
}
export async function saved() {
  while (saving !== idle) if (!(await saving)) throw new Error(tr("app.last_change_couldnt_saved"));
}
async function send(path, opts) {
  const o = { headers: { "Content-Type": "application/json" }, ...opts };
  if (o.body && typeof o.body !== "string") o.body = JSON.stringify(o.body);
  let r;
  try {
    r = await fetch(path, o);
  } catch {
    throw Object.assign(new Error(tr("app.cant_connect_nas_tidy")), {
      offline: true,
    });
  }
  if (r.status === 401) {
    loggedOut();
    throw new Error(tr("common.log_continue"));
  }
  const d = await r.json().catch(() => null);
  if (!r.ok) throw new Error(d?.detail || tr("app.error_server_proxy_front", { status: r.status }));
  if (!d) throw new Error(tr("app.answer_didnt_come_nas"));
  return d;
}
export const post = (p, body = {}) => api(p, { method: "POST", body });
export let out = false;
function loggedOut() {
  if (out) return;
  out = true;
  bar(tr("app.logged_out"), tr("common.log"), () => location.reload());
}
export function bar(text, label, fn) {
  $("#notebar").classList.toggle("hidden", !text);
  if (!text) return;
  $("#notebar").innerHTML = `<span class="grow">${esc(text)}</span><button>${esc(label)}</button>`;
  $("#notebar button").onclick = fn;
}
export const loaders = { rename() {}, help() {} };
