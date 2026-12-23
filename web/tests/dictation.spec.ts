import { test, expect, type APIRequestContext } from "@playwright/test";
import { goAhead, toolAction } from "./helpers";

// Chromium's fake microphone (a steady beep) stands in for a real one, and the fake
// transcription engine writes invented words.
test.use({
  permissions: ["microphone"],
  launchOptions: {
    args: [
      "--use-fake-ui-for-media-stream",
      "--use-fake-device-for-media-stream",
    ],
  },
});

async function clear(request: APIRequestContext) {
  const pending = await (await request.get("/api/attachments/pending")).json();
  for (const item of pending)
    await request.delete(`/api/attachments/${item.id}`);
  const conn = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: conn.id,
      default_model_id: "fake-chat",
      auto_title: false,
    },
  });
}

test.beforeEach(async ({ request }) => clear(request));

test("live words land in the message box as you talk @smoke", async ({
  page,
}) => {
  // A stand-in for the browser's speech service: hears a little, then settles it.
  await page.addInitScript(() => {
    type Handler = ((event: unknown) => void) | null;
    class FakeSpeech {
      lang = "";
      continuous = false;
      interimResults = false;
      onresult: Handler = null;
      onerror: Handler = null;
      onend: (() => void) | null = null;
      private timers: number[] = [];
      start() {
        const result = (text: string, final: boolean) =>
          Object.assign([{ transcript: text }], { isFinal: final });
        this.timers.push(
          window.setTimeout(
            () =>
              this.onresult?.({
                resultIndex: 0,
                results: [result("water the", false)],
              }),
            200,
          ),
          window.setTimeout(
            () =>
              this.onresult?.({
                resultIndex: 0,
                results: [result("Water the beans on Tuesday", true)],
              }),
            500,
          ),
        );
      }
      stop() {
        this.timers.forEach((timer) => clearTimeout(timer));
        window.setTimeout(() => this.onend?.(), 20);
      }
      abort() {
        this.stop();
      }
    }
    // Chromium has its own (unprefixed) service; the stand-in replaces both names.
    Object.assign(window, {
      SpeechRecognition: FakeSpeech,
      webkitSpeechRecognition: FakeSpeech,
    });
  });
  await page.goto("/");
  const box = page.locator(".composer textarea");
  await box.fill("Reminder:");
  await page.getByRole("button", { name: "Dictate", exact: true }).click();
  const stop = page.getByRole("button", { name: "Stop dictation" });
  await expect(stop).toHaveAttribute("aria-pressed", "true");
  await expect(box).toHaveValue("Reminder: water the");
  await expect(box).toHaveValue("Reminder: Water the beans on Tuesday");
  await stop.click();
  await expect(
    page.getByRole("button", { name: "Dictate", exact: true }),
  ).toBeVisible();
  await expect(box).toHaveValue("Reminder: Water the beans on Tuesday");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeEnabled();
});

test("without live words, the Mac writes the words when you stop", async ({
  page,
  request,
}) => {
  await page.addInitScript(() =>
    localStorage.setItem("aether-dictation-live", "off"),
  );
  await page.goto("/");
  const box = page.locator(".composer textarea");
  await page.getByRole("button", { name: "Dictate", exact: true }).click();
  const stop = page.getByRole("button", { name: "Stop dictation" });
  await expect(stop).toBeVisible();
  await expect(page.locator(".composer-dictate-clock")).toHaveText(/0:0[1-9]/, {
    timeout: 5000,
  });
  await stop.click();
  await expect(box).toHaveValue(/Fake transcript\./, { timeout: 20000 });
  await expect(
    page.getByRole("button", { name: "Dictate", exact: true }),
  ).toBeEnabled();
  // The clip was only a way to get the words: it doesn't stay behind.
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/attachments/pending")).json()).length,
    )
    .toBe(0);
  await expect(page.locator("[data-slot=audio-chip]")).toHaveCount(0);
});

