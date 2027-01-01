import { readFileSync } from "node:fs";
import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { desk, emptied, phone } from "./document";

/** Files in their full editors (SPEC §F28). The editor in these tests is a small invented one
 * (server/tests/fixtures/editor), which speaks as the real ones do. */
const FIXTURES = "../server/tests/fixtures";

const editors = (request: APIRequestContext, there: boolean) =>
  request.post(`http://127.0.0.1:18787/tests/editors?there=${there}`);

test.beforeEach(async ({ request }) => {
  await emptied(request);
  await editors(request, true);
});
test.afterEach(({ request }) => editors(request, false));

async function put(request: APIRequestContext, path: string) {
  const made = await request.post("/api/docs/upload", {
    multipart: {
      file: {
        name: path.split("/").at(-1)!,
        mimeType: "application/octet-stream",
        buffer: readFileSync(`${FIXTURES}/${path}`),
      },
    },
  });
  return `doc:${(await made.json()).id}`;
}

/** The window of an editor, and what the invented one knows. */
function craft(page: Page) {
  const shown = page.locator("[data-slot=craft-window]");
  const canvas = shown.frameLocator("iframe").locator("canvas");
  return {
    shown,
    canvas,
    stage: shown.locator(".craft-stage"),
    status: shown.locator(".craft-status"),
    note: shown.locator(".craft-note"),
    done: shown.getByRole("button", { name: "Done" }),
    font: shown.getByRole("button", { name: /^Font/ }),
    state: (): Promise<{
      typed: string;
      font: string;
      fonts: string[];
      dark: boolean;
    }> =>
      canvas.evaluate(() => {
        const { file: _, ...state } = (
          window as unknown as { __editor: Record<string, unknown> }
        ).__editor;
        return state as never;
      }),
    run: (command: string) =>
      canvas.evaluate(
        (_, command) =>
          (
            window as unknown as {
              wordcraft: { request: (how: string, what: object) => unknown };
            }
          ).wordcraft.request("engine.execute", { command }),
        command,
      ),
  };
}

/** Opens a file in Files, and then in the full editor. */
async function edit(page: Page, name: string) {
  await page.setViewportSize(desk);
  await page.goto("/files");
  await page.getByRole("button", { name: `Open ${name}` }).click();
  const reader = page.locator("[data-slot=reader]");
  await reader
    .getByRole("button", { name: "Open in WordCraft, the full editor" })
    .click();
  const editor = craft(page);
  await expect(editor.stage).toHaveAttribute("data-stage", "open");
  return { ...editor, reader };
}

test("a document is changed in the full editor and saves itself @smoke", async ({
  page,
  request,
}) => {
  const ref = await put(request, "documents/plan.docx");
  const { shown, status, done, reader } = await edit(page, "plan.docx");
  await expect(status).toHaveText("WordCraft");
  await expect(shown.locator(".craft-note")).toHaveCount(0);
  // The keyboard is in the editor already.
  await page.keyboard.type("Drew has the key.");
  await expect(status).toHaveText("Saved");
  await page.keyboard.type(" Casey too.");
  // What was typed last is in it, without waiting for it to save itself.
  await done.click();
  await expect(shown).toHaveCount(0);
  await expect(
    reader.locator(".word-run p", { hasText: "Drew has the key. Casey too." }),
  ).toBeVisible();
  const versions = await request.get(`/api/docs/${ref.slice(4)}/versions`);
  expect(await versions.json()).toHaveLength(1);
});

test("a file that would lose something stays as it is", async ({
  page,
  request,
}) => {
  const ref = await put(request, "editor/harvest.docx");
  const before = await (await request.get(`/api/files/info?ref=${ref}`)).json();
  const { shown, note, status, done, reader } = await edit(
    page,
    "harvest.docx",
  );
  await expect(note).toContainText(
    "WordCraft can't keep 1 chart of this file. Your changes go into a copy, and the file stays as it is.",
  );
  await page.keyboard.type("Beans, mostly.");
  await expect(status).toHaveText("Saved to harvest (WordCraft).docx");
  await done.click();
  await expect(shown).toHaveCount(0);
  await expect(reader.locator(".reader-name")).toContainText(
    "harvest (WordCraft).docx",
  );
  const after = await (await request.get(`/api/files/info?ref=${ref}`)).json();
  expect(after.version).toBe(before.version);
});

test("the file itself is changed when that's what he wants", async ({
  page,
  request,
}) => {
  const ref = await put(request, "editor/harvest.docx");
  const before = await (await request.get(`/api/files/info?ref=${ref}`)).json();
  const { note, status } = await edit(page, "harvest.docx");
  await note.getByRole("button", { name: "Change the file itself" }).click();
  await expect(note).toContainText("What it was stays under Earlier versions.");
  await page.keyboard.type("Beans.");
  await expect(status).toHaveText("Saved");
  const after = await (await request.get(`/api/files/info?ref=${ref}`)).json();
  expect(after.version).not.toBe(before.version);
  expect(await (await request.get("/api/docs")).json()).toHaveLength(1);
});

test("a new document opens in the full editor, ready to type into", async ({
  page,
}) => {
  await page.setViewportSize(desk);
  await page.goto("/files");
  await page.getByRole("button", { name: "Blank document" }).click();
  const { shown, stage, state, done } = craft(page);
  await expect(stage).toHaveAttribute("data-stage", "open");
  await page.keyboard.type("Tools");
  expect((await state()).typed).toBe("Tools");
  await done.click();
  await expect(shown).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Open Untitled document.docx" }),
  ).toBeVisible();
});

