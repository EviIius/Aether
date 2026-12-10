import { expect, test, type Page } from "@playwright/test";
import { fileURLToPath } from "node:url";
import { mkdirSync, writeFileSync } from "node:fs";
import { settle } from "./helpers";

/**
 * Checkpoint D1 evidence: every screen, with invented content, at phone and desktop
 * widths in Midnight and in Cobalt light and dark. Not part of the suite: run it on its
 * own, with a fresh test server, and a label for the folder:
 *
 *   D1_SCREENS=before npx playwright test tests/d1-screens.spec.ts --project=chromium
 *
 * D1_ONLY=home,sources limits it to those screens. On the phone, each look also writes
 * targets-<look>-390.json: every control on screen smaller than 44 px.
 *
 * Pictures go to artifacts/d1/<label>/ (gitignored), named <screen>-<look>-<width>.png.
 */
const LABEL = process.env.D1_SCREENS ?? "";
const OUT = `../artifacts/d1/${LABEL}`;
const form = fileURLToPath(
  new URL("./fixtures/synthetic-form.pdf", import.meta.url),
);

test.skip(!LABEL, "Design-pass screenshots: set D1_SCREENS to a folder name.");
test.describe.configure({ mode: "serial" });

const LOOKS = [
  { id: "midnight", palette: "midnight", theme: "dark" },
  { id: "cobalt-light", palette: "cobalt", theme: "light" },
  { id: "cobalt-dark", palette: "cobalt", theme: "dark" },
] as const;
const WIDTHS = [390, 1280] as const;
const HEIGHT: Record<number, number> = { 390: 844, 1280: 800 };

/** Chats made once, then visited in every look. */
const chats: Record<string, string> = {};

async function useModel(
  request: import("@playwright/test").APIRequestContext,
  model: string,
  web: boolean,
) {
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: model,
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": web,
      "agent.enabled": true,
      "memory.enabled": true,
    },
  });
}

async function ask(page: Page, text: string, done: string, file?: string) {
  await page.goto("/");
  await expect(page.locator(".composer textarea")).toBeVisible();
  if (file) {
    await page.locator(".composer-file-input").setInputFiles(file);
    await expect(
      page.locator("[data-slot=document-chip]").first(),
    ).toBeVisible();
  }
  await page.locator(".composer textarea").fill(text);
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText(done).first()).toBeVisible({ timeout: 30_000 });
  await page.waitForURL(/\/c\//);
  return new URL(page.url()).pathname;
}

async function ui(page: Page, patch: Record<string, unknown>) {
  await page.evaluate(async (patch) => {
    const path = "/src/stores/ui.ts";
    const { useUI } = await import(path);
    useUI.getState().set(patch);
  }, patch);
}

