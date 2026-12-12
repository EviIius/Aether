// Aether for Mac: Aether in its own window. Optional: Aether's browser is Aether's own on
// the server by default, seen the same way here as in any browser (Jake, 11 Dec).
//
// Opt-in (settings.json "browser": true, with the server's WORKBENCH_BROWSER_DESKTOP set):
// the chat is Aether's own page (from the server on this Mac), and Aether's browser is a
// native browser view (Electron's WebContentsView, the same kind Claude's desktop app
// uses) that the chat places over its side panel, so clicking, typing, scrolling and
// selecting are the real thing. The server drives that same view for the model over the
// DevTools protocol, on a port only this Mac can reach (written to aether-desktop.json).
// The browser keeps to the sites Jake lists in Settings › Websites, never reaches this
// Mac itself unless listed, downloads nothing, opens no windows, grants no permissions,
// and asks before a button that finishes something.
"use strict";

const {
  app,
  BaseWindow,
  Menu,
  WebContentsView,
  dialog,
  ipcMain,
  session,
  shell,
} = require("electron");
const fs = require("node:fs");
const path = require("node:path");
const sites = require("./sites.js");

app.setName("Aether");
const HOME = path.join(app.getPath("appData"), "Aether Desktop");
app.setPath("userData", HOME);

function setting(key) {
  try {
    return JSON.parse(fs.readFileSync(path.join(HOME, "settings.json"), "utf8"))[key];
  } catch {
    return undefined;
  }
}

const AETHER = new URL(process.env.AETHER_URL || setting("url") || "http://127.0.0.1:8787/");
const ANNOUNCE = path.join(HOME, "aether-desktop.json");
// The app's own browser view, only when asked for: without it, no DevTools port is open.
const BROWSER = process.env.AETHER_BROWSER === "1" || setting("browser") === true;

if (BROWSER) {
  // The DevTools protocol on this Mac only, on a port Chromium picks; the server reads it
  // from aether-desktop.json. Pages on the web can't use it (Chromium refuses their origins).
  app.commandLine.appendSwitch("remote-debugging-port", process.env.AETHER_DEVTOOLS_PORT || "0");
  app.commandLine.appendSwitch("remote-debugging-address", "127.0.0.1");
}
// Keep drawing behind other windows, so Aether's looks and the phone's view keep working.
app.commandLine.appendSwitch("disable-backgrounding-occluded-windows");
app.commandLine.appendSwitch("disable-renderer-backgrounding");

if (!app.requestSingleInstanceLock()) app.quit();

let win = null; // The window.
let ui = null; // Aether's chat in it.
let view = null; // Aether's browser.

// ---- The sites Jake lists, from the server (cached briefly) ----

let listed = { enabled: false, sites: [], at: 0 };
async function current() {
  if (Date.now() - listed.at < 2000) return listed;
  try {
    const answer = await fetch(new URL("/api/browser/state", AETHER), {
      signal: AbortSignal.timeout(3000),
    });
    const state = await answer.json();
    listed = { enabled: Boolean(state.enabled), sites: state.sites || [], at: Date.now() };
  } catch {
    listed = { ...listed, at: Date.now() };
  }
  return listed;
}

// ---- Aether's browser ----

function guard(browser) {
  const own = browser.webContents.session;
  own.webRequest.onBeforeRequest({ urls: ["<all_urls>"] }, (details, callback) => {
    void (async () => {
      const { enabled, sites: list } = await current();
      const url = details.url;
      if (details.resourceType === "mainFrame") {
        const ok = url.startsWith("about:") || (enabled && sites.allowed(url, list));
        return callback(ok ? {} : { cancel: true });
      }
      callback(sites.loopback(url, list) ? { cancel: true } : {});
    })();
  });
  own.setPermissionRequestHandler((_contents, _permission, answer) => answer(false));
  own.setPermissionCheckHandler(() => false);
  own.on("will-download", (event) => event.preventDefault());
  browser.webContents.setWindowOpenHandler(({ url }) => {
    // One tab: a link that opens a window opens here instead, if it's on the list.
    void current().then(({ enabled, sites: list }) => {
      if (enabled && sites.allowed(url, list)) void browser.webContents.loadURL(url);
    });
    return { action: "deny" };
  });
  browser.webContents.on("will-attach-webview", (event) => event.preventDefault());
  browser.webContents.on("context-menu", (_event, params) => menuFor(params).popup({ window: win }));
}

