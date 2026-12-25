import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
} from "@playwright/test";
import { emptied, open, saved, words as line } from "./document";

// What stands among the words of a document and isn't typed: the signs of notes, a field, a
// drawing, an equation, tracked changes, a list to choose from. Words are typed beside it, and it
// stays as it is. An invented letter with one of each.
const letter = { name: "letter.docx" };

test.beforeEach(({ request }) => emptied(request));

const notes = (reader: Locator) => reader.locator(".word-notes .word-par");

/** Puts the caret among a paragraph's own words, so many letters from the start of one of its
 * texts. */
const caret = (p: Locator, text: string, at: number) =>
  p.evaluate(
    (p, { text, at }) => {
      const walk = document.createTreeWalker(p, NodeFilter.SHOW_TEXT);
      let node = walk.nextNode();
      while (node && !node.textContent!.includes(text)) node = walk.nextNode();
      p.closest<HTMLElement>("[contenteditable=true]")!.focus();
      const from = node!.textContent!.indexOf(text) + at;
      getSelection()!.collapse(node, from);
    },
    { text, at },
  );

type Run = { text?: string; kept?: string; held?: Run[]; math?: unknown };
type Block = { runs: Run[]; locked: boolean };
/** The paragraphs as the file has them once it's saved: what's kept is in brackets. */
async function told(reader: Locator, request: APIRequestContext, ref: string) {
  const blocks = await saved<Block>(reader, request, ref);
  expect(blocks.some((block) => block.locked)).toBe(false);
  const seen = (run: Run) =>
    run.held
      ? `[${run.held.map((one) => one.text ?? "drawing").join("")}]`
      : run.text;
  return blocks.map((block) => block.runs.map(seen).join(""));
}

const LETTER = [
  "Dear Avery",
  "Frost ends late[1] here.[2]",
  "See [Bed 4] for the beans.",
  "[drawing]",
  "It takes [x=4] cans a day.",
  "Keep [all][the sharp] tools dry.",
  "Yours is the [North] bed.",
  "[y=8]",
];
const changed = (lines: Record<number, string>) =>
  LETTER.map((one, at) => lines[at] ?? one);

test("words are typed on both sides of what's kept @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, letter);
  const { keyboard } = page;
  await caret(line(reader, "Frost"), "Frost ends late", 15);
  await keyboard.type(" in May");
  await keyboard.press("End");
  await keyboard.type(" Mostly.");
  await caret(line(reader, "See"), " for", 0);
  await keyboard.type(" and 5");
  await caret(line(reader, "It takes"), " cans", 0);
  await keyboard.type(" or so");
  await caret(line(reader, "Yours"), "Yours is the ", 13);
  await keyboard.type("sunny ");
  expect(await told(reader, request, ref)).toEqual(
    changed({
      1: "Frost ends late in May[1] here.[2] Mostly.",
      2: "See [Bed 4] and 5 for the beans.",
      4: "It takes [x=4] or so cans a day.",
      6: "Yours is the sunny [North] bed.",
    }),
  );
  // What's typed after a sign isn't raised as that is.
  const look = (text: string) =>
    reader.locator(".word-page").evaluate((page, text) => {
      const walk = document.createTreeWalker(page, NodeFilter.SHOW_TEXT);
      let node = walk.nextNode();
      while (!node!.textContent!.includes(text)) node = walk.nextNode();
      const { fontSize, verticalAlign } = getComputedStyle(
        node!.parentElement!,
      );
      return [fontSize, verticalAlign, !!node!.parentElement!.closest("sup")];
    }, text);
  expect(await look("Mostly")).toEqual(await look("Frost ends"));
});