test("seed invented content", async ({ page, request }) => {
  test.setTimeout(240_000);
  page.setDefaultTimeout(20_000);
  await page.setViewportSize({ width: 1280, height: 800 });

  await useModel(request, "fake-tools", true);
  chats.web = await ask(
    page,
    "Who won the 2021 NBA Finals?",
    "Synthetic agent answer",
  );
  await useModel(request, "fake-tools", false);
  chats.memory = await ask(
    page,
    "#agent:remember Remember that I prefer metric units",
    "Synthetic answer",
  );
  chats.form = await ask(
    page,
    "#agent:form Fill this in for me.",
    "review the drafted values",
    form,
  );

  await useModel(request, "fake-chat", false);
  const sample = await page.evaluate(async () => {
    const path = "/src/design/notesSample.ts";
    const { notesSample } = await import(path);
    return notesSample as string;
  });
  chats.notes = await ask(
    page,
    "#planner:" + sample,
    "Detailed notes: Synthetic planning sync",
  );
  chats.files = await ask(
    page,
    "#planner:# Invented household budget\n\n" +
      "| Item | Monthly | Note |\n|---|---:|---|\n" +
      "| Rent | $1,200.00 | Due on the 1st |\n| Groceries | $410.00 | Two shops a week |\n" +
      "| Transit | $96.00 | Monthly pass |\n\n" +
      "> **Tip:** groceries were 8% under plan.\n\n" +
      "```python\ntotal = 1200 + 410 + 96\n```\n\n" +
      "Make this a Word doc and a spreadsheet.",
    "Invented household budget",
  );
  // A failed answer: the fake runtime answers 500.
  await page.goto("/");
  await page.locator(".composer textarea").fill("#error:500 This one fails");
  await page.getByRole("button", { name: "Send message" }).click();
  await page.waitForURL(/\/c\//);
  await page.waitForTimeout(3000);
  chats.error = new URL(page.url()).pathname;

  // A collection, a saved answer and a site read into the Library.
  const made = await request.post("/api/library/collections", {
    data: { name: "Invented briefs" },
  });
  const collection = made.ok() ? (await made.json()).id : null;
  await request.post("/api/library/sites", {
    data: {
      url: "https://lanterns.example/",
      collection_id: collection,
      max_pages: 25,
    },
  });
  await expect
    .poll(
      async () =>
        (
          (await (await request.get("/api/library/sites")).json()) as {
            status: string;
          }[]
        )[0]?.status,
      { timeout: 60_000 },
    )
    .toMatch(/ready|failed/);
  await useModel(request, "fake-chat", false);
});

/** Controls on screen smaller than 44 px either way (inline text links excepted). */
async function smallTargets(page: Page) {
  return page.evaluate(() => {
    const out: string[] = [];
    const selector =
      "button, a[href], [role=button], [role=menuitem], [role=tab], [role=switch], " +
      "[role=checkbox], [role=radio], input:not([type=hidden]), select, textarea, summary";
    for (const element of document.querySelectorAll<HTMLElement>(selector)) {
      const box = element.getBoundingClientRect();
      if (!box.width || !box.height) continue;
      if (box.bottom <= 0 || box.top >= innerHeight) continue;
      if (box.right <= 0 || box.left >= innerWidth) continue;
      const style = getComputedStyle(element);
      if (style.visibility === "hidden" || style.pointerEvents === "none")
        continue;
      if (element.tagName === "A" && style.display === "inline") continue;
      if (element.closest("[inert], [aria-hidden=true]")) continue;
      if (box.width >= 44 && box.height >= 44) continue;
      const name = (
        element.getAttribute("aria-label") ||
        element.textContent ||
        element.getAttribute("placeholder") ||
        ""
      )
        .trim()
        .replace(/\s+/g, " ")
        .slice(0, 40);
      out.push(
        `${Math.round(box.width)}x${Math.round(box.height)} ${element.tagName.toLowerCase()}${
          element.getAttribute("role")
            ? "[" + element.getAttribute("role") + "]"
            : ""
        } "${name}"`,
      );
    }
    return out;
  });
}

type Shot = { name: string; run: (page: Page, width: number) => Promise<void> };

const shots: Shot[] = [
  {
    name: "home",
    run: async (page) => {
      await page.goto("/");
      await expect(page.locator(".composer textarea")).toBeVisible();
    },
  },
  {
    name: "sidebar",
    run: async (page, width) => {
      await page.goto("/");
      if (width < 1024)
        await page.getByRole("button", { name: "Open sidebar" }).click();
      await expect(
        page.getByRole("navigation", { name: "Chat history" }),
      ).toBeVisible();
    },
  },
  {
    name: "command",
    run: async (page) => {
      await page.goto("/");
      await ui(page, { command: true });
      await expect(page.getByRole("dialog").first()).toBeVisible();
    },
  },
  {
    name: "tools-menu",
    run: async (page) => {
      await page.goto(chats.files);
      await page
        .locator(".composer")
        .getByRole("button", { name: "Tools", exact: true })
        .click();
      await expect(
        page.getByRole("menu", { name: "Tools", exact: true }),
      ).toBeVisible();
    },
  },
  {
    name: "model-picker",
    run: async (page) => {
      await page.goto(chats.files);
      await page.getByRole("button", { name: "Choose model" }).first().click();
      await expect(page.getByRole("grid", { name: "Models" })).toBeVisible();
    },
  },
  {
    name: "chat-controls",
    run: async (page) => {
      await page.goto(chats.files);
      await page.getByRole("button", { name: "Chat controls" }).first().click();
    },
  },
  {
    name: "chat-menu",
    run: async (page) => {
      await page.goto(chats.files);
      await page
        .locator("header")
        .getByRole("button", { name: /^Actions for/ })
        .first()
        .click();
      await expect(page.getByRole("menu").first()).toBeVisible();
    },
  },
  {
    name: "answer-web",
    run: async (page) => {
      await page.goto(chats.web);
      await expect(
        page.getByText("Synthetic agent answer").first(),
      ).toBeVisible();
    },
  },
  {
    name: "sources",
    run: async (page) => {
      await page.goto(chats.web);
      await page
        .getByRole("button", { name: /\d+ sources?/ })
        .first()
        .click();
      await expect(page.getByRole("dialog").first()).toBeVisible();
    },
  },
  {
    name: "answer-memory",
    run: async (page) => {
      await page.goto(chats.memory);
      await expect(
        page.getByText("Prefers metric units").first(),
      ).toBeVisible();
    },
  },
  {
    name: "answer-form",
    run: async (page) => {
      await page.goto(chats.form);
      const card = page.getByRole("region", {
        name: "Review values for synthetic-form.pdf",
      });
      await card.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "answer-notes",
    run: async (page) => {
      await page.goto(chats.notes);
      await expect(page.locator("article").last()).toBeVisible();
    },
  },
  {
    name: "answer-notes-figure",
    run: async (page) => {
      await page.goto(chats.notes);
      const figure = page.locator("figure").first();
      await figure.scrollIntoViewIfNeeded();
    },
  },
  {
    name: "answer-files",
    run: async (page) => {
      await page.goto(chats.files);
      await page
        .getByRole("group", { name: "Files from this answer" })
        .scrollIntoViewIfNeeded();
    },
  },
  {
    name: "answer-error",
    run: async (page) => {
      await page.goto(chats.error);
    },
  },
  ...[
    "Connections",
    "Models",
    "Presets",
    "Search",
    "Library",
    "Transcription",
    "Memory",
    "Routines",
    "Websites",
    "Appearance",
    "Notifications",
    "Shortcuts",
    "Data",
    "Activity",
    "Connected apps",
    "About",
  ].map((pane): Shot => ({
    name: "settings-" + pane.toLowerCase().replace(/ /g, "-"),
    run: async (page) => {
      await page.goto("/");
      await ui(page, { settings: true, settingsPane: pane });
      await expect(page.locator(".settings-dialog")).toBeVisible();
    },
  })),
  {
    name: "images",
    run: async (page) => {
      await page.goto("/images");
    },
  },
  {
    name: "design",
    run: async (page) => {
      await page.goto("/design");
    },
  },
];

for (const look of LOOKS)
  for (const width of WIDTHS)
    test(`${look.id} at ${width}`, async ({ browser, baseURL }) => {
      test.setTimeout(900_000);
      mkdirSync(OUT, { recursive: true });
      const phone = width < 1024;
      const missed: string[] = [];
      const only = process.env.D1_ONLY?.split(",");
      const targets: Record<string, string[]> = {};
      for (const shot of shots) {
        if (only && !only.includes(shot.name)) continue;
        // A fresh browser per screen, so nothing one screen opens leaks into the next.
        const context = await browser.newContext({
          baseURL,
          viewport: { width, height: HEIGHT[width] },
          deviceScaleFactor: phone ? 2 : 1,
          isMobile: phone,
          hasTouch: phone,
          colorScheme: look.theme,
          reducedMotion: "reduce",
        });
        context.setDefaultTimeout(10_000);
        context.setDefaultNavigationTimeout(20_000);
        await context.addInitScript(
          ({ palette, theme }) => {
            localStorage.setItem("workbench-palette", palette);
            localStorage.setItem("workbench-theme", theme);
          },
          { palette: look.palette, theme: look.theme },
        );
        const page = await context.newPage();
        try {
          await shot.run(page, width);
          await settle(page).catch(() => undefined);
          await page.screenshot({
            path: `${OUT}/${shot.name}-${look.id}-${width}.png`,
            animations: "disabled",
          });
          console.log(`[d1] ${shot.name}-${look.id}-${width}`);
          if (phone) targets[shot.name] = await smallTargets(page);
        } catch (error) {
          missed.push(`${shot.name}: ${String(error).split("\n")[0]}`);
        } finally {
          await context.close();
        }
      }
      console.log(`[d1] ${look.id} ${width}: missed ${missed.length}`, missed);
      if (phone)
        writeFileSync(
          `${OUT}/targets-${look.id}-${width}${only ? "-" + only.join("+") : ""}.json`,
          JSON.stringify(targets, null, 1),
        );
    });
