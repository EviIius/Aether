import { expect, test } from "@playwright/test";
import { fakeAppURL } from "../test-runtime";

/** Connected apps (MCP): the endpoint and its Settings pane. No transcript is read here. */
test("Settings shows how to connect Claude and turns reads off and on @smoke", async ({
  page,
  request,
}) => {
  const listed = await request.post(fakeAppURL + "/mcp", {
    data: { jsonrpc: "2.0", id: 1, method: "tools/list" },
  });
  expect(listed.ok()).toBeTruthy();
  const names = (await listed.json()).result.tools.map(
    (tool: { name: string }) => tool.name,
  );
  expect(names).toEqual([
    "list_recordings",
    "search_transcripts",
    "read_transcript",
  ]);
  expect((await request.get(fakeAppURL + "/mcp")).status()).toBe(405);

  await page.goto("/");
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings" });
  await settings
    .getByRole("button", { name: "Connected apps", exact: true })
    .click();
  const pane = settings.locator('section[aria-label="Connected apps"]');
  await expect(pane).toContainText("make connect-claude");
  await expect(pane).toContainText("http://127.0.0.1:8787/mcp");
  await expect(pane).not.toContainText("From your other devices");
  const toggle = pane.getByRole("switch", {
    name: /Let connected apps read transcripts/,
  });
  await expect(
    pane.getByRole("switch", {
      name: /Let Aether's model read your transcripts/,
    }),
  ).toBeChecked();
  await expect(toggle).toBeChecked();
  await toggle.click();
  await expect(toggle).not.toBeChecked();
  const off = await (await request.get("/api/settings")).json();
  expect(off["mcp.enabled"]).toBe(false);
  await toggle.click();
  await expect(toggle).toBeChecked();
  const on = await (await request.get("/api/settings")).json();
  expect(on["mcp.enabled"]).toBe(true);
});
