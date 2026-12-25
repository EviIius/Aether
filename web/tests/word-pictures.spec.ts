import AxeBuilder from "@axe-core/playwright";
import { test, expect, type Locator, type Page } from "@playwright/test";
import { emptied, open, phone, saved, show, tool, words } from "./document";

// Pictures in a document: chosen, pasted and dropped, made larger and smaller, described, and taken
// out. What's shown is drawn here.

test.beforeEach(({ request }) => emptied(request));

type Held = { image?: string; width?: number; height?: number; alt?: string };
type Block = { runs?: { text?: string; held?: Held[] }[]; rows?: unknown };

/** The pictures of a document, as the file has them. */
const kept = (blocks: Block[]) =>
  blocks.flatMap(({ runs = [] }) =>
    runs.flatMap(({ held = [] }) => held.filter((one) => one.image)),
  );
const card = (page: Page) => page.getByRole("dialog", { name: "Picture" });
const shown = (reader: Locator) => reader.locator(".word-run [data-kept] img");

/** A picture of so many pixels, as a file. */
async function drawn(page: Page, wide: number, high: number, name: string) {
  const url = await page.evaluate(
    ([wide, high]) => {
      const canvas = document.createElement("canvas");
      [canvas.width, canvas.height] = [wide!, high!];
      const pen = canvas.getContext("2d")!;
      pen.fillStyle = "#8fbf9f";
      pen.fillRect(0, 0, wide!, high!);
      pen.fillStyle = "#e8b04a";
      pen.fillRect(wide! / 3, high! / 3, wide! / 3, high! / 3);
      return canvas.toDataURL("image/png");
    },
    [wide, high],
  );
  const buffer = Buffer.from(url.split(",")[1]!, "base64");
  return { name, mimeType: "image/png", buffer };
}
type Drawn = Awaited<ReturnType<typeof drawn>>;

async function choose(page: Page, reader: Locator, file: Drawn) {
  await tool(reader, "Insert").click();
  const chooser = page.waitForEvent("filechooser");
  await page.getByRole("button", { name: "Picture", exact: true }).click();
  await (await chooser).setFiles(file);
}

/** Pastes a file where the caret is, or drops it at a place on the page. */
const give = (page: Page, file: Drawn, at?: { x: number; y: number }) =>
  page.evaluate(
    ({ name, type, held, at }) => {
      const bytes = Uint8Array.from(atob(held), (one) => one.charCodeAt(0));
      const data = new DataTransfer();
      data.items.add(new File([bytes], name, { type }));
      const said = { bubbles: true, cancelable: true };
      if (!at) {
        const paste = new ClipboardEvent("paste", {
          ...said,
          clipboardData: data,
        });
        getSelection()!.anchorNode!.parentElement!.dispatchEvent(paste);
        return;
      }
      const under = document.elementFromPoint(at.x, at.y)!;
      for (const type of ["dragenter", "dragover", "drop"])
        under.dispatchEvent(
          new DragEvent(type, {
            ...{ ...said, dataTransfer: data },
            ...{ clientX: at.x, clientY: at.y },
          }),
        );
    },
    {
      ...{ name: file.name, type: file.mimeType, at },
      held: file.buffer.toString("base64"),
    },
  );

