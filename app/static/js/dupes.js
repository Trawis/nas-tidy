import { $, api, brk, day, esc, fileCell, fmt, loaders, splitPath, state } from "./base.js";
import { tr } from "./i18n.js";
import { act, guard, more, qName, ticked, toast } from "./ui.js";
import { startJob } from "./shell.js";
import { askPreview, eye, thumbUrl } from "./preview.js";
import { makePlan, planMade } from "./plans.js";
import { pickFolder } from "./folders.js";

let dupAsked = 0;
const homeOf = p => (p.startsWith("homes/") && p.split("/").length > 2 ? p.split("/")[1] : "");
const dupStay = (g, keep) => {
  const mine = homeOf(keep),
    out = [];
  if (mine)
    g.files.forEach(f => {
      const h = homeOf(f.path);
      if (h && h !== mine && !out.some(p => homeOf(p) === h)) out.push(f.path);
    });
  return out;
};
let dupKeep = {};
let dupSearch = null,
  dupIn = [];
$("#dupFind").onclick = () => {
  dupKeep = {};
  startJob("/api/dupes/find", nextSearch());
};
const nextSearch = () => ({ min_size: +$("#dupMin").value, folders: dupIn });
const searchChanged = () => JSON.stringify(nextSearch()) !== JSON.stringify(dupSearch);
$("#dupMin").onchange = () => searchChanged() && $("#dupFind").classList.add("primary");
const foldersText = list =>
  !list.length ? tr("common.all_folders") : list.length === 1 ? list[0] : tr("duplicates.folders", { n: list.length });
const drawIn = () => ($("#dupIn").textContent = foldersText(dupIn));
let dupPrefer = { prefer: "", prefer_in: [] };
function drawPrefer() {
  $("#dupRule").value = dupPrefer.prefer;
  $("#dupRuleIn").classList.toggle("hidden", dupPrefer.prefer !== "folder");
  $("#dupRuleIn").textContent = foldersText(dupPrefer.prefer_in);
}
async function savePrefer(prefer, prefer_in) {
  try {
    await api("/api/dupes/prefer", { method: "PUT", body: { prefer, prefer_in } });
    dupKeep = {};
    await loadDupes(false);
  } finally {
    drawPrefer();
  }
}
const pickPrefer = async () => {
  const chosen = await pickFolder("", dupPrefer.prefer_in, tr("folders.choose"));
  chosen?.length ? await savePrefer("folder", chosen) : drawPrefer();
};
$("#dupRule").onchange = e =>
  guard(() => (e.target.value === "folder" ? pickPrefer() : savePrefer(e.target.value, dupPrefer.prefer_in)));
$("#dupRuleIn").onclick = () => guard(pickPrefer);
$("#dupIn").onclick = async () => {
  const chosen = await pickFolder("", dupIn);
  $("#dupIn").focus();
  if (!chosen) return;
  dupIn = chosen;
  drawIn();
  if (searchChanged()) $("#dupFind").classList.add("primary");
};
$("#dupKind").onchange = () => guard(loaders.dupes);
$("#dupMore").onclick = more("#dupList", loadDupes);
const similarView = () => ["like", "film"].includes($("#dupes").dataset.view),
  films = () => $("#dupes").dataset.view === "film";
