import {
  test,
  expect,
  type APIRequestContext,
  type Page,
} from "@playwright/test";
import { goAhead } from "./helpers";

/* Projects (SPEC §F22): chats that share instructions and files. */

type Folder = { id: string; name: string; icon: string; color: string };

async function ready(request: APIRequestContext, model = "fake-tools") {
  const [connection] = await (await request.get("/api/connections")).json();
  await request.patch("/api/settings", {
    data: {
      default_connection_id: connection.id,
      default_model_id: model,
      auto_title: false,
    },
  });
}
const named = async (request: APIRequestContext, name: string) =>
  ((await (await request.get("/api/folders")).json()) as Folder[]).find(
    (one) => one.name === name,
  )!;
const make = async (
  request: APIRequestContext,
  name: string,
  more: object = {},
) =>
  (await (
    await request.post("/api/folders", { data: { name, ...more } })
  ).json()) as Folder;
const box = (page: Page) => page.locator(".composer textarea");
const file = (name: string, text: string) => ({
  name,
  mimeType: "text/plain",
  buffer: Buffer.from(text),
});

for (const width of [390, 1440]) {
  const phone = width < 640;
  test.describe(`${width}`, () => {
    test.beforeEach(async ({ page, request }) => {
      await page.setViewportSize({ width, height: 900 });
      await ready(request);
    });
    const side = async (page: Page) => {
      if (phone)
        await page
          .getByRole("button", { name: "Open sidebar", exact: true })
          .click();
      return page.getByRole("navigation", { name: "Chat history" });
    };

    test("a project from its name to an answer out of its files", async ({
      page,
      request,
      browserName,
    }) => {
      const name = `Garden plan ${width} ${browserName}`;
      await page.goto("/");
      const nav = await side(page);
      await nav
        .getByRole("button", { name: "New project", exact: true })
        .first()
        .click();
      const dialog = page.getByRole("dialog", { name: "New project" });
      const create = dialog.getByRole("button", { name: "Create project" });
      await expect(create).toBeDisabled();
      // The name picks an icon that goes with it, until you pick one.
      await dialog.getByRole("textbox", { name: "Project name" }).fill(name);
      await expect(dialog.getByRole("radio", { name: "Garden" })).toBeChecked();
      await expect(dialog.getByRole("radio", { name: "Green" })).toBeChecked();
      await dialog.getByRole("radio", { name: "Tools" }).check();
      await dialog.getByRole("textbox", { name: "Project name" }).press("End");
      await page.keyboard.type("!");
      await expect(dialog.getByRole("radio", { name: "Tools" })).toBeChecked();
      await create.click();
      await expect(dialog).toBeHidden();
      await expect(page).toHaveURL(/\/p\//);
      const title = `${name}!`;
      const project = page.getByRole("region", { name: title });
      await expect(project.getByRole("heading", { level: 1 })).toHaveText(
        title,
      );
      const folder = await named(request, title);
      expect(folder).toMatchObject({ icon: "tools", color: "green" });

      // What its chats are told.
      await project
        .getByRole("button", {
          name: phone ? /^Instructions/ : "Add instructions",
        })
        .click();
      const told = page.getByRole("dialog", { name: "Instructions" });
      const words = told.getByRole("textbox", { name: "Project instructions" });
      await words.fill("Answer in gallons.");
      // Closed by accident, nothing that was typed is lost.
      await page.keyboard.press("Escape");
      await expect(told).toBeHidden();
      await project
        .getByRole("button", {
          name: phone ? /^Instructions/ : "Add instructions",
        })
        .click();
      await expect(words).toHaveValue("Answer in gallons.");
      await expect(told).toContainText("Not saved yet.");
      await told.getByRole("button", { name: "Save", exact: true }).click();
      await expect(told).toBeHidden();
      await expect(project).toContainText("Answer in gallons.");

      // What they know: a file, and words pasted in.
      if (phone) await project.getByRole("button", { name: /^Files/ }).click();
      const files = phone
        ? page.getByRole("dialog", { name: "Files" })
        : project.getByRole("region", { name: "Files" });
      await page
        .getByLabel("Upload files to the project")
        .setInputFiles([
          file("Watering rota.md", "Monday: Avery waters the north beds."),
          file(
            "Handbook.md",
            Array.from(
              { length: 400 },
              (_, part) =>
                `## Part ${part}\n\n${part === 200 ? "Turn the compost heap every five weeks." : "Beds, paths and tools are everybody's work. ".repeat(4)}`,
            ).join("\n\n"),
          ),
        ]);
      const list = files.getByRole("list", { name: "Project files" });
      await expect(list).toContainText("Watering rota.md");
      await expect(list).toContainText("always at hand");
      await expect(list).toContainText("looked up when needed");
      if (phone)
        await files
          .getByRole("button", { name: "Write or paste text" })
          .click();
      else {
        await files
          .getByRole("button", { name: "Add files to the project" })
          .click();
        await page
          .getByRole("menuitem", { name: "Write or paste text" })
          .click();
      }
      const paste = page.getByRole("dialog", { name: "Write or paste text" });
      await paste.getByRole("textbox", { name: "Title" }).fill("Seed swap");
      await paste
        .getByRole("textbox", { name: "Text", exact: true })
        .fill("Saturday at ten, by the shed.");
      await paste.getByRole("button", { name: "Add to project" }).click();
      await expect(paste).toBeHidden();
      await expect(list).toContainText("Seed swap.md");
      if (phone) {
        await files.getByRole("button", { name: "Close" }).click();
        await expect(files).toBeHidden();
      }

      // A chat that starts here is in it, and answers out of its files.
      await expect(box(page)).toHaveAttribute(
        "placeholder",
        `New chat in ${title}…`,
      );
      await box(page).fill(
        'When do we turn the heap?\n#do search_files {"query":"turn the compost heap"}\n#say Every five weeks [3], and Avery waters on Monday [1].',
      );
      await page.getByRole("button", { name: "Send message" }).click();
      await expect(page).toHaveURL(/\/c\//);
      const id = page.url().split("/c/")[1];
      const answer = page.getByRole("article", { name: "assistant message" });
      await expect(answer).toContainText("Every five weeks");
      await expect(answer).toContainText("Searched the project's files");
      await expect(answer.getByText("2 sources")).toBeVisible();
      const chat = (await (await request.get(`/api/chats/${id}`)).json()).chat;
      expect(chat.folder_id).toBe(folder.id);

      // The answer becomes one of its files too.
      await answer.getByRole("button", { name: "More actions" }).click();
      if (phone)
        await page.getByRole("button", { name: `Save to ${title}` }).click();
      else
        await page.getByRole("menuitem", { name: `Save to ${title}` }).click();
      await expect(page.getByText(`Saved to ${title}`)).toBeVisible();

      // The chat leads back to its project, which lists it.
      await page
        .locator(".topbar")
        .getByRole("link", { name: `Project ${title}` })
        .click();
      await expect(page).toHaveURL(new RegExp(`/p/${folder.id}`));
      const row = project
        .getByRole("region", { name: "Chats in this project" })
        .getByRole("listitem");
      await expect(row).toHaveCount(1);
      await expect(row).toContainText("Every five weeks");
      const kept = await (
        await request.get(`/api/folders/${folder.id}`)
      ).json();
      expect(kept.documents).toHaveLength(4);
      await request.delete(`/api/chats/${id}`);
      await request.delete(`/api/folders/${folder.id}`);
    });

    test("chats move in and out, and stay when the project goes", async ({
      page,
      request,
      browserName,
    }) => {
      const text = `Invented orchard talk ${width} ${browserName}`;
      const name = `Orchard ${width} ${browserName}`;
      const folder = await make(request, name, {
        instructions: "Short answers.",
      });
      await page.goto("/");
      await box(page).fill(text);
      await page.getByRole("button", { name: "Send message" }).click();
      await expect(page).toHaveURL(/\/c\//);
      const id = page.url().split("/c/")[1];
      await expect(
        page.getByRole("article", { name: "assistant message" }),
      ).toContainText("Fake runtime reply.");
      const where = async () =>
        (await (await request.get(`/api/chats/${id}`)).json()).chat.folder_id;
      const nav = await side(page);
      const inHistory = nav.getByRole("link", { name: text, exact: true });
      await nav.getByRole("button", { name: `Actions for ${text}` }).click();
      await page.getByRole("menuitem", { name: "Move to project" }).click();
      await page.getByRole("menuitem", { name, exact: true }).click();
      await expect.poll(where).toBe(folder.id);
      await expect(inHistory).toBeHidden();
      // On a computer the row unfolds; on a phone it only opens its page.
      const fold = nav.getByRole("button", {
        name: `Show the chats of ${name}`,
      });
      if (phone) await expect(fold).toHaveCount(0);
      else {
        await nav.getByRole("link", { name, exact: true }).hover();
        await fold.click();
        await expect(inHistory).toBeVisible();
        await nav
          .getByRole("button", { name: `Hide the chats of ${name}` })
          .click();
        await expect(inHistory).toBeHidden();
      }
      // A search still finds it, and says where it is.
      await nav.getByRole("textbox", { name: "Search history" }).fill(text);
      await expect(inHistory).toContainText(name);
      await nav.getByRole("textbox", { name: "Search history" }).fill("");
      await nav.getByRole("link", { name, exact: true }).click();
      const project = page.getByRole("region", { name, exact: true });
      const row = project.getByRole("listitem").filter({ hasText: text });
      await expect(row).toBeVisible();
      await row.hover();
      await row.getByRole("button", { name: `Actions for ${text}` }).click();
      await page.getByRole("menuitem", { name: "Move to project" }).click();
      await page.getByRole("menuitem", { name: `Remove from ${name}` }).click();
      await expect.poll(where).toBeNull();
      await expect(project).toContainText("No chats yet");
      // Undone, and then the project is deleted: the chat is in the history again.
      await page.getByRole("button", { name: "Undo" }).click();
      await expect.poll(where).toBe(folder.id);
      await page
        .getByRole("button", { name: `Actions for project ${name}` })
        .last()
        .click();
      await page.getByRole("menuitem", { name: "Delete project" }).click();
      const asked = page.getByRole("alertdialog");
      await expect(asked).toContainText("Its chat goes back to your history.");
      await expect(asked).toContainText("Its instructions are deleted.");
      await goAhead(page, "Delete project");
      await expect(page).toHaveURL(/\/$/);
      await expect.poll(where).toBeNull();
      expect(await named(request, name)).toBeUndefined();
      await request.delete(`/api/chats/${id}`);
    });
  });
}

test("a file dropped on the page is for every chat, on the message box for one", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await ready(request);
  const folder = await make(request, "Shed");
  await page.goto(`/p/${folder.id}`);
  const project = page.getByRole("region", { name: "Shed", exact: true });
  await expect(project.getByRole("heading", { level: 1 })).toBeVisible();
  const drop = async (selector: string, name: string) => {
    for (const type of ["dragenter", "dragover", "drop"])
      await page.evaluate(
        ([selector, name, type]) => {
          const data = new DataTransfer();
          data.items.add(
            new File(["The tap needs a washer."], name!, {
              type: "text/plain",
            }),
          );
          document.querySelector(selector!)!.dispatchEvent(
            new DragEvent(type!, {
              bubbles: true,
              cancelable: true,
              dataTransfer: data,
            }),
          );
        },
        [selector, name, type],
      );
  };
  await drop(".project-main", "Repairs.txt");
  await expect(
    project.getByRole("list", { name: "Project files" }),
  ).toContainText("Repairs.txt");
  await drop(".composer", "Photo list.txt");
  await expect(page.locator(".composer")).toContainText("Photo list.txt");
  const known = await (await request.get(`/api/folders/${folder.id}`)).json();
  expect(
    known.documents.map((one: { filename: string }) => one.filename),
  ).toEqual(["Repairs.txt"]);
  // One it can't read says why, and goes away when told to.
  await page
    .getByLabel("Upload files to the project")
    .setInputFiles(file("plot.dwg", "x"));
  await expect(project.getByRole("alert")).toContainText("Choose a PDF, Word");
  await project.getByRole("button", { name: "Dismiss plot.dwg" }).click();
  await expect(project).not.toContainText("plot.dwg");
  // Taken out, it's gone: nothing else has it.
  await project.getByRole("button", { name: "More for Repairs.txt" }).click();
  await page.getByRole("menuitem", { name: "Remove from project" }).click();
  await expect(page.getByRole("alertdialog")).toContainText("it's deleted");
  await goAhead(page, "Remove");
  await expect(project).toContainText("Drop files here");
  await request.delete(`/api/folders/${folder.id}`);
});

test("files from the Library stay there too, and @ lists the project's first", async ({
  page,
  request,
}) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await ready(request);
  const first = await make(request, "Bikes");
  const saved = await (
    await request.post("/api/library/documents", {
      multipart: { file: file("Bike prices.txt", "The Larch 250 is $3,690.") },
    })
  ).json();
  await page.goto(`/p/${first.id}`);
  const project = page.getByRole("region", { name: "Bikes", exact: true });
  await project
    .getByRole("button", { name: "Add files to the project" })
    .click();
  await page.getByRole("menuitem", { name: "From your Library" }).click();
  const sheet = page.getByRole("dialog", { name: "From your Library" });
  await sheet.getByRole("checkbox", { name: /Bike prices/ }).check();
  await sheet.getByRole("button", { name: "Add to project" }).click();
  await expect(sheet).toBeHidden();
  const list = project.getByRole("list", { name: "Project files" });
  await expect(list).toContainText("Bike prices.txt");
  await box(page).fill("Look in ");
  await box(page).pressSequentially("@bike");
  const menu = page.getByRole("listbox", { name: "Tools and files" });
  await expect(
    menu.getByRole("group", { name: "Bikes" }).getByRole("option"),
  ).toHaveText(/Bike prices/);
  await page.keyboard.press("Escape");
  await box(page).fill("");
  await project
    .getByRole("button", { name: "More for Bike prices.txt" })
    .click();
  await page.getByRole("menuitem", { name: "Remove from project" }).click();
  await expect(page.getByText("It's still in your Library.")).toBeVisible();
  await expect(project).toContainText("Drop files here");
  const { documents } = await (await request.get("/api/library")).json();
  expect(documents.map((one: { id: string }) => one.id)).toContain(saved.id);
  await request.delete(`/api/library/documents/${saved.id}`);
  await request.delete(`/api/folders/${first.id}`);
});

test("unsent words stay with their project", async ({ page, request }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await ready(request);
  const [one, two] = [
    await make(request, "First bed"),
    await make(request, "Second bed"),
  ];
  await page.goto("/");
  await box(page).fill("On Home");
  const nav = page.getByRole("navigation", { name: "Chat history" });
  await nav.getByRole("link", { name: "First bed", exact: true }).click();
  await expect(box(page)).toHaveValue("");
  await box(page).fill("In the first");
  await nav.getByRole("link", { name: "Second bed", exact: true }).click();
  await expect(box(page)).toHaveValue("");
  await nav.getByRole("link", { name: "First bed", exact: true }).click();
  await expect(box(page)).toHaveValue("In the first");
  await page.getByRole("link", { name: "New chat" }).first().click();
  await expect(box(page)).toHaveValue("On Home");
  for (const project of [one, two])
    await request.delete(`/api/folders/${project.id}`);
  // A link to one that's gone says so.
  await page.goto(`/p/${one.id}`);
  await expect(page.getByRole("alert")).toContainText("isn’t here any more");
  await page.getByRole("button", { name: "Go to Home" }).click();
  await expect(page).toHaveURL(/\/$/);
});