test("a picture is put in, made smaller, described and taken out @smoke", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Then wait").click();
  await page.keyboard.press("End");
  await page.keyboard.press("Enter");
  await choose(page, reader, await drawn(page, 1600, 800, "beds.png"));
  // It's there at once, as wide as the text, and the caret goes on after it.
  await expect(shown(reader)).toBeVisible();
  await page.keyboard.type("Behind the library");
  const blocks = await saved<Block>(reader, request, ref);
  const at = blocks.findIndex(({ runs }) => runs?.some((run) => run.held));
  expect(kept(blocks)).toMatchObject([{ width: 468, height: 234 }]);
  expect(blocks[at]!.runs!.at(-1)!.text).toBe("Behind the library");

  await shown(reader).click();
  const sizes = card(page).getByRole("group", { name: "How wide it is" });
  const full = sizes.getByRole("button", { name: "Full width" });
  await expect(full).toHaveAttribute("aria-pressed", "true");
  await sizes.getByRole("button", { name: "Small" }).click();
  await expect(full).toHaveAttribute("aria-pressed", "false");
  // Tab goes from the picture to what can be done to it.
  await page.keyboard.press("Tab");
  await expect(sizes.getByRole("button", { name: "Small" })).toBeFocused();
  await card(page).getByRole("button", { name: "Describe it" }).click();
  await expect(
    card(page).getByRole("textbox", { name: "What does it show?" }),
  ).toBeFocused();
  await page.keyboard.type("Four beds in the sun");
  await page.keyboard.press("Enter");
  await expect(shown(reader)).toHaveAttribute("alt", "Four beds in the sun");
  expect(kept(await saved<Block>(reader, request, ref))).toMatchObject([
    { width: 156, height: 78, alt: "Four beds in the sun" },
  ]);

  await card(page).getByRole("button", { name: "Delete the picture" }).click();
  await expect(shown(reader)).toHaveCount(0);
  await expect(card(page)).toHaveCount(0);
  const undo = tool(reader, "Undo");
  for (const box of ["156 78", "156 78", "468 234"]) {
    await undo.click();
    await expect(reader.locator(".word-run [data-kept]")).toHaveAttribute(
      "data-box",
      box,
    );
  }
  while (!(await undo.isDisabled())) await undo.click();
  await expect(shown(reader)).toHaveCount(0);
});

test("a picture is pasted, dropped, and pulled larger by a corner", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const small = await drawn(page, 160, 80, "gate.png");
  await words(reader, "Sow indoors").click();
  await page.keyboard.press("End");
  await give(page, small);
  await expect(shown(reader)).toHaveCount(1);
  // Dropped it's put where it was let go, not where the caret was.
  const line = (await words(reader, "It's quicker").boundingBox())!;
  await give(page, small, { x: line.x + 2, y: line.y + line.height / 2 });
  const second = words(reader, "It's quicker").locator("[data-kept] img");
  await expect(second).toBeVisible();

  await second.click();
  const corner = reader.locator('.picture-frame [data-corner="se"]');
  const from = (await corner.boundingBox())!;
  const [x, y] = [from.x + from.width / 2, from.y + from.height / 2];
  await page.mouse.move(x, y);
  await page.mouse.down();
  await page.mouse.move(x + 80, y + 40, { steps: 4 });
  // What it will be is seen while it's pulled, and the text waits.
  await expect(reader.locator(".picture-frame output")).toHaveText(/ in$/);
  await expect(card(page)).toHaveCount(0);
  const before = (await second.boundingBox())!;
  await page.mouse.up();
  await expect
    .poll(async () => (await second.boundingBox())!.width)
    .toBeGreaterThan(before.width + 70);
  await expect(card(page)).toBeVisible();
  // Escape lets go without a change.
  const now = (await corner.boundingBox())!;
  await page.mouse.move(now.x + 14, now.y + 14);
  await page.mouse.down();
  await page.mouse.move(now.x + 90, now.y + 60, { steps: 3 });
  await page.keyboard.press("Escape");
  await page.mouse.up();
  const [first, last] = kept(await saved<Block>(reader, request, ref));
  expect(first).toMatchObject({ width: 120, height: 60 });
  expect(last!.width! / last!.height!).toBeCloseTo(2, 1);
  expect(last!.width!).toBeGreaterThan(170);
  expect(last!.width!).toBeLessThan(200);
});

test("what a picture moves to the next page is there when it's opened again, too", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  const where = () =>
    reader.locator(".word-paper").evaluate((paper) => {
      const { top } = paper.getBoundingClientRect();
      return [...paper.querySelectorAll(".word-run p")].map((p) => {
        const box = p.getBoundingClientRect();
        return [box.top - top, box.height].map(Math.round);
      });
    });
  // Among the words of a line, and in a cell.
  const all = reader.locator(".word-run p", { hasText: /\w{4}.*\w{4}.*\w{4}/ });
  const [cell] = [reader.locator(".word-cell p", { hasText: /\w/ }).last()];
  for (const p of [all.nth(1), all.nth(3), cell]) {
    await p.click();
    await page.keyboard.press("Home");
    for (let n = 0; n < 4; n++) await page.keyboard.press("ArrowRight");
    const { length } = await shown(reader).all();
    await choose(page, reader, await drawn(page, 1200, 700, "bed.png"));
    await expect(shown(reader)).toHaveCount(length + 1);
  }
  await saved(reader, request, ref);
  const now = await where();
  await page.reload();
  await expect(shown(await show(page))).toHaveCount(3);
  await expect.poll(where).toEqual(now);
});

