import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import {
  box,
  card,
  choose,
  each,
  frame,
  middle,
  on,
  pull,
  thing,
} from "./deck";
import { emptied, open, phone, show, tool } from "./document";
import { settle } from "./helpers";

// Tables on slides: put there, and with other rows and columns. The invented rota of a garden co-op
// has a look for its first row and for every second one.

test.beforeEach(({ request }) => emptied(request));

const rota = { name: "season.pptx" };
const grids = (reader: Locator) =>
  reader.locator('.slide-surface > [data-kind="table"]');
const cell = (table: Locator, row: number, column: number) =>
  table.locator("tr").nth(row).locator(".slide-cell").nth(column);

/** What a table shows: the words in its cells, and their grounds and how heavy the letters are. */
const wordsIn = (table: Locator) =>
  table
    .locator("tr")
    .evaluateAll((rows) =>
      rows.map((row) =>
        [...(row as HTMLTableRowElement).cells].map((one) =>
          one.innerText.trim(),
        ),
      ),
    );
const looksOf = (table: Locator) =>
  table.locator("tr").evaluateAll((rows) =>
    rows.map((row) =>
      [...(row as HTMLTableRowElement).cells].map((one) => {
        const [ground, letters] = [one, one.querySelector("p")!].map((at) =>
          getComputedStyle(at),
        );
        return `${ground!.backgroundColor} ${letters!.color} ${letters!.fontWeight}`;
      }),
    ),
  );
/** Its style has said how it looks now. */
const dressed = (table: Locator) =>
  expect(table.locator(".slide-grid")).not.toHaveAttribute("data-asks", "");

type Cell = { paragraphs: { runs: { text: string }[] }[]; span?: number };
type Table = {
  type: string;
  w: number;
  cols: number[];
  rows: { h: number; cells: Cell[] }[];
};
/** The tables of a slide as the file has them. */
async function saved(
  reader: Locator,
  request: APIRequestContext,
  ref: string,
  slide = 0,
) {
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  const got = await request.get("/api/files/model", { params: { ref } });
  const { shapes } = (await got.json()).slides[slide] as { shapes: Table[] };
  return shapes
    .filter(({ type }) => type === "table")
    .map((one) => ({
      ...one,
      words: one.rows.map(({ cells }) =>
        cells.map(({ paragraphs }) =>
          paragraphs
            .map(({ runs }) => runs.map(({ text }) => text).join(""))
            .join("|"),
        ),
      ),
    }));
}

async function pad(page: Page, reader: Locator, size: string) {
  await tool(reader, "Insert").click();
  await page.getByRole("button", { name: size, exact: true }).click();
}
async function inTable(page: Page, reader: Locator, what: string) {
  await tool(reader, "Table").click();
  const act = page.getByRole("button", { name: what, exact: true });
  await act.click();
  await expect(act).toHaveCount(0);
}

test("a table is put on a slide and written in, and Tab goes on @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { name: "beds.pptx" });
  const { keyboard } = page;
  await thing(reader, "Sow in trays").locator("p").click();
  const before = await on(reader).count();
  await pad(page, reader, "3 columns, 2 rows");
  const table = grids(reader);
  await expect(cell(table, 0, 0)).toBeFocused();
  // Two thirds as wide as the slide, and under what's there.
  expect(await box(table)).toEqual([160, 342, 640, 58.4, 0]);
  await keyboard.type("Bed");
  await keyboard.press("Tab");
  await keyboard.type("What grows");
  await keyboard.press("Tab");
  await keyboard.type("Who");
  await keyboard.press("Tab");
  await keyboard.type("1");
  await cell(table, 1, 2).click();
  await keyboard.type("Avery");
  // After the last one there's another row.
  await keyboard.press("Tab");
  await expect(cell(table, 2, 0)).toBeFocused();
  await keyboard.type("2");
  await dressed(table);
  const looks = await looksOf(table);
  expect(looks[0]![0]).not.toBe(looks[1]![0]);
  expect(looks[1]![0]).not.toBe(looks[2]![0]);

  const [one] = await saved(reader, request, ref);
  expect(one!.words).toEqual([
    ["Bed", "What grows", "Who"],
    ["1", "", "Avery"],
    ["2", "", ""],
  ]);
  expect(one!.rows.map(({ h }) => h)).toEqual([29.2, 29.2, 29.2]);

  // Opened again it's the same.
  await reader.getByRole("button", { name: "Close the file" }).click();
  await show(page, "beds.pptx");
  await expect(grids(reader)).toBeVisible();
  expect(await looksOf(grids(reader))).toEqual(looks);
  await expect(on(reader)).toHaveCount(before + 1);
});

