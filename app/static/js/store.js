import { api } from "./base.js";

export let settings;
export const takeSettings = s => (settings = settings ? { ...s, rules: settings.rules, outline: settings.outline } : s);
export const loadSettings = async () => takeSettings(await api("/api/settings"));
export const unsure = {};
export const known = (key, base, text) => {
  const sent = unsure[key] || [];
  unsure[key] = [...sent, text].slice(-5);
  return [base, ...sent];
};
export async function saveText(key, text) {
  const s = await api("/api/settings", {
    method: "PUT",
    body: { [key]: text, was: { [key]: known(key, settings[key], text) } },
  });
  delete unsure[key];
  takeSettings(s)[key] = s[key];
}