test("what isn't a picture is said so, and leaves nothing behind", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request);
  await words(reader, "Then wait").click();
  await page.keyboard.press("End");
  const wrong = { name: "gate.png", mimeType: "image/png" };
  await give(page, { ...wrong, buffer: Buffer.from("not a picture") });
  await expect(page.getByText("Aether can't read that picture.")).toBeVisible();
  await expect(shown(reader)).toHaveCount(0);
  // One the page can show and the server can't take goes again.
  await page.route("**/api/files/pictures", async (route) => {
    await expect(shown(reader)).toHaveCount(1);
    const error = { code: "file_too_large", message: "Too many pixels." };
    await route.fulfill({ status: 413, json: { error } });
  });
  await give(page, await drawn(page, 40, 40, "gate.png"));
  await expect(page.getByText("Too many pixels.")).toBeVisible();
  await expect(shown(reader)).toHaveCount(0);
  await page.keyboard.type(" Then plant.");
  const blocks = await saved<Block>(reader, request, ref);
  expect(kept(blocks)).toEqual([]);
  expect(JSON.stringify(blocks)).toContain("Then wait two weeks. Then plant.");
});

test("on a phone a picture is put into a cell, and has its card", async ({
  page,
  request,
}) => {
  const { reader, ref } = await open(page, request, { size: phone });
  await words(reader, "North").click();
  await page.keyboard.press("End");
  await tool(reader, "Insert").click();
  const panel = reader.getByRole("region", { name: "Insert" });
  await expect(panel.getByRole("button", { name: "Row below" })).toBeVisible();
  const chooser = page.waitForEvent("filechooser");
  await panel.getByRole("button", { name: "Picture" }).click();
  await (await chooser).setFiles(await drawn(page, 1600, 1600, "north.png"));
  await expect(shown(reader)).toBeVisible();
  // It's as wide as its cell on the page: 150 points, but for the room at its sides.
  type Cells = { rows?: { cells: { blocks: Block[] }[] }[] };
  const blocks = await saved<Block & Cells>(reader, request, ref);
  const cells = blocks.flatMap(({ rows = [] }) =>
    rows.flatMap((row) => row.cells.flatMap((cell) => cell.blocks)),
  );
  expect(kept(cells)).toMatchObject([{ width: 139.2, height: 139.2 }]);

  await shown(reader).click();
  await card(page).getByRole("button", { name: "Describe it" }).click();
  const sheet = page.getByRole("dialog", { name: "Describe the picture" });
  const said = sheet.getByRole("textbox", { name: "What does it show?" });
  await expect(said).toBeFocused();
  await said.fill("The north bed");
  await sheet.getByRole("button", { name: "Save" }).click();
  await expect(sheet).toHaveCount(0);
  await expect(shown(reader)).toHaveAttribute("alt", "The north bed");
  await card(page).getByRole("button", { name: "Delete the picture" }).click();
  await expect(shown(reader)).toHaveCount(0);
});

for (const theme of ["light", "dark"] as const)
  for (const size of [undefined, phone])
    test(`what's done to a picture can be reached by everybody, ${theme}${size ? ", on a phone" : ""}`, async ({
      page,
      request,
    }) => {
      await page.emulateMedia({ colorScheme: theme, reducedMotion: "reduce" });
      const { reader } = await open(page, request, { size });
      await words(reader, "Then wait").click();
      await page.keyboard.press("End");
      await give(page, await drawn(page, 300, 200, "gate.png"));
      await shown(reader).click();
      const scan = async (what: string) => {
        const all = await new AxeBuilder({ page }).include(what).analyze();
        expect(all.violations).toEqual([]);
      };
      await expect(card(page)).toBeVisible();
      await scan(".picture-card");
      await card(page).getByRole("button", { name: "Describe it" }).click();
      await expect(
        page.getByRole("textbox", { name: "What does it show?" }),
      ).toBeFocused();
      await scan("[role=dialog]:has(.link-fields)");
    });
