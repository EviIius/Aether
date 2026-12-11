// Runs in a web page: what a tap at (x, y) would press, so a final button can be confirmed
// first. Returns the button or link under the point, or nothing pressable.
([x, y]) => {
  const clip = (s, n) => (s || "").replace(/\s+/g, " ").trim().slice(0, n);
  const el = document.elementFromPoint(x, y);
  if (!el) return { kind: "none", name: "", href: "" };
  const target = el.closest(
    "button, a[href], input[type=submit], input[type=button], input[type=image], input[type=reset], [role=button], [role=link], [role=menuitem], [role=tab], [role=option]",
  );
  if (!target) {
    // A div or span that acts as a button: it has a click handler or a pointer cursor.
    let node = el;
    for (let i = 0; node && node !== document.body && i < 5; i += 1, node = node.parentElement) {
      const acts = node.hasAttribute("onclick") || getComputedStyle(node).cursor === "pointer";
      const text = clip(node.getAttribute("aria-label") || node.innerText, 200);
      if (acts && text && text.length <= 60) return { kind: "button", name: text, href: "" };
    }
    return { kind: "other", name: "", href: "" };
  }
  const name = clip(
    target.getAttribute("aria-label") || target.innerText || target.value || target.title || target.getAttribute("alt"),
    120,
  );
  const link = target.tagName === "A" || target.getAttribute("role") === "link";
  return { kind: link ? "link" : "button", name, href: target.tagName === "A" ? target.href : "" };
}
