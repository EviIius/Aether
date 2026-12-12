// Runs in Aether's own window (the chat). Gives the page one small bridge: where to show
// the browser (the panel's box), and nothing else. The page is Aether itself.
"use strict";

const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("aetherDesktop", {
  version: 1,
  /** Show Aether's browser over this box of the page (CSS pixels), or hide it (null). */
  place(rect) {
    ipcRenderer.send(
      "aether:browser-place",
      rect
        ? {
            x: Number(rect.x),
            y: Number(rect.y),
            width: Number(rect.width),
            height: Number(rect.height),
            radius: Number(rect.radius ?? 0),
          }
        : null,
    );
  },
  /** A JPEG of the browser's page as a data URL, even while it's out of sight. For the
   * server, which asks through this page: Chromium's own picture needs the page drawing. */
  capture(quality) {
    return ipcRenderer.invoke("aether:browser-capture", Number(quality) || 70);
  },
  /** Give the keyboard to the page in the browser. */
  focus() {
    ipcRenderer.send("aether:browser-focus");
  },
});