loaders.dupes = () => (similarView() ? loadSimilar(false) : loadDupes(false));
document.querySelectorAll("#dupes .seg button").forEach(
  b =>
    (b.onclick = () => {
      $("#dupes").dataset.view = b.dataset.view;
      document.querySelectorAll("#dupes .seg button").forEach(x => x.setAttribute("aria-pressed", x === b));
      guard(loaders.dupes);
    }),
);
let dupShown = "";
async function loadDupes(append) {
  const kind = $("#dupKind").value;
  if (JSON.stringify(dupFilter()) !== dupShown) append = false;
  const offset = append ? $("#dupList").children.length : 0,
    asked = ++dupAsked;
  const [d, st] = await Promise.all([
    api(`/api/dupes?limit=50&offset=${offset}&kind=${encodeURIComponent(kind)}`),
    api("/api/status"),
  ]);
  if (asked !== dupAsked) return;
  if (append && JSON.stringify(d.search) !== JSON.stringify(dupSearch)) return loadDupes(false);
  if (!dupSearch) {
    $("#dupMin").value = d.search.min_size;
    dupIn = d.search.folders;
    drawIn();
  }
  dupSearch = d.search;
  dupPrefer = { prefer: d.prefer, prefer_in: d.prefer_in };
  drawPrefer();
  dupShown = JSON.stringify(dupFilter());
  const busy = st.job.running && st.job.name === "duplicates";
  $("#dupes").classList.toggle("noscan", !st.last_scan);
  $("#dupFind").classList.toggle("hidden", !st.last_scan);
  $("#dupOld").classList.toggle("hidden", busy || !st.hashed || !st.dupes_old);
  dupTotals(d);
  if (st.dupes_stopped && !d.groups_total) $("#dupSummary").textContent = "";
  if (busy) $("#dupSummary").textContent = tr("common.searching");
  else if (!st.hashed) $("#dupSummary").textContent = "";
  $("#dupNote").textContent = busy
    ? ""
    : st.hashed
      ? st.dupes_note
      : st.last_scan
        ? tr("duplicates.compare_content_files_find")
        : "";
  $("#dupFind").classList.toggle("primary", !st.hashed || st.dupes_old || st.dupes_stopped || searchChanged());
  $("#dupFind").textContent =
    busy || !st.hashed
      ? tr("common.find_duplicates")
      : st.dupes_stopped
        ? tr("duplicates.go_search")
        : tr("duplicates.search_again");
  ["#dupFilter", "#dupPrefer"].forEach(x => $(x).classList.toggle("hidden", !st.hashed));
  if (!st.hashed) $("#dupRuleIn").classList.add("hidden");
  if (!append) $("#dupList").innerHTML = "";
  for (const g of d.groups) {
    const keep = g.files.some(f => f.path === dupKeep[g.hash]) ? dupKeep[g.hash] : g.keep;
    const el = document.createElement("div"),
      stay = dupStay(g, keep);
    el.className = "group";
    el.innerHTML =
      `<div class="gh"><label class="check">` +
      `<input type="checkbox" data-set ${g.skip ? "" : "checked"}> ${tr("duplicates.copies_each", { n: g.count, size: fmt(g.size) })}` +
      `</label><span class="grow"></span><span class="muted">${g.wasted ? tr("duplicates.frees", { size: fmt(g.wasted) }) : tr("duplicates.protected")}</span></div>` +
      [...g.files]
        .sort((a, b) => (b.path === keep) - (a.path === keep))
        .map(
          (f, i) =>
            `<label class="copy ${i < 20 ? "" : "more hidden"} ${f.path === keep ? "keep" : stay.includes(f.path) ? "stay" : ""}">` +
            `<input type="radio" name="k_${esc(g.hash)}" value="${esc(f.path)}" ${f.path === keep ? "checked" : ""} aria-label="${tr("duplicates.keep", { file: esc(f.path) })}">${fileCell(f.path)}` +
            `<span class="tag keep">${tr("duplicates.keep_2")}</span><span class="tag stays">${tr("duplicates.stays")}</span><span class="tag go">→ <span class="qname">${esc(qName)}</span></span>` +
            `<span class="s">${day(f.mtime)}</span>${eye(f.path)}</label>`,
        )
        .join("");
    if (g.files.length > 20) {
      const b = document.createElement("button");
      b.textContent = tr("duplicates.show_all", { n: g.files.length });
      b.className = "showall";
      b.onclick = () => {
        el.querySelectorAll(".more").forEach(x => x.classList.remove("hidden"));
        b.remove();
      };
      el.append(b);
    }
    el.classList.toggle("skip", g.skip);
    el.addEventListener("change", e => {
      if ("set" in e.target.dataset) {
        const skip = off => {
          g.skip = off;
          el.classList.toggle("skip", off);
          e.target.checked = !off;
        };
        skip(!e.target.checked);
        return guard(async () => {
          try {
            dupTotals(
              await api("/api/dupes/skip", { method: "POST", save: true, body: { hash: g.hash, skip: g.skip, ...dupFilter() } }),
            );
          } catch (e) {
            skip(!g.skip);
            throw e;
          }
        });
      }
      dupKeep[g.hash] = e.target.value;
      const stay = dupStay(g, e.target.value);
      el.querySelectorAll("label.copy").forEach(l => {
        l.classList.toggle("keep", l.querySelector("input").checked);
        l.classList.toggle("stay", stay.includes(l.querySelector("input").value));
      });
    });
    $("#dupList").appendChild(el);
  }
  $("#dupMore").classList.toggle("hidden", offset + 50 >= d.groups_total);
}
const dupFilter = () => ({ kind: $("#dupKind").value, ...dupSearch, ...dupPrefer });
function dupTotals(d) {
  $("#dupSummary").textContent = d.groups_total
    ? tr("duplicates.sets_duplicates", { n: d.groups_total }) +
      " · " +
      (d.chosen
        ? tr("duplicates.removing_copies_frees", { size: fmt(d.wasted_total) })
        : tr("duplicates.nothing_selected_removal"))
    : $("#dupKind").value || dupSearch.folders.length || dupSearch.min_size > 1
      ? tr("duplicates.no_duplicates_type_size")
      : tr("duplicates.no_duplicates_found");
  $("#dupPlanAuto").textContent = d.chosen ? tr("duplicates.create_plan_sets", { n: d.chosen }) : tr("common.create_plan");
  $("#dupPlanAuto").classList.toggle("hidden", !d.chosen);
  dupChosen = d.chosen;
}
let dupChosen = 0;
act($("#dupPlanAuto"), async () => {
  if (JSON.stringify(dupFilter()) !== dupShown) await loadDupes(false);
  if (!dupChosen) throw new Error(tr("duplicates.select_least_one_set"));
  planMade(await makePlan("/api/plans/dupes-auto", { ...dupFilter(), keep: Object.values(dupKeep) }));
});
let simAsked = 0;
const clock = s => {
  const t = Math.round(s),
    two = n => String(n).padStart(2, "0");
  return (t >= 3600 ? `${Math.floor(t / 3600)}:${two(Math.floor(t / 60) % 60)}` : Math.floor(t / 60)) + ":" + two(t % 60);
};
$("#simFind").onclick = () => startJob("/api/similar/find?kind=" + (films() ? "video" : "image"));
$("#simInstall").onclick = () => startJob("/api/ffmpeg/install");
$("#simMore").onclick = more("#simList", loadSimilar);
$("#simOn").onclick = () =>
  guard(async () => {
    if (!(await askPreview())) return;
    await loadSimilar(false);
    $("#simList [data-best]")?.focus();
  });
