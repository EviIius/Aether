import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { fakeAppURL } from "../test-runtime";
import { openSettingsPane } from "./helpers";

const RUNTIME = "http://127.0.0.1:18080";
type Voice = { said: [string, string][] };

/** The voice of the invented runtime: a low hum, `pace` seconds a word. */
const voice = async (
  request: APIRequestContext,
  state: { installed: boolean; pace?: number; fails?: string },
) => {
  await request.post(`${RUNTIME}/tests/voice`, { data: state });
  await request.get("/api/models?refresh=true");
};
const said = async (request: APIRequestContext) =>
  ((await (await request.get(`${RUNTIME}/tests/voice`)).json()) as Voice).said;

const ready = async (
  page: Page,
  state: { installed: boolean; pace?: number },
) => {
  const { request } = page.context();
  await voice(request, state);
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
      "speech.voice": "",
      "speech.rate": 1,
    },
  });
  return request;
};
// Other tests' answers have no Listen button to meet: this runtime has no voice for them.
test.afterAll(async ({ request }) => {
  await voice(request, { installed: false });
});

const ANSWER = [
  "## The short version",
  "",
  "The change went live on 2026-12-18 [1]. It costs $13,100 a month.",
  "",
  "1. **Backups** are kept for 14 days.",
  "2. Drew checks the copies.",
  "",
  "| What | Before | Now |",
  "|---|---|---|",
  "| Backups | 30 days | 14 days |",
  "",
  "```sh",
  "make deploy",
  "```",
  "",
  "Shall we go on?",
].join("\\n");

const answered = async (page: Page, answer = ANSWER) => {
  await page.goto("/");
  await page.getByRole("textbox", { name: /^Message/ }).fill(`#say ${answer}`);
  await page.getByRole("button", { name: "Send message" }).click();
  const listen = page.getByRole("button", { name: "Listen", exact: true });
  await expect(listen).toBeVisible();
  return listen;
};
const player = (page: Page) =>
  page.getByRole("region", { name: "Reading aloud" });

test("an answer is read aloud, passage by passage, and the passage is lit @smoke", async ({
  page,
}) => {
  const request = await ready(page, { installed: true, pace: 0.02 });
  const listen = await answered(page);
  await listen.click();
  await expect(player(page)).toBeVisible();
  await expect(player(page)).toContainText(/minute left|Getting ready/);
  // What it says: no signs, no sources, no code; a table's row with its column's names.
  await expect
    .poll(async () => (await said(request)).map(([, text]) => text))
    .toEqual([
      "The short version",
      "The change went live on December 18, 2026. It costs $13,100 a month.",
      "1. Backups are kept for 14 days.",
      "2. Drew checks the copies.",
      "Backups. Before: 30 days. Now: 14 days",
      "There's code here, on your screen.",
      "Shall we go on?",
    ]);
  expect((await said(request))[0]![0]).toBe("Easton");
  // At its end the player goes by itself, and so does the light.
  await expect(player(page)).toBeHidden({ timeout: 20_000 });
  await expect(page.locator(".spoken-marks")).toHaveCount(0);
  await expect(listen).toBeVisible();
});

test("it pauses, goes on, skips and stops, and the page keeps up", async ({
  page,
}) => {
  const request = await ready(page, { installed: true, pace: 0.4 });
  const listen = await answered(page);
  await listen.click();
  const marks = page.locator(".spoken-marks i");
  await expect(marks.first()).toBeVisible();
  const pause = player(page).getByRole("button", { name: "Pause" });
  await expect(pause).toBeVisible();
  await pause.click();
  await expect(player(page)).toContainText("Paused");
  await player(page).getByRole("button", { name: "Go on" }).click();
  await expect(player(page)).not.toContainText("Paused");

  // On to the paragraph: the light glides to it, one box a line.
  await player(page)
    .getByRole("button", { name: "On to the next sentence" })
    .click();
  const lit = page.locator(".prose-answer p").first();
  await expect
    .poll(async () => {
      const [mark, text] = [
        await marks.first().boundingBox(),
        await lit.boundingBox(),
      ];
      return mark && text ? Math.abs(mark.y - text.y) < 12 : false;
    })
    .toBe(true);
  for (let i = 0; i < 3; i++)
    await player(page)
      .getByRole("button", { name: "On to the next sentence" })
      .click();
  // A table's row gets a line around it.
  await expect(page.locator(".spoken-marks[data-box]")).toBeVisible();
  const scan = await new AxeBuilder({ page }).include(".speech-bar").analyze();
  expect(scan.violations).toEqual([]);
  await player(page).getByRole("button", { name: "Stop listening" }).click();
  await expect(player(page)).toBeHidden();
  await expect(marks).toHaveCount(0);
  // What was made ahead isn't made again.
  const before = (await said(request)).length;
  await listen.click();
  await expect(marks.first()).toBeVisible();
  expect((await said(request)).length).toBe(before);
});

