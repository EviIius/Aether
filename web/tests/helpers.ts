import { expect, type Locator, type Page } from "@playwright/test";

/** Settle finite motion only: activity loops must never block evidence or axe. */
export async function settle(page: Page) {
  const result = await page.evaluate(
    () =>
      new Promise<{
        settled: boolean;
        elapsed: number;
        animations: unknown[];
      }>((resolve) => {
        const started = performance.now();
        let clearFrames = 0;
        const frame = () => {
          const animations = document.getAnimations().filter((animation) => {
            const timing = animation.effect?.getComputedTiming();
            // Approved TH2 exception: only the bounded greeting keyframes.
            // An arbitrary data-motion="ambient" wrapper cannot bypass G3.
            const target = (animation.effect as KeyframeEffect | null)?.target;
            const ambient =
              animation instanceof CSSAnimation &&
              target instanceof Element &&
              !!target.closest('h1.greeting[data-motion="ambient"]') &&
              [
                "greet-rise",
                "greet-roll",
                "greet-roll-out",
                "greet-type",
                "greet-glow",
                "greet-bloom",
                "greet-bubble",
                "greet-flicker",
                "greet-out",
                "opacity-in",
              ].includes(animation.animationName) &&
              !!timing &&
              typeof timing.endTime === "number" &&
              timing.endTime <= 900;
            return (
              animation.playState === "running" &&
              timing &&
              Number.isFinite(timing.endTime) &&
              !ambient
            );
          });
          clearFrames = animations.length ? 0 : clearFrames + 1;
          const elapsed = performance.now() - started;
          if (clearFrames >= 2 || elapsed >= 1000) {
            resolve({
              settled: clearFrames >= 2 && elapsed <= 1000,
              elapsed,
              animations: animations.map((animation) => ({
                name:
                  animation instanceof CSSAnimation
                    ? animation.animationName
                    : null,
                property:
                  animation instanceof CSSTransition
                    ? animation.transitionProperty
                    : null,
                timing: animation.effect?.getComputedTiming(),
                currentTime: animation.currentTime,
                on: (
                  (animation.effect as KeyframeEffect)?.target as HTMLElement
                )?.outerHTML?.slice(0, 160),
              })),
            });
          } else requestAnimationFrame(frame);
        };
        requestAnimationFrame(frame);
      }),
  );
  expect(
    result,
    "Finite motion must settle within the unchanged 1,000 ms deadline. Still moving: " +
      JSON.stringify(result.animations, null, 1),
  ).toMatchObject({ settled: true });
}

/** Go ahead with what the app is asking about, by its dialog's button. */
export async function goAhead(page: Page, button: string) {
  const question = page.getByRole("alertdialog");
  await question.getByRole("button", { name: button, exact: true }).click();
  await expect(question).toHaveCount(0);
}

/** Chat controls: a button in the top bar, or inside the ⋯ of a chat on a phone. */
export async function openChatControls(page: Page) {
  const bar = page.locator("header.topbar");
  const button = bar.getByRole("button", {
    name: "Chat controls",
    exact: true,
  });
  const more = bar.getByRole("button", { name: /^Actions for / });
  await expect(button.or(more).first()).toBeVisible();
  if (await button.isVisible()) return button.click();
  await more.click();
  await page.getByRole("menuitem", { name: /^Chat controls/ }).click();
}

