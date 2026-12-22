import { describe, expect, it } from "vitest";
import { site, sourceDate, sourceName, sourceTitle } from "./source-name";
const page = (domain: string, title = "", site_name = "") => ({
  kind: "page" as const,
  domain,
  title,
  site_name,
});
describe("a source's name", () => {
  it.each([
    [
      page("stockanalysis.com", "Nasdaq 100 | Stock Analysis"),
      "Stock Analysis",
    ],
    [page("wtop.com", "Local news - WTOP News"), "WTOP News"],
    [page("www.denverpost.com", "Snow | The Denver Post"), "The Denver Post"],
    [page("en.wikipedia.org", "Oak - Wikipedia"), "Wikipedia"],
    [page("reginfo.gov", "Pending rule"), "reginfo.gov"],
    [page("docs.example.co.uk", "Help"), "example.co.uk"],
    [page("example.org", "x", "Example Journal"), "Example Journal"],
    // The server fills in the address when a page gives no name.
    [page("example.org", "x", "www.example.org"), "example.org"],
    [
      page("example.org", "x", "A very long name nobody would say"),
      "example.org",
    ],
    [
      { ...page("", "Handbook.pdf"), kind: "document" as const },
      "Handbook.pdf",
    ],
  ])("%o", (source, name) => expect(sourceName(source)).toBe(name));
  it("leaves the site's name out of its title", () => {
    expect(
      sourceTitle(page("stockanalysis.com", "Nasdaq 100 | Stock Analysis")),
    ).toBe("Nasdaq 100");
    expect(sourceTitle(page("wtop.com", "A - B - WTOP News"))).toBe("A - B");
    expect(sourceTitle(page("example.org", "One - Two"))).toBe("One - Two");
    expect(sourceTitle(page("wikipedia.org", "Wikipedia"))).toBe("Wikipedia");
  });
  it("takes the site out of an address", () => {
    expect(site("news.bbc.co.uk")).toBe("bbc.co.uk");
    expect(site("a.b.example.com")).toBe("example.com");
  });
  it("writes dates short", () => {
    const today = new Date(2026, 11, 22);
    expect(sourceDate("2026-12-21", today)).toBe("Dec 21");
    expect(sourceDate("2026-12-21T23:30:00Z", today)).toBe("Dec 21");
    expect(sourceDate("2024-02-03", today)).toBe("Feb 3, 2024");
    expect(sourceDate("yesterday-ish", today)).toBe("");
    expect(sourceDate(null, today)).toBe("");
  });
});