async function loadSimilar(append) {
  const list = $("#simList"),
    film = films(),
    limit = Math.max(20, list.children.length + (append ? 20 : 0)),
    asked = ++simAsked;
  const [d, st] = await Promise.all([api(`/api/similar?limit=${limit}&kind=${film ? "video" : "image"}`), api("/api/status")]);
  if (asked !== simAsked) return;
  const was = new Set(ticked("#simList"));
  state.appStatus = st;
  const busy = st.job.running && st.job.name === "similar";
  $("#dupes").classList.toggle("noscan", !st.last_scan);
  $("#simFind").classList.toggle("hidden", !st.last_scan || !d.ready);
  $("#simInstall").classList.toggle("hidden", d.ready || !d.size);
  $("#simInstall").textContent = tr("duplicates.install_ffmpeg", { size: fmt(d.size || 0) });
  $("#simFind").classList.toggle("primary", !d.searched);
  $("#simFind").textContent = d.searched
    ? tr("duplicates.search_again")
    : film
      ? tr("duplicates.find_similar_videos")
      : tr("duplicates.find_similar_photos");
  $("#simOff").classList.toggle("hidden", film || !d.total || st.preview);
  $("#simSummary").textContent = !d.ready
    ? tr("duplicates.needs_ffmpeg")
    : busy
      ? tr("common.searching")
      : d.total
        ? tr(film ? "duplicates.groups_similar_videos" : "duplicates.groups_similar_photos", { n: d.total }) +
          (d.groups.length < d.total ? " · " + tr("duplicates.shown", { n: d.groups.length }) : "")
        : d.searched
          ? tr(film ? "duplicates.no_similar_videos_found" : "duplicates.no_similar_photos_found")
          : "";
  const same = new Map([...list.children].map(el => [el.dataset.is, el]));
  const show = g => {
    const is = JSON.stringify([st.preview, g]);
    if (same.has(is)) return same.get(is);
    const el = document.createElement("div");
    el.className = "group";
    el.dataset.is = is;
    el.innerHTML =
      `<div class="gh">${tr(film ? "duplicates.videos" : "duplicates.photos", { n: g.length })}<span class="warn small"></span><span class="grow"></span><button data-best>${tr("duplicates.select_all_but_best")}</button></div><div class="shots">` +
      g
        .map(
          (f, i) =>
            `<div class="shot"><label><span class="pic">${st.preview && !film ? `<img loading="lazy" alt="" src="${esc(thumbUrl(f.path))}">` : ""}</span>` +
            `<input type="checkbox" value="${esc(f.path)}" data-size="${f.size}" ${was.has(f.path) ? "checked" : ""}> <b>${brk(splitPath(f.path)[1])}</b></label>` +
            `<span class="muted small">${brk(splitPath(f.path)[0])}</span>` +
            `<span class="small">${i ? "" : `<span class="tag keep">${tr("duplicates.best")}</span> `}${film ? clock(f.seconds) + ", " : ""}${f.pixels.replace("x", " × ")}, ${fmt(f.size)}${eye(f.path)}</span></div>`,
        )
        .join("") +
      "</div>";
    el.querySelector("[data-best]").onclick = () => simSelect([el]);
    return el;
  };
  list.replaceChildren(...d.groups.map(show));
  list.querySelectorAll("img").forEach(i => (i.onerror = () => i.remove()));
  $("#simMore").classList.toggle("hidden", list.children.length >= d.total);
  $("#simBest").classList.toggle("hidden", d.groups.length < 2);
  $("#simPlan").classList.toggle("hidden", !d.total);
  simCount();
}
function simSelect(groups) {
  groups.forEach(el => el.querySelectorAll("input").forEach((b, i) => (b.checked = i > 0)));
  simCount();
}
function simCount() {
  const on = [...document.querySelectorAll("#simList input:checked")];
  $("#simPlan").textContent = on.length
    ? tr(films() ? "duplicates.remove_videos" : "duplicates.create_plan_remove_photos_2", {
        n: on.length,
        size: fmt(on.reduce((a, b) => a + +b.dataset.size, 0)),
      })
    : tr("duplicates.create_plan_remove_photos");
  document.querySelectorAll("#simList .group").forEach(el => {
    el.querySelector(".warn").textContent = el.querySelector("input:not(:checked)")
      ? ""
      : tr("duplicates.all_photos_group_selected");
  });
}
$("#simList").addEventListener("change", simCount);
$("#simBest").onclick = () => {
  simSelect([...$("#simList").children]);
  if (!$("#simMore").classList.contains("hidden")) toast(tr("duplicates.only_groups_shown_selected"));
};
act($("#simPlan"), async () => {
  const paths = ticked("#simList");
  if (!paths.length) throw new Error(tr("duplicates.select_least_one_photo"));
  planMade(
    await makePlan("/api/plans/quarantine", {
      paths,
      title: tr(films() ? "duplicates.similar_videos_files" : "duplicates.similar_photos_files", { n: paths.length }),
    }),
  );
});
