// Runs in a web page: its visible fields, buttons and links, each tagged with a
// data-aether id for this read. Native fields and the ARIA widgets many sites draw
// instead (Google Forms: role=radio, checkbox, listbox, textbox). See page.py.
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
    const prev = el.previousElementSibling;
    if (prev && !/^(INPUT|SELECT|TEXTAREA|BUTTON)$/.test(prev.tagName)) return clip(prev.innerText, 120);
    return "";
  };
  // The question a control answers: a fieldset's legend, or the heading of the block it sits
  // in. The climb stops at a block holding other questions' fields (a whole form, a list).
  const TYPED = "input:not([type=hidden]):not([type=radio]):not([type=checkbox]):not([type=submit]):not([type=button]), select, textarea, [role=listbox], [role=combobox], [role=textbox]";
  const CHOICE = "input[type=radio], input[type=checkbox], [role=radio], [role=checkbox], [role=switch]";
  const questionOf = (el) => {
    const choice = el.matches(CHOICE);
    let node = el.parentElement;
    for (let depth = 0; node && depth < 10; depth++, node = node.parentElement) {
      if (node.tagName === "FORM" || node === document.body) break;
      if (node.querySelectorAll(TYPED).length > (choice ? 1 : 4)) break;
      if (!choice && node.querySelectorAll(CHOICE).length > 0 && node.querySelectorAll(TYPED).length > 1) break;
      if (node.tagName === "FIELDSET") {
        const legend = node.querySelector("legend");
        if (legend) return clip(legend.innerText, 200);
      }
      const by = (node.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
      if (by.length && /^(radiogroup|group|listitem|list)$/.test(node.getAttribute("role") || "")) {
        const named = clip(by.map(text).join(" "), 200);
        if (named) return named;
      }
      const head = node.querySelector("[role=heading], h1, h2, h3, h4, h5, h6, legend");
      if (head && !head.contains(el) && (head.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) {
        return clip(head.innerText, 200);
      }
    }
    return "";
  };
  const sectionOf = (el) => {
    const heads = Array.from(document.querySelectorAll("h1,h2,h3,h4"));
    let found = "";
    for (const h of heads) {
      if (h.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING) found = h.innerText;
    }
    return clip(found, 120);
  };
  const help = (el) => clip((el.getAttribute("aria-describedby") || "").split(/\s+/).map(text).join(" "), 300);
  document.querySelectorAll("[data-aether]").forEach((el) => el.removeAttribute("data-aether"));
  const fields = [];
  const actions = [];
  let n = 0;
  const tag = (el) => {
    const id = "f" + (++n);
    el.setAttribute("data-aether", id);
    return id;
  };
  const required = (el) => !!(el.required || el.getAttribute("aria-required") === "true");
  const groups = new Map();
  const groupKey = (el) => {
    const group = el.closest("[role=radiogroup], [role=group], fieldset, [role=listitem]") || el.parentElement;
    if (!groups.has(group)) groups.set(group, "aria-group-" + groups.size);
    return groups.get(group);
  };
  const selector = [
    "input", "select", "textarea",
    "[role=radio]", "[role=checkbox]", "[role=switch]", "[role=listbox]", "[role=combobox]",
    "[role=textbox][contenteditable]", "[role=textbox] [contenteditable]",
  ].join(",");
  for (const el of document.querySelectorAll(selector)) {
    const native = /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName);
    if (native) {
      const type = (el.getAttribute("type") || (el.tagName === "INPUT" ? "text" : el.tagName)).toLowerCase();
      if (el.tagName === "INPUT" && ["hidden", "submit", "button", "image", "reset", "file"].includes(type)) continue;
      const choice = ["checkbox", "radio"].includes(type);
      if (!visible(el) && !(choice && el.labels && el.labels.length && visible(el.labels[0]))) continue;
      if (el.disabled || el.readOnly || el.getAttribute("aria-hidden") === "true") continue;
      const question = questionOf(el);
      fields.push({
        id: tag(el), tag: el.tagName.toLowerCase(), type, name: clip(el.name, 120), dom_id: clip(el.id, 120),
        label: labelOf(el), group: choice ? question : "", question,
        section: sectionOf(el), help: help(el),
        autocomplete: clip(el.getAttribute("autocomplete"), 60), placeholder: clip(el.placeholder, 120),
        required: required(el), max_length: el.maxLength > 0 ? el.maxLength : null,
        value: el.tagName === "SELECT" ? el.value : (choice ? (el.checked ? "on" : "") : clip(el.value, 2000)),
        choice: choice ? clip(el.value, 120) : "",
        options: el.tagName === "SELECT" ? Array.from(el.options).slice(0, 300).map((o) => [clip(o.value, 120), clip(o.text, 120)]) : [],
      });
      continue;
    }
    // ARIA widgets. Skip ones inside a native control or another widget already read.
    if (!visible(el) || el.closest("[data-aether]") || el.getAttribute("aria-disabled") === "true") continue;
    const role = el.getAttribute("role") || (el.isContentEditable ? "textbox" : "");
    const question = questionOf(el);
    const base = {
      tag: "aria", name: "", dom_id: clip(el.id, 120), question, section: sectionOf(el), help: help(el),
      autocomplete: "", placeholder: "", required: required(el) || !!(el.closest("[aria-required=true]")),
      max_length: null, options: [],
    };
    if (role === "radio") {
      const label = clip(el.getAttribute("aria-label") || el.getAttribute("data-value") || el.innerText, 200);
      fields.push({ ...base, id: tag(el), type: "radio", name: groupKey(el), label, group: question,
        value: el.getAttribute("aria-checked") === "true" ? "on" : "", choice: label });
    } else if (role === "checkbox" || role === "switch") {
      const label = clip(el.getAttribute("aria-label") || el.getAttribute("data-answer-value") || el.innerText, 200) || question;
      fields.push({ ...base, id: tag(el), type: "checkbox", label, group: question,
        value: el.getAttribute("aria-checked") === "true" ? "on" : "", choice: "" });
    } else if (role === "listbox" || role === "combobox") {
      const options = Array.from(el.querySelectorAll("[role=option]")).slice(0, 300)
        .map((o) => [clip(o.getAttribute("data-value") || o.innerText, 120), clip(o.innerText || o.getAttribute("data-value"), 120)])
        .filter((o) => o[0] || o[1]);
      if (!options.length) continue;
      const chosen = el.querySelector("[role=option][aria-selected=true]");
      fields.push({ ...base, id: tag(el), type: "select", label: labelOf(el) || question, group: "",
        value: chosen ? clip(chosen.getAttribute("data-value") || chosen.innerText, 120) : "", choice: "", options });
    } else if (role === "textbox" || el.isContentEditable) {
      fields.push({ ...base, id: tag(el), type: "textarea", label: labelOf(el) || question, group: "",
        value: clip(el.innerText, 2000), choice: "" });
    }
  }
  const named = (el) => clip(el.getAttribute("aria-label") || el.innerText || el.value || el.title || el.getAttribute("alt"), 120);
  let a = 0;
  for (const el of document.querySelectorAll("button, input[type=submit], input[type=button], input[type=image], [role=button], a[href]")) {
    if (!visible(el) || el.disabled || el.getAttribute("aria-disabled") === "true") continue;
    if (el.closest("[role=listbox], [role=combobox]")) continue;
    if (a >= 80) break;
    const id = "a" + (++a);
    el.setAttribute("data-aether", id);
    const link = el.tagName === "A";
    const submits = !link && !!el.form && (el.type === "submit" || el.type === "image");
    actions.push({ id, kind: link ? "link" : "button", name: named(el), href: link ? el.href : "", submits });
  }
  const frames = Array.from(document.querySelectorAll("iframe")).filter(visible).map((f) => f.src).slice(0, 10);
  const heading = document.querySelector("h1, h2, [role=heading][aria-level='1']");
  return { fields, actions, frames, title: clip(document.title, 200), heading: clip(heading && heading.innerText, 200) };
}
