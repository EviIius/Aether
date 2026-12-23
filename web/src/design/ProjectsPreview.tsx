import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { ChatList } from "@/components/app/ChatList";
import { ChatMenu } from "@/components/app/ChatMenu";
import ProjectSheets from "@/components/projects/ProjectSheets";
import { ProjectPage } from "@/components/projects/ProjectPage";
import { ProjectsGroup } from "@/components/projects/ProjectsGroup";
import { BackupPane } from "@/components/settings/BackupPane";
import { Button } from "@/components/ui/button";
import { Composer } from "@/components/chat/Composer";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import type { Chat } from "@/lib/api";
import type { Folder, Project, ProjectFile } from "@/lib/projects";
import {
  closeProject,
  openProject,
  useProjectUploads,
  type ProjectOpening,
} from "@/stores/projects";
import { useUI } from "@/stores/ui";
import { fixtureModels } from "./ProductionFixtures";

/* Projects in every state (SPEC §F22): in the side menu, on their own page and in their
   sheets, with an invented garden co-op. The backups in Settings are here too. */

const at = (daysAgo: number, hour: number) => {
  const day = new Date();
  day.setDate(day.getDate() - daysAgo);
  day.setHours(hour, 12, 0, 0);
  return day.toISOString();
};
const folder: Folder = {
  id: "fake-project",
  name: "Garden co-op",
  count: 4,
  files: 3,
  position: 0,
  icon: "garden",
  color: "green",
  instructions:
    "We're nine volunteers with 24 raised beds in Denver, zone 6a.\nKeep answers short. Give amounts in cups and gallons, and say which bed you mean.",
  created_at: at(20, 9),
  updated_at: at(0, 8),
};
const others: Folder[] = [
  { name: "Kitchen remodel", icon: "tools", color: "orange" } as const,
  { name: "Trip to Lisbon", icon: "plane", color: "blue" } as const,
  { name: "Spanish lessons", icon: "school", color: "purple" } as const,
  { name: "Book club", icon: "book", color: "yellow" } as const,
  { name: "Old folder", icon: undefined, color: undefined } as const,
  { name: "Podcast ideas", icon: "music", color: "pink" } as const,
].map((one, index) => ({
  ...folder,
  ...one,
  id: `fake-${index}`,
  count: index,
  files: 0,
  instructions: "",
}));
const chat = (id: string, title: string, snippet: string, when: string) =>
  ({
    id,
    title,
    snippet,
    title_source: "user",
    folder_id: folder.id,
    folder_name: folder.name,
    created_at: when,
    updated_at: when,
    pinned: false,
    params: {},
    web_enabled: false,
    library_enabled: false,
  }) satisfies Chat;
const chats = [
  chat(
    "fake-chat-1",
    "Planting plan for April",
    "Beds 3 and 7 get the brassicas. Start the broccoli indoors by March 2, and…",
    at(0, 8),
  ),
  chat(
    "fake-chat-2",
    "Drip lines for the north beds",
    "Half-inch main line, then quarter-inch drippers every 12 inches. You need…",
    at(1, 18),
  ),
  chat(
    "fake-chat-3",
    "Invented lantern chat",
    "Six solar lanterns cover the path from the gate to the shed.",
    at(4, 12),
  ),
  chat(
    "fake-chat-4",
    "Letter to the city about the water bill",
    "Dear Water Services, our co-op was billed twice in October…",
    at(40, 12),
  ),
];
const file = (
  id: string,
  filename: string,
  more: Partial<ProjectFile>,
): ProjectFile => ({
  id,
  filename,
  mime_type: "text/plain",
  bytes: 48_000,
  tokens: 900,
  status: "ready",
  along: true,
  shared: false,
  created_at: at(9, 9),
  ...more,
});
const documents = [
  file("fake-file-1", "Bed map and names.xlsx", { tokens: 640 }),
  file("fake-file-2", "Watering rota.docx", { tokens: 1300 }),
  file("fake-file-3", "Soil and compost handbook.pdf", {
    pages: 184,
    tokens: 91_000,
    along: false,
    shared: true,
  }),
];
const project: Project = {
  ...folder,
  documents,
  tokens: 2100,
  looked_up: true,
};
const fresh: Project = {
  ...folder,
  count: 0,
  files: 0,
  instructions: "",
  documents: [],
  tokens: 0,
  looked_up: true,
};
const reading: Project = {
  ...project,
  looked_up: false,
  documents: [
    documents[0]!,
    documents[2]!,
    file("fake-file-4", "Seed catalogue.pdf", { status: "reading", tokens: 0 }),
    file("fake-file-5", "Scan of the lease.pdf", {
      status: "failed",
      tokens: 0,
      problem:
        "This PDF has no selectable text, and no text could be recognized in it.",
    }),
  ],
};
const library = {
  available: true,
  embedding: null,
  requires_local: true,
  documents: [
    ...documents
      .slice(2)
      .map((one) => ({ ...one, status: "ready", updated_at: at(9, 9) })),
    ...[
      "Pruning calendar.pdf",
      "Grant application.docx",
      "Seed prices.csv",
      "Tool shed inventory.xlsx",
      "Pest guide.pdf",
      "Notes from the spring meeting.md",
      "Volunteer handbook.pdf",
    ].map((filename, index) => ({
      id: `fake-library-${index}`,
      filename,
      status: "ready",
      updated_at: at(index * 3, 10),
    })),
  ],
};

