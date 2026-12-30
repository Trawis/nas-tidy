import { $, api, brk, esc, loaders, out, post, state, when } from "./base.js";
import { num, tr } from "./i18n.js";
import { act, focusKey, guard, kindBoxes, need, restoreFocus, sentence, tickedKinds, toast, typing } from "./ui.js";
import { poll } from "./shell.js";
import { loadSettings } from "./store.js";
import { eye } from "./preview.js";
import { makePlan, planMade } from "./plans.js";

export const viaOptions = (c, url) =>
  `<option value="">${tr("ai.server_ollama_lm_studio")}</option>` +
  c.programs
    .map(p => `<option value="${p.id}" ${p.id === url ? "selected" : ""}>${tr("ai.computer", { name: esc(p.name) })}</option>`)
    .join("");
export const viaNote = (c, id) => {
  const p = c.programs.find(p => p.id === id);
  return p
    ? tr("ai.file_names_sent_text", {
        service: p.sends_to,
        name: p.name,
      })
    : "";
};
let aiCfg = { programs: [] };
let aiModels = [];
function showModels(models, now = $("#aiModel").value) {
  aiModels = models;
  const all = [...models, ...(now && !models.includes(now) ? [now] : [])],
    html = all.map(m => `<option>${esc(m)}</option>`).join("") || `<option value="">${tr("ai.save_url_see_models")}</option>`;
  if ($("#aiModel").innerHTML !== html) $("#aiModel").innerHTML = html;
  $("#aiModel").value = now || all[0] || "";
}
$("#aiUrl").onchange = () => showModels([], "");
function showVia() {
  const cli = $("#aiVia").value;
  $("#aiUrlBox").classList.toggle("hidden", !!cli);
  $("#aiKeyBox").classList.toggle("hidden", !!cli);
  $("#aiViaBox").classList.toggle("hidden", !aiCfg.programs.length);
  $("#aiTo").textContent = viaNote(aiCfg, cli);
}
$("#aiVia").onchange = () => {
  showVia();
  showModels([], "");
  if ($("#aiVia").value) $("#aiSnip").checked = false;
};
let aiBase = "",
  aiReady = false,
  aiRun = null,
  aiRows = [],
  aiIds = [];
kindBoxes($("#aiKinds"));
const aiMain = () =>
  ["#aiSave", "#aiRun", "#aiPlan"].forEach((b, i) =>
    $(b).classList.toggle("primary", i === (!aiReady ? 0 : aiRows.length ? 2 : 1)),
  );
