import { $, FOLDER, api, day, esc, fmt, loaders, splitPath, state } from "./base.js";
import { tr } from "./i18n.js";
import { act, guard, ticked } from "./ui.js";
import { setHash } from "./shell.js";
import { eye } from "./preview.js";
import { crumbs } from "./folders.js";
import { finished, makePlan, planMade } from "./plans.js";

loaders.space = async () => {
  const st = await api("/api/status");
  $("#space").classList.toggle("noscan", !st.last_scan);
  if (!st.last_scan) return;
  const main = state.curFolder ? [] : (await api("/api/folders?path=")).folders;
  await loadFolder(state.curFolder || (main.length === 1 ? main[0].path : ""));
};
const inFolder = () => (state.curFolder ? " " + tr("space.in", { folder: state.curFolder }) : "");
let junkAll = 0,
  junkFolder = "";
async function loadJunk() {
  const p = state.curFolder,
    j = await api("/api/junk?path=" + encodeURIComponent(p));
  if (p !== state.curFolder) return;
  junkAll = j.count;
  junkFolder = p;
  $("#junkInfo").textContent = [
    tr("space.junk_files", { n: j.count }),
    fmt(j.bytes),
    j.count > j.files.length && tr("space.first_shown", { n: j.files.length }),
  ]
    .filter(Boolean)
    .join(" · ");
  $("#junkList").innerHTML = j.count ? fileList(j.files, false, true) : "";
  countTicks("#junkList");
}
let folderAsked = 0;
async function loadFolder(p) {
  const asked = ++folderAsked,
    d = await api("/api/folders?path=" + encodeURIComponent(p));
  if (asked !== folderAsked) return;
  state.curFolder = p;
  $("#crumbs").innerHTML = crumbs(p);
  const max = Math.max(1, ...d.folders.map(f => f.bytes));
  $("#folderList").innerHTML =
    `<div class="list scroll">` +
    d.folders
      .map(
        f =>
          `<div class="item click" data-p="${esc(f.path)}" role="button" tabindex="0">` +
          `<span class="p" style="direction:ltr">${FOLDER} ${esc(f.name)}` +
          `</span><div class="track" style="width:90px"><div class="fill" style="width:${(100 * f.bytes) / max}%"></div>` +
          `</div><span class="s">${fmt(f.bytes)}</span></div>`,
      )
      .join("") +
    (d.loose_files
      ? `<div class="item"><span class="p muted" style="direction:ltr">${tr("space.files_directly", { n: d.loose_files })}</span>` +
        `<span class="s">${fmt(d.loose_bytes)}</span></div>`
      : "") +
    `</div>`;
  $("#folderList")
    .querySelectorAll(".item.click")
    .forEach(i => (i.onclick = () => openFolder(i.dataset.p)));
  lastFolders = d;
  drawTreemap(d);
  $("#emptyInfo").textContent = "";
  $("#emptyPlan").classList.add("hidden");
  $("#emptyList").innerHTML = "";
  await Promise.all([loadLarge(), loadOld(), loadJunk()]);
}
$("#crumbs").onclick = e => e.target.dataset.p !== undefined && openFolder(e.target.dataset.p);
const openFolder = p =>
  guard(async () => {
    state.dirty = false;
    await loadFolder(p);
    if (p !== state.curFolder) return;
    setHash("space" + (p ? "/" + encodeURI(p) : ""));
    $("#crumbs b").focus();
  });
