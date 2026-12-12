// Runs in every page of Aether's browser, in its own world (the page can't see it). Jake's
// clicks are his own, but a button that finishes something (Submit, Pay, Sign…) waits
// for his yes in a Mac sheet first, as in the rest of Aether. Pressing Enter in a form
// that would send asks the same way. Sandboxed: only Electron's IPC is available here.
"use strict";

const { ipcRenderer } = require("electron");

// The same words as FINAL in server/app/browser/rules.py (a server test keeps them equal).
const FINAL = /\b(submit\w*|send|pay\w*|purchase|buy|order|check\s*out|checkout|e-?file|file|filing|transmit|sign\w*|authori[sz]e|approve|confirm\w*|agree\w*|accept\w*|delete\w*|remove|cancel\w*|close\s+account|unsubscribe|transfer|withdraw|deposit|book|reserve|apply\s+now|finish\w*|complete\w*|place|donate|enroll|register|log\s*out|sign\s*out|clear\w*|reset|start\s+over|discard)\b/i;
// Signing in finishes nothing; "Sign" alone (a document) and "Sign up" still ask.
const SIGN_IN = /^\s*(sign|log)\s*(in|on)\b/i;

function finishes(name) {
  return FINAL.test(name.replace(SIGN_IN, ""));
}

function clip(text, size) {
  return String(text || "").replace(/\s+/g, " ").trim().slice(0, size);
}

function nameOf(el) {
  return clip(
    el.getAttribute("aria-label") || el.innerText || el.value || el.title || el.getAttribute("alt"),
    120,
  );
}

/** The button or link a click landed on, or an element acting as one. */
function pressable(start) {
  const el = start instanceof Element ? start : start && start.parentElement;
  if (!el) return null;
  const found = el.closest(
    "button, a[href], input[type=submit], input[type=button], input[type=image], input[type=reset], [role=button], [role=link], [role=menuitem]",
  );
  if (found) return found;
  let node = el;
  for (let i = 0; node && node !== document.body && i < 5; i += 1, node = node.parentElement) {
    const acts = node.hasAttribute("onclick") || getComputedStyle(node).cursor === "pointer";
    const text = clip(node.getAttribute("aria-label") || node.innerText, 200);
    if (acts && text && text.length <= 60) return node;
  }
  return null;
}

// After a yes (here, or in Aether on the phone: the server marks the page for one press),
// the press goes through without asking again.
let passUntil = 0;
function passing() {
  if (Date.now() < passUntil) return true;
  const root = document.documentElement;
  const mark = root && root.getAttribute("data-aether-pass");
  if (mark && Math.abs(Date.now() - Number(mark)) < 5000) {
    root.removeAttribute("data-aether-pass");
    passUntil = Date.now() + 1500;
    return true;
  }
  return false;
}

async function ask(name) {
  try {
    return await ipcRenderer.invoke("aether:confirm-press", { name });
  } catch {
    return false;
  }
}

document.addEventListener(
  "click",
  (event) => {
    if (!event.isTrusted || event.button !== 0 || passing()) return;
    const el = pressable(event.target);
    const name = el ? nameOf(el) : "";
    if (!name || !finishes(name)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const { clientX: x, clientY: y } = event;
    void ask(name).then((yes) => {
      if (!yes) return;
      passUntil = Date.now() + 1500;
      ipcRenderer.send("aether:press-at", { x, y });
    });
  },
  true,
);

document.addEventListener(
  "submit",
  (event) => {
    if (passing()) return;
    const submitter = event.submitter || null;
    const name = submitter ? nameOf(submitter) : "";
    if (submitter && name && !finishes(name)) return; // Next, Continue, Search…
    event.preventDefault();
    event.stopImmediatePropagation();
    const form = event.target;
    void ask(name || "the form").then((yes) => {
      if (!yes || !(form instanceof HTMLFormElement)) return;
      passUntil = Date.now() + 1500;
      form.requestSubmit(submitter && form.contains(submitter) ? submitter : undefined);
    });
  },
  true,
);