let aiAsked = 0;
export async function aiStatus(force) {
  const asked = ++aiAsked,
    st = await api("/api/ai/status" + (force ? "?force=1" : "")).catch(e => ({ configured: true, error: e.message }));
  if (asked !== aiAsked) return st;
  aiReady = !!st.ready;
  const b = $("#aiBadge");
  b.className = "badge " + (st.ready ? "ok" : st.configured ? "bad" : "");
  b.textContent = st.ready
    ? tr("ai.ready", { model: st.model })
    : st.configured
      ? st.online
        ? tr("ai.no_model")
        : tr("ai.not_connected")
      : tr("common.not_set_up");
  $("#aiStatusText").textContent = st.error || (st.ready ? tr("ai.connected", { model: st.model }) : "");
  $("#aiStatusText").className = "small grow " + (st.error ? "warn" : "muted");
  if (st.models) showModels(st.models);
  aiMain();
  return st;
}
setInterval(() => out || document.hidden || !$("#ai.on") || aiStatus(false), 30000);
loaders.ai = async () => {
  const status = aiStatus(false),
    [c, set] = await Promise.all([api("/api/ai/settings"), loadSettings()]);
  aiCfg = c;
  if (!$("#aiChars").value) {
    const cli = c.llm_url.startsWith("cli:");
    $("#aiVia").innerHTML = viaOptions(c, c.llm_url);
    $("#aiUrl").value = cli ? "" : c.llm_url;
    showVia();
    showModels(aiModels, c.llm_model);
    $("#aiSnip").checked = c.ai_send_snippets === "1";
    $("#aiThink").checked = c.ai_thinking === "1";
    aiNumbers();
    $("#aiKey").placeholder = c.llm_api_key_set ? tr("ai.saved_type_replace") : tr("ai.optional");
    status.then(st => ($("#aiSetup").open = !st.ready));
  }
  aiBase = set.jd_base || "";
  $("#aiBase").innerHTML = set.jd_base
    ? tr("ai.files_moved_into", { folder: `<b>${esc(set.jd_base)}</b>` })
    : tr("ai.move_files_choose_main", { page: `<a href="#jd">Johnny.Decimal</a>` });
  const runs = await api("/api/ai/runs");
  $("#aiRunSel").innerHTML = runs
    .map(r => `<option value="${r.id}">#${r.id} · ${esc(r.scope || "/")} · ${esc(r.model)} · ${when(r.created)}</option>`)
    .join("");
  $("#aiResults").classList.toggle("hidden", !runs.length);
  if (runs.length && !runs.some(r => r.id === aiRun)) aiRun = runs[0].id;
  if (aiRun) {
    $("#aiRunSel").value = aiRun;
    await aiLoadRun();
  }
};
$("#aiRunSel").onchange = () => {
  aiRun = +$("#aiRunSel").value;
  guard(aiLoadRun);
};
const aiForm = () => ({
  llm_url: $("#aiVia").value || $("#aiUrl").value.trim(),
  llm_model: $("#aiModel").value,
  ai_send_snippets: $("#aiSnip").checked ? "1" : "0",
  ai_thinking: $("#aiThink").checked ? "1" : "0",
  ai_snippet_chars: $("#aiChars").value,
  ai_batch_files: $("#aiBatch").value,
  llm_timeout: $("#aiTimeout").value,
});
const aiNumbers = () => {
  $("#aiChars").value = aiCfg.ai_snippet_chars;
  $("#aiBatch").value = aiCfg.ai_batch_files;
  $("#aiTimeout").value = aiCfg.llm_timeout;
};
async function aiSave() {
  if (!$("#aiVia").value) need("#aiUrl", tr("common.enter_server_url"));
  need("#aiChars", tr("ai.enter_characters_per_document"));
  need("#aiBatch", tr("ai.enter_files_per_request"));
  need("#aiTimeout", tr("ai.enter_timeout"));
  const body = aiForm();
  if ($("#aiKey").value) body.llm_api_key = $("#aiKey").value;
  aiCfg = await api("/api/ai/settings", { method: "PUT", body });
  aiNumbers();
  $("#aiKey").value = "";
  let st = await aiStatus(true);
  if (!body.llm_model && (st.models || []).length) {
    aiCfg = await api("/api/ai/settings", { method: "PUT", body: { llm_model: st.models[0] } });
    st = await aiStatus(true);
  }
  if (!st.ready) {
    $("#aiStatusText").textContent = "";
    throw new Error(st.error || tr("ai.ai_not_ready"));
  }
  $("#aiSetup").open = false;
  toast(tr("ai.connected_2", { model: st.model }));
}
act($("#aiSave"), aiSave);
act($("#aiRun"), async () => {
  const form = aiForm();
  if ($("#aiKey").value || Object.keys(form).some(k => form[k] !== String(aiCfg[k]))) await aiSave();
  if (!aiReady) {
    $("#aiSetup").open = true;
    throw new Error(tr("ai.connect_ai_first"));
  }
  const scope = need("#aiScope", tr("ai.enter_folder_analyze"));
  if (+$("#aiLimit").value < 1) $("#aiLimit").value = "";
  need("#aiLimit", tr("ai.enter_how_many_files"));
  const r = await post("/api/ai/analyze", {
    scope,
    recursive: $("#aiRec").checked,
    limit: +$("#aiLimit").value,
    kinds: tickedKinds($("#aiKinds")),
  });
  aiRun = r.run_id;
  state.lastJobRunning = state.mine = true;
  state.jobFocus = $("#aiRun");
  state.jobStarted = performance.now();
  poll();
  toast(
    r.total > r.files
      ? tr("ai.analyzing_files", { files: num(r.files), total: r.total })
      : tr("ai.analyzing_files_2", { files: num(r.files) }),
  );
  await loaders.ai();
});
const pct = c => (c == null ? "" : Math.round(c * 100) + "%");
const sure = c => (c == null ? "" : c >= 0.7 ? tr("common.high") : c >= 0.4 ? tr("common.medium") : tr("common.low"));
const AI_STATUS = { planned: tr("ai.planned"), rejected: tr("ai.rejected"), failed: tr("common.failed") };
let aiShown = 200,
  aiShownRun = null;
