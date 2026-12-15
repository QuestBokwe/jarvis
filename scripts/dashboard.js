// The only script the dashboard may run (see Content-Security-Policy in dashboard.py).
// Everything works without it, except Copy and the live status box.
document.addEventListener("click", async (ev) => {
  const b = ev.target.closest("[data-copy]");
  if (!b) return;
  const was = b.textContent;
  try {
    await navigator.clipboard.writeText(b.dataset.copy);
    b.textContent = "Copied";
  } catch {
    b.textContent = "Select and copy it by hand";
  }
  setTimeout(() => { b.textContent = was; }, 1500);
});

// One press, one change: a double click must not record something twice.
document.addEventListener("submit", (ev) => {
  if (ev.target.method !== "post") return;
  if (ev.target.dataset.sent) ev.preventDefault();
  ev.target.dataset.sent = "1";
});
addEventListener("pageshow", () => document.querySelectorAll("form[data-sent]").forEach((f) => delete f.dataset.sent));

// Keep the status box current. The server escapes everything in it.
const box = document.getElementById("status");
if (box) {
  setInterval(async () => {
    if (document.hidden) return;
    try {
      const r = await fetch("/status");
      if (r.ok) box.innerHTML = await r.text();
    } catch { /* the server stopped: keep what is shown */ }
  }, 30000);
}
