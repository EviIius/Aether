import { describe, expect, it } from "vitest";
import {
  fileFacts,
  goodbye,
  guessLook,
  lately,
  words,
  type Folder,
  type ProjectFile,
} from "./projects";

const folder: Folder = {
  id: "one",
  name: "Garden co-op",
  count: 0,
  files: 0,
  position: 0,
  icon: "garden",
  color: "green",
  instructions: "",
  created_at: "2026-12-01T09:00:00Z",
  updated_at: "2026-12-01T09:00:00Z",
};
const file: ProjectFile = {
  id: "file",
  filename: "Handbook.pdf",
  mime_type: "application/pdf",
  bytes: 1000,
  tokens: 1000,
  status: "ready",
  along: true,
  shared: false,
  created_at: "2026-12-01T09:00:00Z",
};

describe("a new project's icon", () => {
  it.each([
    ["Garden co-op", "garden", "green"],
    ["Trip to Lisbon", "plane", "blue"],
    ["Trip budget", "plane", "blue"], // The first word that says something.
    ["Q3 risk reporting", "chart", "blue"],
    ["Spanish lessons", "school", "purple"],
    ["TAXES 2026", "money", "green"],
  ])("%s", (name, icon, color) => {
    expect(guessLook(name)).toEqual({ icon, color });
  });
  it("isn't guessed from parts of words", () => {
    for (const name of ["", "Zebra", "Startup", "Cargo", "Happy"])
      expect(guessLook(name)).toBeUndefined();
  });
});

describe("what's said about a file", () => {
  it("has its size, and how the chats have it", () => {
    expect(fileFacts(file)).toBe("750 words · always at hand");
    expect(fileFacts({ ...file, pages: 1 })).toBe("750 words · always at hand");
    expect(fileFacts({ ...file, pages: 184, along: false })).toBe(
      "184 pages · looked up when needed",
    );
    expect(fileFacts({ ...file, status: "reading" })).toBe("Reading it…");
    expect(
      fileFacts({ ...file, status: "failed", problem: "It has a password." }),
    ).toBe("It has a password.");
  });
  it("rounds words the way people would", () => {
    expect([3, 200, 1500, 22_000].map(words)).toEqual([
      "10 words",
      "150 words",
      "1,100 words",
      "17,000 words",
    ]);
  });
});

it("says when a chat was last used in as few words as will do", () => {
  const now = new Date(2026, 11, 22, 18, 0);
  const at = (month: number, day: number, year = 2026) =>
    lately(new Date(year, month, day, 17, 12).toISOString(), now);
  expect(at(11, 22)).toMatch(/^5:12\sPM$/);
  expect(at(11, 21)).toBe("Yesterday");
  expect(at(11, 18)).toBe("Fri");
  expect(at(10, 28)).toBe("Nov 28");
  expect(at(10, 28, 2025)).toBe("Nov 28, 2025");
});

describe("what goes when a project is deleted", () => {
  it.each([
    [{}, "There's nothing in it."],
    [{ count: 1 }, "Its chat goes back to your history."],
    [
      { count: 3, instructions: "Short." },
      "Its 3 chats go back to your history. Its instructions are deleted.",
    ],
    [
      { files: 2, instructions: "Short." },
      "Its instructions and files are deleted, except files that are in your Library too.",
    ],
  ])("%o", (more, text) => {
    expect(goodbye({ ...folder, ...more })).toBe(text);
  });
});
