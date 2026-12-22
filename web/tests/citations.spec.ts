import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";
import { settle } from "./helpers";

/** Labels in an answer: every number its sources have gets one, and in a table it's small. */

const source = (n: number, site: string) => ({
  n,
  url: `https://${site}/${n}`,
  title: `Invented page ${n}`,
  site_name: site,
  domain: site,
  fetched_at: "2026-12-22T12:00:00Z",
  kind: "page",
  passages: [{ text: `Invented fact ${n}.`, ord: 0, source_url: "" }],
  cited: true,
});
const CONTENT = `The Larch costs $3,690 [2]. The Fir is lighter [7][11], and unless its light
(\`-l\`) is on [11]. Riders like it.

| Bike | Price | Load |
| --- | --- | --- |
| Larch 250 | $3,690 [2] | 210 kg [7][11] |
| Fir 90 | $2,100 [7] | 90 kg [11] |
`;

for (const width of [390, 1440])
  test(`labels go by their sources' numbers, small in a table ${width}`, async ({
    page,
    request,
  }) => {
    const connection = (
      await (await request.get("/api/connections")).json()
    )[0];
    const chat = await (
      await request.post("/api/chats", {
        data: { connection_id: connection.id, model_id: "fake-chat" },
      })
    ).json();
    await request.post(`/api/chats/${chat.id}/messages`, {
      data: { content: "Which bike?", parent_id: null, web: false },
    });
    await expect
      .poll(
        async () =>
          (
            await (await request.get(`/api/chats/${chat.id}`)).json()
          ).messages.at(-1).status,
        { timeout: 20_000 },
      )
      .toBe("complete");
    await page.route(`**/api/chats/${chat.id}`, async (route) => {
      const response = await route.fetch();
      const detail = await response.json();
      const answer = detail.messages.at(-1);
      answer.content = CONTENT;
      detail.sources[answer.id] = [
        source(2, "larch.example"),
        source(7, "fir.example"),
        source(11, "riders.example"),
      ];
      await route.fulfill({ response, json: detail });
    });
    await page.setViewportSize({ width, height: 844 });
    await page.goto(`/c/${chat.id}`);
    const answer = page.getByRole("article", { name: "assistant message" });
    const labels = answer.locator(".citation-pill");
    // Three sources, though their numbers go up to 11: none of the labels is lost.
    await expect(labels).toHaveCount(7);
    const text = answer.locator(".prose-answer p").first();
    await expect(text).toHaveText(
      "The Larch costs $3,690. larch.example The Fir is lighter, fir.example+1 and unless its light (-l) is on. riders.example Riders like it.",
    );
    // In the table each is as wide as an icon and its count.
    const small = answer.locator("td .citation-pill");
    await expect(small).toHaveCount(4);
    for (const pill of await small.all())
      expect((await pill.boundingBox())!.width).toBeLessThan(44);
    await expect(small.nth(1)).toHaveText(/\+1$/);
    await expect(small.nth(1)).toHaveAccessibleName(
      /^View source: Invented page 7; Invented page 11/,
    );
    await settle(page);
    const { violations } = await new AxeBuilder({ page })
      .include('article[aria-label="assistant message"]')
      .analyze();
    expect(violations.map((v) => `${v.id}: ${v.nodes[0]?.html}`)).toEqual([]);
    await small.nth(1).click();
    const card = page.getByRole("dialog", { name: "Citation sources" });
    await expect(card).toContainText("Invented page 7");
    await expect(card).toContainText("Invented page 11");
  });
