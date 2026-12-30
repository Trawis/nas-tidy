import { $, api, brk, day, esc, fmt, loaders, saved, splitPath } from "./base.js";
import { tr } from "./i18n.js";
import { act, asBefore, ask, focusKey, glide, guard, need, restoreFocus, sentence, toast, typing } from "./ui.js";
import { startJob } from "./shell.js";
import { withBrowse } from "./folders.js";
import { eye } from "./preview.js";
import { makePlan, planMade } from "./plans.js";

let md = { rows: [], sources: [] },
  mdShown = 200,
  mdAsked = 0,
  mdLeft = null;
const mdOnline = () =>
  md.sources.find(s => s.id === md.source && (!md.kind || s.kinds.includes(md.kind === "movie" ? "movie" : "show")));
let mdFilled = false;
const mdScopes = () => [...document.querySelectorAll("#mdScopes input")].map(i => i.value.trim()).filter(Boolean);
function mdFolder(value) {
  const row = document.createElement("div");
  row.className = "row more";
  row.innerHTML = `<input class="folder" aria-label="${tr("movies.another_folder")}"><button type="button" class="icon" aria-label="${tr("movies.remove_folder")}">✕</button>`;
  $("#mdAdd").before(row);
  const input = row.querySelector("input");
  input.value = value;
  withBrowse(input);
  row.querySelector(".icon").onclick = () => {
    row.remove();
    $("#mdAdd").focus();
  };
  return input;
}
$("#mdAdd").onclick = () => mdFolder("").focus();
const SURE = {
  High: tr("common.high"),
  Medium: tr("common.medium"),
  Low: tr("common.low"),
  Picked: tr("movies.picked"),
  Changed: tr("movies.changed"),
};
const mdAbout = s =>
  [
    s.kinds.length < 2 && tr("movies.tv_shows_only"),
    s.download ? tr("movies.works_offline") : s.needs_key ? tr("movies.needs_api_key") : tr("movies.no_key_needed"),
  ]
    .filter(Boolean)
    .join(", ");
