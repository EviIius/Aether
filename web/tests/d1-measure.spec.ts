import { expect, test } from "@playwright/test";

/** Scratch measurements for the design pass (not committed). */
test.skip(!process.env.D1_MEASURE, "scratch");

test("measure", async ({ page, request }) => {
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
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto("/");
  await page
    .locator(".composer textarea")
    .fill(
      "#planner:Some text.\n\n```python\ntotal = 1200 + 410 + 96\n```\n\nAfter.",
    );
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page.getByText("After.").first()).toBeVisible();
  const report = await page.evaluate(() => {
    const block = document.querySelector('[data-streamdown="code-block"]');
    const walk = (el: Element, depth: number): string[] => {
      const box = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      const line = `${"  ".repeat(depth)}${el.tagName.toLowerCase()} ${[
        ...el.attributes,
      ]
        .filter((a) => a.name.startsWith("data-") || a.name === "class")
        .map((a) => `${a.name}="${a.value.slice(0, 80)}"`)
        .join(
          " ",
        )} h=${Math.round(box.height)} pad=${s.padding} margin=${s.margin}`;
      return [line, ...[...el.children].flatMap((c) => walk(c, depth + 1))];
    };
    return block ? walk(block, 0).slice(0, 40).join("\n") : "no block";
  });
  console.log(report);
});