function menuFor(params) {
  const contents = view.webContents;
  const items = [];
  if (params.linkURL) items.push({ label: "Copy Link", click: () => require("electron").clipboard.writeText(params.linkURL) });
  if (params.isEditable) {
    items.push({ role: "cut" }, { role: "copy" }, { role: "paste" }, { role: "selectAll" });
  } else if (params.selectionText) {
    items.push({ role: "copy" });
  }
  if (items.length) items.push({ type: "separator" });
  items.push(
    { label: "Back", enabled: contents.navigationHistory.canGoBack(), click: () => contents.navigationHistory.goBack() },
    { label: "Forward", enabled: contents.navigationHistory.canGoForward(), click: () => contents.navigationHistory.goForward() },
    { label: "Reload", click: () => contents.reload() },
  );
  return Menu.buildFromTemplate(items);
}

function createBrowser() {
  view = new WebContentsView({
    webPreferences: {
      partition: "persist:aether-browser",
      preload: path.join(__dirname, "browser-preload.js"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      spellcheck: false,
      backgroundThrottling: false,
    },
  });
  view.setBackgroundColor("#ffffff");
  guard(view);
  void view.webContents.loadURL("about:blank");
}

// The window holds two views: Aether's chat, and Aether's browser. While the panel is
// closed the browser sits *under* the chat at a desktop size: out of sight, but still
// drawing, so Aether can read and look at the page (and the phone can watch it). Hiding
// it, or moving it out of the window, would stop it drawing.
// The size the page was last shown at. Parked, it keeps that size, so the page doesn't
// re-lay itself out (and a still picture of it matches what Jake just saw).
let size = { width: 1280, height: 900 };

function park() {
  if (!win || !view) return;
  win.contentView.addChildView(view, 0); // Under the chat: hidden, still drawing.
  view.setBounds({ x: 0, y: 0, ...size });
}

function show(bounds) {
  if (!win || !view) return;
  size = { width: bounds.width, height: bounds.height };
  win.contentView.addChildView(view); // On top of the chat.
  view.setBounds(bounds);
}

function layout() {
  if (!win || !ui) return;
  const { width, height } = win.getContentBounds();
  ui.setBounds({ x: 0, y: 0, width, height });
}

// ---- Aether's window ----

function createWindow() {
  win = new BaseWindow({
    width: 1440,
    height: 920,
    minWidth: 960,
    minHeight: 620,
    title: "Aether",
    show: false,
  });
  ui = new WebContentsView({
    webPreferences: {
      preload: path.join(__dirname, "preload.js"),
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
      backgroundThrottling: false,
      // The Mac's own spellchecker; elsewhere Chromium would download dictionaries.
      spellcheck: process.platform === "darwin",
    },
  });
  if (view) win.contentView.addChildView(view);
  win.contentView.addChildView(ui);
  layout();
  park();
  win.on("resize", layout);
  const contents = ui.webContents;
  let shown = false;
  const reveal = () => {
    if (!shown && win) {
      shown = true;
      win.show();
    }
  };
  contents.once("did-finish-load", reveal);
  setTimeout(reveal, 3000);
  contents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/i.test(url)) void shell.openExternal(url);
    return { action: "deny" };
  });
  contents.on("will-navigate", (event, url) => {
    let origin = "";
    try {
      origin = new URL(url).origin;
    } catch {
      /* Not an address: refused below. */
    }
    if (origin === AETHER.origin || url.startsWith("file:")) return;
    event.preventDefault();
    if (/^https?:/i.test(url)) void shell.openExternal(url);
  });
  contents.on("did-fail-load", (_event, code, _text, url, main) => {
    if (main && code !== -3 && url.startsWith(AETHER.origin)) {
      void contents.loadFile(path.join(__dirname, "offline.html"), { query: { url: AETHER.href } });
    }
  });
  contents.on("did-start-navigation", (details) => {
    if (details.isMainFrame && !details.isSameDocument) park();
  });
  // On a Mac, closing the window hides it: the app keeps running in the Dock, the page
  // in its browser stays live, and Aether on the phone can still show and use it.
  win.on("close", (event) => {
    if (process.platform === "darwin" && !quitting) {
      event.preventDefault();
      park();
      win.hide();
    }
  });
  win.on("closed", () => {
    contents.close();
    win = null;
    ui = null;
  });
  void contents.loadURL(AETHER.href);
}

// The chat tells us where its browser panel is, in CSS pixels of its page.
ipcMain.on("aether:browser-place", (event, rect) => {
  if (!win || !ui || event.sender !== ui.webContents || !view) return;
  if (!rect || !(rect.width > 0) || !(rect.height > 0)) {
    park();
    return;
  }
  const zoom = ui.webContents.getZoomFactor();
  show({
    x: Math.round(rect.x * zoom),
    y: Math.round(rect.y * zoom),
    width: Math.round(rect.width * zoom),
    height: Math.round(rect.height * zoom),
  });
  // Round the page's corners to match the panel's box (Electron 33+).
  const radius = Number(rect.radius);
  if (typeof view.setBorderRadius === "function" && radius >= 0 && radius < 64)
    view.setBorderRadius(Math.round(radius * zoom));
});