function mdSetup() {
  const s = md.sources.find(s => s.id === $("#mdSource").value) || {};
  $("#mdKeyBox").classList.toggle("hidden", !s.needs_key);
  $("#mdKey").placeholder = s.has_key ? tr("common.saved") : "";
  $("#mdKeyUrl").href = s.key_url || "#";
  $("#mdSends").classList.toggle("hidden", !s.id || !!s.download);
  $("#mdData").classList.toggle("hidden", !s.download);
  $("#mdDataText").textContent = s.data
    ? tr("movies.title_list_uses", { date: day(s.data.date), size: fmt(s.data.size) })
    : s.download || "";
  $("#mdDataGet").textContent = s.data ? tr("movies.update") : tr("common.download");
  $("#mdDataRemove").classList.toggle("hidden", !s.data);
  $("#mdCredit").textContent = s.credit || "";
  $("#mdLogo").classList.toggle("hidden", s.id !== "tmdb");
}
loaders.media = async () => {
  const n = ++mdAsked,
    d = await api("/api/media");
  for (const id of mdOpen.keys()) d.rows.some(x => x.id === id) ? await mdLoadFiles(id) : mdOpen.delete(id);
  if (n !== mdAsked || typing($("#mdTable"))) return;
  if (d.kind && d.list !== md.list) document.querySelector(`[name=mdKind][value=${d.kind}]`).checked = true;
  md = d;
  if (!$("#mdSource").options.length) {
    $("#mdSource").innerHTML =
      `<option value="">${tr("movies.none_use_file_names")}</option>` +
      md.sources.map(s => `<option value="${esc(s.id)}">${esc(s.name)} (${mdAbout(s)})</option>`).join("");
    $("#mdSource").value = md.source;
    $("#mdId").value = md.id;
    $("#mdStyle").value = md.id_style;
    $("#mdKeep").checked = md.keep_names;
  }
  $("#mdIdBadge").textContent = { tvdb: "TheTVDB ID", tmdb: "TMDB ID", imdb: "IMDb ID" }[md.id] || "";
  $("#mdIdBadge").classList.toggle("hidden", !md.id);
  mdNames();
  const on = md.sources.find(s => s.id === md.source);
  $("#mdBadge").textContent = on ? on.name : tr("common.off");
  $("#mdBadge").className = "badge " + (on ? "ok" : "");
  mdSetup();
  const [first, ...more] = md.scopes;
  if (first && !mdFilled && [undefined, first].includes(mdScopes()[0])) {
    $("#mdScope").value = first;
    more.forEach(mdFolder);
  }
  mdFilled = true;
  const fk = focusKey($("#mdTable"));
  mdDraw();
  restoreFocus($("#mdTable"), fk);
};
function mdNames() {
  $("#mdStyleBox").classList.toggle("hidden", !$("#mdId").value);
}
const mdRow = x => {
  const found = x.matches.map(m => ({ id: m[0], title: m[1], original: m[2], year: m[3], link: m[4] })),
    chosen = found.find(m => m.id === x.match_id),
    name = m =>
      (m.original || m.title) + (m.original && m.original !== m.title ? ` / ${m.title}` : "") + (m.year ? ` (${m.year})` : "");
  const level = { High: "hi", Picked: "hi", Low: "lo" }[x.confidence] || "";
  return (
    `<tr data-id="${x.id}" class="${x.use ? "" : "off"}">` +
    `<td><input type="checkbox" data-k="use" aria-label="${esc(x.folder)}" ${x.use ? "checked" : ""}></td>` +
    `<td class="f"><b>${brk(splitPath(x.example)[1])}</b> ${eye(x.example)}<div class="muted small">${brk(splitPath(x.example)[0])}</div>` +
    `<div class="muted small">${[tr("common.files_2", { n: x.count }), x.places > 1 && tr("movies.folders", { n: x.places })].filter(Boolean).join(" · ")}` +
    `${x.kind !== "movie" ? ` · ${tr("movies.season", { numbers: x.seasons.join(", ") })} <button data-act="files" aria-expanded="${mdOpen.has(x.id)}">${tr("movies.episodes")}</button>` : ""}</div>${mdMissing(x)}</td>` +
    `<td class="mdname" data-l="${tr("movies.title")}"><input type="text" data-k="title" aria-label="${tr("movies.title")}" value="${esc(x.new_title || x.title)}">` +
    `<div class="muted small">→ ${brk(`${$("#mdTarget").value.trim() || x.into}/${x.folder}`)}</div>${x.reason && !mdWide() ? `<div class="warn small">${esc(sentence(x.reason))}</div>` : ""}</td>` +
    `<td data-l="${tr("common.year")}"><input type="text" data-k="year" class="year" aria-label="${tr("common.year")}" inputmode="numeric" maxlength="4" value="${esc((x.new_title ? x.new_year : x.year) || "")}"></td>` +
    (mdWide()
      ? `<td ${found.length ? `data-l="${tr("movies.match")}"` : ""}>${
          found.length
            ? `<select data-k="match" aria-label="${tr("movies.match")}"><option value="">${tr("movies.use_name_files")}</option>` +
              found.map(m => `<option value="${esc(m.id)}" ${m === chosen ? "selected" : ""}>${esc(name(m))}</option>`).join("") +
              `</select>`
            : ""
        }${mdOnline() ? ` <button data-act="search">${tr("movies.search")}</button>` : ""}` +
        `${chosen && chosen.link.startsWith("https://") ? ` <a href="${esc(chosen.link)}" target="_blank" rel="noopener noreferrer">${tr("movies.open_page")}</a>` : ""}</td>` +
        `<td class="conf ${level}">${esc(SURE[x.confidence] || "")}${x.reason ? `<div class="muted small">${esc(sentence(x.reason))}</div>` : ""}</td>`
      : "") +
    `</tr>` +
    (mdOpen.has(x.id) ? mdFiles(x.id) : "")
  );
};
const mdWide = () => mdOnline() || md.rows.some(x => x.confidence),
  mdOpen = new Map();
const mdFiles = id =>
  `<tr class="files"><td></td><td colspan="5"><table aria-label="${tr("movies.episodes")}"><tr><th>${tr("common.file")}</th><th>${tr("movies.season_2")}</th><th>${tr("movies.episode")}</th><th>${tr("common.new_name")}</th></tr>` +
  mdOpen
    .get(id)
    .map(
      (f, i) =>
        `<tr data-id="${esc(f.path)}" data-show="${id}" data-i="${i}"><td class="f">${brk(splitPath(f.path)[1])} ${eye(f.path)}<div class="muted small">${brk(splitPath(f.path)[0])}</div></td>` +
        `<td data-l="Season"><input type="text" class="num" data-k="s" inputmode="numeric" aria-label="${tr("movies.season_2")}" value="${esc(f.s)}"></td>` +
        `<td data-l="Episode"><input type="text" class="num" data-k="e" aria-label="${tr("movies.episode_like_5_5")}" value="${esc(f.e)}"></td><td class="f">${brk(f.to)}</td></tr>`,
    )
    .join("") +
  `</table></td></tr>`;
