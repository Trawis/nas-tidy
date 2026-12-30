import { $, KIND_NAMES, esc, loaders } from "./base.js";
import { tr } from "./i18n.js";
import { act, ask, kindBoxes, need, tickedKinds } from "./ui.js";
import { loadSettings, saveText, settings } from "./store.js";
import { makePlan, planMade } from "./plans.js";

const RULE_KINDS = {
  image: "jpg, png, heic",
  video: "mp4, mov, mkv",
  audio: "mp3, m4a, flac",
  document: "pdf, docx, txt",
  spreadsheet: "xlsx, ods, csv",
  presentation: "pptx, odp",
  archive: "zip, rar, 7z",
  program: "exe, dmg, iso",
  code: "py, js, html",
  other: tr("organize.everything_else"),
};
const BY_DATE = {
  "": tr("organize.none"),
  "/{yyyy}": tr("common.year"),
  "/{yyyy}/{yyyy}-{mm}": tr("organize.year_month"),
  "/{artist}/{album}": tr("organize.artist_album"),
};
const orgRow = (kind, folder = "", ext = "") => {
  const by = Object.keys(BY_DATE).find(d => d && folder.endsWith(d) && folder !== d) || "",
    what = kind ? KIND_NAMES[kind] : tr("organize.extensions");
  return (
    `<div class="rule" ${kind ? `data-kind="${kind}"` : ""}>` +
    (kind
      ? `<span><b>${KIND_NAMES[kind]}</b> <span class="hint">${RULE_KINDS[kind]}</span></span>`
      : `<span class="ext"><input data-k="ext" aria-label="${tr("organize.file_extensions")}" placeholder="${tr("organize.example_heic_raw")}" value="${esc(ext)}">` +
        `<button class="icon" aria-label="${tr("organize.remove_row")}">✕</button></span>`) +
    `<input data-k="to" aria-label="${tr("organize.folder", { what })}" placeholder="${tr("organize.not_moved")}" value="${esc(folder.slice(0, folder.length - by.length))}">` +
    `<select data-k="by" aria-label="${tr("organize.subfolders", { what })}">${Object.entries(BY_DATE)
      .filter(([v]) => !v.includes("artist") || kind === "audio" || !kind)
      .map(([v, t]) => `<option value="${v}" ${v === by ? "selected" : ""}>${t}</option>`)
      .join("")}</select></div>`
  );
};
function orgShow(text) {
  const kinds = {},
    exts = [];
  for (const line of text.split("\n")) {
    const [left, to] = line.split("->").map(x => x.trim());
    if (!to || left.startsWith("#")) continue;
    const names = left
      .toLowerCase()
      .split(",")
      .map(x => x.trim().replace(/^\*\./, "."));
    const ext = names.filter(x => x.startsWith(".")).map(x => x.slice(1));
    if (ext.length) exts.push([ext.join(", "), to]);
    for (const k of names.includes("*") ? Object.keys(RULE_KINDS) : names) if (k in RULE_KINDS) kinds[k] ??= to;
  }
  $("#orgRules").innerHTML =
    Object.keys(RULE_KINDS)
      .map(k => orgRow(k, kinds[k]))
      .join("") + exts.map(([e, to]) => orgRow("", to, e)).join("");
  orgExample();
}
function orgText() {
  const rows = [...document.querySelectorAll("#orgRules .rule")].map(r => {
    const v = k => (r.querySelector(`[data-k=${k}]`)?.value || "").trim(),
      ext = v("ext")
        .split(/[\s,;]+/)
        .map(x => x.replace(/^\*?\./, ""))
        .filter(Boolean)
        .map(x => "." + x);
    return {
      left: r.dataset.kind || ext.join(", "),
      to: v("to").replace(/[\\/]+$/, "") && v("to").replace(/[\\/]+$/, "") + v("by"),
      kind: r.dataset.kind,
    };
  });
  return [...rows.filter(r => !r.kind), ...rows.filter(r => r.kind)]
    .filter(r => r.left && r.to)
    .map(r => `${r.left} -> ${r.to}`)
    .join("\n");
}
function orgExample() {
  const rule = orgText()
      .split("\n")
      .find(x => /(^|, )(image|\.jpg)(,| ->)/i.test(x)),
    to = rule?.split(" -> ")[1],
    base = $("#orgTarget").value.trim() || $("#orgScope").value.trim();
  $("#orgExample").textContent = to
    ? tr("organize.example_photo_may_2023", {
        folder: (to.startsWith("/") ? to.slice(1) : (base ? base + "/" : "") + to)
          .replaceAll("{yyyy}", "2023")
          .replaceAll("{mm}", "05")
          .replaceAll("{dd}", "12"),
      })
    : "";
  const how = $("#orgSub").value,
    into = to && (to.startsWith("/") ? to.slice(1) : (base ? base + "/" : "") + to),
    fixed = into && into.split("/{")[0],
    src = how === "whole" ? "Trip" : "Trip/Beach/photo.jpg",
    dst = {
      leave: tr("organize.not_moved"),
      whole: `${fixed}/Trip`,
      path: `${fixed}/Trip/Beach/photo.jpg`,
      split: `${into}/photo.jpg`.replaceAll("{yyyy}", "2023").replaceAll("{mm}", "05").replaceAll("{dd}", "12"),
    }[how];
  $("#orgSubExample").textContent = to ? tr("organize.example", { src, dst }) : "";
}
$("#organize").addEventListener("input", orgExample);
$("#orgAdd").onclick = () => {
  $("#orgRules").insertAdjacentHTML("beforeend", orgRow(""));
  $("#orgRules .rule:last-child input").focus();
};
$("#orgRules").onclick = e => {
  if (!e.target.closest("button")) return;
  e.target.closest(".rule").remove();
  $("#orgAdd").focus();
};
loaders.organize = async () => {
  await loadSettings();
  if (!$("#orgRules [data-kind]")) orgShow(settings.rules);
};
$("#orgReset").onclick = async () => {
  if (await ask(tr("organize.replace_folders_example"), tr("common.replace"))) orgShow(settings.default_rules);
};
act($("#orgPlan"), async () => {
  const scope = need("#orgScope", tr("common.enter_folder_sort")),
    rules = orgText();
  if (!rules) throw new Error(tr("common.enter_folder_least_one"));
  await saveText("rules", rules);
  planMade(
    await makePlan("/api/plans/organize", {
      scope,
      rules,
      was: rules,
      target: $("#orgTarget").value.trim() || scope,
      subfolders: $("#orgSub").value,
    }),
  );
});
$("#renCustom .vars").onclick = e => {
  if (!e.target.dataset.v) return;
  const box = $("#renPattern");
  box.setRangeText(e.target.dataset.v, box.selectionStart, box.selectionEnd, "end");
  box.focus();
  renExample();
};
const renPattern = () => $("#renStyle").value || $("#renPattern").value;
function renExample() {
  const clean = $("#renClean").checked,
    vars = {
      name: clean ? "Scan 0001" : "Scan_0001 (1)",
      orig: "Scan_0001 (1)",
      date: "2023-02-14",
      yyyy: "2023",
      mm: "02",
      dd: "14",
      parent: tr("organize.letters"),
    };
  const find = $("#renFind").value,
    from = `${find && !"scan_0001 (1)".includes(find.toLowerCase()) ? find + "_" : ""}Scan_0001 (1)`,
    orig = find ? from.replace(new RegExp(find.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), "gi"), () => $("#renWith").value) : from;
  vars.orig = orig;
  vars.name = clean
    ? orig
        .replace(/\s*\(1\)$/, "")
        .replace(/_/g, " ")
        .trim()
    : orig;
  $("#renCustom").classList.toggle("hidden", !!$("#renStyle").value);
  $("#renExample").textContent = tr("organize.example_pdf_pdf", {
    name: from,
    new_name: renPattern().replace(/\{(\w+)\}/g, (all, v) => vars[v] ?? all),
  });
}
$("#renStyle").onchange = () => {
  renExample();
  if (!$("#renStyle").value) $("#renPattern").focus();
};
$("#renPattern").oninput = $("#renFind").oninput = $("#renWith").oninput = $("#renClean").onchange = renExample;
renExample();
kindBoxes($("#renKinds"));
act($("#renPlan"), async () =>
  planMade(
    await makePlan("/api/plans/rename", {
      scope: need("#renScope", tr("organize.enter_folder_files")),
      pattern: $("#renStyle").value || need("#renPattern", tr("organize.enter_custom_name")),
      clean: $("#renClean").checked,
      recursive: $("#renRec").checked,
      kinds: tickedKinds($("#renKinds")),
      find: $("#renFind").value,
      replace: $("#renWith").value,
      endings: $("#renEndings").checked,
    }),
  ),
);
