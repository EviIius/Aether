// Runs in a web page: the field that has the keyboard, so the app can say where typing goes
// and hide what's typed into a password field. Also the button Enter would press there.
() => {
  const clip = (s, n) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);
  const el = document.activeElement;
  if (!el || el === document.body || el === document.documentElement) return null;
  const editable = el.matches("input, textarea, [role=textbox]") || el.isContentEditable;
  if (!editable) return null;
  const type = (el.getAttribute("type") || (el.tagName === "INPUT" ? "text" : el.tagName)).toLowerCase();
  if (["checkbox", "radio", "submit", "button", "image", "reset", "file", "hidden"].includes(type)) return null;
  const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
    .map((id) => (document.getElementById(id) || {}).innerText || "").join(" ");
  const label = clip(
    by || (el.labels && el.labels.length ? el.labels[0].innerText : "") || el.getAttribute("aria-label") || el.placeholder || el.title || el.name,
    120,
  );
  let send = "";
  const form = el.form || el.closest("form");
  if (form && el.tagName === "INPUT") {
    const button = form.querySelector("button[type=submit], button:not([type]), input[type=submit], input[type=image]");
    send = button ? clip(button.getAttribute("aria-label") || button.innerText || button.value, 120) || "the form" : "the form";
  }
  return { type, label, autocomplete: clip(el.getAttribute("autocomplete"), 60), name: clip(el.name, 120), id: clip(el.id, 120), send };
}