const mdMissing = x =>
  x.missing.length
    ? `<div class="warn small">${mdOpen.has(x.id) || x.missing.length < 5 ? tr("movies.missing", { episodes: x.missing.join(", ") }) : tr("movies.missing_more", { episodes: x.missing.slice(0, 4).join(", "), n: x.missing.length - 4 })}</div>`
    : "";
const mdLoadFiles = async id => mdOpen.set(id, (await api(`/api/media/${id}/files`)).files);
function mdListed() {
  const only = $("#mdFilter").value;
  return md.rows.filter(x =>
    only === "missing" ? x.missing.length : !only || !["High", "Picked", "Changed"].includes(x.confidence),
  );
}
function mdDraw() {
  const list = mdListed(),
    wide = mdWide();
  const n = md.rows.filter(x => x.use).length,
    looked = md.rows.some(x => x.confidence),
    online = mdOnline();
  const other = md.kind && document.querySelector("[name=mdKind]:checked").value !== md.kind;
  $("#mdResults").classList.toggle("hidden", other || (!md.rows.length && !mdLeft));
  $("#mdInfo").textContent = [
    tr("movies.titles_2", { n: md.rows.length }),
    tr("common.files_2", { n: md.rows.reduce((a, x) => a + x.count, 0) }),
    md.scopes.join(", "),
  ].join(" · ");
  $("#mdStale").classList.toggle("hidden", !md.stale);
  $("#mdFilterBox").classList.toggle("hidden", !wide);
  $("#mdLeft").innerHTML =
    mdLeft && mdLeft.left
      ? `<details class="notes"><summary>${tr("common.files_left_out", { n: mdLeft.left })}</summary>${mdLeft.left_why.map(t => `<div><b>${esc(t)}</b></div>`).join("")}${mdLeft.left_examples.map(t => `<div>${esc(t)}</div>`).join("")}</details>${mdLeft.hint ? `<p class="muted small">${esc(mdLeft.hint)}</p>` : ""}`
      : "";
  $("#mdLookup").textContent = online ? tr("movies.look_up_titles_2", { n }) : tr("movies.look_up_titles_3");
  $("#mdLookup").classList.toggle("primary", !!online && !looked);
  $("#mdPlan").classList.toggle("primary", !online || looked);
  $("#mdPlan").textContent = tr("movies.create_plan_titles", { n });
  $("#mdRead").classList.toggle("primary", $("#mdResults").classList.contains("hidden"));
  $("#mdSure").classList.toggle("hidden", !looked);
  $("#mdTable").innerHTML = md.rows.length
    ? `<table class="ai" aria-label="${tr("movies.titles")}"><tr><th><span class="sr-only">${tr("movies.use")}</span></th><th>${tr("common.files")}</th><th>${tr("movies.title")}</th><th>${tr("common.year")}</th>` +
      `${wide ? `<th>${tr("movies.match")}</th><th>${tr("common.confidence")}</th>` : ""}</tr>${list.slice(0, mdShown).map(mdRow).join("")}</table>` +
      (list.length > mdShown ? `<div class="row center"><button id="mdMore">${tr("common.show_more")}</button></div>` : "")
    : "";
}
let mdLoading;
const mdReload = () => (mdLoading = loaders.media());
const mdChange = (method, path, body, fields = []) =>
  guard(() =>
    api(path, { method, body, save: true }).then(mdReload, e => {
      fields.forEach(asBefore);
      if (!e.offline) mdReload().catch(() => {});
      throw e;
    }),
  );
const mdUse = (ids, use, fields) => mdChange("PATCH", "/api/media", { list: md.list, ids, use }, fields);
const idsOf = rows => rows.map(x => x.id);
$("#mdFilter").onchange = $("#mdTarget").onchange = mdDraw;
document.querySelectorAll("[name=mdKind]").forEach(x => (x.onchange = mdDraw));
const mdSave = body => api("/api/media/settings", { method: "PUT", body: { source: md.source, ...body } });
$("#mdSource").onchange = () =>
  guard(async () => {
    const s = md.sources.find(s => s.id === $("#mdSource").value);
    if (s && s.needs_key && !s.has_key) return (mdSetup(), mdNames(), $("#mdKey").focus());
    await mdSave({ source: $("#mdSource").value });
    await loaders.media();
  });
act($("#mdSave"), async () => {
  await mdSave({ source: $("#mdSource").value, key: $("#mdKey").value });
  $("#mdKey").value = "";
  toast(tr("movies.key_saved"));
  await loaders.media();
});
$("#mdId").onchange =
  $("#mdStyle").onchange =
  $("#mdKeep").onchange =
    () =>
      guard(async () => {
        await mdSave({ id: $("#mdId").value, id_style: $("#mdStyle").value, keep_names: $("#mdKeep").checked });
        if (md.rows.some(x => x.match_id) && $("#mdId").value && $("#mdId").value !== md.id)
          toast(tr("movies.look_up_titles_again"));
        mdOpen.clear();
        await loaders.media();
      });