const shownOf = n => tr("ai.shown", { n, total: aiRows.length });
const aiRowHtml = x => {
  const opts = sel =>
    `<option value="">${tr("ai.no_folder")}</option>` +
    aiIds.map(i => `<option value="${i.code}" ${i.code === sel ? "selected" : ""}>${esc(i.label)}</option>`).join("");
  const v = x.value,
    locked = x.status !== "new" || x.stale,
    stem = x.ext ? x.name.slice(0, -(x.ext.length + 1)) : x.name;
  const st = x.stale
    ? tr("ai.changed_since")
    : x.status !== "new"
      ? (AI_STATUS[x.status] || x.status) + (x.plan_id ? ` #${x.plan_id}` : "")
      : "";
  const says =
    x.status === "failed"
      ? `<span class="warn">${esc(v.error)}</span>`
      : `${esc(v.description)}${v.reason ? `<div class="muted small">${esc(sentence(v.reason))}</div>` : ""}` +
        (v.warnings || []).map(w => `<div class="warn small">${esc(w)}</div>`).join("");
  return (
    `<tr data-id="${x.id}" class="${x.status === "rejected" ? "off" : ""}">
      <td>` +
    `<input type="checkbox" data-k="use_jd" aria-label="${tr("ai.move", { name: esc(x.name) })}" ${x.use_jd ? "checked" : ""} ${locked || !x.jd_id ? "disabled" : ""}>` +
    `</td>
      <td>` +
    `<input type="checkbox" data-k="use_name" aria-label="${tr("ai.rename", { name: esc(x.name) })}" ${x.use_name ? "checked" : ""} ${locked || !x.new_name ? "disabled" : ""}>` +
    `</td>
      <td class="f"><b>${brk(x.name)}</b> ${x.stale ? "" : eye((x.dir ? x.dir + "/" : "") + x.name)}<div class="muted small">${brk(x.dir)}` +
    `</div>${st ? `<span class="st ${x.stale ? "skipped" : esc(x.status)}">${esc(st)}</span>` : ""}` +
    `</td>
      <td class="why">${says}</td>
      <td data-l="Folder">` +
    `<select data-k="jd_id" aria-label="${tr("ai.folder", { name: esc(x.name) })}" ${locked ? "disabled" : ""}>${opts(x.jd_id)}` +
    `</select></td>
      <td data-l="New name">` +
    `<input type="text" data-k="new_name" aria-label="${tr("ai.new_name", { name: esc(x.name) })}" value="${esc(x.new_name)}" placeholder="${esc(stem)}" ${locked ? "disabled" : ""}>` +
    `</td>
      <td class="conf ${x.confidence >= 0.7 ? "hi" : x.confidence < 0.4 ? "lo" : ""}" data-tip="${pct(x.confidence)}">${sure(x.confidence)}` +
    `</td>
      <td>${x.status === "new" ? `<button class="icon" data-act="reject" data-tip="${tr("ai.hide_suggestion")}" aria-label="${tr("ai.reject_suggestion", { name: esc(x.name) })}">✕</button>` : x.status === "rejected" ? `<button class="icon" data-act="restore" aria-label="${tr("ai.restore_suggestion", { name: esc(x.name) })}">${tr("ai.restore")}</button>` : ""}` +
    `</td></tr>`
  );
};
function aiCount() {
  const nt = aiRows.filter(x => x.status === "new" && (x.use_jd || x.use_name)).length;
  $("#aiPlan").textContent = nt ? tr("ai.create_plan_files", { n: nt }) : tr("common.create_plan");
  aiMain();
}
async function aiPatchRow(id, body) {
  try {
    const [x] = (await aiPatch({ ids: [id], ...body })).rows;
    aiRows = aiRows.map(r => (r.id === id ? x || r : r));
  } finally {
    const row = $(`#aiTable tr[data-id="${id}"]`),
      fk = focusKey($("#aiTable"));
    if (row && !typing(row)) {
      row.outerHTML = aiRowHtml(aiRows.find(r => r.id === id));
      restoreFocus($("#aiTable"), fk);
    }
    aiCount();
  }
}
async function aiLoadRun() {
  const run = aiRun,
    d = await api(`/api/ai/runs/${run}`);
  if (run !== aiRun) return;
  if (aiShownRun !== run) aiShown = 200;
  aiShownRun = run;
  const fk = focusKey($("#aiTable"));
  const r = d.run;
  aiRows = d.rows;
  aiIds = d.ids;
  const ok = aiRows.filter(x => x.status !== "failed");
  const per = r.done && (r.seconds / r.done).toFixed(1);
  $("#aiRunInfo").innerHTML =
    esc(
      [
        r.status === "running" && tr("ai.analysis_still_running_all"),
        tr("ai.files_analyzed", { n: r.done, total: r.files }),
        r.done && tr("ai.seconds_per_file", { per }),
        r.failed && tr("ai.failed", { n: r.failed }),
        !r.notes.snippets && tr("ai.text_documents_wasnt_used"),
      ]
        .filter(Boolean)
        .join(" · "),
    ) +
    (r.error ? `<br><span class="warn">${esc(r.error)}</span>` : "") +
    (r.notes.warning ? `<br><span class="warn">${esc(r.notes.warning)}</span>` : "");
  $("#aiChart").innerHTML = ok.length
    ? `<p class="summary">${tr("ai.ai_suggests_folders_new", { folders: num(ok.filter(x => x.jd_id).length), names: num(ok.filter(x => x.new_name).length) })}</p>`
    : "";
  aiCount();
  aiDraw();
  restoreFocus($("#aiTable"), fk);
}
function aiDraw() {
  if (typing($("#aiTable"))) return;
  $("#aiTable").innerHTML = aiRows.length
    ? `<table class="ai" aria-label="${tr("ai.suggestions")}"><tr><th>${tr("ai.move_2")}</th><th>${tr("common.rename")}</th>` +
      `<th>${tr("common.file")}</th><th>${tr("ai.reason")}</th><th>${tr("common.folder")}</th><th>${tr("common.new_name")}</th><th>${tr("common.confidence")}</th><th>` +
      `<span class="sr-only">${tr("ai.reject")}</span></th></tr>` +
      aiRows.slice(0, aiShown).map(aiRowHtml).join("") +
      `</table>`
    : `<p class="muted">${tr("ai.no_results_yet")}</p>`;
  if (aiRows.length > aiShown) {
    $("#aiTable").insertAdjacentHTML(
      "beforeend",
      `<div class="row between"><span class="muted small">${shownOf(aiShown)}</span>` +
        `<button>${tr("common.show_more")}</button></div>`,
    );
    $("#aiTable > .row button").onclick = e => {
      $("#aiTable tbody").insertAdjacentHTML(
        "beforeend",
        aiRows
          .slice(aiShown, (aiShown += 200))
          .map(aiRowHtml)
          .join(""),
      );
      e.target.previousElementSibling.textContent = shownOf(Math.min(aiShown, aiRows.length));
      if (aiShown >= aiRows.length) e.target.remove();
    };
  }
}
const aiPatch = body => api("/api/ai/suggestions", { method: "PATCH", body });
$("#aiTable").addEventListener("change", e =>
  guard(async () => {
    const row = e.target.closest("tr");
    if (!row) return;
    const id = +row.dataset.id,
      k = e.target.dataset.k;
    if (k === "use_jd" || k === "use_name") await aiPatchRow(id, { [k]: e.target.checked });
    else if (k === "jd_id") await aiPatchRow(id, { jd_id: e.target.value, use_jd: !!e.target.value });
    else if (k === "new_name")
      ((e.target.defaultValue = e.target.value),
        await aiPatchRow(id, { new_name: e.target.value, use_name: !!e.target.value.trim() }));
  }),
);
$("#aiTable").addEventListener("click", e => {
  const act = e.target.dataset.act;
  if (!act) return;
  guard(() => aiPatchRow(+e.target.closest("tr").dataset.id, { status: act === "reject" ? "rejected" : "new" }));
});
async function aiTick(k, field) {
  const thr = +$("#aiThr").value,
    open = aiRows.filter(x => x.status === "new" && !x.stale && x[field]);
  const yes = open.filter(x => (x.confidence || 0) >= thr).map(x => x.id);
  if (yes.length) await aiPatch({ ids: yes, [k]: true });
  await aiLoadRun();
  toast(tr("ai.selected", { n: yes.length, total: open.length }));
}
$("#aiTickJd").onclick = () => guard(() => aiTick("use_jd", "jd_id"));
$("#aiTickName").onclick = () => guard(() => aiTick("use_name", "new_name"));
$("#aiUntick").onclick = () =>
  guard(async () => {
    const ids = aiRows.filter(x => x.status === "new").map(x => x.id);
    await aiPatch({ ids, use_jd: false, use_name: false });
    await aiLoadRun();
  });
act($("#aiPlan"), async () => planMade(await makePlan(`/api/ai/runs/${aiShownRun}/plan`, { base: aiBase })));
act($("#afsImport"), async () => {
  const f = $("#afsFile").files[0];
  if (!f) throw new Error(tr("ai.choose_plan_file_first"));
  let plan;
  try {
    plan = JSON.parse(await f.text());
  } catch {
    throw new Error(tr("ai.isnt_json_file"));
  }
  planMade(
    await makePlan("/api/import/afs", { plan, pc_prefix: $("#afsPc").value.trim(), nas_prefix: $("#afsNas").value.trim() }),
  );
});
