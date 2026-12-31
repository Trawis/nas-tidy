import { FOLDER, api, esc, splitPath } from "./base.js";
import { tr } from "./i18n.js";
import { sentence } from "./ui.js";

const nameOf = p => esc(splitPath(p)[1]) || tr("common.all_folders");
export const crumbs = p =>
  ["", ...(p ? p.split("/").map((_, i, a) => a.slice(0, i + 1).join("/")) : [])]
    .map(x =>
      x === p
        ? `<b tabindex="-1" aria-current="page">${nameOf(x)}</b>`
        : `<button type="button" data-p="${esc(x)}">${nameOf(x)}</button>`,
    )
    .join("");
export function pickFolder(start, chosen, none = tr("common.all_folders")) {
  const ticked = new Set(chosen),
    above = f => [...ticked].some(t => f.startsWith(t + "/")),
    d = document.createElement("dialog");
  d.className = "pick";
  d.innerHTML =
    `<h2 id="pickHead">${chosen ? tr("folders.choose_folders") : tr("folders.choose_folder")}</h2><div class="crumbs"></div><div class="list scroll"></div><div class="chips"></div>` +
    `<div class="row end"><button value="no">${tr("common.cancel")}</button><button value="yes" class="primary" disabled>${tr("folders.choose")}</button></div>`;
  d.setAttribute("aria-labelledby", "pickHead");
  let at = "",
    asked = 0;
  const open = async (p, n) => {
    const sub = (await api("/api/browse?text=" + encodeURIComponent(p && p + "/"))).folders.filter(f => splitPath(f)[0] === p);
    if (n !== asked) return;
    at = p;
    d.querySelector(".crumbs").innerHTML = crumbs(p);
    d.querySelector(".list").innerHTML =
      sub
        .map(
          f =>
            (chosen
              ? `<div class="item"><input type="checkbox" data-t="${esc(f)}" aria-label="${esc(f)}" ${ticked.has(f) || above(f) ? "checked" : ""} ${above(f) ? "disabled" : ""}>`
              : "") +
            `<div class="item click" role="button" tabindex="0" data-p="${esc(f)}">${FOLDER} <span class="p">${nameOf(f)}</span></div>` +
            (chosen ? "</div>" : ""),
        )
        .join("") || `<p class="muted">${tr("folders.no_folders")}</p>`;
    if (chosen) return drawTicked();
    const yes = d.querySelector(".primary");
    yes.disabled = !p;
    yes.textContent = p ? tr("folders.choose_2", { folder: splitPath(p)[1] }) : tr("folders.choose");
  };
  const drawTicked = () => {
    const yes = d.querySelector(".primary");
    yes.disabled = false;
    yes.textContent = ticked.size ? tr("folders.choose_n", { n: ticked.size }) : none;
    d.querySelector(".chips").innerHTML = [...ticked]
      .map(
        t =>
          `<span class="chip">${esc(t)} <button data-off="${esc(t)}" aria-label="${tr("folders.remove", { folder: esc(t) })}">✕</button></span>`,
      )
      .join("");
  };
  const go = async p => {
    const n = ++asked;
    try {
      const [up] = splitPath(p);
      if (p && p === start && !(await api("/api/browse?text=" + encodeURIComponent(up && up + "/"))).folders.includes(p)) p = "";
      await open(p, n);
      if (n === asked) (d.querySelector(".item.click") || d.querySelector(".primary")).focus();
    } catch (e) {
      if (n !== asked) return;
      d.querySelector(".list").innerHTML = `<p class="error" role="alert">${esc(sentence(e.message))}</p>`;
    }
  };
  document.body.append(d);
  d.showModal();
  return new Promise(done => {
    go(start);
    d.onchange = e => {
      const t = e.target.dataset.t;
      if (!e.target.checked) ticked.delete(t);
      else {
        ticked.forEach(x => x.startsWith(t + "/") && ticked.delete(x));
        ticked.add(t);
      }
      drawTicked();
    };
    d.onclick = e => {
      const to = e.target.closest("[data-p]"),
        off = e.target.dataset.off;
      if (to) {
        e.preventDefault();
        go(to.dataset.p);
      } else if (off) {
        ticked.delete(off);
        go(at);
      } else if (e.target.matches("button") && e.target.value) d.close(e.target.value);
    };
    d.onclose = () => {
      d.remove();
      done(d.returnValue !== "yes" ? null : chosen ? [...ticked].sort() : at);
    };
  });
}
export function withBrowse(input) {
  const box = document.createElement("span"),
    b = document.createElement("button");
  input.setAttribute("aria-label", input.getAttribute("aria-label") || input.closest("label").firstChild.textContent.trim());
  box.className = "browse";
  input.replaceWith(box);
  b.type = "button";
  b.textContent = tr("folders.browse");
  b.onclick = async e => {
    e.preventDefault();
    const p = await pickFolder(input.value.trim().replace(/\/+$/, ""));
    b.focus();
    if (p === null) return;
    input.value = p;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
  };
  box.append(input, b);
  try {
    if (!input.id) return;
    input.value ||= sessionStorage.getItem(input.id) || "";
    input.addEventListener("change", () => sessionStorage.setItem(input.id, input.value));
  } catch {}
}
document.querySelectorAll("input.folder").forEach(withBrowse);
const folderList = document.createElement("div");
folderList.className = "folder-menu";
folderList.id = "folderMenu";
folderList.setAttribute("role", "listbox");
let folderListOf = null,
  folderListT;
