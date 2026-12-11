// Runs in a web page: where the visible part is, and the words on it, for the model's look.
// Text nodes only, so nothing typed into a field (a password, say) is ever included.
() => {
  const view = window.innerHeight;
  const top = Math.round(window.scrollY);
  const height = Math.max(
    document.documentElement.scrollHeight,
    document.body ? document.body.scrollHeight : 0,
  );
  const parts = [];
  let size = 0;
  let seen = 0;
  if (document.body) {
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    while (walker.nextNode() && size < 1500 && seen < 6000) {
      seen += 1;
      const node = walker.currentNode;
      const text = (node.textContent || "").replace(/\s+/g, " ").trim();
      const parent = node.parentElement;
      if (!text || !parent || parent.closest("script, style, noscript, template")) continue;
      range.selectNodeContents(node);
      const box = range.getBoundingClientRect();
      if (box.width === 0 || box.height === 0 || box.bottom < 0 || box.top > view) continue;
      const style = getComputedStyle(parent);
      if (style.visibility === "hidden" || style.opacity === "0") continue;
      parts.push(text);
      size += text.length + 1;
    }
  }
  return { top, height, view, text: parts.join(" ").slice(0, 1500) };
}
