import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { fakeAppURL } from "../test-runtime";

/** Talking with the model (SPEC §F26). The microphone is an invented one that hums when a test
 * says so, and what's "heard" are the lines the test wrote. */

type Mac = { pace?: number; slow?: number; heard?: string[] };
declare global {
  interface Window {
    /** Someone talks for so many milliseconds. */
    talks: (ms: number, loud?: number) => void;
  }
}

const mac = (request: APIRequestContext, state: Mac | null) =>
  request.post(`${fakeAppURL}/tests/talk`, { data: state ?? {} });
const said = async (request: APIRequestContext) =>
  (
    (await (await request.post(`${fakeAppURL}/tests/talk/said`)).json()) as {
      said: [string, string, boolean][];
    }
  ).said.map(([, text]) => text);

const open = async (page: Page, state: Mac, microphone = true) => {
  const { request } = page.context();
  await mac(request, { pace: 0.12, slow: 0.01, ...state });
  const connection = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: "fake-tools",
      new_chat_model: "fixed",
      auto_title: false,
      "web.default_on": false,
      "speech.voice": "",
    },
  });
  await page.addInitScript((allowed) => {
    navigator.mediaDevices.getUserMedia = async () => {
      if (!allowed) throw new DOMException("No", "NotAllowedError");
      const context = new AudioContext();
      await context.resume();
      const tone = context.createOscillator();
      tone.type = "sawtooth";
      tone.frequency.value = 140;
      const gain = context.createGain();
      gain.gain.value = 0;
      const out = context.createMediaStreamDestination();
      tone.connect(gain).connect(out);
      tone.start();
      window.talks = (ms, loud = 0.25) => {
        const now = context.currentTime;
        gain.gain.setValueAtTime(loud, now);
        gain.gain.setValueAtTime(0, now + ms / 1000);
      };
      return out.stream;
    };
  }, microphone);
  await page.goto("/");
  return request;
};
test.afterEach(async ({ request }) => {
  await mac(request, null);
  await request.post(`${fakeAppURL}/tests/weather`);
});

const begin = (page: Page) =>
  page.getByRole("button", { name: "Talk with Aether" }).click();
const bar = (page: Page) =>
  page.getByRole("region", { name: "Talking with Aether" });
const talks = (page: Page, ms: number) =>
  page.evaluate((time) => window.talks(time), ms);
const answer = (question: string, text: string) => `${question}\n#say ${text}`;

test("what a conversation needs is loaded for someone who talks now and then", async ({
  page,
}) => {
  const woken: string[] = [];
  page.on("request", (request) => {
    const { pathname } = new URL(request.url());
    if (["/api/speech/wake", "/api/chats/ahead"].includes(pathname))
      woken.push(pathname);
  });
  await open(page, { heard: [] });
  await expect(
    page.getByRole("button", { name: "Talk with Aether" }),
  ).toBeVisible();
  await page.waitForTimeout(300);
  expect(woken).toHaveLength(0); // Someone who only writes needs none of it.

  await page.evaluate(() =>
    localStorage.setItem("aether-talked", String(Date.now() - 86_400_000)),
  );
  await page.reload();
  await expect // Without a tap.
    .poll(() => [...woken].sort())
    .toEqual(["/api/chats/ahead", "/api/speech/wake"]);
});

