import { $, api, esc, loaders, post, when } from "./base.js";
import { tr } from "./i18n.js";
import { act, fillIn, guard, need, setQName, toast } from "./ui.js";
import { poll } from "./shell.js";
import { pickFolder } from "./folders.js";
import { known, loadSettings, settings, takeSettings, unsure } from "./store.js";
import { setPreview } from "./preview.js";
import { showUpdates } from "./updates.js";

loaders.settings = async () => {
  const typed = settings && [
    $("#setExclude").value !== setShown[0] && $("#setExclude").value,
    $("#setQName").value !== setShown[1] && $("#setQName").value,
    ...setShown,
  ];
  await Promise.all([loadSettings(), api("/api/login/settings").then(showLogin), api("/api/updates").then(showUpdates)]);
  showSettings();
  if (typed && typed[0] !== false) [$("#setExclude").value, setShown[0]] = [typed[0], typed[2]];
  if (typed && typed[1] !== false) [$("#setQName").value, setShown[1]] = [typed[1], typed[3]];
  unsaved();
};
const unsaved = () =>
  $("#setUnsaved").classList.toggle("hidden", $("#setExclude").value === setShown[0] && $("#setQName").value === setShown[1]);
$("#setExclude").oninput = $("#setQName").oninput = unsaved;
let setShown = ["", ""];
$("#setLanguage").onchange = e =>
  guard(async () => {
    await api("/api/settings", { method: "PUT", body: { language: e.target.value } });
    location.reload();
  });
function showSettings() {
  setShown = [settings.exclude, settings.quarantine[0]];
  [$("#setExclude").value, $("#setQName").value] = setShown;
  setQName(settings.quarantine[0]);
  $("#setPreview").checked = settings.preview;
  $("#setUpdates").value = settings.updates;
  $("#setAuto").checked = settings.auto_update;
  showSchedule();
  $("#setLanguageBox").classList.toggle("hidden", settings.languages.length < 2);
  $("#setLanguage").innerHTML = settings.languages
    .map(code => `<option value="${esc(code)}">${esc(new Intl.DisplayNames([code], { type: "language" }).of(code))}</option>`)
    .join("");
  $("#setLanguage").value = settings.language;
  $("#setBackups").textContent = settings.backups;
  $("#setBackups").parentNode.classList.toggle("hidden", !settings.backups);
  unsaved();
  $("#exMissing").textContent = settings.not_found.length
    ? tr("settings.folders_dont_exist", { names: settings.not_found.join(", ") })
    : "";
}
async function showSchedule() {
  $("#setEvery").value = settings.schedule;
  $("#setAt").value = settings.schedule_at;
  $("#setAtBox").classList.toggle("hidden", settings.schedule === "0");
  $("#setNew").classList.toggle("hidden", settings.schedule === "0");
  const chosen = settings.schedule_folders;
  $("#setNewIn").textContent = !chosen.length ? tr("schedule.no_folder") : chosen.join(", ");
  $("#setNewToBox").classList.toggle("hidden", !chosen.length);
  $("#setNewTo").value = settings.schedule_target;
  const { next } = (await api("/api/status")).schedule;
  $("#setNext").textContent = next ? tr("schedule.next", { time: when(next) }) : "";
}
const saveSchedule = body =>
  guard(async () => {
    try {
      takeSettings(await api("/api/settings", { method: "PUT", body }));
    } finally {
      await showSchedule();
    }
    toast(tr("common.saved"));
  });
$("#setEvery").onchange = $("#setAt").onchange = () =>
  $("#setAt").value && saveSchedule({ schedule: $("#setEvery").value, schedule_at: $("#setAt").value });
$("#setNewIn").onclick = async () => {
  const chosen = await pickFolder("", settings.schedule_folders, tr("schedule.no_folder"));
  $("#setNewIn").focus();
  if (chosen) saveSchedule({ schedule_folders: chosen });
};
$("#setNewTo").addEventListener("change", () => saveSchedule({ schedule_target: $("#setNewTo").value.trim() }));
act($("#accessCheck"), async () => {
  const rows = await post("/api/access");
  $("#accessList").innerHTML =
    `<table class="access">` +
    `<tbody>${rows.map(r => `<tr><td>${esc(r.folder)}</td><td><span class="st ${r.problem ? "error" : "done"}">${esc(r.problem || "OK")}</span></td></tr>`).join("")}` +
    `</tbody></table>`;
});
act($("#logShow"), async () => {
  const t = $("#logText");
  t.textContent = (await api("/api/log")).text || tr("settings.empty");
  t.classList.remove("hidden");
  t.scrollTop = t.scrollHeight;
  $("#logShow").textContent = tr("common.refresh");
});
document.querySelectorAll(".logout").forEach(
  b =>
    (b.onclick = () =>
      guard(async () => {
        await post("/api/logout");
        location.reload();
      })),
);
act($("#setSave"), async () => {
  const [old, oldName] = setShown,
    body = { was: {} };
  need("#setQName", tr("settings.enter_name_folder"));
  if ($("#setExclude").value !== old || unsure.exclude) {
    body.exclude = $("#setExclude").value;
    body.was.exclude = known("exclude", old, body.exclude);
  }
  if ($("#setQName").value !== oldName || unsure.quarantine) {
    body.quarantine = $("#setQName").value;
    body.was.quarantine = known("quarantine", oldName, body.quarantine);
  }
  takeSettings(await api("/api/settings", { method: "PUT", body }));
  delete unsure.exclude;
  delete unsure.quarantine;
  showSettings();
  toast(settings.exclude === old ? tr("common.saved") : tr("settings.saved_scan_again_use"));
});
$("#setPreview").onchange = e =>
  guard(async () => {
    try {
      await setPreview(e.target.checked);
    } catch (err) {
      e.target.checked = !e.target.checked;
      throw err;
    }
    toast(e.target.checked ? tr("settings.preview") : tr("settings.preview_off"));
  });
