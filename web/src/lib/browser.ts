import { useUI } from "@/stores/ui";
import { aetherApp } from "./desktop";

/** Wide enough to show Aether's browser beside the chat instead of over it. */
export const BESIDE = "(min-width: 1024px)";

/** Show the browser beside the chat when there's room for it (a computer), without
 * covering the chat on a phone. For when Aether opens or types into a page itself. */
export function revealBrowser() {
  if (aetherApp || window.matchMedia?.(BESIDE).matches)
    useUI.getState().set({ browser: true });
}
