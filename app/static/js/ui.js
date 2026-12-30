import { $, KIND_NAMES, esc, state } from "./base.js";
import { tr } from "./i18n.js";

export function ask(text, label) {
  const d = document.createElement("dialog");
  d.setAttribute("aria-labelledby", "askText");
  d.innerHTML = `<p id="askText">${esc(text)}</p><div class="row end"><button value="no">${tr("common.cancel")}</button><button value="yes" class="primary">${esc(label)}</button></div>`;
  document.body.append(d);
  d.showModal();
  d.querySelector("button").focus();
  return new Promise(r => {
    d.onclick = e => e.target.value && d.close(e.target.value);
    d.onclose = () => {
      d.remove();
      r(d.returnValue === "yes");
    };
  });
}
export function fillIn(title, html, label, run) {
  const d = document.createElement("dialog");
  d.setAttribute("aria-labelledby", "fillHead");
  d.innerHTML =
    `<h2 id="fillHead">${esc(title)}</h2><div class="form">${html}` +
    `<div class="form-actions"><span class="grow"></span><button>${tr("common.cancel")}</button><button class="primary">${esc(label)}</button></div></div>`;
  document.body.append(d);
  const from = document.activeElement;
  d.onclose = () => {
    d.remove();
    if (!from.isConnected) $("#loginRows button")?.focus();
  };
  const [no, yes] = d.querySelectorAll(".form-actions button");
  no.onclick = () => d.close();
  act(yes, async () => {
    await run(name => d.querySelector(`[name=${name}]`));
    d.close();
  });
  d.showModal();
  (d.querySelector("input:not([hidden], [readonly]), select") || no).focus();
  return d;
}
const tip = document.createElement("div");
tip.id = "tip";
tip.setAttribute("role", "tooltip");
let tipOf = null,
  tipT;
export function hideTip() {
  clearTimeout(tipT);
  tipOf?.removeAttribute("aria-describedby");
  tipOf = null;
  tip.remove();
}
function showTip(el) {
  const text = el.dataset.tip || (el.scrollWidth > el.clientWidth && el.dataset.cut);
  if (el === tipOf && tip.isConnected) return;
  hideTip();
  if (!text || !el.isConnected) return;
  tipOf = el;
  tip.textContent = text;
  (el.closest("dialog") || document.body).append(tip);
  if (el.dataset.tip) el.setAttribute("aria-describedby", "tip");
  const r = el.getBoundingClientRect(),
    t = tip.getBoundingClientRect();
  tip.style.left = Math.max(8, Math.min(innerWidth - t.width - 8, r.left + r.width / 2 - t.width / 2)) + "px";
  tip.style.top = (r.top > t.height + 16 ? r.top - t.height - 6 : r.bottom + 6) + "px";
}
document.addEventListener("mouseover", e => {
  clearTimeout(tipT);
  if (tip.contains(e.target) || !matchMedia("(hover: hover)").matches) return;
  const el = e.target.closest("[data-tip], [data-cut]");
  tipT = setTimeout(() => (el ? showTip(el) : hideTip()), el ? 400 : 200);
});
document.addEventListener("focusin", e => {
  if (!e.target.matches(":focus-visible")) return;
  const el = e.target.closest("[data-tip]") || e.target.closest("label.item")?.querySelector("[data-cut]");
  if (el) showTip(el);
});
document.addEventListener("focusout", hideTip);
document.addEventListener("scroll", hideTip, true);
document.addEventListener("click", hideTip);
document.addEventListener("keydown", e => {
  if (e.key !== "Escape" || !tip.isConnected) return;
  hideTip();
  e.stopImmediatePropagation();
});
let toastT;
export function toast(msg, err, stay) {
  const t = $("#toast");
  clearTimeout(toastT);
  t.dataset.offline = err === "offline" ? "1" : "";
  t.className = err ? "err" : "";
  t.setAttribute("role", err ? "alert" : "status");
  t.setAttribute("aria-live", err ? "assertive" : "polite");
  requestAnimationFrame(() => {
    t.innerHTML =
      `<span>${esc(msg)}</span>` + (err || stay ? `<button class="icon" aria-label="${tr("app.close")}">✕</button>` : "");
    if (err || stay) t.querySelector("button").onclick = () => (t.className = "hidden");
  });
  if (!err && !stay) toastT = setTimeout(() => (t.className = "hidden"), Math.max(4000, 80 * msg.length));
}
document.addEventListener("keydown", e => {
  if (e.key === "Escape") $("#toast").className = "hidden";
});
export async function guard(fn) {
  try {
    return await fn();
  } catch (e) {
    toast(sentence(e.message), e.offline ? "offline" : true);
  }
}
export const sentence = t => {
  t = String(t || "").trim();
  return t && (/^\S+[./]\S/.test(t) ? t : t[0].toUpperCase() + t.slice(1));
};
export const lock = (b, running = state.lastJobRunning) => (b.disabled = !!b.dataset.busy || ("job" in b.dataset && running));
export function need(field, problem) {
  const el = field.matches ? field : $(field),
    text = el.value.trim();
  if (text) return text;
  throw Object.assign(new Error(problem), { field: el });
}
function wrongField(form, text) {
  const quoted = [...text.matchAll(/'([^']+)'/g)].map(m => m[1]);
  return [...form.querySelectorAll("input:not([type=checkbox], [type=radio], [readonly]), textarea")].find(x => {
    const value = x.value.trim().replace(/^\/+|\/+$/g, ""),
      label = form.matches("dialog, #setup") && x.closest("label")?.firstChild.textContent.trim().toLowerCase();
    return (
      x.offsetParent && ((label && text.toLowerCase().includes(label)) || quoted.some(q => (value + "/").startsWith(q + "/")))
    );
  });
}
let wrong = null;
function solved() {
  wrong?.msg.remove();
  wrong?.field?.removeAttribute("aria-invalid");
  wrong = null;
}
export function act(btn, fn) {
  const box = btn.closest(".form-actions, .row, .actions") || btn.parentElement;
  btn.onclick = async () => {
    btn.disabled = true;
    btn.dataset.busy = 1;
    try {
      await fn();
    } catch (e) {
      solved();
      const msg = document.createElement("p"),
        field = e.field || wrongField(btn.closest("dialog, section") || box, e.message);
      wrong = { msg, field };
      msg.className = "form-error";
      msg.setAttribute("role", "alert");
      msg.textContent = sentence(e.message);
      box.after(msg);
      field?.setAttribute("aria-invalid", "true");
      field?.focus();
      msg.scrollIntoView({ block: "nearest" });
    } finally {
      delete btn.dataset.busy;
      lock(btn);
      if (document.activeElement === document.body && btn.offsetParent) btn.focus();
    }
  };
}
document.addEventListener("input", solved);
document.addEventListener("click", e => e.target.closest("button, a") && solved(), true);
export const glide = el =>
  el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
