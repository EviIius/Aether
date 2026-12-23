import { toast } from "sonner";
import { useRuns } from "@/stores/runs";
import { drafts, imageDrafts, keepDrafts } from "./composer-drafts";

/* A new version of Aether. An open page keeps the old one until it's loaded again, so it does
   that by itself once nobody would notice: it's out of sight, or hasn't been touched for a
   while, and nothing in it is unfinished. Until then it offers it. */

const QUIET = 10 * 60_000;
const LOOK = 10 * 60_000;
const UPDATED = "aether-updated";
const RELOADED = "aether-reloaded";

/** What's unfinished that only the page's parts know about: files on their way, a website you
 * and Aether are on. */
const unfinished = new Set<string>();
export const markUnfinished = (what: string, on: boolean) => {
  if (on) unfinished.add(what);
  else unfinished.delete(what);
};

/** Nothing would be lost or interrupted by loading the page again: no unsent words, no answer
 * being written, no open menu or sheet, and nothing that would ask before the page closes (a
 * recording, changes in a file). */
export function nothingToLose() {
  return (
    ![...drafts.values(), ...imageDrafts.values()].some((text) =>
      text.trim(),
    ) &&
    !unfinished.size &&
    !Object.values(useRuns.getState().runs).some(
      (run) => run.stage !== "done",
    ) &&
    !document.querySelector(
      '[role="dialog"], [role="alertdialog"], [role="menu"]',
    ) &&
    window.dispatchEvent(new Event("beforeunload", { cancelable: true }))
  );
}

const session = {
  take(key: string) {
    try {
      const value = sessionStorage.getItem(key);
      sessionStorage.removeItem(key);
      return value;
    } catch {
      return null;
    }
  },
  put(key: string, value: string) {
    try {
      sessionStorage.setItem(key, value);
    } catch {
      // The page still loads again; it only doesn't say so afterwards.
    }
  },
};

export function showUpdateToast(reload: () => void) {
  toast("A new version is available", {
    id: "workbench-update",
    description: "This page switches to it when you're not using it.",
    duration: 15_000,
    action: { label: "Reload", onClick: reload },
  });
}

/** Said once, where the page switched by itself. */
function sayUpdated() {
  if (!session.take(UPDATED)) return;
  const say = () => {
    if (document.hidden) return;
    document.removeEventListener("visibilitychange", say);
    toast("Updated to the newest version", { duration: 4000 });
  };
  document.addEventListener("visibilitychange", say);
  say();
}

const load = () => {
  keepDrafts();
  window.location.reload();
};

/** A part of the page that was never needed until now can't come any more once the version it
 * belongs to is gone from the Mac: the new version has it. */
function onMissingPart(event: Event) {
  const last = Number(session.take(RELOADED) ?? 0);
  // Twice in a row it's something else, and loading again wouldn't help.
  if (Date.now() - last < 30_000) return;
  event.preventDefault();
  session.put(RELOADED, String(Date.now()));
  load();
}

export async function registerPWA() {
  if (!import.meta.env.PROD) return;
  window.addEventListener("vite:preloadError", onMissingPart);
  if (!window.isSecureContext || !("serviceWorker" in navigator)) return;
  let touched = Date.now();
  for (const kind of ["pointerdown", "keydown", "wheel"])
    window.addEventListener(kind, () => (touched = Date.now()), {
      capture: true,
      passive: true,
    });
  const unused = () =>
    (document.hidden || Date.now() - touched > QUIET) && nothingToLose();
  try {
    sayUpdated();
    let controlled = !!navigator.serviceWorker.controller;
    const registration = await navigator.serviceWorker.register("/sw.js", {
      updateViaCache: "none",
    });
    let leaving = false;
    let elsewhere = false; // Another window took the new version already.
    const ready = () =>
      elsewhere ||
      (!!registration.waiting && !!navigator.serviceWorker.controller);
    const go = (byItself = false) => {
      if (leaving) return;
      leaving = true;
      if (byItself) session.put(UPDATED, "1");
      if (registration.waiting)
        registration.waiting.postMessage({ type: "SKIP_WAITING" });
      else load();
    };
    const offer = () => {
      if (!ready()) return;
      if (unused()) go(true);
      else showUpdateToast(() => go());
    };
    navigator.serviceWorker.addEventListener("controllerchange", () => {
      if (leaving) load();
      else if (controlled) {
        elsewhere = true;
        offer();
      }
      controlled = true; // The first one is the installation.
    });
    offer();
    registration.addEventListener("updatefound", () => {
      registration.installing?.addEventListener("statechange", offer);
    });
    const look = () => void registration.update().catch(() => {});
    const settle = () => {
      if (ready() && unused()) go(true);
    };
    window.addEventListener("online", look);
    window.addEventListener("focus", look);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) settle();
      else look();
    });
    setInterval(() => {
      settle();
      if (!document.hidden) look();
    }, LOOK);
  } catch {
    // The online app still works when registration/storage is unavailable.
  }
}