test("he talks, it answers aloud, and all of it is in the chat", async ({
  page,
}) => {
  const request = await open(page, {
    heard: [
      answer(
        "Should I lease?",
        "It's cheaper by the month [1]. But you never own it.",
      ),
      answer("And after 2026-12-24?", "Then it's yours."),
    ],
  });
  await begin(page);
  await expect(bar(page).getByRole("status")).toHaveText("Listening");
  // Nothing to send while the box is empty, and no second talk.
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeDisabled();
  await expect(page.getByRole("button", { name: "Dictate" })).toHaveCount(0);

  const parts: string[] = [];
  page.on("request", (one) => {
    const { pathname, searchParams } = new URL(one.url());
    if (pathname.startsWith("/api/speech/hear/"))
      parts.push(searchParams.get("start")!);
  });
  const sent = page.waitForRequest((one) => /\/messages$/.test(one.url()));
  await talks(page, 900);
  const body = (await sent).postDataJSON();
  expect(body).toMatchObject({ spoken: true, heard: null });
  // What he said was on its way while he still talked.
  expect(parts.slice(0, 2)).toEqual(["0", "16000"]);
  await expect(page).toHaveURL(/\/c\//);
  await expect(bar(page).getByRole("status")).toHaveText("Speaking");
  await expect(
    page.getByText("But you never own it.", { exact: false }).first(),
  ).toBeVisible();
  // It listens again by itself, and the talk goes on in the same chat.
  await expect(bar(page).getByRole("status")).toHaveText("Listening");
  const chat = page.url();
  await talks(page, 900);
  await expect(page.locator(".prose-answer").last()).toContainText(
    "Then it's yours.",
  );
  await expect(bar(page).getByRole("status")).toHaveText("Listening");
  expect(page.url()).toBe(chat);
  expect(await said(request)).toEqual([
    "It's cheaper by the month.",
    "But you never own it.",
    "Then it's yours.",
  ]);

  await page.getByRole("button", { name: "End the talk" }).click();
  await expect(bar(page)).toHaveCount(0);
  await expect(
    page.getByRole("button", { name: "Talk with Aether" }),
  ).toBeVisible();
  // How quick it was, in numbers, and nothing of what was said.
  await expect
    .poll(async () => {
      const talks = await (await request.get("/api/speech/talks")).json();
      return talks.at(-1)?.turns.length;
    })
    .toBe(2);
  const last = (await (await request.get("/api/speech/talks")).json()).at(-1);
  for (const turn of last.turns) {
    expect(turn.written).toBeGreaterThan(300);
    expect(turn.heard).toBeGreaterThan(200);
    expect(turn.heard).toBeLessThanOrEqual(turn.written);
    expect(turn.first).toBeGreaterThan(turn.written);
    expect(turn.first).toBeLessThan(8000);
  }
  expect(JSON.stringify(last)).not.toContain("lease");
});

test("the first sentence comes by itself; without that way, the page asks", async ({
  page,
}) => {
  const asked: string[] = [];
  page.on("request", (one) => {
    if (one.url().endsWith("/api/speech/say"))
      asked.push(one.postDataJSON().text);
  });
  const lines = ["It's cheaper by the month.", "But you never own it."];
  await open(page, {
    heard: [
      answer("Leasing or buying?", lines.join(" ")),
      answer("And after that?", "Then you give it back. Or you buy it."),
    ],
  });
  const reads = page.waitForRequest((one) => /\/chats\/ahead$/.test(one.url()));
  await begin(page);
  // The model reads the chat while he takes a breath, without thinking, as it'll answer.
  expect((await reads).postDataJSON().spoken).toBe(true);
  const state = bar(page).getByRole("status");
  await expect(state).toHaveText("Listening");
  await talks(page, 900);
  await expect(state).toHaveText("Speaking");
  await expect(state).toHaveText("Listening");
  expect(asked).toEqual(lines.slice(1));

  await page.route("**/api/speech/answers/*", (route) => route.abort());
  await talks(page, 900);
  await expect(state).toHaveText("Speaking");
  await expect(state).toHaveText("Listening");
  expect(asked.slice(1)).toEqual(["Then you give it back.", "Or you buy it."]);
  await expect(bar(page)).not.toContainText("voice stopped");
});

test("it says that it looks something up, unless it did so itself", async ({
  page,
}) => {
  const look = '#do weather {"place": "Denver"}';
  const request = await open(page, {
    heard: [
      `Will it rain?\n${look}\n#say It's dry until Friday.`,
      "#agent:preamble Who won the finals?",
    ],
  });
  await request.patch("/api/settings", { data: { "web.default_on": true } });
  await request.post(`${fakeAppURL}/tests/weather?seconds=0.8`);
  await page.reload();
  await begin(page);
  const state = bar(page).getByRole("status");
  await expect(state).toHaveText("Listening");
  await talks(page, 900);
  await expect(page.locator(".prose-answer").last()).toHaveText(
    "It's dry until Friday.",
  );
  await expect(state).toHaveText("Listening");
  const [first, ...rest] = await said(request);
  expect(first).toMatch(
    /^(?:Let me look that up|Let me check|One moment, I'm looking)\.$/,
  );
  expect(rest).toEqual(["It's dry until Friday."]);

  await talks(page, 900);
  await expect
    .poll(async () => (await said(request)).length)
    .toBeGreaterThan(3);
  // "Let me check." once, in the model's own words.
  const more = (await said(request)).slice(2);
  expect(more[0]).toBe("Let me check.");
  expect(more.slice(1).join(" ")).not.toMatch(/Let me|I'm looking/);
});

test("a nod lets it go on, and someone who breaks in is heard", async ({
  page,
}) => {
  const long =
    "First you dig the bed. Then you sow the peas in two rows. After that you water them every other day until May.";
  await open(page, {
    pace: 0.4,
    heard: [
      answer("How do I grow peas?", long),
      "Mm-hmm.",
      answer("Wait, which rows?", "Two rows, a foot apart."),
    ],
  });
  await begin(page);
  const state = bar(page).getByRole("status");
  await expect(state).toHaveText("Listening");
  await talks(page, 900);
  await expect(state).toHaveText("Speaking");
  await page.waitForTimeout(1200);
  await talks(page, 200);
  await page.waitForTimeout(1000);
  await expect(state).toHaveText("Speaking");

  const sent = page.waitForRequest((one) => /\/messages$/.test(one.url()));
  await talks(page, 1000);
  await expect(state).toHaveText("Listening");
  const body = (await sent).postDataJSON();
  // The model is told how far he got.
  expect(long.startsWith(body.heard.slice(0, 20))).toBe(true);
  expect(body.heard.length).toBeGreaterThan(10);
  expect(body.heard.length).toBeLessThan(long.length - 10);
  await expect(page.locator(".prose-answer").last()).toHaveText(
    "Two rows, a foot apart.",
  );
});

test("'stop' makes it quiet, and a goodbye ends the talk", async ({ page }) => {
  await open(page, {
    pace: 0.5,
    heard: [
      answer("Tell me about peas.", "Peas like it cool, and they climb up."),
      "Stop.",
      "Okay, thanks. Bye!",
    ],
  });
  await begin(page);
  const state = bar(page).getByRole("status");
  await expect(state).toHaveText("Listening");
  await talks(page, 900);
  await expect(state).toHaveText("Speaking");
  await page.waitForTimeout(700);
  await talks(page, 220);
  await expect(state).toHaveText("Listening");
  await page.waitForTimeout(500);
  await expect(state).toHaveText("Listening");
  const messages = await page.locator(".prose-answer").count();
  await talks(page, 700);
  // It says goodbye itself: that isn't a message.
  await expect(bar(page)).toContainText("Talk to you later.");
  await expect(bar(page)).toHaveCount(0);
  expect(await page.locator(".prose-answer").count()).toBe(messages);
});

test("typed while they talk, it's answered aloud; muted, nothing is heard", async ({
  page,
}) => {
  const request = await open(page, { heard: ["This is never heard."] });
  await begin(page);
  const state = bar(page).getByRole("status");
  await expect(state).toHaveText("Listening");
  await bar(page).getByRole("button", { name: "Mute" }).click();
  await expect(state).toHaveText("You're muted");
  await talks(page, 800);
  await page.waitForTimeout(900);
  await expect(state).toHaveText("You're muted");
  await page
    .getByRole("textbox", { name: /^Message/ })
    .fill("Out of milk\n#say I'd get two bottles.");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.locator(".prose-answer").last()).toHaveText(
    "I'd get two bottles.",
  );
  await expect.poll(() => said(request)).toEqual(["I'd get two bottles."]);
  // Another chat is another matter: the talk ends.
  await page.getByRole("link", { name: "New chat" }).first().click();
  await expect(bar(page)).toHaveCount(0);
});

test("on a phone it has the whole screen, with captions", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, {
    pace: 0.3,
    heard: [
      answer(
        "Which day is dry?",
        "Saturday is dry all day. Sunday brings rain after lunch.",
      ),
    ],
  });
  await begin(page);
  const view = page.getByRole("dialog", { name: "Talking with Aether" });
  await expect(view.getByRole("status")).toHaveText("Listening");
  await talks(page, 900);
  await expect(view.getByRole("status")).toHaveText("Speaking");
  await expect(view.locator(".convo-said")).toContainText("Which day is dry?");
  // Word by word, what was heard is bright.
  await expect
    .poll(() => view.locator(".convo-word[data-heard]").count())
    .toBeGreaterThan(2);
  const words = await view.locator(".convo-word").count();
  expect(await view.locator(".convo-word[data-heard]").count()).toBeLessThan(
    words,
  );
  const axe = await new AxeBuilder({ page })
    .include("[data-slot='convo-view']")
    .analyze();
  expect(axe.violations).toEqual([]);

  // The chat is behind it; the talk goes on as a bar there.
  await view.getByRole("button", { name: "Show the chat" }).click();
  await expect(view).toHaveCount(0);
  await expect(bar(page)).toBeVisible();
  await expect(page.locator(".prose-answer")).toContainText("Saturday is dry");
  await bar(page).getByRole("button", { name: "Whole screen" }).click();
  await expect(view.getByRole("status")).toHaveText("Listening");
  await expect(view.locator(".convo-word:not([data-heard])")).toHaveCount(0);
  // Escape doesn't end it either.
  await page.keyboard.press("Escape");
  await expect(bar(page)).toBeVisible();
  await bar(page).getByRole("button", { name: "End the talk" }).click();
  await expect(bar(page)).toHaveCount(0);
});

test("says why when it can't listen or speak", async ({ page }) => {
  await open(page, {}, false);
  await begin(page);
  await expect(bar(page)).toContainText(
    "Aether isn't allowed to use the microphone.",
  );
  await expect(bar(page).getByRole("status")).toHaveText("That didn't work");
  await bar(page).getByRole("button", { name: "End the talk" }).click();
  await expect(bar(page)).toHaveCount(0);
});

test("without a voice and ears there's nothing to talk with", async ({
  page,
}) => {
  await mac(page.context().request, null);
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Send message" }),
  ).toBeDisabled();
  await expect(
    page.getByRole("button", { name: "Talk with Aether" }),
  ).toHaveCount(0);
});

test("every state on /design is accessible", async ({ page }) => {
  await page.goto("/design?talk");
  await expect(page.locator(".convo-frame")).toHaveCount(8);
  const axe = await new AxeBuilder({ page })
    .include(".design-page")
    .disableRules(["landmark-unique", "region", "landmark-one-main"])
    .analyze();
  expect(axe.violations).toEqual([]);
});
