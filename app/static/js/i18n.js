const texts = JSON.parse(document.getElementById("texts").textContent);
const plurals = new Intl.PluralRules(document.documentElement.lang);
export const num = n => (+n || 0).toLocaleString();
export const tr = (name, values = {}) => {
  let text = texts[name];
  if (text.other) text = text[plurals.select(values.n)] || text.other;
  return text.replace(/\{(\w+)\}/g, (all, key) => {
    const value = values[key];
    return typeof value === "number" && ["n", "total"].includes(key) ? num(value) : (value ?? all);
  });
};
