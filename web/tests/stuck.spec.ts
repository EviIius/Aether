import AxeBuilder from "@axe-core/playwright";
import {
  expect,
  test,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { settle } from "./helpers";

/** A model that's stuck in Ollama and keeps the others waiting (server/tests/fake_runtime.py). */
const stuck = (request: APIRequestContext, model?: string) =>
  request.post("http://127.0.0.1:18080/tests/stuck", { data: { model } });

test.afterEach(({ request }) => stuck(request));

async function clean(page: Page, selector: string) {
  await settle(page);
  const { violations } = await new AxeBuilder({ page })
    .include(selector)
    .analyze();
  expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
}

for (const width of [390, 1280])
  test(`the chat says which model is stuck, and frees it ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 844 });
    // Whatever model the tests before this one left new chats with.
    const connection = (
      await (await request.get("/api/connections")).json()
    )[0];
    await request.patch("/api/settings", {
      data: {
        default_connection_id: connection.id,
        default_model_id: "fake-chat",
        new_chat_model: "fixed",
      },
    });
    await stuck(request, "gemma4:12b-mlx");
    await page.goto("/");
    await expect(
      page.getByRole("button", { name: "Choose model" }),
    ).toContainText("fake-chat");
    await page.locator(".composer textarea").fill("Hello");
    await page.getByRole("button", { name: "Send message" }).click();
    const said = page.getByRole("alert");
    await expect(said).toContainText(
      "gemma4:12b-mlx is stuck in Fake runtime, and fake-chat has to wait for it.",
    );
    await expect(said.getByRole("button", { name: "Retry" })).toBeVisible();
    await clean(page, '[role="alert"]');
    await said.getByRole("button", { name: "Free it and try again" }).click();
    await expect(
      said.getByRole("button", { name: "Freeing it…" }),
    ).toBeVisible();
    await expect(page.locator(".prose-answer")).toBeVisible({ timeout: 15000 });
    await expect(said).toHaveCount(0);
  });

test("the brief on Home frees it as well", async ({ page, request }) => {
  await stuck(request, "gemma4:12b-mlx");
  const routine = await (
    await request.put("/api/brief", {
      data: {
        schedule: { days: [0, 1, 2, 3, 4, 5, 6], time: "07:00", tz: "UTC" },
        settings: { place: "Denver", topics: ["Small AI models"] },
      },
    })
  ).json();
  try {
    await request.post(`/api/routines/${routine.id}/run`, { data: {} });
    await page.goto("/");
    const card = page.getByRole("region", { name: "Daily brief" });
    await expect(card).toHaveAttribute("data-state", "failed", {
      timeout: 15000,
    });
    await expect(card).toContainText(
      "This brief didn't get finished. gemma4:12b-mlx is stuck in Ollama",
    );
    await clean(page, ".brief");
    await card.getByRole("button", { name: "Free it and try now" }).click();
    await expect(card).toHaveAttribute("data-state", "ready", {
      timeout: 20000,
    });
  } finally {
    const { latest } = await (await request.get("/api/brief")).json();
    await request.delete(`/api/routines/${routine.id}`);
    if (latest) await request.delete(`/api/chats/${latest.message.chat_id}`);
  }
});
