import { expect, it } from "vitest";
import { lastSentence, rehypeCitedSentences } from "./cited-sentences";
type Node = Parameters<ReturnType<typeof rehypeCitedSentences>>[0];
const text = (value: string): Node => ({ type: "text", value });
const el = (
  tagName: string,
  children: Node[],
  properties: Record<string, unknown> = {},
) => ({ type: "element", tagName, children, properties }) satisfies Node;
const cite = () => el("a", [text("cite")], { href: "#cite-1" });
it("finds the sentence before a mark", () => {
  expect(lastSentence("It fell. Then it rose 0.4% to 21,408.")).toBe(
    "Then it rose 0.4% to 21,408",
  );
  expect(lastSentence('He said "no." She left')).toBe("She left");
});
it("gives each citation its own sentence, a table's its row", () => {
  const first = cite();
  const second = cite();
  const cell = cite();
  rehypeCitedSentences()({
    type: "root",
    children: [
      el("p", [
        text("It rose "),
        el("strong", [text("0.4%")]),
        text("."),
        first,
        text(" Then it fell"),
        second,
      ]),
      el("table", [
        el("tr", [el("td", [text("Open")]), el("td", [text("21,300"), cell])]),
      ]),
    ],
  });
  expect(first.properties.dataSentence).toBe("It rose 0.4%");
  expect(second.properties.dataSentence).toBe("Then it fell");
  expect(cell.properties.dataSentence).toBe("Open 21,300");
});
