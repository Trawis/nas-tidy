import "./folders.js";
import "./preview.js";
import "./plans.js";
import "./overview.js";
import "./dupes.js";
import "./space.js";
import "./organize.js";
import "./media.js";
import "./jd.js";
import "./ai.js";
import "./settings.js";
import "./setup.js";
import { api, state } from "./base.js";
import { drafts, poll, route, show } from "./shell.js";

poll();
drafts();
api("/api/status").then(
  s => {
    state.appStatus = s;
    s.setup ? show("setup", true) : route(true);
  },
  () => route(true),
);
window.addEventListener("hashchange", () => route());
api("/api/browse")
  .then(d => {
    const f = d.folders.find(x => x !== "homes");
    if (!d.folders.includes("homes") && f)
      document
        .querySelectorAll("input.folder")
        .forEach(i => (i.placeholder = i.placeholder.replace(/homes\/anna\/Drive|photo(?=\/)/, f)));
  })
  .catch(() => {});