type Shown = {
  side?: Partial<React.ComponentProps<typeof ProjectsGroup>>;
  page?: Project | "loading" | "gone";
  chats?: Chat[];
  sheet?: ProjectOpening;
  uploads?: boolean;
};
const STATES: Record<string, Shown> = {
  Projects: { side: { projects: [folder, ...others] } },
  "Chats of a project": { side: { fixture: chats } },
  "Empty project": { side: { fixture: [] } },
  "Loading chats": { side: { fixture: "loading" } },
  "Chat error": { side: { fixture: "error" } },
  "No projects": { side: { projects: [] } },
  "Loading projects": { side: { loading: true } },
  "Projects error": { side: { failed: true } },
  "Project menu": { side: {} },
  "Search result": {},
  "Move menu": {},
  "Project page": { page: project, chats },
  "New project page": { page: fresh, chats: [] },
  "Files coming in": { page: reading, chats, uploads: true },
  "Page loading": { page: "loading" },
  "Project gone": { page: "gone" },
  "New project": { sheet: { kind: "new" } },
  "New project for a chat": { sheet: { kind: "new", chat: chats[2] } },
  "Name and icon": { sheet: { kind: "look", project: folder } },
  Instructions: { sheet: { kind: "instructions", id: folder.id } },
  "Files sheet": { sheet: { kind: "files", id: folder.id } },
  "Paste text": { sheet: { kind: "files", id: folder.id, view: "text" } },
  "From the Library": {
    sheet: { kind: "files", id: folder.id, view: "library" },
  },
};
const BACKUPS = [
  "Backup ready",
  "No backup",
  "Backup warning",
  "Backup loading",
  "Backup error",
  "Backing up",
];
export const projectStates = [...Object.keys(STATES), ...BACKUPS];

function client(state: Shown) {
  const query = new QueryClient({
    defaultOptions: { queries: { retry: false, staleTime: Infinity } },
  });
  query.setQueryData(["bootstrap"], {
    attachment_extensions: { document: [".pdf", ".docx"], text: [".md"] },
  });
  query.setQueryData(["library", "project"], library);
  query.setQueryData(["docs"], []);
  if (state.page !== "loading" && state.page !== "gone")
    query.setQueryData(["project", folder.id], state.page ?? project);
  if (state.chats)
    query.setQueryData(["folder-chats", folder.id], {
      pages: [{ items: state.chats, next_cursor: null }],
      pageParams: [""],
    });
  return query;
}

export function ProjectsPreview() {
  const [name, setName] = useState("Projects");
  return (
    <main className="p-4 sm:p-8">
      <h1 className="mb-4 font-serif text-2xl">Projects · synthetic preview</h1>
      <div className="mb-4 flex flex-wrap gap-2">
        {projectStates.map((one) => (
          <Button
            key={one}
            variant={one === name ? "default" : "outline"}
            onClick={() => setName(one)}
          >
            {one}
          </Button>
        ))}
      </div>
      <Themes />
      <State key={name} name={name} onDone={() => setName("Projects")} />
    </main>
  );
}