function squarify(items, x, y, w, h) {
  const out = [],
    total = items.reduce((a, i) => a + i.v, 0) || 1;
  let rest = items.map(i => ({ ...i, a: (i.v / total) * w * h }));
  const worst = (row, side, sum) => {
    const mx = Math.max(...row.map(r => r.a)),
      mn = Math.min(...row.map(r => r.a));
    return Math.max((side * side * mx) / (sum * sum), (sum * sum) / (side * side * mn));
  };
  while (rest.length) {
    const side = Math.min(w, h);
    const row = [rest[0]];
    let sum = rest[0].a,
      i = 1;
    for (; i < rest.length; i++) {
      const s2 = sum + rest[i].a;
      if (worst([...row, rest[i]], side, s2) > worst(row, side, sum)) break;
      row.push(rest[i]);
      sum = s2;
    }
    rest = rest.slice(i);
    if (w >= h) {
      const cw = sum / h;
      let cy = y;
      row.forEach(r => {
        out.push({ ...r, x, y: cy, w: cw, h: r.a / cw });
        cy += r.a / cw;
      });
      x += cw;
      w -= cw;
    } else {
      const ch = sum / w;
      let cx = x;
      row.forEach(r => {
        out.push({ ...r, x: cx, y, w: r.a / ch, h: ch });
        cx += r.a / ch;
      });
      y += ch;
      h -= ch;
    }
  }
  return out;
}
function drawTreemap(d) {
  let items = d.folders.filter(f => f.bytes > 0).map(f => ({ v: f.bytes, name: f.name, path: f.path, count: f.count }));
  $("#mapPanel").classList.toggle("hidden", items.length + (d.loose_bytes > 0) === 1);
  const el = $("#treemap"),
    W = el.clientWidth || 1000,
    H = el.clientHeight || 320;
  if (items.length > 40) {
    const rest = items.slice(40);
    items = items.slice(0, 40);
    items.push({ v: rest.reduce((a, f) => a + f.v, 0), name: tr("space.more_folders", { n: rest.length }) });
  }
  if (d.loose_bytes > 0) items.push({ v: d.loose_bytes, name: tr("space.files", { n: d.loose_files }) });
  items.sort((a, b) => b.v - a.v);
  const top = items.length ? items[0].v : 1;
  el.innerHTML = items.length
    ? squarify(items, 0, 0, W, H)
        .map(
          r =>
            `<div class="${r.w < 70 || r.h < 38 ? "tiny" : ""}" style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px;${r.path ? `--heat:${Math.round(12 + (34 * r.v) / top)}%` : ""}" ${r.path ? `data-p="${esc(r.path)}" role="button" tabindex="0"` : ""} ${r.w < 70 || r.h < 38 ? `data-tip="${esc(r.name)} · ${fmt(r.v)}"` : ""}>` +
            `<b data-cut="${esc(r.name)}">${esc(r.name)}</b>${fmt(r.v)}</div>`,
        )
        .join("")
    : `<p class="muted" style="padding:12px">${tr("space.folder_empty")}</p>`;
  el.querySelectorAll("div[data-p]").forEach(t => (t.onclick = () => openFolder(t.dataset.p)));
}
let lastFolders = null;
let tmT;
window.addEventListener("resize", () => {
  clearTimeout(tmT);
  tmT = setTimeout(() => lastFolders && document.querySelector("#space.on") && drawTreemap(lastFolders), 300);
});
let emptyIn = "";
async function loadEmpty() {
  const p = state.curFolder,
    d = await finished(await api("/api/empty?path=" + encodeURIComponent(p)));
  if (p !== state.curFolder) return;
  emptyIn = p;
  $("#emptyPlan").classList.toggle("hidden", !d.count);
  $("#emptyPlan").textContent = tr("space.create_plan_remove_folders", { n: d.count });
  $("#emptyInfo").textContent = [
    tr("space.empty_folders_2", { n: d.count }) + inFolder(),
    d.count > d.folders.length && tr("space.first_shown", { n: d.folders.length }),
  ]
    .filter(Boolean)
    .join(" · ");
  $("#emptyList").innerHTML = d.folders.length
    ? `<div class="list">` +
      d.folders.map(p => `<div class="item"><span class="p"><bdi>${esc(p)}</bdi></span></div>`).join("") +
      `</div>`
    : "";
}
act($("#emptyFind"), async () => {
  $("#emptyInfo").textContent = tr("common.searching");
  try {
    await loadEmpty();
  } catch (e) {
    $("#emptyInfo").textContent = "";
    throw e;
  }
});
act($("#emptyPlan"), async () => planMade(await makePlan("/api/plans/empty-dirs", { scope: emptyIn })));
$("#largeKind").onchange = () => guard(loadLarge);
async function loadLarge() {
  const q = () => `/api/large?limit=100&path=${encodeURIComponent(state.curFolder)}&kind=${$("#largeKind").value}`,
    asked = q(),
    rows = await api(asked);
  if (asked !== q()) return;
  $("#largeList").innerHTML = fileList(rows, false, false);
  countTicks("#largeList");
}
$("#oldYears").onchange = () => guard(loadOld);
async function loadOld() {
  const q = () => `/api/old?years=${$("#oldYears").value}&path=${encodeURIComponent(state.curFolder)}`,
    asked = q(),
    d = await api(asked);
  if (asked !== q()) return;
  $("#oldInfo").textContent = [
    tr("common.files_2", { n: d.count }) + inFolder(),
    fmt(d.bytes),
    d.count > d.files.length && tr("space.largest_shown", { n: d.files.length }),
  ]
    .filter(Boolean)
    .join(" · ");
  $("#oldList").innerHTML = fileList(d.files, true, false);
  countTicks("#oldList");
}
function fileList(rows, showDate, ticked) {
  if (!rows.length) return `<p class="muted">${tr("space.no_such_files")}</p>`;
  return (
    `<div class="list"><label class="item pick all"><input type="checkbox" data-all ${ticked ? "checked" : ""}>` +
    `<span class="muted">${tr("space.select_all_shown")}</span></label>` +
    rows
      .map(
        f =>
          `<label class="item pick">` +
          `<input type="checkbox" value="${esc(f.path)}" data-size="${f.size}" ${ticked ? "checked" : ""} aria-label="${esc(f.path)}">` +
          `<span class="two" data-cut="${esc(f.path)}"><b>${esc(splitPath(f.path)[1])}` +
          `</b> <span>${esc(splitPath(f.path)[0])}</span>` +
          `</span>${eye(f.path)}${showDate ? `<span class="s">${day(f.mtime)}</span>` : ""}<span class="s">${fmt(f.size)}</span>` +
          `</label>`,
      )
      .join("") +
    `</div>`
  );
}
const PICKS = { "#junkList": "#junkPlan", "#largeList": "#largePlan", "#oldList": "#oldPlan" };
function countTicks(sel) {
  const boxes = [...document.querySelectorAll(`${sel} input:not([data-all])`)],
    on = boxes.filter(b => b.checked),
    b = $(PICKS[sel]);
  const n = on.length,
    bytes = on.reduce((a, i) => a + +i.dataset.size, 0);
  const more = sel === "#junkList" && n ? junkAll - boxes.length : 0;
  b.textContent = !n
    ? tr("space.create_plan_remove_files")
    : tr("space.create_plan_remove_files_2", { n: n + more }) + (more ? "" : ` (${fmt(bytes)})`);
  const all = $(`${sel} [data-all]`);
  if (all) {
    all.checked = n === boxes.length;
    all.indeterminate = n > 0 && n < boxes.length;
  }
}
for (const sel in PICKS)
  $(sel).addEventListener("change", e => {
    if ("all" in e.target.dataset)
      document.querySelectorAll(`${sel} input:not([data-all])`).forEach(i => (i.checked = e.target.checked));
    countTicks(sel);
  });
for (const [btn, list, title] of [
  ["#junkPlan", "#junkList", tr("space.junk_files_2")],
  ["#largePlan", "#largeList", tr("space.large_files")],
  ["#oldPlan", "#oldList", tr("space.old_files")],
])
  act($(btn), async () => {
    const paths = ticked(list);
    if (!paths.length) throw new Error(tr("space.select_least_one_file"));
    const rest = list === "#junkList" && junkAll > document.querySelectorAll("#junkList input:not([data-all])").length;
    const except = rest ? [...document.querySelectorAll("#junkList input:not([data-all]):not(:checked)")].map(i => i.value) : [];
    planMade(
      await makePlan("/api/plans/quarantine", {
        paths,
        title: `${title}: ${tr("common.files_2", { n: rest ? junkAll - except.length : paths.length })}`,
        ...(rest ? { junk: junkFolder, except } : {}),
      }),
    );
  });