test("rows and columns come and go, and the look of the table goes along", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, rota);
  const { keyboard } = page;
  const table = grids(reader).first();
  const [head, odd, even] = (await looksOf(table)).map((row) => row[0]);
  expect(new Set([head, odd, even]).size).toBe(3);
  const wide = (await box(table))[2]!;

  await cell(table, 1, 1).click();
  await inTable(page, reader, "Row below");
  await expect(cell(table, 2, 0)).toBeFocused();
  await keyboard.type("Between");
  await dressed(table);
  // What was the third row isn't the second one of two any more.
  expect((await looksOf(table)).map((row) => row[0])).toEqual([
    ...[head, odd, even, odd],
  ]);

  await cell(table, 0, 2).click();
  await inTable(page, reader, "Column right");
  await expect(cell(table, 0, 3)).toBeFocused();
  await keyboard.type("Note");
  await dressed(table);
  expect((await looksOf(table)).map((row) => row[3])).toEqual([
    ...[head, odd, even, odd],
  ]);
  // It's as wide as there's room for on the slide, as much on this side as on the other.
  const [x, , now] = await box(table);
  expect(now).toBeGreaterThan(wide);
  expect(x! + now!).toBeCloseTo(960 - 48, 0);

  await cell(table, 3, 0).click();
  await inTable(page, reader, "Delete row");
  await cell(table, 0, 1).click();
  await inTable(page, reader, "Delete column");
  const words = [
    ["Week", "Turns the compost", "Note"],
    ["1", "Blake", ""],
    ["Between", "", ""],
  ];
  expect(await wordsIn(table)).toEqual(words);
  const looks = await looksOf(table);
  const [one] = await saved(reader, request, ref);
  expect(one!.words).toEqual(words);
  expect(one!.w).toBeCloseTo((await box(table))[2]!, 1);

  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  expect(await wordsIn(table)).toEqual([
    ["Week", "Waters", "Turns the compost"],
    ["1", "Avery", "Blake"],
    ["2", "Casey", ""],
  ]);
  expect((await looksOf(table)).map((row) => row[0])).toEqual([
    ...[head, odd, even],
  ]);
  const redo = tool(reader, "Redo");
  while (!(await redo.isDisabled())) await redo.click();
  expect(await wordsIn(table)).toEqual(words);
  await dressed(table);
  expect(await looksOf(table)).toEqual(looks);
  await saved(reader, request, ref);
  await reader.getByRole("button", { name: "Close the file" }).click();
  await show(page, "season.pptx");
  expect(await wordsIn(table)).toEqual(words);
  expect(await looksOf(table)).toEqual(looks);
});

