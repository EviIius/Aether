import { addMenu, closeTools, webTool, libraryTool } from "./helpers";
import { test, expect, type APIRequestContext } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { mkdir } from "node:fs/promises";
import { settle } from "./helpers";

const dir = "../artifacts/phase-7/7b";
async function setup(
  request: APIRequestContext,
  theme: "light" | "dark" = "light",
) {
  await request.delete("/api/library", { data: { confirmation: "DELETE" } });
  const conn = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      auto_title: false,
      "appearance.theme": theme,
      "appearance.font": "serif",
      "appearance.size": "M",
      "appearance.reduce_motion": "system",
      default_connection_id: conn.id,
      default_model_id: "fake-chat",
      "web.default_on": false,
      "library.requires_local": true,
      "library.query_prefix": "",
      "library.document_prefix": "",
    },
  });
  await request.post("/api/library/embedding", {
    data: { embedding: { connection_id: conn.id, model_id: "fake-embedding" } },
  });
  const collection = await (
    await request.post("/api/library/collections", {
      data: { name: "Invented policies" },
    })
  ).json();
  const body = await (
    await request.post("/api/library/documents", {
      multipart: {
        collection_id: collection.id,
        file: {
          name: "Invented-handbook.pdf",
          mimeType: "application/pdf",
          buffer: await import("node:fs/promises").then((fs) =>
            fs.readFile("../server/tests/fixtures/documents/two-pages.pdf"),
          ),
        },
      },
    })
  ).json();
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/library")).json()).documents.find(
          (d: { id: string }) => d.id === body.id,
        )?.status,
    )
    .toBe("ready");
  return { doc: body.id, collection, conn };
}