function Themes() {
  const ui = useUI();
  return (
    <div className="mb-6 flex gap-2">
      {["light", "dark"].map((theme) => (
        <Button
          key={theme}
          variant="outline"
          onClick={() => ui.set({ theme: theme as "light" | "dark" })}
        >
          {theme}
        </Button>
      ))}
    </div>
  );
}

function State({ name, onDone }: { name: string; onDone: () => void }) {
  const state = STATES[name];
  const [query] = useState(() => client(state ?? {}));
  const phone = useMediaQuery("(max-width: 639px)");
  const ui = useUI();
  const sheet = state?.sheet;
  useEffect(() => {
    if (sheet) openProject(sheet);
    return closeProject;
  }, [sheet]);
  // Its page asks again while a file is being read: the invented project answers for itself.
  const page = state?.page;
  useEffect(() => {
    if (!page || typeof page === "string") return;
    const real = window.fetch;
    window.fetch = (input, init) =>
      String(input).endsWith(`/folders/${folder.id}`)
        ? Promise.resolve(Response.json(page))
        : real(input, init);
    return () => {
      window.fetch = real;
    };
  }, [page]);
  const uploads = state?.uploads;
  useEffect(() => {
    if (!uploads) return;
    useProjectUploads.setState({
      uploads: [
        {
          key: "fake-1",
          project: folder.id,
          name: "Photos of the beds.pptx",
          percent: 62,
        },
        {
          key: "fake-2",
          project: folder.id,
          name: "Plot plan.dwg",
          percent: 100,
          problem:
            "Choose a PDF, Word, Excel or PowerPoint file, or a text file.",
        },
      ],
    });
    return () => useProjectUploads.setState({ uploads: [] });
  }, [uploads]);
  const menu = (chat: Chat) => (
    <ChatMenu
      chat={chat}
      ui={ui}
      mutate={async () => true}
      setAction={() => {}}
      projects={[folder, ...others]}
    />
  );
  if (!state)
    return (
      <QueryClientProvider client={query}>
        <Box>
          <Backups state={name} />
        </Box>
      </QueryClientProvider>
    );
  return (
    <QueryClientProvider client={query}>
      {state.page ? (
        <div
          data-slot="organization-fixture"
          className="flex h-[720px] overflow-hidden rounded-xl border border-line bg-bg"
        >
          <ProjectPage
            id={folder.id}
            docked={phone}
            menu={menu}
            onHome={onDone}
            activeChats={["fake-chat-2"]}
            composer={
              <Composer
                model={fixtureModels[0]}
                placeholder={`New chat in ${folder.name}…`}
                onSend={() => {}}
              />
            }
          />
        </div>
      ) : (
        <Box>
          {name === "Search result" || name === "Move menu" ? (
            <ChatList
              chats={[chats[2]!]}
              search={name === "Search result" ? "lantern" : ""}
              menu={menu}
              onOpen={() => {}}
              hasNext={false}
              onNext={() => {}}
            />
          ) : (
            <ProjectsGroup
              projects={[folder]}
              retry={() => {}}
              menu={menu}
              onOpen={() => {}}
              over={false}
              fixture={chats}
              {...state.side}
            />
          )}
        </Box>
      )}
      <ProjectSheets />
    </QueryClientProvider>
  );
}

function Box({ children }: { children: React.ReactNode }) {
  return (
    <div
      data-slot="organization-fixture"
      className="side h-auto max-w-xs rounded-xl border border-line py-2"
    >
      {children}
    </div>
  );
}

function Backups({ state }: { state: string }) {
  return (
    <BackupPane
      fixture={
        state === "Backup loading"
          ? "loading"
          : state === "Backup error"
            ? "error"
            : state === "Backing up"
              ? "busy"
              : state === "No backup"
                ? { last_at: null, count: 0, bytes: 0 }
                : {
                    last_at: "2026-10-05T03:30:00",
                    count: 7,
                    bytes: 43000000,
                    warning:
                      state === "Backup warning"
                        ? "Backup skipped: not enough free disk space. Free space and try again."
                        : null,
                  }
      }
    />
  );
}
