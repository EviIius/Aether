import { test, expect } from "@playwright/test";
import { readFile, writeFile } from "node:fs/promises";
import { fakeAppURL as host } from "../test-runtime";
test("built PWA installs and never caches APIs", async ({ page, request }) => {
  const manifest = await (
    await request.get(host + "/manifest.webmanifest")
  ).json();
  expect(manifest.display).toBe("standalone");
  expect(manifest.icons.map((i: { sizes: string }) => i.sizes)).toContain(
    "512x512",
  );
  await page.goto(host + "/");
  await page.evaluate(async () => {
    await navigator.serviceWorker.ready;
  });
  await expect
    .poll(() =>
      page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
    )
    .toBe(true);
  await page.reload(); // Exercise a document loaded under the activated worker.
  await page.evaluate(async () => {
    await fetch("/api/bootstrap");
    await fetch("/api/attachments/pending");
  });
  const cached = await page.evaluate(async () => {
    const paths = [];
    for (const name of await caches.keys())
      for (const req of await (await caches.open(name)).keys())
        paths.push(new URL(req.url).pathname);
    return paths;
  });
  expect(cached).toContain("/index.html");
  expect(cached.some((p) => p.startsWith("/api"))).toBe(false);
});
test("a waiting PWA update prompts before reload", async ({ page }) => {
  const path = "../server/app/static/sw.js";
  const original = await readFile(path, "utf8");
  try {
    await page.goto(host + "/");
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
    });
    await expect
      .poll(() =>
        page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
      )
      .toBe(true);
    await writeFile(
      path,
      original.replace("workbench-shell-", "workbench-shell-test-update-"),
    );
    await page.evaluate(async () => {
      const registration = await navigator.serviceWorker.getRegistration();
      await registration!.update();
    });
    await expect(
      page.getByText("A new version is available", { exact: true }),
    ).toBeVisible();
    const navigation = page.waitForEvent("load");
    await page.getByRole("button", { name: "Reload", exact: true }).click();
    await navigation;
    expect(
      await page.evaluate(async () =>
        (await caches.keys()).every((key) => key.includes("test-update")),
      ),
    ).toBe(true);
  } finally {
    await writeFile(path, original);
  }
});

test("an unused page switches to a new version by itself, and unsent words stay", async ({
  page,
}) => {
  const path = "../server/app/static/sw.js";
  const original = await readFile(path, "utf8");
  const publish = async (name: string) => {
    await writeFile(
      path,
      original.replace("workbench-shell-", `workbench-shell-${name}-`),
    );
    await page.evaluate(async () => {
      const registration = await navigator.serviceWorker.getRegistration();
      await registration!.update();
    });
  };
  const leave = () =>
    page.evaluate(() => {
      Object.defineProperty(document, "hidden", {
        value: true,
        configurable: true,
      });
      document.dispatchEvent(new Event("visibilitychange"));
    });
  const offer = page.getByText("A new version is available", { exact: true });
  const box = page.getByRole("textbox", { name: "Message" });
  try {
    await page.goto(host + "/");
    await page.evaluate(() => navigator.serviceWorker.ready);
    await expect
      .poll(() =>
        page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
      )
      .toBe(true);
    // With something unsent it only offers, also once you've left.
    await box.fill("Half a thought");
    await publish("second");
    await expect(offer).toBeVisible();
    let loads = 0;
    page.on("load", () => loads++);
    await leave();
    await page.waitForTimeout(400);
    expect(loads).toBe(0);
    await page.getByRole("button", { name: "Reload", exact: true }).click();
    await expect.poll(() => loads).toBe(1);
    await expect(box).toHaveValue("Half a thought");
    // With nothing unsent it switches the moment the page is out of sight.
    await box.fill("");
    await publish("third");
    await expect(offer).toBeVisible();
    await leave();
    await expect.poll(() => loads).toBe(2);
    await expect(
      page.getByText("Updated to the newest version", { exact: true }),
    ).toBeVisible();
    expect(
      await page.evaluate(async () =>
        (await caches.keys()).every((key) => key.includes("third")),
      ),
    ).toBe(true);
  } finally {
    await writeFile(path, original);
  }
});

test("offline PWA navigation", async ({ page, context, browserName }) => {
  test.skip(
    browserName === "webkit",
    "Playwright WebKit offline reload returns an internal navigation error; physical Safari check is required.",
  );
  await page.goto(host + "/");
  await page.evaluate(() => navigator.serviceWorker.ready);
  await expect
    .poll(() =>
      page.evaluate(() => Boolean(navigator.serviceWorker.controller)),
    )
    .toBe(true);
  await page.reload();
  await context.setOffline(true);
  await page.reload();
  await expect(
    page.getByRole("heading", { name: "Can't reach Aether" }),
  ).toBeVisible({ timeout: 15000 });
  await context.setOffline(false);
});
