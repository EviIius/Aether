import { BrowserBody } from "@/components/browser/BrowserSheet";
import { PageDrafts } from "@/components/chat/PageDrafts";
import { WebsitesPane } from "@/components/settings/WebsitesPane";
import type { BrowserState, PageDraft, PageView } from "@/lib/api";

/** Website forms (P4.1), every state with invented data: /design?websites */

const sites = [
  { host: "plots.example.org", start: "https://plots.example.org/apply" },
  { host: "*.example.gov", start: "https://forms.example.gov/start" },
];

const draft = (patch: Partial<PageDraft> = {}): PageDraft => ({
  id: "design-page-draft",
  message_id: "design-agent",
  url: "https://plots.example.org/apply",
  title: "Garden plot application",
  fingerprint: "design",
  status: "pending",
  created_at: "2026-12-10T12:00:00Z",
  updated_at: "2026-12-10T12:00:00Z",
  fields: [
    {
      number: 1,
      label: "Full name",
      kind: "text",
      section: "About you",
      value: "Avery Stone",
      source: "the user's message",
      options: [],
      option_labels: [],
      check: "",
      keep: true,
    },
    {
      number: 2,
      label: "Email",
      kind: "email",
      section: "About you",
      value: "avery@example.org",
      source: "the user's message",
      options: [],
      option_labels: [],
      check: "",
      keep: true,
    },
    {
      number: 6,
      label: "Plot size",
      kind: "select",
      section: "Your plot",
      value: "Large (4 x 8)",
      source: "synthetic-letter.pdf",
      options: ["", "s", "l"],
      option_labels: ["Choose", "Small (2 x 4)", "Large (4 x 8)"],
      check: "",
      keep: true,
    },
    {
      number: 7,
      label: "Household size",
      kind: "number",
      section: "Your plot",
      value: "41",
      source: "synthetic-letter.pdf",
      options: [],
      option_labels: [],
      check: "not found in synthetic-letter.pdf",
      keep: true,
    },
    {
      number: 8,
      label: "I need tools",
      kind: "checkbox",
      section: "Your plot",
      value: "Yes",
      source: "the user's message",
      options: [],
      option_labels: [],
      check: "",
      keep: true,
    },
  ],
  sensitive: [
    {
      number: 3,
      label: "Social Security number",
      why: "asks for social security",
    },
    { number: 5, label: "Password", why: "a password field" },
  ],
  typed: [],
  ...patch,
});

const off: BrowserState = {
  enabled: false,
  running: false,
  window: false,
  loading: false,
  agent: "",
  url: "",
  blocked: "",
  notice: "",
  mode: "launch",
  app: true,
  sites: [],
};

const closed: BrowserState = { ...off, enabled: true, sites };

const open: BrowserState = {
  ...closed,
  running: true,
  url: "https://plots.example.org/apply",
  blocked: "login.example.net",
  notice: "The page didn't move on. It still needs: Full name",
};

const page: PageView = {
  url: open.url,
  title: "Garden plot application",
  fingerprint: "design",
  fields: 9,
  frames: 0,
  sensitive: [
    {
      number: 3,
      label: "Social Security number",
      why: "asks for social security",
    },
  ],
  actions: [
    { id: "a1", kind: "button", name: "Continue", host: "", final: false },
    {
      id: "a2",
      kind: "button",
      name: "Save and come back later",
      host: "",
      final: false,
    },
    {
      id: "a3",
      kind: "button",
      name: "Submit application",
      host: "",
      blocked: '"Submit" finishes something: Aether asks you first',
      final: true,
    },
    {
      id: "a4",
      kind: "link",
      name: "Help with plots",
      host: "plots.example.org",
      final: false,
    },
    {
      id: "a5",
      kind: "link",
      name: "Partner site",
      host: "partner.example.net",
      blocked: "it goes to partner.example.net, which isn't on your list",
      final: false,
    },
  ],
};

// A plain invented page, drawn here so the preview needs no server.
const picture = {
  width: 1280,
  height: 900,
  src:
    "data:image/svg+xml;utf8," +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 900"><rect width="1280" height="900" fill="#fafaf7"/><text x="80" y="120" font-family="sans-serif" font-size="44" fill="#222">Garden plot application</text><text x="80" y="200" font-family="sans-serif" font-size="26" fill="#555">About you</text><rect x="80" y="230" width="520" height="56" rx="8" fill="#fff" stroke="#ccc"/><rect x="80" y="320" width="520" height="56" rx="8" fill="#fff" stroke="#ccc"/><rect x="80" y="760" width="200" height="64" rx="10" fill="#2a5bd7"/><text x="122" y="802" font-family="sans-serif" font-size="26" fill="#fff">Continue</text></svg>`,
    ),
};

