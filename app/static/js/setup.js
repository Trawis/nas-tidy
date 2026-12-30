import { $, api, esc, fmt, loaders, post, state } from "./base.js";
import { tr } from "./i18n.js";
import { act, guard, need, sentence } from "./ui.js";
import { poll, show, startJob } from "./shell.js";
import { loadSettings, saveText, settings, unsure } from "./store.js";
import { aiStatus, viaNote, viaOptions } from "./ai.js";
import { canSee, newPassword } from "./settings.js";
import { tasks } from "./overview.js";

let setupStep = 0,
  setupRows = null,
  setupOff = new Set(),
  setupOld = 0;
const setupGo = n => {
  setupStep = n;
  return guard(async () => {
    await loaders.setup();
    const h = $("#setupBody h2");
    h.tabIndex = -1;
    h.focus();
  });
};
async function setupDone(tab) {
  if (state.appStatus.setup !== false) await api("/api/settings", { method: "PUT", body: { setup: "done" } });
  document.body.classList.remove("setup");
  setupStep = 0;
  setupRows = null;
  setupOff = new Set();
  show(tab);
}
$("#setupSkip").onclick = () =>
  guard(async () => {
    if (setupStep === 0 && setupRows) await setupFolders();
    await setupDone("overview");
  });
async function setupFolders() {
  const all = setupRows.map(r => r.folder),
    old = settings.exclude,
    keep = old.split("\n").filter(x => !all.includes(x.trim()));
  const exclude = [...keep, ...setupOff].filter(x => x.trim()).join("\n");
  if (exclude === old && !unsure.exclude) return;
  await saveText("exclude", exclude);
  setupOld = state.appStatus.last_scan ? state.appStatus.last_scan.finished : 0;
}
$("#setupAgain").onclick = () => {
  setupStep = 0;
  show("setup");
};
loaders.setup = async () => {
  document.body.classList.add("setup");
  const st = await api("/api/status");
  if (!setupStep && !setupRows && st.job.running && st.job.name === "scan") setupStep = 3;
  document.querySelectorAll("#setupSteps li").forEach((li, i) => {
    li.className = i < setupStep ? "done" : i === setupStep ? "on" : "";
    i === setupStep ? li.setAttribute("aria-current", "step") : li.removeAttribute("aria-current");
  });
  const box = $("#setupBody");
  $("#stepLogin").classList.toggle("hidden", st.local);
  const foot = (next, back = true) =>
    `<div class="form-actions">${back ? `<button id="suBack">${tr("common.back")}</button>` : ""}<span class="grow"></span>` +
    `<button id="suNext" class="primary">${next}</button></div>`;
  if (setupStep === 0) {
    if (!setupRows) {
      box.innerHTML = `<p class="muted">${tr("setup.checking_folders")}</p>`;
      await loadSettings();
      try {
        setupRows = await post("/api/access");
      } catch (e) {
        box.innerHTML = `<p class="error">${esc(sentence(e.message))}</p>${foot(tr("setup.try_again"), false)}`;
        $("#suNext").onclick = () => setupGo(0);
        return;
      }
      const ex = settings.exclude.split("\n").map(x => x.trim());
      setupOff = new Set(setupRows.map(r => r.folder).filter(f => ex.includes(f)));
    }
    const bad = setupRows.some(r => r.problem),
      shares = st.shares || {};
    box.innerHTML =
      (st.notice ? `<p class="callout-line">${esc(st.notice)}</p>` : "") +
      `<h2>${tr("setup.which_folders_should_nas")}</h2>` +
      (setupRows.length
        ? `<div class="list">${setupRows.map(r => `<label class="item pick">` + `<input type="checkbox" value="${esc(r.folder)}" ${setupOff.has(r.folder) ? "" : "checked"}><span class="two">` + `<b>${esc(r.folder)}</b> <span>${esc(shares[r.folder] || "")}</span></span>` + `<span class="st ${r.problem ? "error" : "done"}">${esc(r.problem || "OK")}</span></label>`).join("")}` +
          `</div>`
        : `<p class="error">${tr("setup.no_folders_found_check")}</p>`) +
      (bad
        ? `<p class="callout-line">${tr("setup.files_folders_marked_red")} <a href="#setup" id="suRetry">${tr("setup.check_again")}</a></p>`
        : "") +
      `<p class="muted small">${st.docker ? tr("setup.add_folders_cloud_edit") : tr("setup.add_folders_cloud_start")} · ${tr("setup.deselect_folders_photo_apps")}</p>` +
      foot(tr("setup.next"), false);
    box.querySelectorAll("input").forEach(i => (i.onchange = () => setupOff[i.checked ? "delete" : "add"](i.value)));
    if (bad)
      $("#suRetry").onclick = e => {
        e.preventDefault();
        setupRows = null;
        setupGo(0);
      };
    act($("#suNext"), async () => {
      if (setupOff.size >= setupRows.length) throw new Error(tr("setup.select_least_one_folder"));
      await setupFolders();
      await setupGo(st.local ? 2 : 1);
    });
  } else if (setupStep === 1) {
    box.innerHTML = st.login
      ? `<h2>${tr("common.login")}</h2><p class="muted">${tr("setup.nas_tidy_asks_login")}</p>` + foot(tr("setup.next"))
      : `<h2>${tr("setup.do_want_set_password")}</h2>` +
        `<p class="muted">${tr("setup.without_one_anyone_network")}</p>` +
        `<input name="username" autocomplete="username" value="nas-tidy" hidden>${newPassword(tr("common.password"))}${foot(tr("setup.not_now"))}`;
    $("#suBack").onclick = () => setupGo(0);
    const pw = box.querySelector("[name=password]");
    if (pw) {
      canSee(box);
      pw.oninput = () => ($("#suNext").textContent = pw.value ? tr("common.set_password") : tr("setup.not_now"));
    }
    act($("#suNext"), async () => {
      if (pw?.value) await api("/api/login/password", { method: "PUT", body: { password: pw.value } });
      if (pw?.value) poll();
      await setupGo(2);
    });
  } else if (setupStep === 2) {
    const c = await api("/api/ai/settings"),
      ai = c.llm_url ? await aiStatus(false) : {};
    const cli = c.llm_url.startsWith("cli:");
    box.innerHTML =
      `<h2>${tr("setup.connect_ai_model")}</h2>` +
      `<label class="${c.programs.length ? "" : "hidden"}">${tr("common.ai")} <select id="suVia">${viaOptions(c, c.llm_url)}` +
      `</select> <span id="suTo" class="hint"></span>` +
      `</label>
      <label id="suUrlBox">${tr("common.server_url")} <input id="suUrl" value="${esc(cli ? "" : c.llm_url)}" placeholder="http://192.168.1.20:11434" inputmode="url">` +
      `</label>
      <div class="form-actions"><button id="suConnect">${tr("setup.connect")}</button>` +
      `<span id="suState" class="small muted"></span>` +
      `</div>
      <label id="suModelBox" class="${(ai.models || []).length ? "" : "hidden"}">${tr("common.model")} <select id="suModel">` +
      `</select></label>
      <label class="check" id="suTextBox">` +
      `<input type="checkbox" id="suText" ${c.ai_send_snippets === "1" ? "checked" : ""}> <span>${tr("common.send_beginning_documents")}</span></label>` +
      foot(ai.ready ? tr("setup.next") : tr("setup.not_now"));
    const fill = s => {
      $("#suModel").innerHTML = (s.models || [])
        .map(m => `<option ${m === s.model ? "selected" : ""}>${esc(m)}</option>`)
        .join("");
      ["#suModelBox", "#suTextBox"].forEach(x => $(x).classList.toggle("hidden", !(s.models || []).length));
      $("#suNext").textContent = (s.models || []).length ? tr("setup.next") : tr("setup.not_now");
      $("#suState").textContent = (s.models || []).length ? tr("setup.connected") : "";
    };
    fill(ai);
    const via = () => {
      $("#suUrlBox").classList.toggle("hidden", !!$("#suVia").value);
      $("#suTo").textContent = viaNote(c, $("#suVia").value);
    };
    via();
    $("#suVia").onchange = () => {
      via();
      fill({});
      if ($("#suVia").value) $("#suText").checked = false;
    };
    $("#suUrl").oninput = () => fill({});
    $("#suUrl").onkeydown = e => {
      if (e.key !== "Enter") return;
      e.stopPropagation();
      $("#suConnect").click();
    };
    act($("#suConnect"), async () => {
      const url = $("#suVia").value || $("#suUrl").value.trim();
      if (!url) need("#suUrl", tr("common.enter_server_url"));
      await api("/api/ai/settings", { method: "PUT", body: { llm_url: url } });
      const s = await aiStatus(true);
      fill(s);
      if (!(s.models || []).length) throw new Error(s.error || tr("setup.server_no_models"));
    });
    $("#suBack").onclick = () => setupGo(st.local ? 0 : 1);
    act($("#suNext"), async () => {
      if ($("#suModel").value) {
        await api("/api/ai/settings", {
          method: "PUT",
          body: { llm_model: $("#suModel").value, ai_send_snippets: $("#suText").checked ? "1" : "0" },
        });
        await aiStatus(true);
      }
      await setupGo(3);
    });
  } else {
    const run = st.job.running && st.job.name === "scan",
      done = st.last_scan && st.last_scan.finished > setupOld && !run;
    if (!done) {
      box.innerHTML = `<h2>${run ? tr("setup.scanning") : tr("setup.ready_scan")}</h2>` + foot(tr("common.scan"));
      $("#suNext").dataset.job = "";
      $("#suNext").disabled = st.job.running;
      $("#suBack").disabled = run;
      $("#suBack").onclick = () => setupGo(2);
      $("#suNext").onclick = async () => {
        $("#setupBody h2").textContent = tr("setup.scanning");
        $("#suBack").disabled = true;
        if (await startJob("/api/scan")) return;
        $("#setupBody h2").textContent = tr("setup.ready_scan");
        $("#suBack").disabled = false;
      };
    } else {
      const sm = await api("/api/summary");
      box.innerHTML =
        `<h2>${tr("common.files_2", { n: sm.files })}, ${fmt(sm.bytes)}</h2><p class="muted">${tr("setup.what_do_want_do")}</p>` +
        tasks() +
        `<div class="form-actions"><button id="suBack">${tr("common.back")}</button><span class="grow"></span><button id="suDone">${tr("setup.finish")}</button></div>`;
      box.querySelectorAll("[data-go]").forEach(b => (b.onclick = () => guard(() => setupDone(b.dataset.go))));
      $("#suBack").onclick = () => setupGo(2);
      $("#suDone").onclick = () => guard(() => setupDone("overview"));
    }
  }
  $("#setupSkip").classList.toggle("hidden", !!$("#setupBody .choices"));
};
