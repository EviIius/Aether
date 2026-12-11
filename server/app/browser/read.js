// Runs in a web page: its visible fields, buttons and links, each tagged with a
// data-aether id for this read. See page.py.
() => {
  const clip = (s, n) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);
  const visible = (el) => {
    if (!el.isConnected) return false;
    const style = getComputedStyle(el);
    if (style.visibility === "hidden" || style.display === "none") return false;
    const box = el.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && el.getClientRects().length > 0;
  };
  const text = (id) => clip((document.getElementById(id) || {}).innerText, 200);
  const labelOf = (el) => {
    const by = (el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    if (by.length) return clip(by.map(text).join(" "), 200);
    if (el.labels && el.labels.length) return clip(Array.from(el.labels).map((l) => l.innerText).join(" "), 200);
    if (el.getAttribute("aria-label")) return clip(el.getAttribute("aria-label"), 200);
    if (el.title) return clip(el.title, 200);
    if (el.placeholder) return clip(el.placeholder, 200);
    let prev = el.previousElementSibling;
    if (prev && !/^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(prev.tagName)) return clip(prev.innerText, 120);
    return "";
  };
  const sectionOf = (el) => {
    const set = el.closest("fieldset");
    const legend = set && set.querySelector("legend");
    if (legend) return clip(legend.innerText, 120);
    let node = el;
    const heads = Array.from(document.querySelectorAll("h1,h2,h3,h4"));
    let found = "";
    for (const h of heads) {
      if (h.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING) found = h.innerText;
    }
    return clip(found, 120);
  };
  const groupLabel = (el) => {
    const set = el.closest("fieldset");
    const legend = set && set.querySelector("legend");
    if (legend) return clip(legend.innerText, 200);
    const group = el.closest("[role=radiogroup],[role=group]");
    if (group) return labelOf(group) || clip(group.getAttribute("aria-label"), 200);
    return "";
  };
  document.querySelectorAll("[data-aether]").forEach((el) => el.removeAttribute("data-aether"));
  const fields = [];
  const actions = [];
  let n = 0;
  const controls = document.querySelectorAll("input, select, textarea");
  for (const el of controls) {
    const type = (el.getAttribute("type") || (el.tagName === "INPUT" ? "text" : el.tagName)).toLowerCase();
    if (el.tagName === "INPUT" && ["hidden", "submit", "button", "image", "reset", "file"].includes(type)) continue;
    if (!visible(el) && !(["checkbox", "radio"].includes(type) && el.labels && el.labels.length && visible(el.labels[0]))) continue;
    if (el.disabled || el.readOnly) continue;
    const id = "f" + (++n);
    el.setAttribute("data-aether", id);
    const item = {
      id, tag: el.tagName.toLowerCase(), type, name: clip(el.name, 120), dom_id: clip(el.id, 120),
      label: labelOf(el), group: ["radio", "checkbox"].includes(type) ? groupLabel(el) : "",
      section: sectionOf(el), help: clip((el.getAttribute("aria-describedby") || "").split(/\s+/).map(text).join(" "), 300),
      autocomplete: clip(el.getAttribute("autocomplete"), 60), placeholder: clip(el.placeholder, 120),
      required: !!(el.required || el.getAttribute("aria-required") === "true"),
      max_length: el.maxLength > 0 ? el.maxLength : null,
      value: el.tagName === "SELECT" ? el.value : (["checkbox", "radio"].includes(type) ? (el.checked ? "on" : "") : clip(el.value, 2000)),
      choice: ["checkbox", "radio"].includes(type) ? clip(el.value, 120) : "",
      options: el.tagName === "SELECT" ? Array.from(el.options).slice(0, 300).map((o) => [clip(o.value, 120), clip(o.text, 120)]) : [],
    };
    fields.push(item);
  }
  const named = (el) => clip(el.getAttribute("aria-label") || el.innerText || el.value || el.title || el.getAttribute("alt"), 120);
  let a = 0;
  for (const el of document.querySelectorAll("button, input[type=submit], input[type=button], input[type=image], [role=button], a[href]")) {
    if (!visible(el) || el.disabled || el.getAttribute("aria-disabled") === "true") continue;
    if (a >= 80) break;
    const id = "a" + (++a);
    el.setAttribute("data-aether", id);
    const link = el.tagName === "A";
    const submits = !link && !!el.form && (el.type === "submit" || el.type === "image");
    actions.push({ id, kind: link ? "link" : "button", name: named(el), href: link ? el.href : "", submits });
  }
  const frames = Array.from(document.querySelectorAll("iframe")).filter(visible).map((f) => f.src).slice(0, 10);
  const heading = document.querySelector("h1, h2");
  return { fields, actions, frames, title: clip(document.title, 200), heading: clip(heading && heading.innerText, 200) };
}
