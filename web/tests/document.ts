import { readFileSync } from "node:fs";
import {
  expect,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";

/** What the tests of documents share. All of these are invented (server/tests/papers.py). */
const FIXTURES = "../server/tests/fixtures/documents";
export const desk = { width: 1440, height: 900 };
export const phone = { width: 393, height: 852 };

export async function emptied(request: APIRequestContext) {
  for (const item of await (await request.get("/api/docs")).json())
    await request.delete(`/api/docs/${item.id}`);
}

/** Puts a document into Files, and says what the server calls it. */
export async function put(request: APIRequestContext, name = "plan.docx") {
  const made = await request.post("/api/docs/upload", {
    multipart: {
      file: {
        name,
        mimeType: "application/octet-stream",
        buffer: readFileSync(`${FIXTURES}/${name}`),
      },
    },
  });
  return `doc:${(await made.json()).id}`;
}

/** Opens one that's in Files. */
export async function show(page: Page, name = "plan.docx") {
  await page.goto("/files");
  await page.getByRole("button", { name: `Open ${name}` }).click();
  const reader = page.locator("[data-slot=reader]");
  await expect(reader.locator(".word-run p, .slide p").first()).toBeVisible();
  return reader;
}

export async function open(
  page: Page,
  request: APIRequestContext,
  { name = "plan.docx", size = desk } = {},
) {
  const ref = await put(request, name);
  await page.setViewportSize(size);
  return { reader: await show(page, name), ref };
}

export const words = (reader: Locator, text: string | RegExp) =>
  reader.locator(".word-run p", { hasText: text }).first();

export const tool = (reader: Locator, name: string | RegExp) =>
  reader.getByRole("toolbar", { name: "Formatting" }).getByRole("button", {
    name,
    ...(typeof name === "string" && { exact: true }),
  });

/** The document as the server has it, once it's saved. */
export async function saved<Block>(
  reader: Locator,
  request: APIRequestContext,
  ref: string,
): Promise<Block[]> {
  await expect(reader.locator(".reader-status")).toHaveText("Saved", {
    timeout: 10_000,
  });
  const model = await request.get("/api/files/model", { params: { ref } });
  return (await model.json()).blocks;
}