test("a meeting records here, then attaches for the Mac to transcribe", async ({
  page,
}) => {
  await page.goto("/");
  await (await toolAction(page, "Record a meeting")).click();
  const bar = page.getByRole("group", { name: "Recording a meeting" });
  await expect(bar).toBeVisible();
  await expect(bar).toContainText("Recording");
  await expect(bar).toContainText(/0:0[1-9]/, { timeout: 5000 });
  await bar.getByRole("button", { name: "Pause recording" }).click();
  await expect(bar).toContainText("Paused");
  await bar.getByRole("button", { name: "Resume recording" }).click();
  await expect(bar).toContainText("Recording");
  await bar.getByRole("button", { name: "Stop and transcribe" }).click();
  await expect(bar).toHaveCount(0);
  const chip = page.locator("[data-slot=audio-chip]");
  await expect(chip).toHaveCount(1);
  await expect(chip).toContainText(/Meeting \d{4}-\d{2}-\d{2}/);
  await expect(
    page.getByRole("button", { name: "Summarize", exact: true }),
  ).toBeVisible({ timeout: 20000 });
});

test("Record on the Meetings page starts one in a new chat", async ({
  page,
}) => {
  await page.goto("/meetings");
  await page.getByRole("button", { name: "Record", exact: true }).click();
  await expect(page).toHaveURL(/\/$/);
  const bar = page.getByRole("group", { name: "Recording a meeting" });
  await expect(bar).toContainText(/0:0[1-9]/, { timeout: 8000 });
  await bar.getByRole("button", { name: "Discard the recording" }).click();
  await expect(bar).toHaveCount(0);
  // Only once: the next visit doesn't record.
  await page.reload();
  await expect(page.locator(".composer textarea")).toBeVisible();
  await expect(bar).toHaveCount(0);
});

test("on a phone the recorder fits and the mic sits by send", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  const dictate = page.getByRole("button", { name: "Dictate", exact: true });
  await expect(dictate).toBeVisible();
  const mic = await dictate.boundingBox();
  // Drawn at 40 points; the tap area round it reaches 44.
  expect(mic!.width).toBeGreaterThanOrEqual(40);
  await (await toolAction(page, "Record a meeting")).click();
  const bar = page.getByRole("group", { name: "Recording a meeting" });
  await expect(bar).toBeVisible();
  const box = await bar.boundingBox();
  expect(box!.x).toBeGreaterThanOrEqual(0);
  expect(box!.x + box!.width).toBeLessThanOrEqual(390);
  await bar.getByRole("button", { name: "Discard the recording" }).click();
  await expect(bar).toHaveCount(0);
  await expect(page.locator("[data-slot=audio-chip]")).toHaveCount(0);
});

test("a meeting the page closed on is kept and can still be attached", async ({
  page,
  request,
}) => {
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/");
  await (await toolAction(page, "Record a meeting")).click();
  const bar = page.getByRole("group", { name: "Recording a meeting" });
  // Pieces are kept every 4 seconds.
  await expect(bar).toContainText(/0:0[6-9]/, { timeout: 15000 });
  await page.reload();
  const kept = page.getByRole("group", {
    name: "Unfinished meeting recording",
  });
  await expect(kept).toBeVisible();
  await expect(kept).toContainText("A meeting recording wasn't finished");
  await kept.getByRole("button", { name: "Attach" }).click();
  await expect(kept).toHaveCount(0);
  const chip = page.locator("[data-slot=audio-chip]");
  await expect(chip).toContainText(/Meeting \d{4}-\d{2}-\d{2}/);
  await expect(
    page.getByRole("button", { name: "Summarize", exact: true }),
  ).toBeVisible({ timeout: 20000 });
  // Once the upload has arrived, the browser's copy is let go.
  await page.reload();
  await expect(page.locator("[data-slot=audio-chip]")).toHaveCount(1);
  await expect(
    page.getByRole("group", { name: "Unfinished meeting recording" }),
  ).toHaveCount(0);
  const pending = await (await request.get("/api/attachments/pending")).json();
  expect(pending).toHaveLength(1);
});

test("an unfinished meeting can be let go", async ({ page }) => {
  page.on("dialog", (dialog) => void dialog.accept());
  await page.goto("/");
  await (await toolAction(page, "Record a meeting")).click();
  await expect(
    page.getByRole("group", { name: "Recording a meeting" }),
  ).toContainText(/0:0[6-9]/, { timeout: 15000 });
  await page.reload();
  const kept = page.getByRole("group", {
    name: "Unfinished meeting recording",
  });
  await kept.getByRole("button", { name: "Discard" }).click();
  await goAhead(page, "Discard");
  await expect(kept).toHaveCount(0);
  await page.reload();
  await expect(page.locator(".composer textarea")).toBeVisible();
  await expect(kept).toHaveCount(0);
});
