/** The Aether app on the Mac (desktop/, Electron) gives its window this bridge. With it,
 * Aether's browser is a real browser view the app lays over the browser panel. */
export type AetherApp = {
  version: number;
  /** Show the browser over this box (CSS pixels of this page), or tuck it away (null). */
  place(
    rect: {
      x: number;
      y: number;
      width: number;
      height: number;
      /** Corner rounding, to match the box. */
      radius?: number;
    } | null,
  ): void;
  /** Give the keyboard to the page in the browser. */
  focus(): void;
};

export const aetherApp: AetherApp | undefined =
  typeof window === "undefined"
    ? undefined
    : (window as unknown as { aetherDesktop?: AetherApp }).aetherDesktop;
