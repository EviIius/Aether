import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import {
  test,
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";
import { settle } from "./helpers";

// What every open file has: words to find, its pages and contents, and a size that keeps the place.
// All files are invented (server/tests/fixtures).
const FIXTURES = "../server/tests/fixtures";
const desk = { width: 1440, height: 900 };
const phone = { width: 393, height: 852 };

test.beforeEach(async ({ request }) => {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
});

async function open(
  page: Page,
  request: APIRequestContext,
  name: string,
  file: string | Buffer,
  size = desk,
) {
  await page.setViewportSize(size);
  const buffer =
    typeof file === "string" ? readFileSync(`${FIXTURES}/${file}`) : file;
  await request.post("/api/docs/upload", {
    multipart: {
      file: { name, mimeType: "application/octet-stream", buffer },
    },
  });
  await page.goto("/files");
  await page.getByRole("button", { name: `Open ${name}` }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(
    reader
      .locator(
        ".word-page p, .sheet-cell, .slide p, .textLayer span, .text-editor, .image-desk img",
      )
      .first(),
  ).toBeVisible();
  return reader;
}

const finder = (reader: Locator) => ({
  field: reader.getByRole("textbox", { name: "Find", exact: true }),
  count: reader.locator(".find-count"),
});
/** What's lit on the page, and what's shown of it. */
const lit = (page: Page) =>
  page.evaluate(() => {
    const words = (name: string) =>
      [...(CSS.highlights.get(name) ?? [])].map((range) => {
        const own = document.createRange();
        own.setStart(range.startContainer, range.startOffset);
        own.setEnd(range.endContainer, range.endOffset);
        return own.toString();
      });
    return { all: words("found"), here: words("found-here") };
  });

test("words are found in a document, from one place to the next @smoke", async ({
  page,
  request,
}) => {
  const reader = await open(
    page,
    request,
    "Handbook.docx",
    "documents/handbook.docx",
  );
  const { field, count } = finder(reader);
  await page.keyboard.press("ControlOrMeta+f");
  await expect(field).toBeFocused();
  // Without minding capitals.
  await field.fill("CO-OP");
  await expect(count).toHaveText("1 of 3");
  expect(await lit(page)).toEqual({
    all: ["co-op", "co-op", "co-op"],
    here: ["co-op"],
  });
  await settle(page);
  const scan = await new AxeBuilder({ page }).include(".word").analyze();
  expect(scan.violations).toEqual([]);

  await field.press("Enter");
  await expect(count).toHaveText("2 of 3");
  await expect(
    reader.locator(".word-run p", { hasText: "four beds" }),
  ).toBeInViewport();
  await field.press("Shift+Enter");
  await field.press("Shift+Enter");
  await expect(count).toHaveText("3 of 3");
  await field.fill("co-opera");
  await expect(count).toHaveText("Not found");
  await field.fill("dozen beds");
  await expect(count).toHaveText("1 of 1");

  // Once that's done, the words are selected: what's typed takes their place.
  await field.press("Escape");
  await expect(field).toHaveCount(0);
  expect(await page.evaluate(() => getSelection()!.toString())).toBe(
    "dozen beds",
  );
  await page.keyboard.type("twelve beds");
  await expect(
    reader.locator(".word-run p", { hasText: "with a twelve beds" }),
  ).toBeVisible();
  // Words that are selected are looked for at once, and it looks again as one types.
  await reader
    .locator(".word-run h2, .word-run p", { hasText: /^Beds and/ })
    .dblclick({ position: { x: 12, y: 10 } });
  await reader.getByRole("button", { name: "Find", exact: true }).click();
  await expect(field).toHaveValue("Beds");
  const before = Number((await count.innerText()).split(" of ")[1]);
  await reader.locator(".word-run p", { hasText: "Water early" }).click();
  await page.keyboard.press("End");
  await page.keyboard.type(" Beds.");
  await expect(count).toHaveText(new RegExp(` of ${before + 1}$`));
});

test("the size changes around what's looked at", async ({ page, request }) => {
  const reader = await open(
    page,
    request,
    "Handbook.docx",
    "documents/handbook.docx",
  );
  const frame = reader.locator(".word-frame");
  // A table on page 4, in the middle of the view.
  const row = reader.locator(".word-run p", { hasText: "May 17" });
  await row.evaluate((element) => element.scrollIntoView({ block: "center" }));
  const middle = () =>
    row.evaluate((element) => {
      const { top, height } = element.getBoundingClientRect();
      const view = element.closest(".word-frame")!.getBoundingClientRect();
      return top + height / 2 - view.top - view.height / 2;
    });
  const size = reader.locator(".reader-zoom > button").nth(1);
  const usual = await size.innerText();
  for (const [name, shown] of [
    ["Larger", "100%"],
    ["Larger", "110%"],
    ["Larger", "125%"],
    ["Smaller", "110%"],
  ]) {
    await reader.getByRole("button", { name, exact: true }).click();
    await expect(size).toHaveText(shown);
    expect(Math.abs(await middle())).toBeLessThan(25);
  }
  // Twice in a moment is two steps.
  await reader
    .getByRole("button", { name: "Smaller", exact: true })
    .evaluate((button: HTMLElement) => {
      button.click();
      button.click();
    });
  await expect(size).toHaveText("90%");
  await size.click();
  await expect(size).toHaveText(usual);
  expect(Math.abs(await middle())).toBeLessThan(25);
  // At the top, the top stays.
  await frame.evaluate((element) => {
    element.scrollTop = 0;
  });
  await reader.getByRole("button", { name: "Larger", exact: true }).click();
  await expect(size).toHaveText("100%");
  expect(await frame.evaluate((element) => element.scrollTop)).toBeLessThan(4);
});

test("a workbook: typing is taken back, and words are found on every sheet", async ({
  page,
  request,
}) => {
  const reader = await open(page, request, "Plan.xlsx", "files/plan.xlsx");
  const grid = reader.locator(".sheet-grid");
  const at = reader.locator(".sheet-where");
  const status = reader.locator(".reader-status");
  const main = reader.locator('.sheet-pane[data-part="main"]');
  await main.locator(".sheet-cell", { hasText: "Done" }).first().click();
  await expect(at).toHaveText("G3");
  await expect(reader.getByRole("button", { name: "Undo" })).toHaveCount(0);
  await page.keyboard.type("Late");
  await page.keyboard.press("Enter");
  await page.keyboard.type("Later");
  await page.keyboard.press("Enter");
  const late = main.locator(".sheet-cell", { hasText: /^Late$/ });
  const later = main.locator(".sheet-cell", { hasText: /^Later$/ });
  await expect(late).toHaveCount(1);
  await expect(later).toHaveCount(1);
  await page.keyboard.press("ControlOrMeta+z");
  await expect(at).toHaveText("G4");
  await expect(late).toHaveCount(1);
  await expect(later).toHaveCount(0);
  await reader.getByRole("button", { name: "Undo" }).click();
  await expect(at).toHaveText("G3");
  await expect(late).toHaveCount(0);
  await expect(status).toHaveText("Saved");
  await reader.getByRole("button", { name: "Redo" }).click();
  await expect(late).toHaveCount(1);
  await expect(status).toHaveText("Saved");

  // Names stand on both sheets, and what's been typed is found too.
  const { field, count } = finder(reader);
  await grid.focus();
  await page.keyboard.press("ControlOrMeta+f");
  await field.fill("late");
  await expect(count).toHaveText("1 of 1");
  await expect(at).toHaveText("G3");
  await field.fill("casey");
  await expect(count).not.toHaveText("1 of 1");
  const all = Number((await count.innerText()).split(" of ")[1]);
  expect(all).toBeGreaterThan(5);
  await expect(main.locator('[data-mark="here"]')).toHaveText("Casey");
  await field.press("Shift+Enter");
  await expect(count).toHaveText(`${all} of ${all}`);
  await expect(reader.getByRole("tab", { name: "People" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  await expect(reader.locator('[data-mark="here"]')).toBeInViewport();
  await field.press("Escape");
  await expect(grid).toBeFocused();
  await expect(reader.locator("[data-mark]")).toHaveCount(0);
});

test("slides are gone to by how they look", async ({ page, request }) => {
  const reader = await open(
    page,
    request,
    "Season.pptx",
    "documents/season.pptx",
  );
  const pill = reader.getByRole("group", { name: "View" });
  await pill.getByRole("button", { name: /^Slide 1 of 3/ }).click();
  const list = page.getByRole("dialog", { name: "Slides" });
  await expect(list.locator(".reader-thumb .slide-surface")).toHaveCount(3);
  await settle(page);
  const scan = await new AxeBuilder({ page })
    .include(".reader-contents")
    .analyze();
  expect(scan.violations).toEqual([]);
  await list.getByRole("button", { name: /Open day/ }).click();
  await expect(
    pill.getByRole("button", { name: /^Slide 3 of 3/ }),
  ).toBeVisible();
  await expect(
    reader.locator(".slide-text", { hasText: "Open day" }),
  ).toBeInViewport();

  const { field, count } = finder(reader);
  await pill.getByRole("button", { name: "Find" }).click();
  await field.fill("compost");
  await expect(count).toHaveText("1 of 1");
  await expect(
    reader.locator(".slide-cell", { hasText: "Turns the compost" }),
  ).toBeInViewport();
  await field.press("Escape");

  // Larger than there's room for, it can be scrolled to both sides.
  const surface = reader.locator(".slide-surface").first();
  const wide = async () => (await surface.boundingBox())!.width;
  const before = await wide();
  for (let n = 0; n < 3; n++)
    await pill.getByRole("button", { name: "Larger" }).click();
  await expect.poll(wide).toBeGreaterThan(before * 1.3);
  await pill.getByRole("button", { name: /Fit the width/ }).click();
  await expect.poll(wide).toBeCloseTo(before, 0);

  // What's typed is taken back with a tap, as there's no keyboard for that on a phone.
  await reader.locator(".slide-text", { hasText: "Open day" }).click();
  await page.keyboard.press("End");
  await page.keyboard.type(" at last");
  await expect(reader.getByText("Open day at last")).toBeVisible();
  await reader.getByRole("button", { name: "Undo" }).click();
  await expect(reader.getByText("Open day at last")).toHaveCount(0);
});

test("a text file: words are lit where they stand", async ({
  page,
  request,
}) => {
  const lines = Array.from(
    { length: 90 },
    (_, n) =>
      `${n + 1}. ${n % 9 === 4 ? "Garlic for the café" : "Beans"} in bed ${n + 1}, and somebody waters it before the sun is on the bed and before the shop opens on that side of the street.`,
  );
  const reader = await open(
    page,
    request,
    "Season.md",
    Buffer.from(lines.join("\n")),
  );
  const { field, count } = finder(reader);
  await reader.getByRole("button", { name: "Find", exact: true }).click();
  // Without the accent it's found as well.
  await field.fill("garlic for the cafe");
  await expect(count).toHaveText("1 of 10");
  for (let n = 0; n < 6; n++) await field.press("Enter");
  await expect(count).toHaveText("7 of 10");
  await expect(reader.locator("mark[data-here]")).toBeInViewport();
  const [over, under] = await reader
    .locator(".text-editor")
    .evaluateAll((all) =>
      all.map((one) => [one.scrollHeight, one.clientWidth, one.scrollTop]),
    );
  expect(over).toEqual(under);
  await field.press("Escape");
  expect(
    await page.evaluate(() => {
      const own = document.activeElement as HTMLTextAreaElement;
      return own.value.slice(own.selectionStart, own.selectionEnd);
    }),
  ).toBe("Garlic for the café");
});

test("a picture comes nearer with a double click, where it was clicked", async ({
  page,
  request,
}) => {
  const picture = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    [canvas.width, canvas.height] = [2400, 1600];
    const pen = canvas.getContext("2d")!;
    for (let x = 0; x < 24; x++)
      for (let y = 0; y < 16; y++) {
        pen.fillStyle = `hsl(${x * 15} 40% ${30 + y * 3}%)`;
        pen.fillRect(x * 100, y * 100, 96, 96);
      }
    return canvas.toDataURL("image/png").split(",")[1];
  });
  const reader = await open(
    page,
    request,
    "Beds.png",
    Buffer.from(picture, "base64"),
  );
  const image = reader.locator(".image-desk img");
  const size = reader.locator(".reader-zoom > button").nth(1);
  await expect(size).not.toHaveText("1%");
  const usual = await size.innerText();
  const stage = (await reader.locator(".image-stage").boundingBox())!;
  const [x, y] = [stage.x + stage.width * 0.7, stage.y + stage.height * 0.45];
  /** What part of the picture is under the pointer. */
  const under = async () => {
    const box = (await image.boundingBox())!;
    return [(x - box.x) / box.width, (y - box.y) / box.height];
  };
  const before = await under();
  await page.mouse.dblclick(x, y);
  await expect(size).toHaveText("100%");
  const after = await under();
  expect(after[0]).toBeCloseTo(before[0], 1);
  expect(after[1]).toBeCloseTo(before[1], 1);
  await size.click();
  await expect(size).toHaveText(usual);
});

test("a PDF: what's drawn is taken back, and a save keeps the place", async ({
  page,
  request,
}) => {
  const reader = await open(page, request, "Guide.pdf", "documents/guide.pdf");
  const pill = reader.getByRole("group", { name: "View" });
  const size = reader.locator(".reader-zoom > button").nth(1);
  await pill.getByRole("button", { name: "Larger" }).click();
  await expect(size).toHaveText("100%");
  await pill.getByRole("button", { name: /^Page 1 of 6/ }).click();
  await page.getByRole("textbox", { name: "Go to page" }).fill("5");
  await page.keyboard.press("Enter");
  const five = pill.getByRole("button", { name: /^Page 5 of 6/ });
  await expect(five).toBeVisible();
  const drawn = reader.locator(".pdf-stage .inkEditor");
  const draw = async () => {
    const box = (await reader.locator(".pdf-stage").boundingBox())!;
    await page.mouse.move(box.x + 200, box.y + 200);
    await page.mouse.down();
    await page.mouse.move(box.x + 300, box.y + 260, { steps: 8 });
    await page.mouse.up();
  };
  await reader.getByRole("button", { name: "Draw" }).click();
  const undo = reader.getByRole("button", { name: "Undo" });
  await expect(undo).toBeDisabled();
  await draw();
  // It belongs to the file by itself, a moment after.
  await expect(drawn).toHaveCount(1);
  await undo.click();
  await expect(drawn).toHaveCount(0);
  await reader.getByRole("button", { name: "Redo" }).click();
  await expect(drawn).toHaveCount(1);
  await undo.click();
  // Or at once, when it's saved.
  await draw();
  await reader.getByRole("button", { name: "Save" }).click();
  await expect(reader.locator(".reader-status")).toHaveText("In Files");
  // Drawn anew from the file, with the line in it.
  await expect(drawn).toHaveCount(0);
  await expect(five).toBeVisible();
  await expect(size).toHaveText("100%");
  await expect(
    reader.locator('.page[data-page-number="5"] .inkAnnotation'),
  ).toHaveCount(1);
});

test.describe("on a phone", () => {
  test.use({ hasTouch: true, isMobile: true });

  /** Two fingers, from so far apart to so far. */
  async function pinch(page: Page, on: Locator, from: number, to: number) {
    const box = (await on.boundingBox())!;
    const [x, y] = [box.x + box.width / 2, box.y + box.height * 0.4];
    const touch = await page.context().newCDPSession(page);
    const send = (type: "touchStart" | "touchMove" | "touchEnd", wide = 0) =>
      touch.send("Input.dispatchTouchEvent", {
        type,
        touchPoints: wide
          ? [
              { x: x - wide / 2, y, id: 0 },
              { x: x + wide / 2, y, id: 1 },
            ]
          : [],
      });
    await send("touchStart", from);
    for (let n = 1; n <= 10; n++) {
      await send("touchMove", from + ((to - from) * n) / 10);
      await page.waitForTimeout(20);
    }
    await send("touchEnd");
    await touch.detach();
  }

  test("a PDF: its contents, two fingers, and words", async ({
    page,
    request,
  }) => {
    const reader = await open(
      page,
      request,
      "Guide.pdf",
      "documents/guide.pdf",
      phone,
    );
    const stage = reader.locator(".pdf-stage");
    const pill = reader.getByRole("group", { name: "View" });
    const sheet = stage.locator(".page").first();
    const wide = async () => (await sheet.boundingBox())!.width;
    // As wide as the screen, with a little room around it.
    expect(await wide()).toBeCloseTo(phone.width - 16, -1);
    expect((await sheet.boundingBox())!.y).toBeGreaterThan(
      (await stage.boundingBox())!.y + 6,
    );
    await pill.getByRole("button", { name: /^Page 1 of 6/ }).click();
    const list = page.getByRole("dialog", { name: "Contents" });
    await expect(list.locator("ol")).toHaveText(
      /Welcome1Beds2Paths3Compost4Water5Tools6/,
    );
    await list.getByRole("button", { name: /Water/ }).click();
    await expect(
      pill.getByRole("button", { name: /^Page 5 of 6/ }),
    ).toBeVisible();

    const usual = await wide();
    await pinch(page, stage, 100, 200);
    await expect.poll(wide).toBeGreaterThan(usual * 1.7);
    await expect(
      pill.getByRole("button", { name: /^Page 5 of 6/ }),
    ).toBeVisible();
    // Smaller than the screen is no use: it comes back.
    await pinch(page, stage, 300, 60);
    await expect
      .poll(async () => Math.abs((await wide()) - usual))
      .toBeLessThan(2);
    // Fingers that are quicker than the page is drawn count as well.
    await stage.evaluate((on) => {
      const { left, top, width } = on.getBoundingClientRect();
      const fingers = (apart: number) =>
        [-1, 1].map(
          (side, identifier) =>
            new Touch({
              identifier,
              target: on,
              clientX: left + width / 2 + (side * apart) / 2,
              clientY: top + 200,
            }),
        );
      for (const [type, touches] of [
        ["touchstart", fingers(100)],
        ["touchmove", fingers(150)],
        ["touchmove", fingers(200)],
        ["touchend", []],
      ] as const)
        on.dispatchEvent(
          new TouchEvent(type, { bubbles: true, touches: [...touches] }),
        );
    });
    await expect.poll(wide).toBeGreaterThan(usual * 1.7);
    await pinch(page, stage, 300, 60);
    await expect
      .poll(async () => Math.abs((await wide()) - usual))
      .toBeLessThan(2);

    const { field, count } = finder(reader);
    await pill.getByRole("button", { name: "Find" }).click();
    await expect(field).toBeFocused();
    await expect(pill).toBeHidden();
    await field.fill("water");
    await expect(count).toHaveText(/ of 4$/);
    await expect(stage.locator(".highlight.selected")).toBeInViewport();
    await reader.getByRole("button", { name: "Next", exact: true }).click();
    // The keyboard stays.
    await expect(field).toBeFocused();
    await reader.getByRole("button", { name: "Close find" }).click();
    await expect(stage.locator(".highlight")).toHaveCount(0);
  });

  test("a document's text: its letters grow around what's read", async ({
    page,
    request,
  }) => {
    const reader = await open(
      page,
      request,
      "Handbook.docx",
      "documents/handbook.docx",
      phone,
    );
    const frame = reader.locator(".word-frame");
    const words = reader.locator(".word-run p", { hasText: "Each bed is" });
    const size = () =>
      words.evaluate((p) => parseFloat(getComputedStyle(p).fontSize));
    const top = () =>
      words.evaluate(
        (p) =>
          p.getBoundingClientRect().top -
          p.closest(".word-frame")!.getBoundingClientRect().top,
      );
    await frame.evaluate((element) => {
      const p = [...element.querySelectorAll(".word-run p")].find((one) =>
        one.textContent!.includes("Each bed is"),
      )!;
      element.scrollTop +=
        p.getBoundingClientRect().top -
        element.getBoundingClientRect().top -
        10;
    });
    const [before, was] = [await size(), await top()];
    await pinch(page, frame, 100, 160);
    await expect.poll(size).toBeGreaterThan(before * 1.4);
    expect(Math.abs((await top()) - was)).toBeLessThan(12);
    // No smaller than can be read.
    await pinch(page, frame, 300, 60);
    await expect.poll(size).toBeGreaterThan(before * 0.65);
    await expect
      .poll(() =>
        frame.evaluate((element) => element.scrollWidth - element.clientWidth),
      )
      .toBe(0);
  });
});