let loginNow;
function showLogin(c) {
  loginNow = c;
  $("#loginBadge").textContent = c.on ? "On" : tr("common.off");
  $("#loginBadge").className = "badge " + (c.on ? "ok" : "");
  $("#loginText").textContent = c.on
    ? tr("settings.change_logs_out_all")
    : c.local
      ? tr("settings.optional_only_computer_can")
      : tr("settings.optional_without_login_anyone");
  const row = (title, text, buttons) =>
      `<div class="item"><span class="grow"><b>${esc(title)}</b><br><span class="muted small">${esc(text)}</span></span>${buttons}</div>`,
    button = (id, text, more = "") => `<button data-do="${id}" ${more}>${text}</button>`;
  $("#loginRows").innerHTML =
    row(
      tr("common.password"),
      c.fixed ? tr("settings.set_app_password_can") : c.password ? tr("settings.set") : tr("settings.not_set"),
      c.fixed
        ? ""
        : c.password
          ? button("password", tr("common.change")) + button("noPassword", tr("common.remove"))
          : button("password", tr("common.set_password")),
    ) +
    row(
      tr("settings.two_factor_authentication"),
      c.code
        ? tr("settings.asks_code_authenticator_app")
        : c.password
          ? tr("settings.off_asks_code_authenticator")
          : tr("settings.needs_password_first"),
      c.code ? button("noCode", tr("settings.turn_off")) : button("code", tr("common.turn"), c.password ? "" : "disabled"),
    ) +
    row(
      tr("settings.google_github_own_login"),
      c.service ? tr("common.log_2", { name: c.service.name }) : tr("common.not_set_up"),
      button("account", tr("settings.add_account")),
    ) +
    c.accounts
      .map((a, i) =>
        row(
          a,
          tr("settings.can_log"),
          button("noAccount", tr("common.remove"), `data-n="${i}" aria-label="${tr("settings.remove", { name: esc(a) })}"`),
        ),
      )
      .join("");
}
const nowField = () =>
  loginNow.password
    ? `<input name="username" autocomplete="username" value="nas-tidy" hidden><label>${tr("settings.current_password")} <input name="current" type="password" autocomplete="current-password"></label>`
    : "";
export const newPassword = label =>
  `<label>${label} <input name="password" type="password" autocomplete="new-password">` +
  `<span class="hint">${tr("settings.least_8_characters_few")}</span></label>` +
  `<label class="check"><input type="checkbox" name="see"> ${tr("settings.show_password")}</label>`;
export const canSee = root =>
  (root.querySelector("[name=see]").onchange = e =>
    (root.querySelector("[name=password]").type = e.target.checked ? "text" : "password"));