test("another voice goes on where the first one was, and a speed is kept", async ({
  page,
}) => {
  const request = await ready(page, { installed: true, pace: 0.4 });
  await (await answered(page)).click();
  await player(page)
    .getByRole("button", { name: /^Speed/ })
    .click();
  await page.getByRole("menuitemradio", { name: "1.5×" }).click();
  await expect(
    player(page).getByRole("button", { name: "Speed, now 1.5×" }),
  ).toBeVisible();
  await expect(page.getByRole("menu")).toHaveCount(0);
  await player(page)
    .getByRole("button", { name: /^Speed/ })
    .click();
  await page.getByRole("menuitem", { name: "Choose a voice…" }).click();
  const voices = page.getByRole("radiogroup", { name: "Voices" });
  await expect(voices.getByRole("radio")).toHaveCount(2);
  await expect(voices.getByRole("radio", { name: /Easton/ })).toBeChecked();
  await voices.getByRole("radio", { name: /Zoey/ }).click();
  await expect(voices.getByRole("radio", { name: /Zoey/ })).toBeChecked();
  await expect.poll(async () => (await said(request)).at(-1)?.[0]).toBe("Zoey");
  const kept = await (await request.get("/api/settings")).json();
  expect(kept["speech.voice"]).toBe("phonon/Zoey");
  expect(kept["speech.rate"]).toBe(1.5);
  await page.keyboard.press("Escape");
  await expect(player(page)).toBeVisible();
});

test("without a voice Listen offers to get one, and then reads", async ({
  page,
}) => {
  const request = await ready(page, { installed: false, pace: 0.03 });
  await (await answered(page, "Hello there, Avery.")).click();
  await expect(player(page)).toContainText("Aether needs a voice first");
  await expect(player(page)).toContainText("113 MB, once.");
  await player(page).getByRole("button", { name: "Get it" }).click();
  await expect(player(page)).toContainText("Getting the voice…");
  await expect
    .poll(async () => (await said(request)).map(([, text]) => text), {
      timeout: 15_000,
    })
    .toEqual(["Hello there, Avery."]);
});

test("Settings › Voice: choosing a voice is hearing it", async ({ page }) => {
  const request = await ready(page, { installed: true, pace: 0.05 });
  await page.goto("/");
  await page.getByRole("button", { name: "Settings" }).first().click();
  await page.getByRole("button", { name: "Voice", exact: true }).click();
  const pane = page.getByRole("region", { name: "Voice", exact: true });
  const zoey = pane.getByRole("radio", { name: /Zoey/ });
  await zoey.click();
  await expect(zoey).toHaveAttribute("data-status", "playing");
  await expect(zoey).toBeChecked();
  const [who, words] = (await said(request)).at(-1)!;
  expect([who, words]).toEqual([
    "Zoey",
    expect.stringMatching(/^Good morning/),
  ]);
  // It's a sample: no player, and it stops with the page.
  await expect(player(page)).toHaveCount(0);
  const scan = await new AxeBuilder({ page })
    .include(".settings-pane")
    .analyze();
  expect(scan.violations).toEqual([]);
  await page.keyboard.press("Escape");
  await expect(pane).toBeHidden();
});

test("the best voices come first, and the funny ones stay under For fun", async ({
  page,
}) => {
  const request = await ready(page, { installed: true, pace: 0.05 });
  await request.post(`${fakeAppURL}/tests/talk`, { data: { pace: 0.1 } });
  try {
    await page.goto("/");
    const woken = page.waitForResponse(/\/speech\/wake\?ears=false/);
    await page.getByRole("button", { name: "Settings" }).first().click();
    await page.getByRole("button", { name: "Voice", exact: true }).click();
    const pane = page.getByRole("region", { name: "Voice", exact: true });
    // Nobody has chosen one yet: the first of the best reads.
    const best = pane.getByRole("radiogroup", { name: "Best voices" });
    await expect(best.getByRole("radio")).toHaveCount(2);
    await expect(best.getByRole("radio", { name: /^Mara/ })).toBeChecked();
    await expect((await woken).ok()).toBe(true);
    const theo = best.getByRole("radio", { name: /^Theo/ });
    await theo.click();
    await expect(theo).toHaveAttribute("data-status", "playing");
    await expect(theo).toBeChecked();
    await expect(pane.getByRole("radio", { name: /^Rex/ })).toHaveCount(0);
    await pane.getByRole("button", { name: "For fun" }).click();
    const rex = pane.getByRole("radio", { name: /^Rex/ });
    await rex.click();
    await expect(rex).toHaveAttribute("data-status", "playing");
    const told = await request.post(`${fakeAppURL}/tests/talk/said`);
    const by = ((await told.json()).said as [string, string][]).map(
      ([who]) => who,
    );
    expect(by).toEqual(["theo", "rex"]);
  } finally {
    await request.post(`${fakeAppURL}/tests/talk`, { data: {} });
    await request.patch("/api/settings", { data: { "speech.voice": "" } });
  }
});