test("a row over the first one is the heading now, also in the letters", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, rota);
  const table = grids(reader).first();
  const [head, odd] = (await looksOf(table)).map((row) => row[0]);
  await cell(table, 0, 0).click();
  await inTable(page, reader, "Row above");
  await page.keyboard.type("Who waters");
  await dressed(table);
  const looks = (await looksOf(table)).map((row) => row[0]);
  expect(looks.slice(0, 2)).toEqual([head, odd]);
  // What's typed in what was the heading isn't bold any more, on the page as in the file.
  await cell(table, 1, 0).click();
  await page.keyboard.press("End");
  await page.keyboard.type("s");
  await tool(reader, "Bold").click();
  await page.keyboard.type("!");
  const [one] = await saved(reader, request, ref);
  expect(one!.words.slice(0, 2)).toEqual([
    ["Who waters", "", ""],
    ["Weeks!", "Waters", "Turns the compost"],
  ]);
  const { runs } = one!.rows[1]!.cells[0]!.paragraphs[0]!;
  expect(
    runs.map(({ b, text }: { b?: boolean; text: string }) => [text, !!b]),
  ).toEqual([
    ["Weeks", false],
    ["!", true],
  ]);

  // The whole table goes with its last row, or at once.
  await cell(table, 2, 0).click();
  await inTable(page, reader, "Delete table");
  await expect(table).toHaveCount(0);
  await expect(frame(reader)).toHaveCount(0);
  await tool(reader, "Undo").click();
  await expect(table).toHaveCount(1);
});

test("a copy of a table that has changed goes its own way", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, rota);
  const { keyboard } = page;
  const [table, copy] = [grids(reader).first(), grids(reader).nth(1)];
  await cell(table, 2, 0).click();
  await inTable(page, reader, "Row below");
  await keyboard.type("3");
  await dressed(table);
  await keyboard.press("Escape");
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  await keyboard.press("ControlOrMeta+d");
  await expect(copy).toBeVisible();
  // It's chosen as a whole: a click goes to the words that are there.
  await page.mouse.click(...(await middle(cell(copy, 3, 1))));
  await expect(cell(copy, 3, 1)).toBeFocused();
  await keyboard.type("Drew");
  await inTable(page, reader, "Row below");
  await keyboard.type("4");
  await cell(copy, 1, 0).click();
  await inTable(page, reader, "Delete row");
  await dressed(copy);
  const first = [
    ["Week", "Waters", "Turns the compost"],
    ["1", "Avery", "Blake"],
    ["2", "Casey", ""],
    ["3", "", ""],
  ];
  const other = [first[0], first[2], ["3", "Drew", ""], ["4", "", ""]];
  let tables = await saved(reader, request, ref);
  expect(tables.map((one) => one.words)).toEqual([first, other]);

  // And so do those on another slide like this one.
  await reader.getByRole("button", { name: "Slide 1", exact: true }).click();
  await page.getByRole("button", { name: "Duplicate", exact: true }).click();
  await expect(grids(reader)).toHaveCount(4);
  const last = grids(reader).nth(3);
  await cell(last, 2, 2).click();
  await keyboard.type("Mara");
  await cell(last, 3, 0).click();
  await inTable(page, reader, "Row below");
  await keyboard.type("5");
  tables = await saved(reader, request, ref, 1);
  expect(tables.map((one) => one.words)).toEqual([
    first,
    [...other.slice(0, 2), ["3", "Drew", "Mara"], other[3], ["5", "", ""]],
  ]);
  tables = await saved(reader, request, ref, 0);
  expect(tables.map((one) => one.words)).toEqual([first, other]);
});

test("a table takes the place that nothing is in yet", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { name: "beds.pptx" });
  const second = on(reader, 2);
  await second.nth(1).scrollIntoViewIfNeeded();
  await second.first().locator("p").click();
  await tool(reader, "Insert").click();
  // With the keys, too.
  const group = page.getByRole("group", { name: "New table" });
  await group.getByRole("button").first().focus();
  for (const key of ["ArrowRight", "ArrowDown", "ArrowDown"])
    await page.keyboard.press(key);
  await expect(group.getByRole("status")).toHaveText("2 columns, 3 rows");
  await settle(page);
  expect(
    (await new AxeBuilder({ page }).include(".word-new").analyze()).violations,
  ).toEqual([]);
  await page.keyboard.press("Enter");
  await expect(cell(grids(reader), 0, 0)).toBeFocused();
  await expect(second).toHaveCount(2);
  expect(await box(grids(reader))).toEqual([72, 108, 432, 87.6, 0]);
  const [one] = await saved(reader, request, ref, 1);
  expect(one!.words).toEqual(Array(3).fill(["", ""]));
});

