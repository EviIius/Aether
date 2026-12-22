import {
  controlsSaved,
  openChatControls,
  openModelCard,
  setParameter,
} from "./helpers";
import {
  test,
  expect,
  type Page,
  type APIRequestContext,
} from "@playwright/test";
async function setup(page: Page, request: APIRequestContext, width = 390) {
  await page.setViewportSize({ width, height: 900 });
  const conn = (await (await request.get("/api/connections")).json())[0];
  await request.patch("/api/settings", {
    data: {
      default_connection_id: conn.id,
      default_model_id: "fake-chat",
      default_preset_id: null,
      auto_title: false,
    },
  });
  await request.put("/api/models/prefs", {
    data: {
      connection_id: conn.id,
      model_id: "fake-chat",
      params: {},
      context_length: 16384,
      display_name: null,
    },
  });
  await page.goto("/");
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toContainText("fake-chat");
  return conn;
}
const open = openChatControls;
const controls = (page: Page) =>
  page.getByRole("region", { name: "Chat controls", exact: true });
const close = (page: Page) =>
  page.getByRole("button", { name: "Close chat controls" }).click();
for (const width of [390, 1440]) {
  test(`5A preset from panel, exact payload and independent copy ${width}`, async ({
    page,
    request,
    browserName,
  }) => {
    await setup(page, request, width);
    await open(page);
    const panel = controls(page);
    await expect(panel.locator(".ctl-status")).toHaveText(
      "Changes save themselves",
    );
    await setParameter(panel, "Temperature", ".65");
    await panel
      .getByRole("switch", { name: "Own instructions for this chat" })
      .click();
    await panel
      .getByRole("textbox", { name: "System prompt", exact: true })
      .fill("Synthetic preset instruction.");
    await panel.getByRole("combobox", { name: "Preset", exact: true }).click();
    await page
      .getByRole("option", { name: "Save as preset…", exact: true })
      .click();
    const editor = page.getByRole("dialog", {
        name: "Save as preset",
        exact: true,
      }),
      name = `Synthetic ${width} ${browserName}`;
    await editor.getByRole("textbox", { name: "Preset name" }).fill(name);
    await editor
      .getByRole("button", { name: "Save preset", exact: true })
      .click();
    await expect(editor).not.toBeVisible();
    await panel.getByRole("combobox", { name: "Preset", exact: true }).click();
    await page.getByRole("option", { name, exact: true }).click();
    await controlsSaved(panel);
    await close(page);
    const question = `Synthetic preset request ${width} ${browserName}`;
    await page.locator(".composer textarea").fill(question);
    await page.getByRole("button", { name: "Send message" }).click();
    await expect(page).toHaveURL(/\/c\//);
    const id = page.url().split("/c/")[1];
    const detail = async () =>
      await (await request.get(`/api/chats/${id}`)).json();
    await expect
      .poll(async () => (await detail()).messages.at(-1).status)
      .toBe("complete");
    const captures = (
      await (await request.get("http://127.0.0.1:18080/tests/state")).json()
    ).captures;
    const sent = captures.findLast(
      (r: { messages?: { content: string }[] }) =>
        r.messages?.at(-1)?.content === question,
    );
    expect(sent.options).toEqual({ temperature: 0.65, num_ctx: 16384 });
    expect(sent.messages[0].content).toContain("Synthetic preset instruction.");
    const before = (await detail()).chat;
    const preset = (await (await request.get("/api/presets")).json()).find(
      (p: { name: string }) => p.name === name,
    );
    await request.patch(`/api/presets/${preset.id}`, {
      data: {
        params: { top_k: 19 },
        system_prompt: "A different synthetic instruction.",
      },
    });
    expect((await detail()).chat).toEqual(before);
    await request.delete(`/api/presets/${preset.id}`);
    expect((await detail()).chat).toEqual(before);
  });
  test(`5A retained edits, validation, saving by itself and Undo ${width}`, async ({
    page,
    request,
  }) => {
    await setup(page, request, width);
    await open(page);
    const panel = controls(page),
      status = panel.locator(".ctl-status"),
      temperature = panel.getByRole("spinbutton", {
        name: "Temperature",
        exact: true,
      }),
      mark = page
        .getByRole("button", { name: "Chat controls", exact: true })
        .locator(".bg-brand");
    await setParameter(panel, "Temperature", "3");
    await expect(panel.getByText("Choose a value from 0 to 2.")).toBeVisible();
    await expect(status).toHaveText("Fix the marked value to save it");
    // Closing the panel keeps the unsaved value and marks the button.
    await close(page);
    await expect(mark).toBeVisible();
    await open(page);
    await expect(temperature).toHaveValue("3");
    const chatPatches: string[] = [];
    page.on("request", (r) => {
      if (
        r.method() === "PATCH" &&
        new URL(r.url()).pathname.startsWith("/api/chats/")
      )
        chatPatches.push(r.url());
    });
    await setParameter(panel, "Temperature", ".55");
    await controlsSaved(panel);
    const context = panel.getByRole("spinbutton", { name: "Context length" });
    const saved = async () =>
      (await (await request.get("/api/models")).json()).find(
        (m: { model_id: string }) => m.model_id === "fake-chat",
      ).context_length;
    await context.fill("8192");
    await context.press("Enter");
    await expect.poll(saved).toBe(8192);
    expect(chatPatches).toEqual([]); // New-chat sampling stays in the local draft until Send.
    // Undo steps back one saved change at a time.
    const undo = panel.getByRole("button", { name: "Undo", exact: true });
    await undo.click();
    await expect.poll(saved).toBe(16384);
    await expect(context).toHaveValue("16384");
    await expect(temperature).toHaveValue(".55");
    await undo.click();
    await expect(temperature).toHaveValue("");
    await expect(undo).toHaveCount(0);
    await setParameter(panel, "Temperature", ".55");
    await controlsSaved(panel);
    await close(page);
    await expect(mark).toHaveCount(0);
    await open(page);
    await expect(
      panel.getByRole("button", { name: "Temperature: 0.55", exact: true }),
    ).toBeVisible();
    await close(page);
  });
}
test("5A default preset can be explicitly cleared before first send", async ({
  page,
  request,
}) => {
  const conn = await setup(page, request);
  const preset = await (
    await request.post("/api/presets", {
      data: {
        name: "Synthetic Default",
        params: { top_k: 31 },
        system_prompt: "Synthetic default prompt.",
      },
    })
  ).json();
  await request.patch("/api/settings", {
    data: { default_preset_id: preset.id },
  });
  await page.reload();
  await open(page);
  const panel = controls(page);
  await panel.getByRole("button", { name: "Advanced sampling 1 set" }).click();
  await expect(
    panel.getByRole("button", { name: "Top K: 31", exact: true }),
  ).toBeVisible();
  await panel.getByRole("combobox", { name: "Preset", exact: true }).click();
  await page.getByRole("option", { name: "None", exact: true }).click();
  await controlsSaved(panel);
  await close(page);
  await page.locator(".composer textarea").fill("Synthetic explicit None");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page).toHaveURL(/\/c\//);
  const chat = (
    await (await request.get("/api/chats/" + page.url().split("/c/")[1])).json()
  ).chat;
  expect(chat.params).toEqual({});
  expect(chat.system_prompt).toBeNull();
  expect(chat.connection_id).toBe(conn.id);
  await request.delete(`/api/presets/${preset.id}`);
});
test("the model list opened again at once still starts on the model in use", async ({
  page,
  request,
}) => {
  await setup(page, request, 1440);
  const pill = page.getByRole("button", { name: "Choose model" });
  const inUse = page.locator(
    '[data-slot="model-choice"][data-active-model="true"]',
  );
  // Not the first in the list.
  await pill.click();
  await page
    .locator('[data-slot="model-choice"]')
    .filter({ hasText: "fake-tools" })
    .click();
  await expect(pill).toContainText("fake-tools");
  await pill.click();
  await page.getByPlaceholder("Search models…").fill("fake-reasoning");
  await expect(page.locator('[data-slot="model-choice"]')).toHaveCount(1);
  await page.keyboard.press("Escape");
  // While it's still fading out.
  await pill.evaluate((button: HTMLElement) => button.click());
  await expect(page.locator('[data-slot="model-choice"]')).not.toHaveCount(1);
  await expect(inUse).toContainText("fake-tools");
  await expect(inUse).toHaveAttribute("data-selected", "true");
  await expect(page.getByPlaceholder("Search models…")).toBeFocused();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("grid", { name: "Models" })).toHaveCount(0);
  await expect(pill).toContainText("fake-tools");
});

