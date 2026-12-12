// Runs in a web page before Aether takes a picture for the model: grey boxes over every
// field the user types themselves, so the picture never shows a secret. Removed straight
// after the picture by calling it again with no selectors.
(selectors) => {
  for (const old of document.querySelectorAll("[data-aether-cover]")) old.remove();
  let made = 0;
  for (const selector of selectors) {
    for (const el of document.querySelectorAll(selector)) {
      const box = el.getBoundingClientRect();
      if (!box.width || !box.height) continue;
      const cover = document.createElement("div");
      cover.setAttribute("data-aether-cover", "");
      const style = cover.style;
      style.position = "fixed";
      style.left = `${box.left}px`;
      style.top = `${box.top}px`;
      style.width = `${box.width}px`;
      style.height = `${box.height}px`;
      style.background = "#8a8a8a";
      style.zIndex = "2147483647";
      style.pointerEvents = "none";
      document.documentElement.appendChild(cover);
      made += 1;
    }
  }
  return made;
}
