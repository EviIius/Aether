import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";

export type PushDevice = components["schemas"]["PushDevice"];
export type PushState = components["schemas"]["PushState"];
const DEVICE = "aether.push.device";

export type PushSupport =
  "ready" | "install-first" | "insecure" | "unsupported";

export interface PushEnvironment {
  secure: boolean;
  ios: boolean;
  standalone: boolean;
  serviceWorker: boolean;
  pushManager: boolean;
  notification: boolean;
}

export function environment(): PushEnvironment {
  const ua = navigator.userAgent;
  return {
    secure: window.isSecureContext,
    ios:
      /iPhone|iPad|iPod/.test(ua) ||
      (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1),
    standalone:
      window.matchMedia?.("(display-mode: standalone)").matches ||
      (navigator as Navigator & { standalone?: boolean }).standalone === true,
    serviceWorker: "serviceWorker" in navigator,
    pushManager: "PushManager" in window,
    notification: "Notification" in window,
  };
}

/** Whether this browser can get notifications, and if not, what would fix it. */
export function pushSupport(env: PushEnvironment): PushSupport {
  if (!env.secure) return "insecure";
  // iPhone and iPad only deliver web notifications to apps added to the Home Screen.
  if (env.ios && !env.standalone) return "install-first";
  if (!env.serviceWorker || !env.pushManager || !env.notification)
    return "unsupported";
  return "ready";
}

/** A short name for the device list, from the browser's user agent. */
export function deviceName(ua: string): string {
  if (/iPhone/.test(ua)) return "iPhone";
  if (/iPad/.test(ua)) return "iPad";
  if (/Android/.test(ua)) return "Android phone";
  const browser = /Edg\//.test(ua)
    ? "Edge"
    : /Firefox\//.test(ua)
      ? "Firefox"
      : /Chrome\//.test(ua)
        ? "Chrome"
        : /Safari\//.test(ua)
          ? "Safari"
          : "Browser";
  const os = /Macintosh|Mac OS X/.test(ua)
    ? "Mac"
    : /Windows/.test(ua)
      ? "Windows"
      : /Linux/.test(ua)
        ? "Linux"
        : "";
  return os ? `${os} · ${browser}` : browser;
}

/** The server's public key, as the bytes PushManager.subscribe() wants. */
export function keyBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const padded = base64url.replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded + "=".repeat((4 - (padded.length % 4)) % 4));
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

function sameKey(current: ArrayBuffer | null, publicKey: string) {
  if (!current) return false;
  const want = keyBytes(publicKey);
  const have = new Uint8Array(current);
  return have.length === want.length && have.every((b, i) => b === want[i]);
}

export function thisDevice(): string | null {
  try {
    return localStorage.getItem(DEVICE);
  } catch {
    return null;
  }
}

export async function turnOn(publicKey: string): Promise<PushDevice> {
  const permission = await Notification.requestPermission();
  if (permission !== "granted")
    throw new Error(
      permission === "denied"
        ? "Notifications are blocked for Aether. Allow them in Settings for this app, then try again."
        : "Notifications weren't allowed.",
    );
  const registration = await navigator.serviceWorker.ready;
  let subscription = await registration.pushManager.getSubscription();
  // A subscription made for another server key can't receive this server's notifications.
  if (
    subscription &&
    !sameKey(subscription.options.applicationServerKey, publicKey)
  ) {
    await subscription.unsubscribe();
    subscription = null;
  }
  subscription ??= await registration.pushManager.subscribe({
    userVisibleOnly: true,
    applicationServerKey: keyBytes(publicKey),
  });
  const json = subscription.toJSON();
  const device = await api<PushDevice>("/push/devices", {
    endpoint: json.endpoint,
    keys: json.keys,
    label: deviceName(navigator.userAgent),
  });
  try {
    localStorage.setItem(DEVICE, device.id);
  } catch {
    /* Presence reports need storage; notifications still arrive without it. */
  }
  reportPresence(true);
  return device;
}

export async function turnOff(): Promise<void> {
  const id = thisDevice();
  const registration = await navigator.serviceWorker.getRegistration();
  const subscription = await registration?.pushManager.getSubscription();
  await subscription?.unsubscribe();
  if (id) await api(`/push/devices/${id}`, undefined, "DELETE");
  try {
    localStorage.removeItem(DEVICE);
  } catch {
    /* Nothing to forget. */
  }
}

/** Tell the server whether Aether is on screen, so this device isn't pinged while it is. */
export function reportPresence(visible: boolean) {
  const id = thisDevice();
  if (!id) return;
  const body = JSON.stringify({ device_id: id, visible });
  if (!visible && navigator.sendBeacon) {
    // A page that's going away may not finish a fetch; a beacon still goes out.
    navigator.sendBeacon(
      "/api/push/presence",
      new Blob([body], { type: "application/json" }),
    );
    return;
  }
  void fetch("/api/push/presence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body,
    keepalive: true,
  }).catch(() => {});
}

/** Listeners check for a device when they fire, so turning notifications on later works too. */
export function watchPresence() {
  const report = () => reportPresence(document.visibilityState === "visible");
  report();
  document.addEventListener("visibilitychange", report);
  window.addEventListener("pagehide", () => reportPresence(false));
}
