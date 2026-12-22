import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import {
  controlsSaved,
  openModels,
  openSettingsPane,
  setThinking,
  settle,
} from "./helpers";

/** The fake models, with Qwen4's thinking levels (High is its own everyday level). */
async function qwen4(page: Page) {
  await page.route("**/api/models", async (route) => {
    const response = await route.fetch();
    const models = await response.json();
    for (const model of models)
      model.reasoning = {
        options: ["off", "low", "medium", "high", "xhigh", "max"],
        default: "high",
      };
    await route.fulfill({ response, json: models });
  });
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toContainText("fake-chat");
}
const open = async (page: Page) => {
  await page
    .getByRole("button", { name: "Chat controls", exact: true })
    .click();
  return page.getByRole("region", { name: "Chat controls", exact: true });
};

for (const width of [390, 1440])
  test(`the thinking slider offers the model's own levels, lights up at the top and undoes ${width} @smoke`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    await qwen4(page);
    const composer = page.locator(".composer");
    // By its class: behind the phone's sheet it's hidden from assistive technology.
    const pill = page.locator(".model-pill");
    await expect(pill).toContainText("High");
    const panel = await open(page);
    const slider = panel.getByRole("slider", { name: "Thinking" });
    await expect(slider).toHaveAttribute("aria-valuemax", "5");
    await expect(slider).toHaveAttribute(
      "aria-valuetext",
      "High, model default",
    );
    await setThinking(panel, "Extra high");
    await expect(panel.getByText(/Takes its time/)).toBeVisible();
    await controlsSaved(panel);
    await expect(pill).toContainText("Extra high");
    await expect(composer).toHaveAttribute("data-mode", "deep");

    // Dragging snaps to a level; the last one is the model's hardest.
    await settle(page);
    const rail = (await slider.boundingBox())!;
    const y = rail.y + rail.height / 2;
    await page.mouse.move(rail.x + rail.width * 0.8, y);
    await page.mouse.down();
    await page.mouse.move(rail.x + rail.width * 0.4, y, { steps: 6 });
    await page.mouse.move(rail.x + rail.width - 6, y, { steps: 8 });
    await expect(slider).toHaveAttribute("aria-valuetext", "Max");
    await page.mouse.up();
    await expect(composer).toHaveAttribute("data-mode", "ultra");
    await controlsSaved(panel);
    await settle(page);

    const undo = panel.getByRole("button", { name: "Undo", exact: true });
    while (await undo.isVisible()) {
      await undo.click();
      await settle(page);
    }
    await expect(slider).toHaveAttribute(
      "aria-valuetext",
      "High, model default",
    );
    await expect(composer).not.toHaveAttribute("data-mode");
    await page.getByRole("button", { name: "Close chat controls" }).click();

    // The same slider sits under the models, and both show the same level.
    await openModels(page);
    await setThinking(page, "Low");
    await page.keyboard.press("Escape");
    await expect(pill).toContainText("Low");
    await open(page);
    await expect(slider).toHaveAttribute("aria-valuetext", "Low");
  });

test("a switch springs across and its knob stays on the track", async ({
  page,
}) => {
  await qwen4(page);
  const panel = await open(page);
  const own = panel.getByRole("switch", {
    name: "Own instructions for this chat",
  });
  const place = () =>
    own.evaluate((element) => {
      const track = element
        .querySelector('[data-slot="switch-track"]')!
        .getBoundingClientRect();
      const knob = element
        .querySelector('[data-slot="switch-thumb"]')!
        .getBoundingClientRect();
      return {
        left: knob.left - track.left,
        right: track.right - knob.right,
      };
    });
  await settle(page);
  expect((await place()).left).toBeCloseTo(2, 0);
  // Where the knob is on every frame after a tap: a spring, not a jump.
  const stops = await own.evaluate(async (element: HTMLElement) => {
    const knob = element.querySelector('[data-slot="switch-thumb"]')!;
    const seen = new Set<number>();
    element.click();
    const end = performance.now() + 400;
    while (performance.now() < end) {
      await new Promise(requestAnimationFrame);
      seen.add(Math.round(knob.getBoundingClientRect().left * 2));
    }
    return seen.size;
  });
  expect(stops).toBeGreaterThan(3);
  await settle(page);
  expect((await place()).right).toBeCloseTo(2, 0);
});

