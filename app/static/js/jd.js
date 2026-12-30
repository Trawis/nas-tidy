import { $, api, esc, loaders } from "./base.js";
import { tr } from "./i18n.js";
import { act, ask, guard, need } from "./ui.js";
import { loadSettings, saveText, settings, takeSettings } from "./store.js";
import { makePlan, planMade } from "./plans.js";

const jdWords = new Map();
let jdBefore = [];
const jdFolder = line => {
  const label = line.split("|")[0].trim();
  return /^\d\d\.\d\d\s+\S/.test(label) ? label : "";
};
const jdCode = label => label.slice(0, 5),
  jdName = label => label.slice(5).trim();
function jdWordsOf(label, labels) {
  if (jdWords.has(label)) return jdWords.get(label);
  const gone = l => !labels.includes(l),
    was =
      [...jdWords.keys()].reverse().find(l => gone(l) && jdName(l) === jdName(label)) ||
      jdBefore.find(l => gone(l) && jdCode(l) === jdCode(label));
  return jdWords.get(was) || "";
}
function jdShow(outline) {
  $("#jdOutline").value = outline
    .split("\n")
    .map(line => {
      const [folder, ...words] = line.split("|");
      if (jdFolder(line) && words.length) jdWords.set(jdFolder(line), words.join(",").trim());
      return folder.trimEnd();
    })
    .join("\n");
}
function jdText() {
  const lines = $("#jdOutline").value.split("\n"),
    labels = lines.map(jdFolder);
  return lines
    .map((line, i) => {
      const words = labels[i] && !line.includes("|") && jdWordsOf(labels[i], labels);
      return words ? `${line.trimEnd()} | ${words}` : line;
    })
    .join("\n");
}
loaders.jd = async () => {
  await loadSettings();
  if (!$("#jdOutline").value) jdShow(settings.outline);
  if (!$("#jdBase").value) $("#jdBase").value = settings.jd_base || "";
  await previewJD();
};
$("#jdBase").addEventListener("change", () =>
  api("/api/settings", { method: "PUT", body: { jd_base: $("#jdBase").value.trim() } }).then(takeSettings, () => {}),
);
$("#jdReset").onclick = async () => {
  if (await ask(tr("johnny.replace_folders_keywords_example"), tr("common.replace"))) {
    jdWords.clear();
    jdShow(settings.default_outline);
    guard(() => previewJD(true));
  }
};
let jdT;
$("#jdOutline").addEventListener("input", () => {
  clearTimeout(jdT);
  jdT = setTimeout(() => guard(() => previewJD(true)), 500);
});
$("#jdOutline").addEventListener("change", () => jdShow(jdText()));
$("#jdWords").addEventListener("change", e => {
  const { folder } = e.target.dataset;
  for (const l of jdWords.keys()) if (jdCode(l) === jdCode(folder)) jdWords.delete(l);
  jdWords.set(folder, e.target.value.replace(/[|\n]/g, ",").trim());
  guard(() => previewJD(true));
});
let jdShown = "",
  jdWrong = 0,
  jdLast = Promise.resolve();
const previewJD = save => (jdLast = jdLast.catch(() => {}).then(() => jdParse(save)));
async function jdParse(save) {
  const outline = jdText(),
    d = await api("/api/jd/parse", { method: "POST", body: { outline } });
  $("#jdErrors").textContent = d.errors.join("\n");
  jdWrong = d.errors.length;
  if (save && !d.errors.length) {
    try {
      await saveText("outline", outline);
    } catch (e) {
      $("#jdErrors").textContent = tr("johnny.not_saved") + ": " + e.message;
    }
  }
  if (d.errors.length) return;
  const ids = d.nodes.flatMap(a => a.children.flatMap(c => c.children));
  ids.forEach(i => jdWords.set(i.label, i.keywords.join(", ")));
  jdBefore = ids.map(i => i.label);
  const shown = jdBefore.join("\n");
  if (shown === jdShown && $("#jdWords").contains(document.activeElement)) return;
  jdShown = shown;
  $("#jdWords").innerHTML =
    ids
      .map(
        i =>
          `<label>${esc(i.label)} <textarea data-folder="${esc(i.label)}" rows="2" placeholder="${tr("johnny.no_keywords")}">${esc(i.keywords.join(", "))}</textarea></label>`,
      )
      .join("") || `<p class="muted">${tr("johnny.only_folders_number_like")}</p>`;
}
const jdReady = async () => {
  clearTimeout(jdT);
  await previewJD(true);
  if (jdWrong) throw new Error(tr("johnny.correct_folder_names_first"));
  if ($("#jdErrors").textContent) throw new Error($("#jdErrors").textContent);
  return { outline: settings.outline, was: settings.outline };
};
act($("#jdCreate"), async () => {
  need("#jdBase", tr("johnny.enter_main_folder"));
  need("#jdOutline", tr("johnny.enter_least_one_folder"));
  const text = await jdReady();
  await planMade(await makePlan("/api/plans/jd-create", { base: $("#jdBase").value.trim(), ...text }));
});
act($("#jdFile"), async () => {
  need("#jdBase", tr("johnny.enter_main_folder"));
  need("#jdScope", tr("common.enter_folder_sort"));
  need("#jdOutline", tr("johnny.enter_least_one_folder"));
  const text = await jdReady();
  await planMade(
    await makePlan("/api/plans/jd-file", {
      base: $("#jdBase").value.trim(),
      scope: $("#jdScope").value.trim(),
      recursive: $("#jdRec").checked,
      ...text,
    }),
  );
});
act($("#jdCheck"), async () => {
  const d = await api("/api/jd/check?base=" + encodeURIComponent($("#jdBase").value.trim()));
  $("#jdIssues").innerHTML = d.length
    ? `<div class="list">` +
      d
        .map(
          i => `<div class="item"><span class="p"><bdi>${esc(i.path)}</bdi></span><span class="s">${esc(i.problem)}</span></div>`,
        )
        .join("") +
      `</div>`
    : `<p class="muted">${tr("johnny.no_problems_found")}</p>`;
});
