import { $, api, brk, esc, fmt, loaders, post, saved, saving, splitPath, state, when } from "./base.js";
import { num, tr } from "./i18n.js";
import { act, ask, focusKey, glide, guard, restoreFocus, sentence, toast } from "./ui.js";
import { drafts, jobButtons, load, poll, setHash, show, startJob } from "./shell.js";
import { eye, pvClose } from "./preview.js";

const STATUS = {
  draft: tr("plans.draft"),
  applying: tr("plans.applying"),
  applied: tr("plans.applied"),
  undoing: tr("plans.undoing"),
  undone: tr("plans.undone"),
  discarded: tr("plans.discarded"),
  interrupted: tr("plans.interrupted"),
  unchanged: tr("plans.nothing_changed"),
  partly: tr("plans.partly_undone"),
  pending: tr("plans.waiting"),
  done: tr("common.done"),
  skipped: tr("plans.skipped"),
  error: tr("common.failed"),
  "left out": tr("plans.left_out"),
};
function planStatus(p) {
  const [name, cls = "", text = STATUS[name]] = statusOf(p);
  return [name, cls, text];
}
function statusOf(p) {
  const c = p.counts || {};
  if (p.status === "applying" || p.status === "undoing") return state.lastJobRunning ? [p.status] : ["interrupted", "partial"];
  if (p.status !== "applied") return [p.status];
  const missed = [c.skipped && tr("plans.skipped_2", { n: c.skipped }), c.error && tr("plans.failed", { n: c.error })]
    .filter(Boolean)
    .join(", ");
  if (!c.done) return ["unchanged", "partial"];
  if (c.undone) return ["partly", "partial"];
  return missed ? ["applied", "partial", `${STATUS.applied} · ${missed}`] : ["applied"];
}
const STATUS_TIP = {
  draft: tr("plans.nothing_changed_yet_check"),
  interrupted: tr("plans.nas_tidy_stopped_while"),
  unchanged: tr("plans.every_change_skipped_plan"),
  partly: tr("plans.some_files_couldnt_put"),
};
const statusTip = p => {
  const t = STATUS_TIP[planStatus(p)[0]];
  return t ? `data-tip="${t}"` : "";
};
const moves = (n, kind) => (kind === "rename" ? tr("plans.renames", { n }) : tr("plans.moves", { n }));
const planText = (s, applied, kind) =>
  [
    s.moves && moves(s.moves, kind),
    s.folders && tr("plans.new_folders", { n: s.folders }),
    s.removed &&
      (applied ? tr("plans.empty_folders_removed", { n: s.removed }) : tr("plans.empty_folders_remove", { n: s.removed })),
  ]
    .filter(Boolean)
    .join(", ");