/** The message box's + : a menu on a computer, a sheet on a phone. */
export function addMenu(page: Page) {
  return page
    .getByRole("menu", { name: "Add files and tools", exact: true })
    .or(page.getByRole("dialog", { name: "Add to chat", exact: true }));
}
export async function openTools(page: Page) {
  if (!(await addMenu(page).isVisible())) {
    await settle(page);
    await page
      .locator(".composer")
      .getByRole("button", { name: "Add files and tools", exact: true })
      .click();
    await expect(addMenu(page)).toBeVisible();
    await settle(page);
  }
}
export async function closeTools(page: Page) {
  await page.keyboard.press("Escape");
  await expect(addMenu(page)).toHaveCount(0);
}
/** One thing in the + menu to press: "Create image", "Edit photo", "Record a meeting". */
export async function toolAction(page: Page, name: string) {
  await openTools(page);
  return addMenu(page)
    .getByRole("menuitem", { name, exact: true })
    .or(addMenu(page).getByRole("button", { name, exact: true }));
}
/** One thing in the + menu to switch on or off. */
async function toolToggle(page: Page, name: string) {
  await openTools(page);
  return addMenu(page)
    .getByRole("menuitemcheckbox", { name, exact: true })
    .or(addMenu(page).getByRole("switch", { name, exact: true }));
}
export async function enterImageMode(page: Page) {
  await (await toolAction(page, "Create image")).click();
}
export async function openAttachmentPicker(page: Page) {
  await openTools(page);
  const chooser = page.waitForEvent("filechooser");
  await addMenu(page)
    .getByRole("menuitem", { name: /^Add files/ })
    .or(addMenu(page).getByText("Photos and files", { exact: true }))
    .click();
  return chooser;
}
export const webTool = (page: Page) => toolToggle(page, "Search the web");
export const libraryTool = (page: Page) => toolToggle(page, "Library");

/** The model picker, from the pill in the message box. */
export async function openModels(page: Page) {
  const models = page.getByRole("grid", { name: "Models", exact: true });
  if (!(await models.isVisible()))
    await page
      .getByRole("button", { name: "Choose model", exact: true })
      .click();
  await expect(models).toBeVisible();
  await settle(page);
}
/** The thinking slider in the picker or in Chat controls: move it to a level by name. */
export async function setThinking(where: Page | Locator, level: string) {
  const slider = where.getByRole("slider", { name: "Thinking", exact: true });
  await slider.focus();
  await slider.press("Home");
  for (let i = 0; i < 8; i++) {
    const text = (await slider.getAttribute("aria-valuetext")) ?? "";
    if (text === level || text.startsWith(level + ",")) return slider;
    await slider.press("ArrowRight");
  }
  throw new Error(`No thinking level called ${level}`);
}
export async function recordingAction(page: Page, name: string) {
  await settle(page);
  await page.getByRole("button", { name: /^Recording actions for/ }).click();
  return page.getByRole("menuitem", { name, exact: true });
}

/** Open a Settings section. On a phone, Settings is a list of sections and each opens on
 * top of it, so this goes back to the list first when a section is showing. */
export async function openSettingsPane(settings: Locator, name: string) {
  const back = settings.getByRole("button", { name: "Back to Settings" });
  if (await back.isVisible()) await back.click();
  await settings.getByRole("button", { name, exact: true }).click();
}

/** Settings › Models: open one model's card, and hand it back. */
export async function openModelCard(settings: Locator, name: string) {
  const title = { name: new RegExp(`^${name}`) };
  const card = settings
    .locator(".model-card")
    .filter({ has: settings.page().getByRole("button", title) });
  const head = card.getByRole("button", title);
  if ((await head.getAttribute("aria-expanded")) !== "true") await head.click();
  return card;
}

/** Chat controls: open a parameter's row (and Advanced sampling, if it's in there), set
 * its value and leave the field, which saves it. */
export async function setParameter(
  controls: Locator | Page,
  label: string,
  value: string,
) {
  const field = await openParameter(controls, label);
  await field.fill(value);
  await field.blur();
}
export async function openParameter(controls: Locator | Page, label: string) {
  const row = controls.getByRole("button", {
    name: new RegExp(`^${label}: `),
  });
  if (!(await row.isVisible()))
    await controls.getByRole("button", { name: /^Advanced sampling/ }).click();
  if ((await row.getAttribute("aria-expanded")) !== "true") await row.click();
  return controls.getByRole("spinbutton", { name: label, exact: true });
}
/** Chat controls save themselves; this waits until they say so. */
export async function controlsSaved(controls: Locator | Page) {
  await expect(controls.locator(".ctl-status")).toHaveText("Saved");
}
