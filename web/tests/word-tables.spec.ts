import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator, type Page } from "@playwright/test";
import {
  emptied,
  open,
  phone,
  put,
  saved,
  show,
  tool,
  words,
} from "./document";
import { settle } from "./helpers";

// Tables that are put into a document, and rows and columns that come and go in one.

test.beforeEach(({ request }) => emptied(request));

type Block = {
  type: string;
  runs?: { text?: string }[];
  rows?: { cells: { blocks: Block[] }[] }[];
  widths?: number[];
};
const say = ({ runs }: Block) => runs!.map((run) => run.text ?? "").join("");
/** What a table says, cell by cell: in the file, and on the page. */
const told = ({ rows }: Block) =>
  rows!.map(({ cells }) => cells.map((one) => one.blocks.map(say).join(" ")));
const seen = (table: Locator) =>
  table.evaluate((one) =>
    [...one.querySelectorAll("tr")].map((row) =>
      [...row.children].map((cell) =>
        [...cell.querySelectorAll("p")].map((p) => p.textContent).join(" "),
      ),
    ),
  );
/** What's behind the first cell of each row. */
const colors = (table: Locator) =>
  table.evaluate((one) =>
    [...one.querySelectorAll("tr")].map(
      (row) => getComputedStyle(row.children[0]!).backgroundColor,
    ),
  );

/** Does something to the rows and columns the caret is in. */
async function choose(page: Page, reader: Locator, what: string) {
  await tool(reader, "Table").click();
  const menu = page.getByRole("dialog", { name: "Table" });
  await menu.getByRole("button", { name: what, exact: true }).click();
  await expect(menu).toHaveCount(0);
}

test("a table is put in, and Tab goes through it and adds rows @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Then wait two weeks.").click();
  await tool(reader, "Insert").click();
  const menu = page.getByRole("dialog", { name: "Insert" });
  const size = menu.getByRole("button", { name: "3 columns, 2 rows" });
  await size.hover();
  await expect(menu.locator("output")).toHaveText("3 columns, 2 rows");
  await size.click();
  await expect(menu).toHaveCount(0);
  // The caret is in its first cell.
  for (const word of ["Bed", "What", "When", "North", "Beans", "April"]) {
    await page.keyboard.type(word);
    await page.keyboard.press("Tab");
  }
  await page.keyboard.type("South");
  const all = [
    ["Bed", "What", "When"],
    ["North", "Beans", "April"],
    ["South", "", ""],
  ];
  const table = reader.locator(".word-table").first();
  expect(await seen(table)).toEqual(all);
  // It's as wide as the text, and its columns are equally wide.
  const wide = (one: Locator) =>
    one.evaluate((box) => Math.round(box.getBoundingClientRect().width));
  const across = await wide(words(reader, "Then wait two weeks."));
  expect(Math.abs((await wide(table)) - across)).toBeLessThan(18);
  const cells = table.locator("tr").first().locator(".word-cell");
  expect(
    Math.abs((await wide(cells.first())) - (await wide(cells.last()))),
  ).toBeLessThanOrEqual(1);

  const blocks = await saved<Block>(reader, request, ref);
  const at = blocks.findIndex(
    (block) => block.runs && say(block) === "Then wait two weeks.",
  );
  expect(told(blocks[at + 1]!)).toEqual(all);
  expect(say(blocks[at + 2]!)).toBe("After it");
  // And that's how it's opened again.
  const again = await show(page);
  expect(await seen(again.locator(".word-table").first())).toEqual(all);
});

test("rows and columns come and go, and undo brings them back", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const table = reader.locator(".word-table");
  const before = await seen(table);
  expect(before).toEqual([
    ["Bed", "What"],
    ["North", "Beans Peas"],
  ]);
  await words(reader, "North").click();
  await choose(page, reader, "Row below");
  await page.keyboard.type("South");
  await choose(page, reader, "Row below");
  await page.keyboard.type("West");
  // A new row is begun at its left, and a new column at its top.
  await choose(page, reader, "Column right");
  await page.keyboard.type("When");
  const all = [
    ["Bed", "When", "What"],
    ["North", "", "Beans Peas"],
    ["South", "", ""],
    ["West", "", ""],
  ];
  expect(await seen(table)).toEqual(all);
  const inFile = (blocks: Block[]) => blocks.find((one) => one.rows)!;
  expect(told(inFile(await saved(reader, request, ref)))).toEqual(all);

  // Rows that are selected go together, from the first to the last.
  await words(reader, "North").click();
  await words(reader, "South").click({ modifiers: ["Shift"] });
  await tool(reader, "Table").click();
  const menu = page.getByRole("dialog", { name: "Table" });
  await expect(
    menu.getByRole("list", { name: "Delete" }).getByRole("button"),
  ).toHaveText(["Delete 2 rows", "Delete 3 columns", "Delete table"]);
  await menu.getByRole("button", { name: "Delete 2 rows" }).click();
  expect(await seen(table)).toEqual([all[0], all[3]]);

  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  expect(await seen(table)).toEqual(before);

  await words(reader, "North").click();
  await choose(page, reader, "Delete table");
  await expect(table).toHaveCount(0);
  // The caret is where the table was.
  await page.keyboard.type("By the way: ");
  await expect(words(reader, "By the way: ")).toBeVisible();
  const blocks = await saved<Block>(reader, request, ref);
  expect(blocks.some((block) => block.rows)).toBe(false);
});

