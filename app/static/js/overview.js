import { $, KIND_NAMES, api, esc, fmt, loaders, state, when } from "./base.js";
import { num, tr } from "./i18n.js";
import { guard } from "./ui.js";
import { load, show, startJob } from "./shell.js";

export const tasks = (done = []) =>
  `<div class="choices">` +
  [
    ["dupes", tr("common.find_duplicates")],
    ["space", tr("setup.see_what_takes_space")],
    ["organize", tr("setup.sort_messy_folder")],
    ["rename", tr("common.clean_up_names")],
    ["media", tr("setup.name_movies_shows")],
    ["jd", tr("setup.file_documents")],
  ]
    .filter(([t]) => !done.includes(t))
    .map(([t, text]) => `<button data-go="${t}"><b>${text}</b></button>`)
    .join("") +
  `</div>`;
$("#scanBtn").onclick = () => startJob("/api/scan");
loaders.overview = async () => {
  const [st, sm, d, ps] = await Promise.all([
    api("/api/status"),
    api("/api/summary"),
    api("/api/dupes?limit=1").catch(() => ({ wasted_total: 0, groups_total: 0 })),
    api("/api/plans").catch(() => []),
  ]);
  const ls = st.last_scan,
    { last } = st.schedule;
  const shares = Object.entries(st.shares || {});
  ["#statCards", "#byType"].forEach(s => $(s).classList.toggle("hidden", !ls));
  $("#overGrid").classList.toggle("grid2", !!ls);
  $("#scanInfo").innerHTML =
    (ls ? tr("overview.scanned", { time: esc(when(ls.finished)) }) : tr("overview.not_scanned_yet")) +
    (shares.length
      ? `<br>${tr("overview.folders", { names: shares.map(([n, p]) => `${esc(n)}<span class="wide"> (${p === n + ":" ? tr("overview.cloud") : esc(p)})</span>`).join(", ") })}`
      : "") +
    (last
      ? `<br>${tr("schedule.last", { time: esc(when(last.time)) })} · ${[
          last.error && esc(last.error),
          last.files !== undefined && tr("common.files_2", { n: last.files }),
          last.sets !== undefined && tr("duplicates.sets_duplicates", { n: last.sets }),
          last.plans && tr("schedule.plans", { n: last.plans }),
        ]
          .filter(Boolean)
          .join(" · ")}`
      : "");
  $("#scanBtn").classList.toggle("hidden", !ls);
  const draft = ps.find(p => p.status === "draft");
  const denied = st.denied || [];
  $("#notices").innerHTML =
    (st.login_notice
      ? `<div class="callout-line info row"><span class="grow">${esc(st.login_notice)}</span>${st.login ? "" : `<button id="loginSet">${tr("common.set_up_login")}</button>`}<button id="loginHide">${tr("overview.dont_show_again")}</button></div>`
      : "") +
    [
      st.notice,
      ls && sm.folders_changed && tr("overview.folders_changed_since_last"),
      (st.gone || []).length &&
        tr("overview.arent_connected_if_dont", { n: st.gone.length, names: st.gone.join(", ") }) +
          (st.docker ? " · " + tr("overview.if_connected_disk_again") : ""),
    ]
      .filter(Boolean)
      .map(t => `<p class="callout-line">${esc(t)}</p>`)
      .join("") +
    (sm.trash_bytes
      ? `<p class="callout-line info">${tr("overview.free_space_delete_folders", {
          size: fmt(sm.trash_bytes),
          folders:
            sm.trash
              .slice(0, 5)
              .map(f => `<code>${esc(f)}</code>`)
              .join(", ") + (sm.trash.length > 5 ? "…" : ""),
        })}</p>`
      : "") +
    (denied.length
      ? `<details class="callout-line"><summary>${tr("overview.folders_cant_read", { n: denied.length })}</summary>${denied.map(esc).join("<br>")}</details>`
      : "") +
    ((st.readonly || []).length
      ? `<details class="callout-line">` +
        `<summary>${tr("overview.files_read_only_folders", { n: st.readonly.length })}</summary>${st.readonly.map(esc).join("<br>")}` +
        `</details>`
      : "");
  if (st.login_notice) {
    if (!st.login) $("#loginSet").onclick = () => show("settings").then(() => $("#loginRows button").focus());
    $("#loginHide").onclick = () =>
      guard(async () => {
        await api("/api/settings", { method: "PUT", body: { login_hint: "off" } });
        await load();
      });
  }
  const bad = st.bad_names || [];
  $("#badNames").classList.toggle("hidden", !bad.length);
  $("#badNames").innerHTML = bad.length
    ? `<details>` +
      `<summary>${tr("overview.files_left_out_because", { n: bad.length })}</summary>${bad.some(p => p.includes("(probably:")) ? `<p class="muted small">${tr("overview.names_usually_come_old", { command: "<code>convmv -f cp1250 -t utf8 --notest</code>", other: "<code>cp1251</code>" })}</p>` : ""}` +
      `<div class="list scroll short">${bad.map(p => `<div class="item"><span class="p"><bdi>${esc(p)}</bdi></span></div>`).join("")}` +
      `</div></details>`
    : "";
  const search = d.search || { min_size: 1, folders: [] },
    only = [
      ...(search.min_size > 1 ? [tr("overview.searched_from", { size: fmt(search.min_size) })] : []),
      ...search.folders.map(esc),
    ];
  const junk = sm.kinds.find(k => k.kind === "junk");
  $("#statCards").innerHTML = [
    [num(sm.files), tr("overview.files"), "space"],
    [fmt(sm.bytes), tr("overview.total_size"), "space"],
    [
      st.hashed ? fmt(d.wasted_total) : "?",
      !st.hashed
        ? tr("overview.duplicates_not_checked_yet")
        : st.dupes_stopped
          ? tr("overview.duplicates_far")
          : [tr("overview.duplicates"), ...only].join(" · "),
      "dupes",
    ],
    [num(junk ? junk.count : 0), tr("overview.junk_files"), "space", "junk"],
  ]
    .map(
      ([v, l, t, at]) =>
        `<a class="card" href="#${t}" ${at ? `data-at="${at}"` : ""}><div class="v">${v}</div><div class="l">${l}</div></a>`,
    )
    .join("");
  $("#statCards [data-at]").onclick = async e => {
    e.preventDefault();
    state.curFolder = "";
    await show("space");
    $("#junk").scrollIntoView();
  };
  const drafts = ps.filter(p => p.status === "draft").length,
    applied = ps.some(p => p.status === "applied" || p.status === "undone");
  const steps = [
    [!!ls, tr("common.scan"), "overview", tr("common.scan")],
    [st.hashed && !st.dupes_stopped, tr("common.find_duplicates"), "dupes", tr("overview.open")],
    [applied || drafts > 0, tr("overview.create_plan"), "organize", tr("overview.open")],
    [
      drafts === 0 && applied,
      drafts ? tr("overview.review_drafts", { n: drafts }) : tr("overview.apply_plan"),
      "plans",
      applied || drafts ? tr("common.review") : "",
    ],
  ];
  const next = steps.findIndex(x => !x[0]);
  $("#nextSteps")
    .closest(".panel")
    .classList.toggle("hidden", next < 0);
  $("#whatNext").classList.toggle("hidden", next >= 0);
  $("#whatNext div").innerHTML = tasks(st.hashed && !d.groups_total && !only.length ? ["dupes"] : []);
  $("#whatNext")
    .querySelectorAll("[data-go]")
    .forEach(b => (b.onclick = () => show(b.dataset.go)));
  $("#nextSteps").innerHTML = steps
    .map(
      ([done, t, tab, act], i) =>
        `<li class="${done ? "done" : i === next ? "next" : ""}">
    <span class="n" aria-hidden="true">${done ? "✓" : i + 1}` +
        `</span><span class="t"><b>${esc(t)}</b>` +
        `</span>
    ${done ? `<span class="sr-only">${tr("common.done")}</span>` : !act ? "" : `<button data-go="${tab}" class="${i === next ? "primary" : ""}" ${tab === "overview" ? "data-job" : ""}>${act}</button>`}` +
        `</li>`,
    )
    .join("");
  $("#nextSteps")
    .querySelectorAll("button[data-go]")
    .forEach(
      b =>
        (b.onclick = () => {
          if (b.dataset.go === "overview") return startJob("/api/scan");
          if (b.dataset.go === "plans" && draft) state.selPlan = draft.id;
          show(b.dataset.go, false, b.dataset.go === "plans" && draft ? "plans/" + draft.id : "");
        }),
    );
  const max = Math.max(1, ...sm.kinds.map(k => k.bytes));
  $("#kindBars").innerHTML =
    sm.kinds
      .map(
        k =>
          `<div class="kbar"><div>${esc(KIND_NAMES[k.kind] || k.kind)}</div><div class="track">` +
          `<div class="fill" style="width:${(100 * k.bytes) / max}%"></div></div>` +
          `<div class="muted">${fmt(k.bytes)} · ${tr("common.files_2", { n: k.count })}</div></div>`,
      )
      .join("") || `<p class="muted">${ls ? tr("overview.scan_found_no_files") : tr("overview.run_scan_see")}</p>`;
};