const needNow = field => field("current") && need(field("current"), tr("settings.enter_current_password"));
async function loginSave(method, path, field, body, done) {
  needNow(field);
  showLogin(await api("/api/login/" + path, { method, body: { ...body, current: field("current")?.value } }));
  api("/api/updates").then(showUpdates);
  toast(done);
  poll();
}
const openAfter = () => (loginNow.accounts.length || loginNow.local ? "" : " · " + tr("settings.anyone_network_can_then"));
const LOGIN = {
  password() {
    canSee(
      fillIn(
        loginNow.password ? tr("settings.change_password") : tr("settings.set_password"),
        nowField() + newPassword(tr("settings.new_password")),
        tr("common.save"),
        f => {
          needNow(f);
          need(f("password"), tr("settings.enter_new_password"));
          return loginSave("PUT", "password", f, { password: f("password").value }, tr("settings.password_saved"));
        },
      ),
    );
  },
  noPassword() {
    fillIn(
      tr("settings.remove_password"),
      `<p>${loginNow.code ? tr("settings.two_factor_authentication_turned") : ""}${openAfter()}</p>${nowField()}`,
      tr("common.remove"),
      f => loginSave("PUT", "password", f, { password: "" }, tr("settings.password_removed")),
    );
  },
  async code() {
    const c = await post("/api/login/code");
    fillIn(
      tr("settings.turn_two_factor_authentication"),
      `<p>${tr("settings.scan_code_authenticator_app")}</p>` +
        `<img class="qr" src="${esc(c.qr)}" alt="${tr("settings.qr_code_authenticator_app")}">` +
        `<p class="small muted">${tr("settings.cant_scan_enter_key", { link: `<a href="${esc(c.url)}">${tr("settings.open_app_device")}</a>`, key: `<code>${esc(c.secret.replace(/(.{4})(?=.)/g, "$1 "))}</code>` })}</p>` +
        `<label>${tr("settings.code_app")} <input name="code" inputmode="numeric" autocomplete="one-time-code" maxlength="8"></label>${nowField()}` +
        `<p class="hint">${tr("settings.if_lose_phone_can")}</p>`,
      tr("common.turn"),
      f => {
        need(f("code"), tr("settings.enter_code_app"));
        return loginSave(
          "PUT",
          "code",
          f,
          { secret: c.secret, code: f("code").value },
          tr("settings.two_factor_authentication_2"),
        );
      },
    );
  },
  noCode() {
    fillIn(
      tr("settings.turn_off_two_factor"),
      `<p>${tr("settings.after_password_enough_log")}</p>${nowField()}`,
      tr("settings.turn_off"),
      f => loginSave("PUT", "code", f, { secret: "" }, tr("settings.two_factor_authentication_off")),
    );
  },
  account() {
    const s = loginNow.service || {},
      WHERE = {
        google: ["https://console.cloud.google.com/auth/clients", "Google Cloud", tr("settings.create_client_web_application")],
        github: ["https://github.com/settings/developers", "GitHub", tr("settings.create_oauth_app")],
      };
    const d = fillIn(
      tr("settings.log_account"),
      `<label>${tr("settings.service")} <select name="kind"><option value="google">${"Google"}</option><option value="github">GitHub</option><option value="other">${tr("settings.other_openid_connect")}</option></select></label>` +
        `<p class="small" data-x="where"></p><p class="callout-line" data-x="warn"></p>` +
        `<label>${tr("settings.redirect_url")} <input name="redirect" readonly value="${esc(location.origin)}/oauth/callback"></label>` +
        `<label data-x="issuer">${tr("settings.issuer_url")} <input name="issuer" inputmode="url" placeholder="https://auth.example.com" value="${esc(s.kind === "other" ? s.issuer : "")}"></label>` +
        `<label>${tr("settings.client_id")} <input name="client_id" autocomplete="off" value="${esc(s.client_id || "")}"></label>` +
        `<label>${tr("settings.client_secret")} <input name="client_secret" type="password" autocomplete="off" placeholder="${s.secret ? tr("common.saved") : ""}"></label>${nowField()}` +
        `<p class="callout-line" data-x="switch"></p>`,
      tr("settings.continue"),
      async f => {
        needNow(f);
        const body = Object.fromEntries(["kind", "issuer", "client_id", "client_secret", "current"].map(k => [k, f(k)?.value]));
        location.href = (await post("/api/login/accounts", body)).url;
        await new Promise(() => {});
      },
    );
    const kind = d.querySelector("[name=kind]"),
      x = n => d.querySelector(`[data-x=${n}]`);
    kind.value = s.kind || "google";
    kind.onchange = () => {
      const w = WHERE[kind.value],
        h = location.hostname,
        google =
          kind.value === "google" &&
          !["localhost", "127.0.0.1"].includes(h) &&
          (location.protocol !== "https:" || /^[\d.]+$|:/.test(h) || !h.includes("."));
      x("where").innerHTML = w
        ? w[2].replace("{link}", `<a href="${w[0]}" target="_blank" rel="noopener noreferrer">${w[1]}</a>`) +
          " " +
          tr("settings.enter_redirect_url_get")
        : tr("settings.create_client_nas_tidy");
      x("warn").textContent = google ? tr("settings.google_accepts_only_https") : "";
      x("warn").classList.toggle("hidden", !google);
      x("issuer").classList.toggle("hidden", !!w);
      const other =
        kind.value !== s.kind || (!w && d.querySelector("[name=issuer]").value.trim().replace(/\/+$/, "") !== s.issuer);
      x("switch").textContent = tr("settings.accounts_cant_log_any", { name: s.name });
      x("switch").classList.toggle("hidden", !loginNow.accounts.length || !other);
    };
    kind.onchange();
    d.querySelector("[name=issuer]").oninput = kind.onchange;
    d.querySelector("[name=redirect]").onfocus = e => e.target.select();
  },
  noAccount(b) {
    const name = loginNow.accounts[b.dataset.n],
      last = loginNow.accounts.length < 2 && !loginNow.password && !loginNow.local;
    fillIn(
      tr("settings.remove_account"),
      `<p>${tr("settings.cant_log_any_more", { name: esc(name) })}${last ? " · " + tr("settings.anyone_network_can_then") : ""}</p>${nowField()}`,
      tr("common.remove"),
      f => loginSave("DELETE", "accounts", f, { n: +b.dataset.n, name }, tr("settings.account_removed")),
    );
  },
};
$("#loginRows").onclick = e => e.target.dataset.do && guard(async () => LOGIN[e.target.dataset.do](e.target));