const isFolder = el => el.matches?.("input.folder");
function closeFolderList() {
  clearTimeout(folderListT);
  folderListOf?.setAttribute("aria-expanded", "false");
  folderListOf?.removeAttribute("aria-activedescendant");
  folderListOf = null;
  folderList.remove();
}
async function openFolderList(input) {
  const typed = input.value,
    text = typed.trim().normalize("NFC").toLowerCase(),
    d = await api("/api/browse?text=" + encodeURIComponent(typed)).catch(() => ({ folders: [] }));
  if (document.activeElement !== input || input.value !== typed) return;
  const found = d.folders.filter(
    f => (f + "/").normalize("NFC").toLowerCase().includes(text) && f !== typed.trim().replace(/\/+$/, ""),
  );
  closeFolderList();
  if (!found.length) return;
  folderList.innerHTML = found
    .slice(0, 100)
    .map((f, i) => {
      const [up, name] = splitPath(f);
      return `<div role="option" id="folder${i}" data-p="${esc(f)}">${FOLDER}<span><span class="muted">${up && esc(up) + "/"}</span>${esc(name)}</span></div>`;
    })
    .join("");
  folderListOf = input;
  for (const [k, v] of [
    ["role", "combobox"],
    ["aria-controls", folderList.id],
    ["aria-expanded", "true"],
  ])
    input.setAttribute(k, v);
  input.closest(".browse").append(folderList);
  folderList.scrollTop = 0;
}
function chooseFolder(p) {
  const input = folderListOf;
  closeFolderList();
  input.value = p;
  for (const type of ["input", "change"]) input.dispatchEvent(new Event(type, { bubbles: true }));
}
folderList.onmousedown = e => e.preventDefault();
folderList.onclick = e => {
  e.preventDefault();
  e.stopPropagation();
  const o = e.target.closest("[data-p]");
  if (o) chooseFolder(o.dataset.p);
};
document.addEventListener("input", e => {
  if (!isFolder(e.target) || !e.isTrusted) return;
  clearTimeout(folderListT);
  folderListT = setTimeout(() => openFolderList(e.target), 150);
});
document.addEventListener(
  "click",
  e => isFolder(e.target) && (folderListOf === e.target ? closeFolderList() : openFolderList(e.target)),
);
document.addEventListener("focusout", closeFolderList);
document.addEventListener(
  "keydown",
  e => {
    if (!isFolder(e.target) || e.isComposing) return;
    const all = [...folderList.children],
      at = all.findIndex(o => o.ariaSelected === "true"),
      step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (step && !folderListOf) openFolderList(e.target);
    else if (step) {
      const to = all.at((Math.max(at, step > 0 ? -1 : 0) + step) % all.length);
      all.forEach(o => (o.ariaSelected = String(o === to)));
      e.target.setAttribute("aria-activedescendant", to.id);
      to.scrollIntoView({ block: "nearest" });
    } else if (folderListOf && e.key === "Enter" && at >= 0) chooseFolder(all[at].dataset.p);
    else if (folderListOf && e.key === "Escape") closeFolderList();
    else return;
    e.preventDefault();
    e.stopPropagation();
  },
  true,
);