test("5A model name dialog, dual-name picker search and reset", async ({
  page,
  request,
}) => {
  await setup(page, request);
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings", exact: true });
  await settings.getByRole("button", { name: "Models", exact: true }).click();
  await openModelCard(settings, "fake-chat");
  await settings
    .getByRole("button", { name: "Rename fake-chat", exact: true })
    .click();
  let editor = page.getByRole("dialog", { name: "Rename model", exact: true });
  await editor
    .getByRole("textbox", { name: "Display name for fake-chat", exact: true })
    .fill("Synthetic Display");
  await editor.getByRole("button", { name: "Save name" }).click();
  await expect(editor).not.toBeVisible();
  await settings.getByRole("button", { name: "Close settings" }).click();
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toContainText("Synthetic Display");
  // A phone shows the search box only for a long list of models; a computer always takes
  // typing.
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("button", { name: "Choose model" }).click();
  await page.getByPlaceholder("Search models…").fill("fake-chat");
  await expect(
    page
      .locator('[data-slot="model-choice"]')
      .filter({ hasText: "Synthetic Display" }),
  ).toBeVisible();
  await expect(
    page
      .locator('[data-slot="model-choice"]')
      .filter({ hasText: "Synthetic Display" }),
  ).toContainText("fake-chat");
  await page.getByPlaceholder("Search models…").fill("Synthetic Display");
  await expect(
    page
      .locator('[data-slot="model-choice"]')
      .filter({ hasText: "Synthetic Display" }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  // It opens on the model in use, without the last search: Enter alone changes nothing.
  const pill = page.getByRole("button", { name: "Choose model" });
  await pill.click();
  await expect(page.getByPlaceholder("Search models…")).toHaveValue("");
  await expect(
    page.locator('[data-slot="model-choice"][data-active-model="true"]'),
  ).toHaveAttribute("data-selected", "true");
  await page.keyboard.press("Enter");
  await expect(page.getByRole("grid", { name: "Models" })).toHaveCount(0);
  await expect(pill).toContainText("Synthetic Display");
  await page.keyboard.press("Control+,");
  await settings.getByRole("button", { name: "Models", exact: true }).click();
  await openModelCard(settings, "Synthetic Display");
  await settings
    .getByRole("button", { name: "Rename Synthetic Display", exact: true })
    .click();
  editor = page.getByRole("dialog", { name: "Rename model", exact: true });
  await editor
    .getByRole("textbox", { name: "Display name for fake-chat" })
    .fill("");
  await editor.getByRole("button", { name: "Save name" }).click();
  await expect(editor).not.toBeVisible();
  await settings.getByRole("button", { name: "Close settings" }).click();
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toContainText("fake-chat");
});
test("5A palette opens the preset list", async ({ page, request }) => {
  await setup(page, request);
  await page.keyboard.press("Control+k");
  await page.getByRole("option", { name: "Apply preset…" }).click();
  await expect(page.getByRole("listbox")).toBeVisible();
  await expect(
    page.getByRole("option", { name: "None", exact: true }),
  ).toBeVisible();
});

test("5A pristine new chat uses the server default without a second patch", async ({
  page,
  request,
}) => {
  await setup(page, request);
  const preset = await (
    await request.post("/api/presets", {
      data: {
        name: "Synthetic Server Default",
        params: { top_k: 29 },
        system_prompt: "Synthetic server-default prompt.",
      },
    })
  ).json();
  await request.patch("/api/settings", {
    data: { default_preset_id: preset.id },
  });
  await page.reload();
  const patches: string[] = [];
  page.on("request", (r) => {
    if (
      r.method() === "PATCH" &&
      new URL(r.url()).pathname.startsWith("/api/chats/")
    )
      patches.push(r.url());
  });
  await page
    .locator(".composer textarea")
    .fill("Synthetic server-default request");
  await page.getByRole("button", { name: "Send message" }).click();
  await expect(page).toHaveURL(/\/c\//);
  const id = page.url().split("/c/")[1];
  const detail = async () =>
    await (await request.get(`/api/chats/${id}`)).json();
  await expect
    .poll(async () => (await detail()).messages.at(-1).status)
    .toBe("complete");
  expect((await detail()).chat.params).toEqual({ top_k: 29 });
  expect(patches).toEqual([]);
  await request.delete(`/api/presets/${preset.id}`);
});

test("5A unfinished controls are isolated between chats and models", async ({
  page,
  request,
}) => {
  const conn = await setup(page, request);
  const chat = await (
    await request.post("/api/chats", {
      data: { connection_id: conn.id, model_id: "fake-chat" },
    })
  ).json();
  const other = await (
    await request.post("/api/chats", {
      data: { connection_id: conn.id, model_id: "fake-chat" },
    })
  ).json();
  await page.goto("/c/" + chat.id);
  await open(page);
  let panel = controls(page);
  // Too high to save: kept with this chat, model and nowhere else until it's fixed.
  await setParameter(panel, "Top K", "470");
  await close(page);
  // SPA navigation keeps the control draft store alive; both chats are synthetic.
  await page.evaluate((id) => {
    history.pushState({}, "", `/c/${id}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, other.id);
  await expect(page).toHaveURL("/c/" + other.id);
  await open(page);
  panel = controls(page);
  await expect(
    panel.getByRole("spinbutton", { name: "Top K", exact: true }),
  ).toHaveCount(0);
  await close(page);
  await page.evaluate((id) => {
    history.pushState({}, "", `/c/${id}`);
    window.dispatchEvent(new PopStateEvent("popstate"));
  }, chat.id);
  await open(page);
  panel = controls(page);
  await expect(
    panel.getByRole("spinbutton", { name: "Top K", exact: true }),
  ).toHaveValue("470");
  await close(page);
  const unchanged = (await (await request.get("/api/chats/" + chat.id)).json())
    .chat;
  expect(unchanged.params).toEqual({});
  await page.getByRole("button", { name: "Choose model" }).click();
  await page
    .locator('[data-slot="model-choice"]')
    .filter({ hasText: "fake-vision" })
    .click();
  await expect(
    page.getByRole("button", { name: "Choose model" }),
  ).toContainText("fake-vision");
  await open(page);
  await expect(
    controls(page).getByRole("spinbutton", { name: "Top K", exact: true }),
  ).toHaveCount(0);
});

test("5A Settings presets rename, order, default and deletion keep chat copies", async ({
  page,
  request,
}) => {
  const conn = await setup(page, request);
  const first = await (
    await request.post("/api/presets", {
      data: { name: "Synthetic One", params: { top_k: 21 } },
    })
  ).json();
  const second = await (
    await request.post("/api/presets", { data: { name: "Synthetic Two" } })
  ).json();
  const chat = await (
    await request.post("/api/chats", {
      data: {
        connection_id: conn.id,
        model_id: "fake-chat",
        preset_id: first.id,
      },
    })
  ).json();
  await page.keyboard.press("Control+,");
  const settings = page.getByRole("dialog", { name: "Settings", exact: true });
  await settings.getByRole("button", { name: "Presets", exact: true }).click();
  const one = settings.getByRole("article", { name: "Preset Synthetic One" });
  await one.getByRole("button", { name: "Move Synthetic One down" }).click();
  await expect
    .poll(async () =>
      (await (await request.get("/api/presets")).json()).map(
        (p: { id: string }) => p.id,
      ),
    )
    .toEqual([second.id, first.id]);
  await one.getByRole("button", { name: "Edit / rename" }).click();
  const editor = page.getByRole("dialog", { name: "Edit preset", exact: true });
  await editor
    .getByRole("textbox", { name: "Preset name" })
    .fill("Synthetic Renamed");
  await editor.getByRole("button", { name: "Save preset" }).click();
  await expect(editor).not.toBeVisible();
  const renamed = settings.getByRole("article", {
    name: "Preset Synthetic Renamed",
  });
  await renamed
    .getByRole("switch", { name: "Use Synthetic Renamed for new chats" })
    .click();
  await expect
    .poll(
      async () =>
        (await (await request.get("/api/settings")).json()).default_preset_id,
    )
    .toBe(first.id);
  await renamed.getByRole("button", { name: "Delete", exact: true }).click();
  const confirmation = page.getByRole("alertdialog", {
    name: "Delete preset?",
  });
  await expect(confirmation).toContainText(
    "Existing chats keep their copied settings.",
  );
  await confirmation
    .getByRole("button", { name: "Delete preset", exact: true })
    .click();
  await expect(confirmation).not.toBeVisible();
  await expect(renamed).toHaveCount(0);
  expect(
    (await (await request.get("/api/settings")).json()).default_preset_id,
  ).toBeNull();
  expect(
    (await (await request.get("/api/chats/" + chat.id)).json()).chat,
  ).toEqual(chat);
  await request.delete(`/api/presets/${second.id}`);
});

test("5A controls wait for the requested chat instead of exposing an empty draft", async ({
  page,
  request,
}) => {
  const conn = await setup(page, request);
  const chat = await (
    await request.post("/api/chats", {
      data: { connection_id: conn.id, model_id: "fake-chat" },
    })
  ).json();
  await request.patch(`/api/chats/${chat.id}`, {
    data: { params: { top_k: 42 } },
  });
  let release: () => void = () => {};
  const loaded = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(`**/api/chats/${chat.id}`, async (route) => {
    await loaded;
    await route.continue();
  });
  await page.goto("/c/" + chat.id);
  // Hold chat detail, while waiting for the separate model/header bootstrap.
  await expect(
    page.getByRole("button", { name: "Choose model", exact: true }),
  ).toContainText("fake-chat");
  await open(page);
  const panel = controls(page);
  await expect(panel.getByRole("status")).toHaveText("Loading chat controls…");
  await expect(panel.locator(".ctl-status")).toHaveCount(0);
  release();
  await panel.getByRole("button", { name: "Advanced sampling 1 set" }).click();
  await expect(
    panel.getByRole("button", { name: "Top K: 42", exact: true }),
  ).toBeVisible();
  await expect(panel.locator(".ctl-status")).toHaveText(
    "Changes save themselves",
  );
});
