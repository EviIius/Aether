import { Fragment } from "react";

type Row = { kind: "head" | "point" | "line"; text: string; deep?: boolean };

/** A line of a table says its cells one after the other; the line under its header is
 * nothing to read. */
const cells = (line: string) =>
  /^\|[\s|:-]+$/.test(line)
    ? ""
    : line
        .split("|")
        .map((cell) => cell.trim())
        .filter(Boolean)
        .join(" · ");

/** "Kind: training": which layout the notes get, for Aether. */
const KIND = /^\W*kind\W+(?:training|meeting)\b/i;

function rowsOf(text: string): Row[] {
  return text.split("\n").flatMap((raw): Row[] => {
    const line = raw.trim();
    if (KIND.test(line)) return [];
    const head = /^#{1,6}\s+(.+)$/.exec(line);
    if (head) return [{ kind: "head", text: head[1]! }];
    const point = /^(?:[-*•]|\d+[.)])\s+(.+)$/.exec(line);
    if (point)
      return [{ kind: "point", text: point[1]!, deep: /^\s{2,}/.test(raw) }];
    const said = line.startsWith("|") ? cells(line) : line;
    return said ? [{ kind: "line", text: said }] : [];
  });
}

/** Its bold words; other signs stay as they were written. */
const Words = ({ text }: { text: string }) =>
  text
    .split(/\*\*(.+?)\*\*/g)
    .map((part, index) =>
      index % 2 ? (
        <strong key={index}>{part}</strong>
      ) : (
        <Fragment key={index}>{part}</Fragment>
      ),
    );

/** What a close reading of a recording put down, before the notes were written from it: who
 * was there, the points in order, who took on what, and the names it heard wrong. */
export function Findings({ text }: { text: string }) {
  return rowsOf(text).map((row, index) => (
    <p key={index} data-row={row.kind} data-deep={row.deep || undefined}>
      <Words text={row.text} />
    </p>
  ));
}
