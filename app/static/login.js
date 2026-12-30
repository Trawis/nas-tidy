const $ = id => document.getElementById(id);
const problem = text => ($("problem").textContent = text);
const offline = on => $("offline").classList.toggle("hidden", !on);

fetch("/api/login")
  .then(r => r.json())
  .then(ways => {
    if (!ways.password && !ways.service) return location.reload();
    $("withPassword").classList.toggle("hidden", !ways.password);
    $("service").classList.toggle("hidden", !ways.service);
    $("service").textContent = $("service").textContent.replace("{name}", ways.service);
    (ways.password ? $("password") : $("service")).focus();
  })
  .catch(() => {
    $("withPassword").classList.remove("hidden");
    offline(true);
  });

$("login").addEventListener("submit", async e => {
  e.preventDefault();
  problem("");
  offline(false);
  for (const x of ["password", "code"]) $(x).removeAttribute("aria-invalid");
  try {
    const r = await fetch("/api/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ password: $("password").value, code: $("code").value }),
    });
    if (r.ok) return location.reload();
    const d = await r.json(),
      first = d.code && $("codeBox").classList.contains("hidden");
    $("codeBox").classList.toggle("hidden", !d.code);
    const field = d.code ? $("code") : $("password");
    if (!first) {
      problem(d.detail);
      field.setAttribute("aria-invalid", "true");
    }
    field.select();
  } catch {
    offline(true);
  }
});