test("a table's rows keep its colors, whichever come and go", async ({
  page,
  request,
}) => {
  const { reader } = await open(page, request, { name: "handbook.docx" });
  const table = reader.locator(".word-table");
  // The first is dark, and then every second one is light.
  const [dark, light] = ["rgb(31, 78, 61)", "rgb(234, 241, 237)"];
  const plain = "rgba(0, 0, 0, 0)";
  const before = [dark, plain, light, plain, light];
  await words(reader, "May 10").click();
  expect(await colors(table)).toEqual(before);
  await choose(page, reader, "Row above");
  await page.keyboard.type("May 7");
  await expect
    .poll(() => colors(table))
    .toEqual([dark, plain, light, plain, light, plain]);
  // Without the first one, the next is that.
  await words(reader, "Week").click();
  await choose(page, reader, "Delete row");
  await expect.poll(() => colors(table)).toEqual(before);
  await expect(words(reader, "May 3")).toHaveCSS("color", "rgb(255, 255, 255)");
  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  await expect.poll(() => colors(table)).toEqual(before);
  expect((await seen(table)).map(([week]) => week)).toEqual([
    "Week",
    "May 3",
    "May 10",
    "May 17",
    "May 24",
  ]);
});

test("cells over several rows or columns go on being that", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { name: "rota.docx" });
  const table = reader.locator(".word-table");
  const inFile = async () => {
    const blocks = await saved<Block>(reader, request, ref);
    return told(blocks.find((one) => one.rows)!);
  };
  // One over two rows takes in what comes between them, and stays when the first of them goes.
  await words(reader, "Avery").click();
  await choose(page, reader, "Row below");
  await page.keyboard.type("Drew");
  await words(reader, "Avery").click();
  await choose(page, reader, "Delete row");
  await words(reader, "North").click();
  await page.keyboard.press("End");
  await page.keyboard.type(" bed");
  const rows = [
    ["Who waters in May"],
    ["North bed", "Drew", ""],
    ["Blake", "May 10"],
    ["South", "Casey", "May 17"],
  ];
  expect(await seen(table)).toEqual(rows);
  // In the file, the cell goes on from the one above.
  const [title, first, second, last] = rows;
  expect(await inFile()).toEqual([title, first, ["", ...second!], last]);
  // One over all columns takes in a new one.
  await words(reader, "Casey").click();
  await choose(page, reader, "Column left");
  await expect(words(reader, "Who waters")).toBeVisible();
  expect(await seen(table)).toEqual([
    title,
    ["North bed", "", "Drew", ""],
    ["", "Blake", "May 10"],
    ["South", "", "Casey", "May 17"],
  ]);
  const wide = (text: string) =>
    words(reader, text).evaluate(
      (p) => (p.closest(".word-cell") as HTMLTableCellElement).colSpan,
    );
  expect(await wide("Who waters")).toBe(4);
  const undo = tool(reader, "Undo");
  while (!(await undo.isDisabled())) await undo.click();
  expect(await seen(table)).toEqual([
    title,
    ["North", "Avery", "May 3"],
    ["Blake", "May 10"],
    ["South", "Casey", "May 17"],
  ]);
});

test("columns are made wider and narrower by the line between them", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const cell = (text: string) =>
    reader.locator(".word-cell", { hasText: text }).first();
  const line = reader.locator(".column-line");
  const pull = async (of: Locator, by: number) => {
    await of.scrollIntoViewIfNeeded();
    const { x, y, width, height } = (await of.boundingBox())!;
    const [edge, middle] = [x + width, y + height / 2];
    await page.mouse.move(edge - 40, middle);
    await expect(line).toHaveCount(0);
    await page.mouse.move(edge - 2, middle);
    await expect(line).toBeVisible();
    await page.mouse.down();
    await page.mouse.move(edge + by, middle, { steps: 4 });
    await expect(line.locator("output")).toHaveText(/ in$/);
    await page.mouse.up();
    await expect(line).toHaveCount(0);
  };
  const widths = async () => {
    const blocks = await saved<Block>(reader, request, ref);
    return blocks.find((block) => block.rows)!.widths!;
  };
  // What one gives up, the next one has.
  await pull(cell("North"), -60);
  const [first, second] = await widths();
  expect(first).toBeLessThan(115);
  expect(first! + second!).toBeCloseTo(300, 0);
  // The last one goes on up to the margin.
  await pull(cell("What"), 900);
  const [same, last] = await widths();
  expect(same).toBe(first);
  expect(same! + last!).toBeCloseTo(468, 0);
  // Let go with Escape, all is as it was.
  const { x, y, width, height } = (await cell("North").boundingBox())!;
  await page.mouse.move(x + width - 2, y + height / 2);
  await page.mouse.down();
  await page.mouse.move(x + width + 90, y + height / 2, { steps: 4 });
  await page.keyboard.press("Escape");
  await page.mouse.up();
  await expect(line).toHaveCount(0);
  const undo = tool(reader, "Undo");
  for (let times = 0; times < 2; times++) await undo.click();
  await expect(undo).toBeDisabled();
  expect(await widths()).toEqual([150, 150]);
});