ipcMain.on("aether:browser-focus", (event) => {
  if (ui && event.sender === ui.webContents && view) view.webContents.focus();
});

ipcMain.handle("aether:browser-capture", async (event, quality) => {
  if (!ui || event.sender !== ui.webContents || !view) return null;
  const image = await view.webContents.capturePage(undefined, { stayHidden: true, stayAwake: true });
  const q = Math.max(30, Math.min(95, Math.round(Number(quality) || 70)));
  return `data:image/jpeg;base64,${image.toJPEG(q).toString("base64")}`;
});

ipcMain.handle("aether:confirm-press", async (event, { name }) => {
  if (!view || event.sender !== view.webContents) return false;
  const shown = String(name || "").replace(/\s+/g, " ").trim().slice(0, 80) || "this button";
  const form = shown === "the form";
  const { response } = await dialog.showMessageBox(win, {
    type: "question",
    buttons: [form ? "Send It" : `Press ${shown}`, "Don't Press"],
    defaultId: 1,
    cancelId: 1,
    message: form ? "Send this form?" : `Press “${shown}”?`,
    detail: "It finishes something, like sending, signing or paying, and the site may not let you take it back.",
  });
  return response === 0;
});

ipcMain.on("aether:press-at", (event, point) => {
  if (!view || event.sender !== view.webContents) return;
  const x = Math.round(Number(point.x));
  const y = Math.round(Number(point.y));
  for (const type of ["mouseDown", "mouseUp"]) {
    view.webContents.sendInputEvent({ type, x, y, button: "left", clickCount: 1 });
  }
});

// ---- Telling the server where to find the browser ----

function announce(tries = 50) {
  try {
    const port = Number(fs.readFileSync(path.join(HOME, "DevToolsActivePort"), "utf8").split("\n")[0]);
    if (!port) throw new Error("no port yet");
    fs.writeFileSync(
      ANNOUNCE,
      JSON.stringify({ port, pid: process.pid, version: app.getVersion(), aether: AETHER.origin }),
      { mode: 0o600 },
    );
  } catch {
    if (tries > 0) setTimeout(() => announce(tries - 1), 100);
  }
}

function menu() {
  const browserItems = [
    { label: "Back", accelerator: "CmdOrCtrl+[", click: () => view?.webContents.navigationHistory.goBack() },
    { label: "Forward", accelerator: "CmdOrCtrl+]", click: () => view?.webContents.navigationHistory.goForward() },
    { label: "Reload Page", accelerator: "CmdOrCtrl+R", click: () => view?.webContents.reload() },
  ];
  Menu.setApplicationMenu(
    Menu.buildFromTemplate([
      ...(process.platform === "darwin" ? [{ role: "appMenu" }] : []),
      { role: "editMenu" },
      {
        label: "View",
        submenu: [
          { label: "Reload Aether", accelerator: "CmdOrCtrl+Shift+R", click: () => ui?.webContents.reload() },
          { label: "Developer Tools", accelerator: "Alt+CmdOrCtrl+I", click: () => ui?.webContents.toggleDevTools() },
          { type: "separator" },
          { role: "resetZoom" },
          { role: "zoomIn" },
          { role: "zoomOut" },
          { type: "separator" },
          { role: "togglefullscreen" },
        ],
      },
      { label: "Browser", submenu: browserItems },
      { role: "windowMenu" },
    ]),
  );
}

let quitting = false;
app.on("before-quit", () => {
  quitting = true;
});

function reveal() {
  if (!win) createWindow();
  else {
    if (win.isMinimized()) win.restore();
    win.show();
    win.focus();
  }
}

app.on("second-instance", reveal);

app.whenReady().then(() => {
  if (process.platform !== "darwin") {
    // The Mac checks spelling itself; elsewhere Chromium would download dictionaries.
    session.defaultSession.setSpellCheckerEnabled(false);
    session.fromPartition("persist:aether-browser").setSpellCheckerEnabled(false);
  }
  menu();
  if (BROWSER) createBrowser();
  createWindow();
  if (BROWSER) announce();
  app.on("activate", reveal);
});

app.on("window-all-closed", () => {
  // On a Mac the app (and its browser) stays until quit, so Aether can still use the
  // browser from the phone with the window closed.
  if (process.platform !== "darwin") app.quit();
});

app.on("will-quit", () => {
  fs.rmSync(ANNOUNCE, { force: true });
});