act($("#mdDataGet"), () => startJob("/api/media/data"));
$("#mdDataRemove").onclick = () => mdChange("DELETE", "/api/media/data");
act($("#mdRead"), async () => {
  if (
    md.rows.some(x => ["Picked", "Changed"].includes(x.confidence)) &&
    !(await ask(tr("movies.find_titles_again_changes"), tr("movies.find_titles")))
  )
    return;
  mdOpen.clear();
  if (!mdScopes().length) need("#mdScope", tr("movies.enter_folder_movies_shows"));
  mdLeft = await makePlan("/api/media/read", {
    scopes: mdScopes(),
    kind: document.querySelector("[name=mdKind]:checked").value,
  });
  mdShown = 200;
  await loaders.media();
  if (!md.rows.length)
    throw new Error(
      { movie: tr("movies.no_movies_found"), show: tr("movies.no_shows_found"), anime: tr("movies.no_anime_found") }[
        document.querySelector("[name=mdKind]:checked").value
      ] +
        " · " +
        (mdLeft.hint || tr("movies.check_folder")),
    );
  glide($("#mdResults"));
});
$("#mdLookup").onclick = () => {
  if (mdOnline()) return startJob("/api/media/lookup", { list: md.list });
  $("#mdSetup").open = true;
  $("#mdSource").focus();
  toast(tr("movies.choose_where_look_up"));
};
$("#mdSure").onclick = () =>
  guard(async () => {
    const sure = md.rows.filter(x => ["High", "Picked"].includes(x.confidence));
    await api("/api/media", {
      method: "PATCH",
      body: { list: md.list, ids: idsOf(md.rows.filter(x => !sure.includes(x))), use: false },
    });
    await mdUse(idsOf(sure), true);
  });
$("#mdAll").onclick = () => mdUse(idsOf(mdListed()), true);
$("#mdNone").onclick = () => mdUse(idsOf(mdListed()), false);
act($("#mdPlan"), async () => {
  await saved();
  await mdLoading?.catch(() => {});
  const now = await api("/api/media");
  if (now.list !== md.list || JSON.stringify(now.rows) !== JSON.stringify(md.rows)) {
    await mdReload();
    throw new Error(tr("movies.list_changed_another_window"));
  }
  planMade(await makePlan("/api/media/plan", { list: md.list, target: $("#mdTarget").value.trim() }));
});
$("#mdTable").onchange = e => {
  const row = e.target.closest("tr"),
    k = e.target.dataset.k,
    id = +row.dataset.id;
  if (row.dataset.show) {
    const f = mdOpen.get(+row.dataset.show)[row.dataset.i],
      v = n => row.querySelector(`[data-k=${n}]`).value;
    e.target.dataset.sent = e.target.value;
    return mdChange("PATCH", "/api/media", { list: md.list, ids: [+row.dataset.show], path: f.path, s: v("s"), e: v("e") }, [
      e.target,
    ]);
  }
  if (k === "use") {
    const boxes = [e.target, ...(e.target.also || [])];
    return mdUse(
      boxes.map(x => +x.closest("tr").dataset.id),
      e.target.checked,
      boxes,
    );
  }
  if (k === "match") return mdChange("POST", "/api/media/choose", { list: md.list, id, match: e.target.value }, [e.target]);
  const val = n => row.querySelector(`[data-k=${n}]`).value;
  if (e.target.type === "text") e.target.dataset.sent = e.target.value;
  if (k) mdChange("PATCH", "/api/media", { list: md.list, ids: [id], [k]: val(k) }, [e.target]);
};
$("#mdTable").onclick = e => {
  if (e.target.id === "mdMore") {
    mdShown += 200;
    return mdDraw();
  }
  if (e.target.dataset.act === "files")
    return guard(async () => {
      const id = +e.target.closest("tr").dataset.id;
      if (!mdOpen.delete(id)) await mdLoadFiles(id);
      mdDraw();
      $(`#mdTable tr[data-id="${id}"] [data-act=files]`).focus();
    });
  if (e.target.dataset.act !== "search") return;
  const row = e.target.closest("tr"),
    val = n => row.querySelector(`[data-k=${n}]`).value;
  mdChange("POST", "/api/media/search", { list: md.list, id: +row.dataset.id, text: `${val("title")} ${val("year")}` });
};
