const names = list => Object.fromEntries(list.split(" ").map(name => [name, "readonly"]));
const browser = names(
  "AbortSignal CSS Event Intl URL cancelAnimationFrame clearTimeout dispatchEvent document fetch getSelection history innerHeight innerWidth localStorage location matchMedia navigator performance requestAnimationFrame scrollTo sessionStorage setInterval setTimeout window",
);
const rules = {
  eqeqeq: ["error", "smart"],
  "no-const-assign": "error",
  "no-dupe-keys": "error",
  "no-import-assign": "error",
  "no-redeclare": "error",
  "no-self-assign": "error",
  "no-undef": "error",
  "no-unreachable": "error",
  "no-unused-vars": ["error", { args: "none", caughtErrors: "none" }],
  "no-var": "error",
  "prefer-const": ["error", { destructuring: "all" }],
};
const files = (files, sourceType, globals) => ({ files, languageOptions: { ecmaVersion: 2024, sourceType, globals }, rules });
export default [files(["app/static/js/*.js"], "module", browser), files(["app/static/login.js"], "script", browser)];