document.addEventListener("keydown", e => {
  if (e.key !== "Enter" || e.isComposing || !e.target.matches("input:not([type=checkbox], [type=radio], [type=file])")) return;
  const b =
    e.target.closest(".browse")?.querySelector("#mdSave") ||
    [...(e.target.closest(".form")?.querySelectorAll("button.primary") || [])].pop();
  if (b && b.offsetParent && !b.disabled) b.click();
});
let lastBox = null;
document.addEventListener("click", e => {
  const box = e.target,
    list = box.type === "checkbox" && box.closest(".list, tbody");
  if (!list) return;
  box.also = [];
  if (e.shiftKey && lastBox !== box && list.contains(lastBox)) {
    const all = [...list.querySelectorAll("input[type=checkbox]:not([data-all], :disabled)")],
      [i, j] = [all.indexOf(lastBox), all.indexOf(box)].sort((a, b) => a - b);
    box.also = all.slice(i, j + 1).filter(x => x !== box && x.checked !== box.checked && x.dataset.k === box.dataset.k);
    box.also.forEach(x => (x.checked = box.checked));
  }
  lastBox = box;
});
export const kindBoxes = el => {
  el.innerHTML +=
    `<select aria-label="${tr("common.file_types")}"><option value="">${tr("common.all")}</option><option value="some">${tr("app.only_some")}</option></select>` +
    `<span class="boxes hidden">${KINDS.map(k => `<label><input type="checkbox" value="${k}"> ${KIND_NAMES[k]}</label>`).join(" ")}</span>`;
  el.querySelector("select").onchange = e => el.querySelector(".boxes").classList.toggle("hidden", !e.target.value);
};
export const tickedKinds = el => {
  if (!el.querySelector("select").value) return [];
  const on = [...el.querySelectorAll("input:checked")].map(i => i.value);
  if (!on.length) throw new Error(tr("app.select_least_one_file"));
  return on;
};
export let qName = "_to_delete";
export function setQName(n) {
  if (n && n !== qName) {
    qName = n;
    document.querySelectorAll(".qname").forEach(e => (e.textContent = n));
  }
}
export const more = (list, load) => () =>
  guard(async () => {
    const n = $(list).children.length;
    await load(true);
    $(list).children[n]?.querySelector("input, button").focus();
  });
export const ticked = sel => [...document.querySelectorAll(`${sel} input:checked:not([data-all])`)].map(i => i.value);
const KINDS = ["image", "video", "document", "spreadsheet", "presentation", "audio", "archive", "other"];
document.addEventListener("keydown", e => {
  const t = e.target;
  if (e.defaultPrevented) return;
  if ((e.key === "Enter" || e.key === " ") && t.getAttribute && t.getAttribute("role") === "button" && t.tagName !== "BUTTON") {
    e.preventDefault();
    t.click();
  }
});
export function focusKey(root) {
  const a = document.activeElement;
  if (!a || !root.contains(a)) return null;
  const row = a.closest("[data-id]");
  if (!row) return null;
  const place = [...row.querySelectorAll("a, button, input, select")].indexOf(a);
  return [row.dataset.id, a.dataset.k || a.dataset.act || "", a.type === "text" && [a.selectionStart, a.selectionEnd], place];
}
export const typing = root => {
  const a = document.activeElement;
  return root.contains(a) && a.type === "text" && a.value !== (a.dataset.sent ?? a.defaultValue);
};
export function asBefore(field) {
  delete field.dataset.sent;
  if (field.options) [...field.options].forEach(o => (o.selected = o.defaultSelected));
  else if (field.type === "checkbox") field.checked = field.defaultChecked;
  else field.value = field.defaultValue;
}
export function restoreFocus(root, key) {
  if (!key) return;
  const row = root.querySelector(`[data-id="${CSS.escape(key[0])}"]`);
  if (!row) return;
  const el = key[1]
    ? row.querySelector(`[data-k="${key[1]}"], [data-act="${key[1]}"]`)
    : row.querySelectorAll("a, button, input, select")[key[3]];
  (el || row).focus();
  if (el && key[2]) el.setSelectionRange(...key[2]);
}
