// Runs in a web page: scroll what's under (x, y) by dy at once (no smooth scrolling), so
// the live view can show the result straight away. Returns where the page now is.
([x, y, dy]) => {
  let el = document.elementFromPoint(x, y);
  for (; el && el !== document.body && el !== document.documentElement; el = el.parentElement) {
    const style = getComputedStyle(el);
    if (/(auto|scroll|overlay)/.test(style.overflowY) && el.scrollHeight > el.clientHeight + 1) {
      const before = el.scrollTop;
      el.scrollBy({ top: dy, behavior: "instant" });
      if (el.scrollTop !== before) return { inner: true, scroll: window.scrollY };
    }
  }
  window.scrollBy({ top: dy, behavior: "instant" });
  return { inner: false, scroll: window.scrollY };
}