test("closing the panel straight after typing still saves", async ({
  page,
}) => {
  await qwen4(page);
  const panel = await open(page);
  await panel.getByRole("button", { name: /^Temperature/ }).click();
  await panel
    .getByRole("spinbutton", { name: "Temperature", exact: true })
    .fill("0.35");
  await page.getByRole("button", { name: "Close chat controls" }).click();
  await open(page);
  await expect(
    panel.getByRole("button", { name: "Temperature: 0.35", exact: true }),
  ).toBeVisible();
  await expect(panel.locator(".ctl-status")).toHaveText(
    "Changes save themselves",
  );
});

test("a save that failed marks the button, keeps the value and goes through on reopening", async ({
  page,
}) => {
  await qwen4(page);
  let offline = true;
  await page.route("**/api/models/prefs", (route) =>
    offline ? route.abort() : route.continue(),
  );
  const panel = await open(page);
  await panel.getByRole("button", { name: "8K", exact: true }).click();
  await expect(panel.locator(".ctl-status")).toHaveText("Couldn’t save");
  await page.getByRole("button", { name: "Close chat controls" }).click();
  const mark = page
    .getByRole("button", { name: "Chat controls", exact: true })
    .getByText("Not saved");
  await expect(mark).toHaveCount(1);
  offline = false;
  await open(page);
  await controlsSaved(panel);
  await expect(mark).toHaveCount(0);
  await panel.getByRole("button", { name: "16K", exact: true }).click();
  await controlsSaved(panel);
});

test("a slider saves when it's let go, and its row shows the value", async ({
  page,
}) => {
  await qwen4(page);
  const panel = await open(page);
  await panel.getByRole("button", { name: /^Max output tokens/ }).click();
  await settle(page);
  const slider = panel.getByRole("slider", {
    name: "Max output tokens slider",
  });
  await slider.focus();
  await page.keyboard.press("ArrowRight");
  await controlsSaved(panel);
  await expect(
    panel.getByRole("button", { name: "Max output tokens: 4,352" }),
  ).toBeVisible();
  await panel
    .getByRole("button", { name: "Use model default for Max output tokens" })
    .click();
  await expect(
    panel.getByRole("button", { name: "Max output tokens: model default" }),
  ).toBeVisible();
});

for (const [palette, theme] of [
  ["midnight", "dark"],
  ["cobalt", "light"],
  ["industrial", "dark"],
  ["paper", "light"],
] as const)
  test(`chat controls pass axe in ${palette} ${theme}`, async ({
    page,
    request,
  }) => {
    await request.patch("/api/settings", {
      data: { "appearance.theme": theme, "appearance.palette": palette },
    });
    try {
      await qwen4(page);
      const panel = await open(page);
      for (const level of ["High", "Extra high", "Max"]) {
        await setThinking(panel, level);
        await panel.getByRole("button", { name: /^Temperature/ }).hover();
        await settle(page);
        const audit = await new AxeBuilder({ page })
          .include('[aria-label="Chat controls"]')
          .analyze();
        expect(
          audit.violations.map((v) => [v.id, v.nodes.map((n) => n.html)]),
          level,
        ).toEqual([]);
      }
    } finally {
      await request.patch("/api/settings", {
        data: { "appearance.theme": "system", "appearance.palette": "cobalt" },
      });
    }
  });

test("Transcription shows one plain line, with the paths folded away", async ({
  page,
}) => {
  const check = (name: string, detail: string, ok = true) => ({
    name,
    detail,
    ok,
    blocking: name !== "vad_model",
  });
  let voice = true;
  await page.route("**/api/transcription/status*", (route) =>
    route.fulfill({
      json: {
        configured: true,
        ready: true,
        version: "0.1.0",
        glossary_terms: 8,
        checks: [
          check("ffmpeg", "/opt/tools/ffmpeg"),
          check("model", "/data/models/ggml-large-v3-turbo.bin (1.62 GB)"),
          check("vad_model", voice ? "/data/vad.bin" : "File not found", voice),
        ],
      },
    }),
  );
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toBeVisible();
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings", exact: true });
  await openSettingsPane(settings, "Transcription");
  await expect(settings.getByRole("status").first()).toHaveText(
    "ReadyWhisper large-v3-turbo · voice detection on · 8 glossary terms",
  );
  await expect(settings.getByText("/opt/tools/ffmpeg")).toHaveCount(0);
  await settings.getByRole("button", { name: "System diagnostics" }).click();
  await expect(settings.getByText("/opt/tools/ffmpeg")).toBeVisible();
  voice = false;
  await settings.getByRole("button", { name: "Check setup" }).click();
  await expect(
    settings.getByText("Voice detection needs attention"),
  ).toBeVisible();
});
