import { describe, expect, it } from "vitest";
import { callout, rehypeCallouts } from "./callouts";

type Node = Parameters<typeof callout>[0];
const text = (value: string): Node => ({ type: "text", value });
const element = (tagName: string, children: Node[]): Node => ({
  type: "element",
  tagName,
  properties: {},
  children,
});
const quote = (...paragraphs: Node[][]): Node =>
  element(
    "blockquote",
    paragraphs.flatMap((children) => [text("\n"), element("p", children)]),
  );
const words = (node: Node): string =>
  node.value ?? (node.children ?? []).map(words).join("");

describe("callouts", () => {
  it("turns a marked quote into a titled box, keeping the rest of its lines", () => {
    const node = quote([
      text("[!NOTE] Note on the transcript\nNo speaker labels."),
    ]);
    expect(callout(node)).toBe(true);
    expect(node.properties).toMatchObject({
      className: ["callout"],
      dataCallout: "note",
    });
    const [title, ...rest] = node.children!;
    expect(title!.properties).toEqual({ className: ["callout-title"] });
    expect(words(title!)).toBe("Note on the transcript");
    expect(rest.map(words).join("").trim()).toBe("No speaker labels.");
  });

  it("gives the kind's own title when none is written, and drops an empty first line", () => {
    const node = quote(
      [text("[!caution]")],
      [text("Keep it within the team.")],
    );
    callout(node);
    expect(node.properties?.dataCallout).toBe("caution");
    expect(words(node.children![0]!)).toBe("Caution");
    expect(node.children!.filter((c) => c.tagName === "p")).toHaveLength(2);
    expect(words(node).includes("[!")).toBe(false);
  });

  it("keeps formatting in the title and maps aliases", () => {
    const node = quote([
      text("[!INFO] "),
      element("strong", [text("Bold title")]),
      text("\nBody"),
    ]);
    callout(node);
    expect(node.properties?.dataCallout).toBe("note");
    expect(node.children![0]!.children![1]!.tagName).toBe("strong");
  });

  it("leaves ordinary quotes alone, anywhere in the tree", () => {
    const plain = quote([text("Just a quote [!NOTE] later")]);
    const marked = quote([text("[!TIP] Try this")]);
    const tree = element("root", [element("div", [plain, marked])]);
    rehypeCallouts()(tree);
    expect(plain.properties).toEqual({});
    expect(marked.properties?.dataCallout).toBe("tip");
  });
});