const noMatch = s => tr("plans.files_no_matching_folder", { n: s.unmatched });
const camera = s => tr("plans.photos_videos_keep_their", { n: s.camera });
export const makePlan = async (p, body) => {
  const page = $(".tab.on");
  await saved();
  const r = await finished(await post(p, body));
  return { ...r, here: page === $(".tab.on") };
};
export async function finished(r) {
  if (r.pending) {
    state.jobStarted = performance.now();
    poll();
  }
  while (r.pending) r = await api("/api/planned/" + r.pending);
  return r;
}
export function planMade(r) {
  const s = r.summary;
  if (!r.plan_id)
    throw new Error(
      [
        tr("plans.nothing_change"),
        s.camera
          ? sentence(camera(s))
          : s.skipped
            ? tr("plans.files_skipped_example", { n: s.skipped, example: s.skipped_examples[0] || "" })
            : s.unmatched
              ? sentence(noMatch(s))
              : "",
      ]
        .filter(Boolean)
        .join(" · "),
    );
  toast(
    tr("plans.plan_created", { id: r.plan_id, changes: planText(s, false, r.kind) }) +
      (s.replaced && s.replaced.length ? " · " + tr("plans.replaces_plan", { ids: s.replaced.join(", #") }) : ""),
    false,
    !r.here,
  );
  if (!r.here) return drafts();
  state.selPlan = r.plan_id;
  drafts();
  return show("plans", false, "plans/" + state.selPlan).then(showDetail);
}
const showDetail = () => {
  const top = $("#planDetail").getBoundingClientRect().top;
  if (innerWidth < 980 || top < 0) glide($("#planDetail"));
};
loaders.plans = async () => {
  const fk = focusKey($("#planList"));
  const ps = await api("/api/plans");
  if (state.selPlan && !ps.some(p => p.id === state.selPlan)) {
    state.selPlan = null;
    setHash("plans", true);
  }
  $("#planList").innerHTML = ps.length
    ? `<div class="list">` +
      ps
        .map(
          p =>
            `<div class="item plan ${p.id === state.selPlan ? "sel" : ""}" data-id="${p.id}" role="button" tabindex="0" aria-pressed="${p.id === state.selPlan}">` +
            `<div class="grow"><div><b>#${p.id}</b> ${brk(p.title)}</div>` +
            `<div class="muted small">${when(p.created)} · ${planText(p.summary, p.status === "applied", p.kind) || tr("plans.nothing_do")}` +
            `</div></div><span class="st ${p.status} ${planStatus(p)[1]}" ${statusTip(p)}>${esc(planStatus(p)[2])}</span></div>`,
        )
        .join("") +
      `</div>`
    : `<div class="panel empty">${tr("plans.no_plans_yet")}</div>`;
  $("#plans .split").classList.toggle("wide-right", !!ps.length);
  $("#plans .split").classList.toggle("one", !ps.length);
  restoreFocus($("#planList"), fk);
  $("#planList")
    .querySelectorAll(".plan")
    .forEach(el => {
      el.onclick = async () => {
        state.selPlan = +el.dataset.id;
        setHash("plans/" + state.selPlan);
        await guard(loaders.plans);
        showDetail();
      };
    });
  if (state.selPlan) await planDetail(state.selPlan);
  else {
    $("#planDetail").className = "panel empty";
    $("#planDetail").textContent = tr("plans.select_plan");
  }
};
function opCell(o) {
  if (o.op === "mkdir")
    return `<div class="chg"><span class="op">${tr("plans.new_folder")}</span><span class="b">${esc(o.dst)}</span></div>`;
  if (o.op === "rmdir")
    return `<div class="chg"><span class="op">${tr("plans.remove_empty_folder")}</span><span class="b">${esc(o.dst)}</span></div>`;
  const [sd, sn] = splitPath(o.src),
    [dd, dn] = splitPath(o.dst);
  if (o.quarantine)
    return `<div class="chg"><span class="op">${tr("plans.move", { folder: esc(o.quarantine) })}</span><span class="b">${brk(sn)}</span><span class="f">${brk(sd || "/")}</span></div>`;
  const name =
    sn === dn
      ? `<span class="b">${brk(dn)}</span>`
      : `<span class="a">${brk(sn)}</span><span class="b"><span class="arrow">→</span> ${brk(dn)}</span>`;
  const dir =
    sd === dd
      ? `<span class="f">${brk(dd || "/")}</span>`
      : `<span class="f">${brk(sd || "/")} <span class="arrow">→</span> <b>${brk(dd || "/")}</b></span>`;
  return `<div class="chg">${name}${dir}</div>`;
}
function opRow(o, draft) {
  const size = o.op === "move" ? eye(o.status === "done" ? o.dst : o.src) + fmt(o.size) : "",
    state = draft ? "" : `<span class="st ${esc(o.status)}">${esc(STATUS[o.status] || o.status)}</span>`,
    [folder, name] = o.note?.startsWith("keeps ") ? splitPath(o.note.slice(6)) : [],
    note = !name
      ? sentence(o.note)
      : name === splitPath(o.src)[1]
        ? tr("plans.copy_stays", { folder })
        : tr("plans.copy_stays_2", { folder, name }),
    tick = `<input type="checkbox" data-seq="${o.seq}" ${o.status === "left out" ? "" : "checked"} aria-label="${tr("plans.change", { n: o.seq + 1 })}">`;
  return (
    `<tr class="${o.status === "left out" ? "off" : ""}"><td class="num muted">${draft ? tick : o.seq + 1}</td>` +
    `<td><span class="meta">${size}${state}</span>${opCell(o)}` +
    (o.stale ? `<div class="small warn">${tr("plans.file_changed_moved_will")}</div>` : "") +
    (o.error ? `<div class="small warn">${esc(sentence(o.error))}</div>` : "") +
    (note ? `<div class="small muted">${brk(note)}</div>` : "") +
    `</td><td class="num muted nowrap wide">${size}</td>${draft ? "" : `<td class="wide">${state}</td>`}</tr>`
  );
}
const planUrl = id => `/api/plans/${id}?limit=${planLimit}&find=${encodeURIComponent(planFind)}`;
let planShown = null,
  planFind = "",
  planLimit = 500,
  findT;
