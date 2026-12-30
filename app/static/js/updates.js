import { $, api, esc, post, when } from "./base.js";
import { tr } from "./i18n.js";
import { act, guard, toast } from "./ui.js";
import { startJob } from "./shell.js";
import { settings, takeSettings } from "./store.js";

const updateRow = (title, text, button = "") =>
  `<div class="item"><span class="grow"><b>${esc(title)}</b><br><span class="muted small">${esc(text)}</span></span>${button}</div>`;
export function showUpdates(u) {
  const job = (path, text, primary) =>
      `<button data-job data-update="${path}" ${primary ? 'class="primary"' : ""}>${esc(text)}</button>`,
    r = u.result,
    at = when(r.time),
    checked = u.checked ? tr("updates.checked", { when: when(u.checked) }) : tr("updates.not_checked");
  $("#updRows").innerHTML =
    updateRow(
      tr("updates.installed"),
      u.installed,
      u.previous ? job("rollback", tr("updates.go_back", { version: u.previous })) : "",
    ) +
    updateRow(
      tr("updates.latest"),
      [u.latest, u.latest && !u.newer ? tr("updates.up_to_date") : "", checked].filter(Boolean).join(" · "),
      u.newer && !u.problem ? job("install", tr("updates.update_now"), true) : "",
    ) +
    (["done", "failed", "returned"].includes(r.step)
      ? updateRow(
          tr("updates.last_update"),
          r.step === "done"
            ? tr("updates.updated", { version: r.to, when: at })
            : tr("updates.failed", { version: r.to || "", when: at, error: r.error }).trim(),
        )
      : "");
  $("#updProblem").textContent = u.problem;
  $("#updNotes").classList.toggle("hidden", !u.latest);
  $("#updNotes pre").textContent = u.notes;
  $("#updNotes a").href = u.page;
}
$("#updRows").onclick = e => e.target.dataset.update && startJob("/api/updates/" + e.target.dataset.update);
act($("#updCheck"), async () => showUpdates(await post("/api/updates/check")));
$("#setUpdates").onchange = e =>
  guard(async () => {
    try {
      takeSettings(await api("/api/settings", { method: "PUT", body: { updates: e.target.value } }));
    } catch (err) {
      e.target.value = settings.updates;
      throw err;
    }
    toast(tr("common.saved"));
  });
$("#setAuto").onchange = e =>
  guard(async () => {
    try {
      takeSettings(await api("/api/settings", { method: "PUT", body: { auto_update: e.target.checked ? "1" : "0" } }));
    } catch (err) {
      e.target.checked = !e.target.checked;
      throw err;
    }
    toast(tr("common.saved"));
  });