test("on a phone a table comes from the panel, and so do its rows", async ({
  browser,
  request,
}) => {
  const context = await browser.newContext({
    ...{ viewport: phone, hasTouch: true, isMobile: true },
  });
  const page = await context.newPage();
  const { reader, ref } = await open(page, request, {
    ...{ name: "beds.pptx", size: phone },
  });
  const panel = reader.getByRole("region", { name: "Insert" });
  await tool(reader, "Insert").tap();
  const tile = panel.getByRole("button", { name: "Table" });
  await expect(tile).toHaveAttribute("aria-expanded", "false");
  await tile.tap();
  await panel
    .getByRole("button", { name: "2 columns, 2 rows", exact: true })
    .tap();
  const table = grids(reader);
  // All of it is chosen: it can be put somewhere before it's written in. What was under the panel
  // hasn't been tapped.
  await expect(frame(reader)).toHaveAttribute("data-whole", "true");
  await expect(card(page)).toBeVisible();
  await expect(reader.locator(".slides-deck > .slide").first()).toBeInViewport({
    ratio: 0.9,
  });
  await page.touchscreen.tap(...(await middle(cell(table, 0, 0))));
  await expect(cell(table, 0, 0)).toBeFocused();
  await page.keyboard.type("Bed");
  await tool(reader, "Insert").tap();
  await panel.getByRole("button", { name: "Row below" }).tap();
  await expect(cell(table, 1, 0)).toBeFocused();
  // It stays for more of them.
  await panel.getByRole("button", { name: "Column right" }).tap();
  await expect(cell(table, 0, 1)).toBeFocused();
  await dressed(table);
  await settle(page);
  expect(
    (await new AxeBuilder({ page }).include(".reader").analyze()).violations,
  ).toEqual([]);
  await panel.getByRole("button", { name: "Close the panel" }).tap();
  await page.keyboard.type("Who");
  const [one] = await saved(reader, request, ref);
  expect(one!.words).toEqual([
    ["Bed", "Who", ""],
    ["", "", ""],
    ["", "", ""],
  ]);
  await context.close();
});

test("the line between two columns is pulled, and the table stays as wide", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, rota);
  const table = grids(reader).first();
  const line = reader.locator(".column-line");
  const { x, y, width, height } = (await cell(table, 1, 0).boundingBox())!;
  const point = await each(reader);
  await page.mouse.move(x + width - 1, y + height / 2);
  await expect(line).toBeVisible();
  await pull(page, await middle(line), [-60 * point, 0], () =>
    expect(line.locator("output")).toHaveText("2.2 in"),
  );
  await expect(line).toHaveCount(0);
  const [one] = await saved(reader, request, ref);
  expect(one!.cols[0]).toBeCloseTo(156, 0);
  expect(one!.cols[1]).toBeCloseTo(276, 0);
  expect(one!.cols[2]).toBeCloseTo(216, 1);
  expect(one!.w).toBe(648);
  // At the table's own edge it's the table that's pulled.
  await page.mouse.move(x, y + height / 2);
  await expect(line).toHaveCount(0);
  await tool(reader, "Undo").click();
  expect((await cell(table, 1, 0).boundingBox())!.width).toBeCloseTo(width, 1);
});

test("a table that's chosen is copied, moved and deleted like anything else", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, rota);
  const table = grids(reader).first();
  await cell(table, 0, 0).click();
  await inTable(page, reader, "Column left");
  await dressed(table);
  await choose(page, table);
  await page.keyboard.press("ControlOrMeta+c");
  await page.keyboard.press("Escape");
  await page.keyboard.press("ControlOrMeta+v");
  await expect(grids(reader)).toHaveCount(2);
  await page.keyboard.press("ArrowDown");
  const tables = await saved(reader, request, ref);
  expect(tables.map((one) => one.words[1])).toEqual(
    Array(2).fill(["", "1", "Avery", "Blake"]),
  );
  expect(tables.map((one) => one.cols.length)).toEqual([4, 4]);
});