for (const width of [390, 1280])
  test(`he makes a voice of his own ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    const request = await ready(page, { installed: true, pace: 0.05 });
    await request.post(`${fakeAppURL}/tests/talk`, {
      data: { pace: 0.1, designs: 0.4 },
    });
    try {
      await page.goto("/");
      if (width < 640)
        await page.getByRole("button", { name: "Open sidebar" }).click();
      await page.getByRole("button", { name: "Settings", exact: true }).click();
      await openSettingsPane(
        page.getByRole("dialog", { name: "Settings" }),
        "Voice",
      );
      const pane = page.getByRole("region", { name: "Voice", exact: true });
      const yours = pane.getByRole("region", { name: "Your voices" });
      await yours.getByRole("button", { name: /^Make a voice/ }).click();
      const words = yours.getByRole("textbox", { name: /How should it/ });
      await expect(words).toBeFocused();
      // An idea fills the box; what he writes himself counts just the same.
      await yours.getByRole("button", { name: "Sea captain" }).click();
      await expect(words).toHaveValue(/^An old sea captain/);
      await words.fill("Someone who sounds like Avery Drew");
      await yours.getByRole("button", { name: "Hear it" }).click();
      await expect(yours.getByRole("alert")).toContainText(
        "Describe the voice itself",
      );
      await words.fill("A gravelly old captain, slow and amused");
      await yours.getByRole("button", { name: "Hear it" }).click();
      await expect(
        yours.getByRole("button", { name: "Making it…" }),
      ).toBeVisible();
      await expect(yours.getByRole("button", { name: "Stop" })).toBeVisible();
      await yours.getByRole("button", { name: "Another take" }).click();
      await expect(yours.getByRole("button", { name: "Stop" })).toBeVisible();
      const scan = await new AxeBuilder({ page })
        .include(".settings-pane")
        .analyze();
      expect(scan.violations).toEqual([]);
      await yours.getByRole("textbox", { name: "Name" }).fill("Barnaby");
      await yours.getByRole("button", { name: "Keep it" }).click();

      // It's in the list, it reads from now on, and it says so.
      const barnaby = yours.getByRole("radio", { name: /^Barnaby/ });
      await expect(barnaby).toBeChecked();
      await expect(barnaby).toHaveAttribute("data-status", "playing");
      await expect(words).toHaveCount(0);
      const state = await (await request.get("/api/speech")).json();
      expect(state.voice).toMatch(/^breeze\/own-[0-9a-f]{8}$/);

      await yours.getByRole("button", { name: "Edit" }).click();
      const name = yours.getByRole("textbox", { name: "Name of Barnaby" });
      await name.fill("Captain Barnaby");
      await name.press("Enter");
      await expect(
        yours.getByRole("button", { name: "Remove Captain Barnaby" }),
      ).toBeVisible();
      await yours
        .getByRole("button", { name: "Remove Captain Barnaby" })
        .click();
      await expect(yours.getByRole("listitem")).toHaveCount(0);
      await expect(yours.getByRole("button", { name: "Edit" })).toHaveCount(0);
      // Another one reads now.
      await expect(pane.getByRole("radio", { name: /^Mara/ })).toBeChecked();
    } finally {
      await request.post(`${fakeAppURL}/tests/talk`, { data: {} });
      await request.patch("/api/settings", { data: { "speech.voice": "" } });
    }
  });

test("a recording's notes are read in the sheet that shows them on a phone", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const request = await ready(page, { installed: true, pace: 0.4 });
  await request.post(`${fakeAppURL}/tests/meetings`);
  await page.goto("/meetings");
  await page.getByRole("button", { name: /^Open Storage sync 3/ }).click();
  const sheet = page.locator("[data-slot=meeting]");
  await sheet.getByRole("button", { name: "Listen", exact: true }).click();
  await expect(
    sheet.getByRole("region", { name: "Reading aloud" }),
  ).toBeVisible();
  await expect(sheet.locator(".spoken-marks i").first()).toBeVisible();
  await expect
    .poll(async () => (await said(request))[0]?.[1])
    .toContain("Storage sync 3");
  await sheet.getByRole("button", { name: "Stop listening" }).click();
  await expect(sheet.locator(".spoken-marks")).toHaveCount(0);
});

for (const [width, theme] of [
  [390, "light"],
  [390, "dark"],
  [1280, "dark"],
] as const)
  test(`every state of the player and the voices is fine at ${width} in ${theme}`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    await page.addInitScript(
      (value) => localStorage.setItem("workbench-theme", value),
      theme,
    );
    await page.goto("/design?speech");
    await expect(page.locator(".design-page figure")).toHaveCount(8);
    await expect(page.locator(".voice-row").first()).toBeVisible();
    // Nothing is cut off at its side.
    const edges = await page
      .locator(".speech-card, .voice-row, .voice-offer")
      .evaluateAll((all) =>
        all.map((one) => innerWidth - one.getBoundingClientRect().right),
      );
    expect(Math.min(...edges)).toBeGreaterThanOrEqual(8);
    const scan = await new AxeBuilder({ page })
      .include(".design-page")
      // The same player stands there eight times.
      .disableRules(["landmark-unique"])
      .analyze();
    expect(scan.violations).toEqual([]);
    await page.screenshot({
      path: `../artifacts/speech/states-${width}-${theme}.png`,
      fullPage: true,
    });
  });