for (const width of [390, 1440])
  for (const theme of ["light", "dark"] as const)
    test(`7B Library scope citations retained history ${width} ${theme}`, async ({
      page,
      request,
    }, testInfo) => {
      await setup(request, theme);
      await page.setViewportSize({ width, height: 900 });
      await page.addInitScript(
        (theme) => localStorage.setItem("workbench-theme", theme),
        theme,
      );
      await page.goto("/");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      const library = await libraryTool(page);
      await expect(library).toBeEnabled();
      await (await webTool(page)).click();
      await expect(await webTool(page)).toHaveAttribute("aria-checked", "true");
      await library.click();
      await expect(page.locator(".composer-note")).toHaveText(
        "Search is off while Library is on. They work one at a time.",
      );
      await expect(
        page.getByText(
          "Library and web search can't be combined in one message.",
          { exact: true },
        ),
      ).toHaveCount(0);
      await expect(library).toHaveAttribute("aria-checked", "true");
      await expect(await webTool(page)).toHaveAttribute(
        "aria-checked",
        "false",
      );
      await closeTools(page);
      await page
        .getByRole("button", { name: "Choose Library collections" })
        .click();
      await page.getByRole("checkbox", { name: "Invented policies" }).check();
      await page.keyboard.press("Escape");
      const composer = page.locator(".composer textarea");
      await composer.fill("#lib What does the invented handbook say?");
      await page
        .getByRole("button", { name: "Send message", exact: true })
        .click();
      await expect(page.getByTestId("library-activity")).toContainText(
        "Searched your Library",
      );
      await expect(
        page.getByRole("button", { name: "Send message", exact: true }),
      ).toBeVisible();
      const citation = page
        .getByRole("button", {
          name: "View source: Invented-handbook.pdf",
          exact: true,
        })
        .first();
      await expect(citation).toBeVisible();
      await citation.click();
      await expect(
        page.getByRole("link", { name: "Open file" }),
      ).toHaveAttribute("href", /#page=1/);
      await expect(page.getByLabel("Citation sources")).toContainText(
        "Invented silver orchard",
      );
      await settle(page);
      expect(
        (await new AxeBuilder({ page }).analyze()).violations.filter((v) =>
          ["serious", "critical"].includes(v.impact ?? ""),
        ),
      ).toEqual([]);
      await mkdir(dir, { recursive: true });
      await page.screenshot({
        path: `${dir}/fake-library-card-${width}-${theme}-${testInfo.project.name}.png`,
      });
      if (width < 640)
        await page.getByRole("button", { name: "Close citation" }).click();
      else await page.keyboard.press("Escape");
      await page.getByRole("button", { name: /1 source\b/ }).click();
      await page.getByRole("button", { name: "What the model saw" }).click();
      await expect(
        page.getByRole("dialog", { name: "Sources", exact: true }),
      ).toContainText("Invented silver orchard");
      await settle(page);
      expect(
        (await new AxeBuilder({ page }).analyze()).violations.filter((v) =>
          ["serious", "critical"].includes(v.impact ?? ""),
        ),
      ).toEqual([]);
      await page.screenshot({
        path: `${dir}/fake-library-sources-${width}-${theme}-${testInfo.project.name}.png`,
      });
      await page.keyboard.press("Escape");
      const snapshot = await (await request.get("/api/library")).json();
      await request.delete(
        `/api/library/documents/${snapshot.documents[0].id}`,
      );
      await page.reload();
      await expect(citation).toBeVisible();
      await citation.click();
      await expect(
        page.getByText(
          "Original file removed. Saved passages remain available.",
        ),
      ).toBeVisible();
      await expect(page.getByRole("link", { name: "Open file" })).toHaveCount(
        0,
      );
    });

test("7B Library touch targets and reasoning toolbar fit at 320 pixels", async ({
  page,
  request,
}) => {
  await setup(request);
  await request.patch("/api/settings", {
    data: { default_model_id: "fake-reasoning" },
  });
  await page.setViewportSize({ width: 320, height: 900 });
  await page.goto("/");
  await (await libraryTool(page)).click();
  await expect(await libraryTool(page)).toBeChecked();
  await closeTools(page);
  for (const name of ["Add files and tools", "Choose model"]) {
    const control = page.getByRole("button", { name, exact: true });
    const box = await control.boundingBox();
    expect(box).not.toBeNull();
    // Drawn at 40 points; the tap area round it reaches 44.
    expect(box!.width).toBeGreaterThanOrEqual(40);
    expect(box!.height).toBeGreaterThanOrEqual(40);
    expect(
      await page.evaluate(
        ({ x, y, name }) =>
          document
            .elementFromPoint(x, y)
            ?.closest("button")
            ?.getAttribute("aria-label") === name,
        { x: box!.x + box!.width / 2, y: box!.y - 1.5, name },
      ),
    ).toBe(true);
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(320);
  }
  const scope = page.getByRole("button", {
    name: "Choose Library collections",
    exact: true,
  });
  await expect(scope).toBeVisible();
  await settle(page);
  const scopeBox = await scope.boundingBox();
  expect(scopeBox!.height).toBeGreaterThanOrEqual(36);
  expect(scopeBox!.width).toBeGreaterThanOrEqual(22);
  expect(scopeBox!.x).toBeGreaterThanOrEqual(0);
  expect(scopeBox!.x + scopeBox!.width).toBeLessThanOrEqual(320);
  const send = await page
    .getByRole("button", { name: "Send message", exact: true })
    .boundingBox();
  expect(send).not.toBeNull();
  expect(send!.x + send!.width).toBeLessThanOrEqual(320);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(320);
});

test("7B disabled Library can be turned off; missing files and failure notices", async ({
  page,
  request,
}) => {
  await request.delete("/api/library", { data: { confirmation: "DELETE" } });
  await request.post("/api/library/embedding", { data: { embedding: null } });
  await page.goto("/");
  const library = await libraryTool(page);
  await expect(library).toHaveAttribute("aria-disabled", "true");
  await expect(addMenu(page)).toContainText("Choose an embedding model");
  await closeTools(page);
  const conn = (await (await request.get("/api/connections")).json())[0];
  const item = await (
    await request.post("/api/chats", {
      data: { connection_id: conn.id, model_id: "fake-chat" },
    })
  ).json();
  await request.patch(`/api/chats/${item.id}`, {
    data: { library_enabled: true },
  });
  await page.goto(`/c/${item.id}`);
  await page.locator(".composer textarea").fill("#lib Synthetic empty scope");
  await page.getByRole("button", { name: "Send message", exact: true }).click();
  await expect(page.locator(".answer-notice")).toContainText(
    "No ready files in this scope",
  );
  await (await libraryTool(page)).click();
  await expect(await libraryTool(page)).not.toBeChecked();
});

test("7B all synthetic answer states axe and keyboard", async ({
  page,
}, testInfo) => {
  // Whole-page axe runs over every answer state on /design.
  test.setTimeout(120_000);
  for (const width of [390, 1440])
    for (const theme of ["light", "dark"] as const) {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: theme });
      await page.goto("/design");
      await page
        .getByRole("button", {
          name: theme === "light" ? "Light" : "Dark",
          exact: true,
        })
        .click();
      await page.goto("/design?library-answers");
      await expect(page.locator("html")).toHaveAttribute("data-theme", theme);
      await mkdir(dir + "/states", { recursive: true });
      for (const state of [
        "Ready",
        "Searching",
        "Empty scope",
        "Failed",
        "Uncited",
        "Removed file",
        "No embedding",
        "No ready files",
        "Remote model",
        "Collections",
      ]) {
        await page.getByRole("button", { name: state, exact: true }).click();
        await settle(page);
        const citations = page.getByRole("button", {
          name: "View source: Invented-handbook.pdf",
          exact: true,
        });
        if (
          [
            "Searching",
            "Empty scope",
            "Failed",
            "Uncited",
            "No embedding",
            "No ready files",
            "Remote model",
          ].includes(state)
        ) {
          await expect(citations).toHaveCount(0);
        } else {
          await expect(citations).toHaveCount(1);
        }
        if (
          ["No embedding", "No ready files", "Remote model"].includes(state)
        ) {
          await expect(
            page.getByRole("button", { name: "Library", exact: true }),
          ).toHaveAttribute("aria-disabled", "true");
          await expect(page.getByTestId("library-activity")).toHaveCount(0);
        }
        if (
          [
            "Searching",
            "Empty scope",
            "Failed",
            "No embedding",
            "No ready files",
            "Remote model",
          ].includes(state)
        ) {
          await expect(
            page.getByRole("button", { name: /1 source\b/ }),
          ).toHaveCount(0);
        }
        expect(
          (await new AxeBuilder({ page }).analyze()).violations.filter((v) =>
            ["serious", "critical"].includes(v.impact ?? ""),
          ),
        ).toEqual([]);
        await page.screenshot({
          path: `${dir}/states/fake-library-answer-${state.toLowerCase().replaceAll(" ", "-")}-${width}-${theme}-${testInfo.project.name}.png`,
        });
      }
      await page
        .getByRole("button", { name: "Choose Library collections" })
        .click();
      await settle(page);
      expect(
        (await new AxeBuilder({ page }).analyze()).violations.filter((v) =>
          ["serious", "critical"].includes(v.impact ?? ""),
        ),
      ).toEqual([]);
      await page.keyboard.press("Escape");
      await expect(page.getByLabel("Library scope")).toHaveCount(0);
      await expect(
        page.getByRole("button", { name: "Choose Library collections" }),
      ).toBeFocused();
      await mkdir(dir, { recursive: true });
      await page.screenshot({
        path: `${dir}/fake-library-answer-preview-${width}-${theme}-${testInfo.project.name}.png`,
      });
    }
});
