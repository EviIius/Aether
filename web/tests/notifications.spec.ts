import { expect, test } from "@playwright/test";

/** Phone notifications: the Settings pane, its device list and its switch. Nothing is
 * pushed here; the push service itself is covered by the server's tests. */
for (const width of [390, 1440]) {
  test(`Settings lists notification devices and saves when to notify ${width} @smoke`, async ({
    page,
    request,
  }) => {
    await page.setViewportSize({ width, height: 900 });
    const state = await (await request.get("/api/push")).json();
    for (const device of state.devices)
      await request.delete("/api/push/devices/" + device.id);
    await request.patch("/api/settings", { data: { "push.answers": true } });
    const added = await request.post("/api/push/devices", {
      data: {
        endpoint: "https://web.push.apple.com/synthetic-browser-fixture",
        keys: {
          p256dh: "BSyntheticBrowserFixtureKeyNotARealSubscriptionKey00000000",
          auth: "synthetic-auth-0",
        },
        label: "iPhone",
      },
    });
    expect(added.status()).toBe(201);
    const refused = await request.post("/api/push/devices", {
      data: {
        endpoint: "https://attacker.example/collect",
        keys: {
          p256dh: "BSyntheticBrowserFixtureKeyNotARealSubscriptionKey00000000",
          auth: "synthetic-auth-0",
        },
      },
    });
    expect(refused.status()).toBe(422);

    await page.goto("/");
    if (width < 640)
      await page.getByRole("button", { name: "Open sidebar" }).click();
    await page.getByRole("button", { name: "Settings", exact: true }).click();
    const settings = page.getByRole("dialog", { name: "Settings" });
    await settings
      .getByRole("button", { name: "Notifications", exact: true })
      .click();
    const pane = settings.locator('section[aria-label="Notifications"]');
    await expect(
      pane.getByRole("button", { name: "Turn on for this device" }),
    ).toBeVisible();
    await expect(pane.getByRole("listitem")).toHaveCount(1);
    await expect(pane.getByRole("listitem")).toContainText("iPhone");
    await expect(pane.getByRole("listitem")).toContainText("Apple");

    const answers = pane.getByRole("switch", {
      name: /An answer takes longer than 20 seconds/,
    });
    await expect(answers).toBeChecked();
    await answers.click();
    await expect(answers).not.toBeChecked();
    await expect
      .poll(
        async () =>
          (await (await request.get("/api/settings")).json())["push.answers"],
      )
      .toBe(false);

    await pane.getByRole("button", { name: "Remove iPhone" }).click();
    await expect(pane).toContainText("No devices yet.");
    expect((await (await request.get("/api/push")).json()).devices).toEqual([]);
  });
}
