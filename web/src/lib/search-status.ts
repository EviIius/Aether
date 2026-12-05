import type { components } from "@/lib/api-types";

export const PROVIDER_NAMES: Record<string, string> = {
  ollama: "Ollama Search",
  searxng: "SearXNG",
  exa: "Exa",
  ddgs: "DuckDuckGo",
  brave: "Brave",
};

/** Why a search service isn't working right now, from its last failure. */
export function searchTrouble(
  status: components["schemas"]["SearchStatus"][] | undefined,
  provider: string,
): string | null {
  const row = status?.find((s) => s.provider === provider);
  return row && row.configured && !row.reachable && row.error
    ? row.error
    : null;
}

/** One word for a service's row: set up and working, set up and failing, or not set up. */
export function searchState(
  status: components["schemas"]["SearchStatus"][] | undefined,
  provider: string,
): string {
  const row = status?.find((s) => s.provider === provider);
  if (!row) return "";
  if (!row.configured) return "Not set up";
  return row.reachable ? "Ready" : "Not working";
}