test("fonts come from the Mac, which the editor can't see", async ({
  page,
  request,
}) => {
  await put(request, "documents/plan.docx");
  const { font, state, status } = await edit(page, "plan.docx");
  await expect(font).toHaveText("Calibri");
  await font.click();
  const menu = page.locator(".craft-fonts");
  // Every family once. Its kinds are found by typing.
  await expect(menu.getByRole("option")).toHaveText([
    ...["Arial", "Calibri", "Cambria", "Courier New", "Times New Roman"],
    "Larch Sans",
  ]);
  await expect(menu).toContainText("Aptos isn't on this Mac, so Inter");
  await page.keyboard.type("larch");
  await expect(menu.getByRole("option")).toHaveText([
    "Larch Sans",
    "Larch Sans Light",
  ]);
  await page.keyboard.press("Enter");
  await expect(font).toHaveText("Larch Sans");
  const now = await state();
  expect(now.font).toBe("Larch Sans");
  // Its regular and its bold letters.
  expect(now.fonts).toHaveLength(2);
  // And on he types.
  await page.keyboard.type("Ready.");
  await expect(status).toHaveText("Saved");
  await font.click();
  await expect(menu.getByText("Used last")).toBeVisible();
});

test("it looks as Aether does, also when that changes", async ({
  page,
  request,
}) => {
  await put(request, "documents/plan.docx");
  await page.addInitScript(() => {
    try {
      localStorage.setItem("workbench-theme", "dark");
    } catch {
      /* The editor's page has nowhere to keep it. */
    }
  });
  const { state } = await edit(page, "plan.docx");
  expect((await state()).dark).toBe(true);
});

test("what an editor makes besides goes into Files", async ({
  page,
  request,
}) => {
  await put(request, "documents/plan.docx");
  const { run, status, shown, done } = await edit(page, "plan.docx");
  await run("file.saveAs");
  await expect(status).toHaveText("Saved to plan 2.docx");
  await done.click();
  await expect(shown).toHaveCount(0);
  const names = (await (await request.get("/api/docs")).json()).map(
    (doc: { name: string }) => doc.name,
  );
  expect(names.sort()).toEqual(["plan 2.docx", "plan.docx"]);
});

test("one that can't be opened can be left again", async ({
  page,
  request,
}) => {
  await put(request, "editor/Broken.docx");
  await page.setViewportSize(desk);
  await page.goto("/files");
  await page.getByRole("button", { name: "Open Broken.docx" }).click();
  await page.getByRole("button", { name: /the full editor/ }).click();
  const { shown } = craft(page);
  const said = shown.getByRole("alert");
  await expect(said).toContainText("WordCraft couldn't open this file");
  await expect(said).toContainText("It isn't a document.");
  await said.getByRole("button", { name: "Close" }).click();
  await expect(shown).toHaveCount(0);
  await expect(page.locator("[data-slot=reader]")).toBeVisible();
});

test("an editor can't reach anything of Aether's", async ({
  page,
  request,
}) => {
  await put(request, "documents/plan.docx");
  const { canvas } = await edit(page, "plan.docx");
  const tried = await canvas.evaluate(async () => {
    const out: Record<string, string> = {};
    const attempt = async (name: string, what: () => unknown) => {
      try {
        await what();
        out[name] = "it could";
      } catch {
        out[name] = "no";
      }
    };
    await attempt("chats", () => fetch("/api/chats"));
    await attempt("the web", () => fetch("https://larch.example/"));
    await attempt("the page", () => window.parent.document.body);
    await attempt("cookies", () => document.cookie);
    await attempt("storage", () => indexedDB.open("aether"));
    out.origin = window.origin;
    return out;
  });
  expect(tried).toEqual({
    ...{ chats: "no", "the web": "no", "the page": "no" },
    ...{ cookies: "no", storage: "no", origin: "null" },
  });
});

test("on a phone, and without the editors, Aether's own are there", async ({
  page,
  request,
}) => {
  await put(request, "documents/plan.docx");
  const full = page.getByRole("button", { name: /the full editor/ });
  await page.setViewportSize(phone);
  await page.goto("/files");
  await page.getByRole("button", { name: "Open plan.docx" }).click();
  await expect(
    page.locator("[data-slot=reader] .word-run").first(),
  ).toBeVisible();
  await expect(full).toHaveCount(0);
  await editors(request, false);
  await page.setViewportSize(desk);
  await page.goto("/files");
  await page.getByRole("button", { name: "Open plan.docx" }).click();
  await expect(
    page.locator("[data-slot=reader] .word-run").first(),
  ).toBeVisible();
  await expect(full).toHaveCount(0);
});

for (const theme of ["light", "dark"])
  test(`every state on /design is accessible, ${theme}`, async ({ page }) => {
    await page.addInitScript(
      (theme) => localStorage.setItem("workbench-theme", theme),
      theme,
    );
    await page.goto("/design?craft");
    await expect(page.locator("[data-slot=craft-sample]")).toHaveCount(11);
    await page.waitForTimeout(400);
    const axe = await new AxeBuilder({ page })
      .include(".design-page")
      .disableRules(["landmark-unique", "region", "landmark-one-main"])
      .analyze();
    expect(axe.violations).toEqual([]);
  });