let planTicks = 0;
async function planDetail(id) {
  $("#planDetail").classList.add("loading");
  if (planShown !== id) [planShown, planFind, planLimit] = [id, "", 500];
  let p, ticks, asked;
  try {
    do {
      ticks = planTicks;
      await saving;
      p = await api((asked = planUrl(id)));
    } while ((ticks !== planTicks || asked !== planUrl(id)) && id === state.selPlan);
  } catch (e) {
    if (id === state.selPlan) {
      $("#planDetail").className = "panel empty";
      $("#planDetail").textContent = tr("plans.plan_couldnt_loaded");
    }
    throw e;
  }
  const s = p.summary;
  if (id !== state.selPlan) return;
  const draft = p.status === "draft",
    at = document.activeElement,
    had = $("#planDetail").contains(at) && (at.id || "h2"),
    caret = had === "planFind" && [at.selectionStart, at.selectionEnd];
  const notes = [...(s.notes || []), ...(s.camera ? [camera(s)] : [])];
  const more = [
    [s.unmatched, s.unmatched && noMatch(s), s.unmatched_examples],
    [s.same, tr("plans.files_keep_their_name", { n: s.same }), s.same_examples],
    [
      s.skipped,
      draft ? tr("plans.files_will_left_out", { n: s.skipped }) : tr("common.files_left_out", { n: s.skipped }),
      s.skipped_examples,
    ],
  ]
    .filter(x => x[0])
    .map(
      ([n, text, list]) =>
        `<details class="notes"><summary>${esc(sentence(text))}` +
        `</summary>${(list || []).map(x => `<div>${esc(x)}</div>`).join("")}${list && n > list.length ? `<div>${tr("plans.more", { n: n - list.length })}</div>` : ""}` +
        `</details>`,
    )
    .join("");
  const total = Object.values(p.counts).reduce((a, b) => a + b, 0),
    listed = p.found ?? total;
  const [, cls, label] = planStatus(p);
  const cut = !state.lastJobRunning && ["applying", "undoing"].includes(p.status);
  const chosen = () => (s.moves ? `${moves(s.moves, p.kind)} · ${fmt(s.bytes)}` : "");
  const chips = [
    s.folders && tr("plans.new_folders", { n: s.folders }),
    planText({ removed: s.removed }, p.status === "applied"),
    ...Object.entries(p.counts)
      .filter(([k]) => k !== "pending" && !(draft && k === "left out"))
      .map(([k, v]) => `${num(v)} ${STATUS[k] || k}`),
  ].filter(Boolean);
  const moved = p.status === "applied" && (p.trash || []).length,
    rest = p.status === "applied" && (p.counts.skipped || 0) + (p.counts.error || 0);
  $("#planDetail").className = "panel";
  $("#planDetail").innerHTML =
    `<div class="plan-head"><h2 tabindex="-1">#${p.id} ${esc(p.title)}</h2>` +
    `<span class="st ${p.status} ${cls}" ${statusTip(p)}>${esc(label)}</span>
    <span class="actions">` +
    `<a class="button" href="/api/plans/${p.id}/csv" download>${tr("plans.save_csv")}</a>${p.status === "draft" ? `<button class="danger" id="pDiscard" data-job>${tr("plans.discard")}</button><button class="primary" id="pApply" data-job>${tr("plans.apply")}</button>` : ""}
    ${rest ? `<button id="pRetry" data-job>${tr("plans.try_rest_again")}</button>` : ""}
    ${(p.status === "applied" && p.counts.done) || cut ? `<button id="pUndo" data-job>${tr("plans.undo")}</button>` : ""}
    ${["applied", "undone"].includes(p.status) ? `<button class="danger" id="pDelete" data-job>${tr("plans.delete")}</button>` : ""}` +
    `</span>` +
    `</div>
    ${p.stale ? `<p class="callout-line">${tr("plans.files_changed_since_plan", { n: p.stale })}</p>` : ""}
    ${draft && s.split ? `<p class="callout-line">${tr("plans.splits_folders", { n: s.split })}</p>` : ""}
    ${cut ? `<p class="callout-line">${tr("plans.plan_interrupted_undo_reverses")}</p>` : ""}
    ${moved ? `<p class="callout-line info">${tr("plans.files", { folders: p.trash.map(f => `<code>${esc(f)}</code>`).join(", ") })} · ${tr("plans.free_space_delete_folders", { n: p.trash.length })}</p>` : ""}
    <div class="chips"><span class="chip ${s.moves ? "" : "hidden"}" id="pMoves">${esc(chosen())}</span>${chips.map(c => `<span class="chip">${esc(c)}</span>`).join("")}` +
    `<span class="chip ${p.counts["left out"] && draft ? "" : "hidden"}" id="pOut"></span></div>
    ${notes.length ? `<ul class="notes">${notes.map(n => `<li>${esc(sentence(n))}</li>`).join("")}</ul>` : ""}${more}
    ${total > 20 ? `<input id="planFind" type="search" aria-label="${tr("plans.find_plan")}" placeholder="${tr("plans.find_plan")}" value="${esc(planFind)}">` : ""}
    <div class="scroll tall">` +
    `<table aria-label="${tr("plans.changes")}"><thead><tr>` +
    `<th class="num">${draft ? `<input type="checkbox" id="pAll" ${p.counts["left out"] ? "" : "checked"} aria-label="${tr("plans.all_changes")}">` : "#"}` +
    `</th><th>${tr("common.change")}</th><th class="num wide">${tr("plans.size")}</th>${draft ? "" : `<th class="wide">${tr("plans.status")}</th>`}</tr></thead>` +
    `<tbody>
    ${p.ops.map(o => opRow(o, draft)).join("")}` +
    `</tbody></table>` +
    `</div>
    ${listed > p.ops.length ? `<div class="row between">` + `<span class="muted small">${tr("plans.changes_shown_problems_come", { n: p.ops.length, total: listed })}</span>` + `<button id="pMore">${tr("common.show_more")}</button></div>` : planFind ? `<p class="muted small">${tr("plans.changes_found", { n: listed })}</p>` : ""}`;
  const b = id => document.getElementById(id);
  const counted = () => {
    if (!b("pApply")) return;
    const out = p.counts["left out"] || 0;
    $("#pOut").textContent = tr("plans.left_out_2", { n: out });
    $("#pOut").classList.toggle("hidden", !out);
    $("#pMoves").textContent = chosen();
    $("#pMoves").classList.toggle("hidden", !s.moves);
    $("#pAll").checked = !out;
    $("#pAll").indeterminate = out > 0 && !!p.counts.pending;
  };
  jobButtons(state.lastJobRunning);
  if (draft) counted();
  if (had && document.activeElement === document.body) (b(had) || $("#planDetail h2")).focus({ preventScroll: true });
  if (caret) b("planFind")?.setSelectionRange(...caret);
  $("#pAll")?.classList.toggle("hidden", !!planFind);
  if (b("planFind"))
    b("planFind").oninput = e => {
      planFind = e.target.value;
      clearTimeout(findT);
      findT = setTimeout(() => guard(() => planDetail(id)), 300);
    };
  if (draft)
    $("#planDetail tbody").onchange = $("#pAll").onchange = e =>
      guard(async () => {
        planTicks++;
        const all = e.target.id === "pAll",
          boxes = [e.target, ...(e.target.also || [])],
          c = await api(`/api/plans/${p.id}/ops`, {
            method: "PATCH",
            body: { on: e.target.checked, seq: all ? null : boxes.map(x => +x.dataset.seq) },
          }).catch(err => {
            boxes.forEach(x => (x.checked = !e.target.checked));
            counted();
            throw err;
          });
        p.counts = c;
        if (all) return planDetail(id);
        for (const x of boxes) {
          x.closest("tr").classList.toggle("off", !e.target.checked);
          const o = p.ops.find(o => o.seq === +x.dataset.seq);
          if (o.op !== "move") continue;
          s.moves += e.target.checked ? 1 : -1;
          s.bytes += e.target.checked ? o.size || 0 : -(o.size || 0);
        }
        counted();
      });
  b("pMore") &&
    (b("pMore").onclick = () => {
      const n = p.ops.length;
      planLimit += 2000;
      guard(async () => {
        await planDetail(id);
        const row = $("#planDetail tbody").rows[n];
        row && ((row.tabIndex = -1), row.focus({ preventScroll: true }));
      });
    });
  b("pApply") &&
    (b("pApply").onclick = () =>
      guard(async () => {
        await saved();
        if (!p.counts.pending) throw new Error(tr("plans.select_least_one_change"));
        const n = p.counts.pending,
          now = await api(planUrl(p.id)),
          off = new Set(now.ops.filter(o => o.status === "left out").map(o => o.seq));
        if (
          now.status !== "draft" ||
          n !== (now.counts.pending || 0) ||
          [...document.querySelectorAll("#planDetail [data-seq]")].some(x => x.checked === off.has(+x.dataset.seq))
        ) {
          await loaders.plans();
          throw new Error(tr("plans.plan_changed_another_window"));
        }
        if (
          await ask(
            [
              tr("plans.apply_plan", { id: p.id, title: p.title }) + "\n" + tr("plans.makes_changes", { n }),
              planFind && tr("plans.includes_changes_search_doesnt"),
              p.stale && tr("plans.about_will_skipped", { n: p.stale }),
              tr("plans.can_undo_later"),
            ]
              .filter(Boolean)
              .join(" · "),
            tr("plans.apply"),
          )
        )
          (pvClose(), startJob(`/api/plans/${p.id}/apply`));
      }));
  b("pUndo") &&
    (b("pUndo").onclick = async () => {
      const later = (p.newer || []).map(x => "#" + x);
      if (
        await ask(
          tr("plans.undo_plan", { id: p.id, title: p.title }) +
            (later.length ? "\n" + tr("plans.plan_moved_some_files", { n: later.length, names: later.join(", ") }) : ""),
          tr("plans.undo"),
        )
      )
        (pvClose(), startJob(`/api/plans/${p.id}/undo`));
    });
  b("pRetry") && act(b("pRetry"), async () => planMade(await makePlan(`/api/plans/${p.id}/retry`)));
  const gone = b("pDiscard") || b("pDelete");
  gone &&
    (gone.onclick = () =>
      guard(async () => {
        const about = { id: p.id, title: p.title },
          text = draft
            ? tr("plans.discard_plan", about)
            : tr("plans.delete_plan", about) + (p.status === "applied" ? "\n" + tr("plans.files_stay_no_undo") : "");
        if (!(await ask(text, draft ? tr("plans.discard") : tr("plans.delete")))) return;
        try {
          await api(`/api/plans/${p.id}?was=${p.status}`, { method: "DELETE" });
          state.selPlan = null;
          toast(draft ? tr("plans.plan_discarded", about) : tr("plans.plan_deleted", about));
        } finally {
          await load();
          drafts();
          if (document.activeElement === document.body) ($("#planList .plan") || $("#main")).focus({ preventScroll: true });
        }
      }));
}