export function WebsitesPreview() {
  const card = (title: string, body: React.ReactNode) => (
    <div className="mb-6 rounded-lg border border-line p-4">
      <h3 className="mb-2 text-sm">{title}</h3>
      {body}
    </div>
  );
  return (
    <section className="design-card mb-8" aria-label="Website forms">
      <h2 className="mb-5 text-lg font-medium">
        Website forms · Aether's browser · synthetic fixtures
      </h2>
      {card(
        "Review card · drafted values waiting, one marked, two for you to type",
        <PageDrafts messageId="design-agent" made={1} preview={[draft()]} />,
      )}
      {card(
        "Review card · typed, one not typed",
        <PageDrafts
          messageId="design-agent"
          made={1}
          preview={[
            draft({
              status: "typed",
              typed: [
                { number: 1, label: "Full name", ok: true, problem: "" },
                { number: 6, label: "Plot size", ok: true, problem: "" },
                {
                  number: 7,
                  label: "Household size",
                  ok: false,
                  problem: "the field moved",
                },
              ],
            }),
          ]}
        />,
      )}
      {card(
        "Review card · discarded",
        <PageDrafts
          messageId="design-agent"
          made={1}
          preview={[draft({ status: "dismissed" })]}
        />,
      )}
      {card(
        "Browser sheet · Websites off",
        <BrowserBody preview={{ state: off }} />,
      )}
      {card(
        "Browser sheet · no page open: your sites",
        <BrowserBody preview={{ state: closed }} />,
      )}
      {card(
        "Browser sheet · live page, a blocked sign-in host and a notice",
        <BrowserBody preview={{ state: open, page, picture }} />,
      )}
      {card(
        "Beside the chat (a computer) · loading, and Aether looking at the page",
        <div className="h-[560px] overflow-hidden rounded-md border border-line">
          <BrowserBody
            layout="panel"
            preview={{
              state: {
                ...open,
                blocked: "",
                notice: "",
                loading: true,
                agent: "Looking at the page",
              },
              page: { ...page, actions: page.actions.slice(0, 2) },
              picture,
              focus: { label: "Full name", secret: false, send: "Continue" },
            }}
          />
        </div>,
      )}
      {card(
        "In the Aether app on the Mac · the page is a real browser view (a still stands in here)",
        <div className="h-[560px] overflow-hidden rounded-md border border-line">
          <BrowserBody
            layout="panel"
            preview={{
              state: {
                ...open,
                mode: "desktop",
                blocked: "",
                notice: "",
                agent: "Looking at the page",
              },
              page,
              picture,
              native: true,
            }}
          />
        </div>,
      )}
      {card(
        "On the phone · the Aether app on the Mac is closed",
        <BrowserBody
          preview={{ state: { ...closed, mode: "desktop", app: false } }}
        />,
      )}
      {card(
        "Browser sheet · typing into a password field",
        <BrowserBody
          preview={{
            state: { ...open, blocked: "", notice: "" },
            page: { ...page, actions: [] },
            picture,
            focus: { label: "Password", secret: true, send: "Sign in" },
          }}
        />,
      )}
      {card(
        "Settings › Websites · on, two sites",
        <WebsitesPane
          enabled
          sites={sites}
          showWindow={false}
          onShowWindowChange={() => {}}
          onEnabledChange={() => {}}
          onSitesChange={async () => true}
        />,
      )}
      {card(
        "Settings › Websites · the browser lives in the Aether app on the Mac",
        <WebsitesPane
          enabled
          sites={sites}
          showWindow={false}
          desktop
          onShowWindowChange={() => {}}
          onEnabledChange={() => {}}
          onSitesChange={async () => true}
        />,
      )}
      {card(
        "Settings › Websites · off, no sites",
        <WebsitesPane
          enabled={false}
          sites={[]}
          showWindow={false}
          onShowWindowChange={() => {}}
          onEnabledChange={() => {}}
          onSitesChange={async () => true}
        />,
      )}
    </section>
  );
}
