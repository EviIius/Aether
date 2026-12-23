import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

// The fake model repeats whatever follows "#planner:", so the answer is this invented note.
const ask =
  "#planner:# Invented notes\n\n| Item | Cost |\n|---|---|\n| Rent | $1,200.00 |\n\n" +
  "Make this a Word doc and a spreadsheet.";

test("asking for Word and Excel gives the answer files to download @smoke", async ({
  page,
  request,
}) => {
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-chat",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
    },
  });
  await page.goto("/");
  await page.locator(".composer textarea").fill(ask);
  await page.getByRole("button", { name: "Send message" }).click();

  const files = page.getByRole("group", { name: "Files from this answer" });
  // Called by the words of its title and the day it was written.
  const word = files.getByRole("link", {
    name: /^Download Invented_Notes_\d{4}-\d\d-\d\d as a Word document$/,
  });
  await expect(word).toBeVisible();
  await expect(
    files.getByRole("link", {
      name: /^Download Invented_Notes_\d{4}-\d\d-\d\d as an Excel workbook$/,
    }),
  ).toBeVisible();
  const href = await word.getAttribute("href");
  const docx = await request.get(href!);
  expect(docx.status()).toBe(200);
  expect(docx.headers()["content-type"]).toContain("wordprocessingml.document");
  expect(docx.headers()["content-disposition"]).toMatch(
    /"Invented_Notes_\d{4}-\d\d-\d\d\.docx"/,
  );
  expect((await docx.body()).subarray(0, 2).toString()).toBe("PK");

  await page.getByRole("button", { name: "More actions" }).last().click();
  const menu = page.getByRole("menu");
  await expect(
    menu.getByRole("menuitem", { name: "Download as Word document" }),
  ).toBeVisible();
  const excel = menu.getByRole("menuitem", {
    name: "Download as Excel workbook",
  });
  await expect(excel).toHaveAttribute(
    "href",
    /\/api\/messages\/.+\/download\?format=xlsx$/,
  );
  const xlsx = await request.get((await excel.getAttribute("href"))!);
  expect(xlsx.headers()["content-type"]).toContain("spreadsheetml.sheet");
});

for (const width of [390, 1280])
  for (const theme of ["light", "dark"])
    test(`answer files on /design are accessible at ${width} ${theme}`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (value) => localStorage.setItem("workbench-theme", value),
        theme,
      );
      await page.goto("/design");
      const section = page.getByRole("region", { name: "Answer files" });
      await section.scrollIntoViewIfNeeded();
      await expect(
        section.getByRole("link", {
          name: /^Download Weekly_Sync\w*_Notes_2026-12-06 as a Word document$/,
        }),
      ).toBeVisible();
      await expect(section.getByRole("link")).toHaveCount(4);
      await section.screenshot({
        animations: "disabled",
        path: `../artifacts/office/files-${width}-${theme}.png`,
      });
      const violations = (
        await new AxeBuilder({ page })
          .include('[aria-label="Answer files"]')
          .analyze()
      ).violations.filter((v) =>
        ["serious", "critical"].includes(v.impact ?? ""),
      );
      expect(violations).toEqual([]);
    });
