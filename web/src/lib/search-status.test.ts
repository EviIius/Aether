import { describe, expect, it } from "vitest";
import { PROVIDER_NAMES, searchState, searchTrouble } from "./search-status";

describe("search status", () => {
  const status = [
    {
      provider: "ollama",
      configured: true,
      reachable: false,
      error: "Ollama Search key rejected (HTTP 401)",
    },
    { provider: "exa", configured: true, reachable: true, error: null },
    {
      provider: "brave",
      configured: false,
      reachable: false,
      error: null,
    },
  ];

  it("says why a configured service is failing", () => {
    expect(searchTrouble(status, "ollama")).toBe(
      "Ollama Search key rejected (HTTP 401)",
    );
  });

  it("stays quiet for working or unconfigured services", () => {
    expect(searchTrouble(status, "exa")).toBeNull();
    expect(searchTrouble(status, "brave")).toBeNull();
    expect(searchTrouble(undefined, "exa")).toBeNull();
  });

  it("labels each row in one word", () => {
    expect(searchState(status, "ollama")).toBe("Not working");
    expect(searchState(status, "exa")).toBe("Ready");
    expect(searchState(status, "brave")).toBe("Not set up");
    expect(searchState(undefined, "exa")).toBe("");
  });

  it("names every service", () => {
    expect(Object.keys(PROVIDER_NAMES).sort()).toEqual(
      ["brave", "ddgs", "exa", "ollama", "searxng"].sort(),
    );
  });
});
