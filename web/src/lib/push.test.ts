import { describe, expect, it } from "vitest";
import {
  deviceName,
  keyBytes,
  pushSupport,
  type PushEnvironment,
} from "./push";

const desktop: PushEnvironment = {
  secure: true,
  ios: false,
  standalone: false,
  serviceWorker: true,
  pushManager: true,
  notification: true,
};

describe("phone notifications", () => {
  it("says what a browser needs before it can get notifications", () => {
    expect(pushSupport(desktop)).toBe("ready");
    expect(pushSupport({ ...desktop, secure: false })).toBe("insecure");
    // iPhone Safari only notifies Home Screen apps.
    expect(pushSupport({ ...desktop, ios: true })).toBe("install-first");
    expect(pushSupport({ ...desktop, ios: true, standalone: true })).toBe(
      "ready",
    );
    expect(pushSupport({ ...desktop, pushManager: false })).toBe("unsupported");
  });

  it("names devices the way people do", () => {
    expect(
      deviceName(
        "Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/19.1 Mobile/15E148 Safari/604.1",
      ),
    ).toBe("iPhone");
    expect(
      deviceName(
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36",
      ),
    ).toBe("Mac · Chrome");
    expect(
      deviceName(
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0",
      ),
    ).toBe("Windows · Edge");
  });

  it("turns the server key into the 65 bytes PushManager wants", () => {
    const raw = new Uint8Array(65).map((_, i) => (i * 37) % 256);
    raw[0] = 4;
    const encoded = btoa(String.fromCharCode(...raw))
      .replace(/\+/g, "-")
      .replace(/\//g, "_")
      .replace(/=+$/, "");
    expect(Array.from(keyBytes(encoded))).toEqual(Array.from(raw));
  });
});