test("a caret stands before and behind an equation on its own line", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, letter);
  const { keyboard, mouse } = page;
  const p = reader.locator(".word-run p").nth(7);
  const equation = p.locator(".word-math");
  const [own, all] = [await equation.boundingBox(), await p.boundingBox()];
  // It's in the middle, and its line is the only one.
  const middle = (box: typeof all) => box!.x + box!.width / 2;
  expect(Math.abs(middle(own) - middle(all))).toBeLessThan(2);
  const other = await line(reader, "Yours is").boundingBox();
  expect(Math.abs(all!.height - other!.height)).toBeLessThan(4);
  // Pressed once or twice, it's selected as one thing.
  const y = own!.y + own!.height / 2;
  for (let times = 0; times < 2; times++) {
    await mouse.click(middle(own), y);
    await expect(p.locator("[data-picked]")).toHaveCount(1);
  }
  await keyboard.press("End");
  await keyboard.press("Enter");
  await keyboard.type("So eight.");
  expect(await told(reader, request, ref)).toEqual([...LETTER, "So eight."]);
  await mouse.click(all!.x + 20, y);
  await keyboard.type("Then ");
  await expect(p).toHaveText(/^Then /);
  expect(await told(reader, request, ref)).toEqual([
    ...LETTER.slice(0, -1),
    "Then [y=8]",
    "So eight.",
  ]);
});

test("a note goes with its sign, and comes back with it", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, letter);
  const { keyboard } = page;
  await expect(notes(reader)).toHaveText([/Around April/, /On the hill/]);
  const frost = line(reader, "Frost");
  await caret(frost, " here.", 0);
  await keyboard.press("Backspace");
  await expect(frost).toHaveText("Frost ends late here.1");
  await expect(notes(reader)).toHaveText([/^1 On the hill/]);
  expect(await told(reader, request, ref)).toEqual(
    changed({ 1: "Frost ends late here.[1]" }),
  );
  await keyboard.press("ControlOrMeta+z");
  await expect(frost).toHaveText("Frost ends late1 here.2");
  await expect(notes(reader)).toHaveCount(2);
  // With Delete it's what comes after the caret.
  await caret(frost, "here.", 5);
  await keyboard.press("Delete");
  await expect(frost).toHaveText("Frost ends late1 here.");
  await expect(notes(reader)).toHaveText([/Around April/]);
});

test("a drawing is chosen with a click, and goes with one key", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, letter);
  const drawing = reader.locator(".word-kept", {
    has: page.locator(".word-thing"),
  });
  await drawing.click();
  await expect(drawing).toHaveAttribute("data-picked", "");
  const scan = await new AxeBuilder({ page })
    .include("[data-slot=reader]")
    .analyze();
  expect(scan.violations).toEqual([]);
  await page.keyboard.press("Backspace");
  await expect(drawing).toHaveCount(0);
  // Its line is still there to be typed in.
  await page.keyboard.type("Beans here");
  expect(await told(reader, request, ref)).toEqual(
    changed({ 3: "Beans here" }),
  );
  await page.keyboard.press("ControlOrMeta+z");
  await page.keyboard.press("ControlOrMeta+z");
  await expect(drawing).toHaveCount(1);
  expect(await told(reader, request, ref)).toEqual(LETTER);
});

test("what's kept goes along when its paragraph is parted or joined", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, letter);
  const { keyboard } = page;
  await caret(line(reader, "See"), "See ", 4);
  await keyboard.press("Enter");
  await caret(line(reader, "tools dry"), "Keep ", 0);
  await keyboard.press("Backspace");
  const [title, frost, , drawing, , , yours, equation] = LETTER;
  expect(await told(reader, request, ref)).toEqual([
    title,
    frost,
    "See ",
    "[Bed 4] for the beans.",
    drawing,
    "It takes [x=4] cans a day.Keep [all][the sharp] tools dry.",
    yours,
    equation,
  ]);
  // Opened again it looks the same.
  const looks = () =>
    reader.locator(".word-page p").evaluateAll((all) =>
      all.map((p) => {
        const { top, height } = p.getBoundingClientRect();
        return [p.textContent, Math.round(top), Math.round(height)];
      }),
    );
  const before = await looks();
  await reader.getByRole("button", { name: "Close the file" }).click();
  await page.getByRole("button", { name: `Open ${letter.name}` }).click();
  await expect(line(reader, "Dear Avery")).toBeVisible();
  await expect.poll(looks).toEqual(before);
});