test("on a phone a table is made with a finger, and Tab stays in the text", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { size: phone });
  const text = reader.locator(".word-page");
  await words(reader, "Then wait two weeks.").click();
  await tool(reader, "Insert").click();
  const panel = reader.getByRole("region", { name: "Insert" });
  await panel.getByRole("button", { name: "2 columns, 3 rows" }).click();
  await expect(text).toBeFocused();
  const table = reader.locator(".word-table").first();
  await expect(table).toBeInViewport();
  await page.keyboard.type("Bed");
  await page.keyboard.press("Tab");
  await expect(text).toBeFocused();
  await page.keyboard.type("What");
  // In a table the same button is for its rows and columns.
  if (!(await panel.isVisible())) await tool(reader, "Insert").click();
  // Rows and columns, and what can stand in a cell.
  const things = panel.locator(".word-things button");
  await expect(things).toHaveCount(9);
  for (const one of await things.all())
    expect((await one.boundingBox())!.height).toBeGreaterThanOrEqual(44);
  await settle(page);
  const scan = await new AxeBuilder({ page }).include(".word").analyze();
  expect(scan.violations).toEqual([]);
  await panel.getByRole("button", { name: "Column right" }).click();
  await page.keyboard.type("When");
  await panel.getByRole("button", { name: "Delete row" }).click();
  expect(await seen(table)).toEqual([
    ["", "", ""],
    ["", "", ""],
  ]);
  await tool(reader, "Undo").click();
  const all = [
    ["Bed", "What", "When"],
    ["", "", ""],
    ["", "", ""],
  ];
  expect(await seen(table)).toEqual(all);
  const blocks = await saved<Block>(reader, request, ref);
  expect(told(blocks.find((block) => block.rows)!)).toEqual(all);
});

for (const theme of ["light", "dark"] as const)
  test(`the menus for tables can be read and reached by everybody, ${theme}`, async ({
    page,
    request,
  }) => {
    await page.emulateMedia({ colorScheme: theme });
    const { reader } = await open(page, request);
    await words(reader, "Then wait").click();
    // With the keyboard: Tab goes to the pad, and the arrows go over it.
    await expect(tool(reader, "Insert")).toBeEnabled();
    await tool(reader, "Insert").focus();
    await page.keyboard.press("Enter");
    const menu = page.getByRole("dialog", { name: "Insert" });
    await expect(menu.getByRole("button").first()).toBeFocused();
    const others = await menu.locator(".word-things button").count();
    for (let at = 0; at < others; at++) await page.keyboard.press("Tab");
    await expect(
      menu.getByRole("button", { name: "1 column, 1 row", exact: true }),
    ).toBeFocused();
    await page.keyboard.press("ArrowRight");
    await page.keyboard.press("ArrowDown");
    await expect(menu.locator("output")).toHaveText("2 columns, 2 rows");
    await settle(page);
    const scan = await new AxeBuilder({ page }).include(".word-menu").analyze();
    expect(scan.violations).toEqual([]);
    await page.keyboard.press("Enter");
    await expect(reader.locator(".word-table")).toHaveCount(2);
    await page.keyboard.type("Bed");
    expect((await seen(reader.locator(".word-table").first()))[0]).toEqual([
      "Bed",
      "",
    ]);
    await tool(reader, "Table").click();
    await settle(page);
    const more = await new AxeBuilder({ page }).include(".word-menu").analyze();
    expect(more.violations).toEqual([]);
  });

test("a long document is changed all at once, without a wait", async ({
  page,
  request,
}) => {
  const ref = await put(request);
  const model = await request.get("/api/files/model", { params: { ref } });
  const { version } = await model.json();
  const said =
    "Water early, before the sun is on the beds, and not on the leaves. ";
  const ops = Array.from({ length: 700 }, (_, at) => ({
    op: "insert",
    id: `n${at}`,
    after: at ? `n${at - 1}` : "p2",
    like: "p2",
    runs: [{ text: `${at + 1}. ${said.repeat(3)}`, as: "p2:0" }],
  }));
  const made = await request.post("/api/files/edit", {
    data: { ref, version, ops },
  });
  expect(made.ok()).toBe(true);
  await page.setViewportSize({ width: 1440, height: 900 });
  const reader = await show(page);
  await words(reader, "Sow indoors").click();
  await page.keyboard.press("ControlOrMeta+a");
  // Reading how its letters look took a minute here once.
  const since = Date.now();
  await tool(reader, "Bold").click();
  await tool(reader, "Paragraph").click();
  await page.getByRole("button", { name: "Center" }).click();
  await page.keyboard.press("Escape");
  await expect(words(reader, "700. Water")).toHaveCSS("text-align", "center");
  await expect(words(reader, "700. Water").locator("b")).toHaveCount(1);
  expect(Date.now() - since).toBeLessThan(25_000);
});
