import { createContext, useContext, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  Ellipsis,
  FileSpreadsheet,
  FileText,
  Presentation,
  Globe,
  Info,
  RefreshCw,
} from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import { SheetHead } from "@/components/app/SheetHead";
import { ProjectIcon } from "@/components/projects/ProjectIcon";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuPortal,
  DropdownMenuSeparator,
  DropdownMenuSub,
  DropdownMenuSubContent,
  DropdownMenuSubTrigger,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { api, type Message, type Model } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { modelLabel } from "@/lib/chat-presentation";
import { focusBack } from "@/lib/focus-back";
import { ChatProject } from "@/lib/projects";
import { downloadUrl, hasParts, hasTable } from "./AnswerFiles";
import { saveToLibrary, saveToProject } from "./SaveToLibrary";

/** What the model reported about an answer, as label and value. */
export function answerFacts(message: Message): [string, string][] {
  const s = message.stats;
  const facts: [string, string | null][] = [
    ["Model", message.model ? modelLabel(message.model) : null],
    ["Speed", s ? `${s.tokens_per_sec.toFixed(1)} tokens/s` : null],
    [
      "Tokens",
      s
        ? `${s.tokens_estimated ? "≈" : ""}${s.completion_tokens.toLocaleString()}`
        : null,
    ],
    [
      "First word",
      s?.ttft_ms == null ? null : `${(s.ttft_ms / 1000).toFixed(2)} s`,
    ],
    [
      "Context used",
      s?.prompt_tokens == null
        ? null
        : `${s.prompt_tokens.toLocaleString()} of ${(s.context_length ?? 0).toLocaleString()}`,
    ],
    [
      "Settings",
      s
        ? Object.entries(s.params ?? {})
            .map(([key, value]) => `${key.replace(/_/g, " ")} ${String(value)}`)
            .join(" · ") || "Model’s own"
        : null,
    ],
    ["Ranking", message.web?.ranking ?? null],
  ];
  return facts.filter((fact): fact is [string, string] => !!fact[1]);
}

type Props = {
  message: Message;
  onRegenerateWith?: (model: Model) => void;
  /** Answer again with a web search; only for an answer that went without one. */
  onSearch?: () => void;
};

/** The models an answer can be tried again with. A ref, so a model loading or being
 * renamed doesn't draw every answer again; it's read when a menu opens. */
export const OtherModels = createContext<{ current: Model[] }>({ current: [] });

/** What both layouts offer. Only asked for while one is open: a long chat has hundreds of
 * these buttons. */
function useAnswer(message: Message) {
  const models = useContext(OtherModels).current;
  const project = useContext(ChatProject);
  const query = useQueryClient();
  const library = useQuery({
    queryKey: ["library", "save"],
    queryFn: () => api<components["schemas"]["LibraryIndex"]>("/library"),
    staleTime: 30_000,
  });
  const places: ({ id: string; name: string } | null)[] = [
    null,
    ...(library.data?.collections ?? []),
  ];
  return {
    models,
    project,
    keep: () =>
      project &&
      void saveToProject(
        query,
        { message_id: message.id, source: null },
        project,
      ),
    finished:
      message.kind !== "image" &&
      !!message.content.trim() &&
      (message.status === "complete" || message.status === "stopped"),
    noLibrary: library.data?.available === false,
    places,
    facts: answerFacts(message),
    save: async (collection: { id: string; name: string } | null) => {
      const saved = await saveToLibrary(
        {
          message_id: message.id,
          source: null,
          collection_id: collection?.id ?? null,
        },
        collection ? collection.name : "your Library",
      );
      if (saved) void query.invalidateQueries({ queryKey: ["library"] });
    },
  };
}

/** Everything an answer can do beyond copy and retry: a menu on a computer, a sheet on a
 * phone. */
export function MoreActions(props: Props) {
  const phone = useMediaQuery("(max-width: 639px)");
  const [open, setOpen] = useState(false);
  // The sheet itself is made the first time it's wanted.
  const [wanted, setWanted] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  if (phone)
    return (
      <>
        <IconButton
          ref={button}
          label="More actions"
          onClick={() => {
            setWanted(true);
            setOpen(true);
          }}
        >
          <Ellipsis />
        </IconButton>
        {wanted && (
          <Drawer open={open} onOpenChange={setOpen}>
            <DrawerContent
              className="drawer-sheet"
              onCloseAutoFocus={focusBack(button)}
            >
              <SheetHead
                onClose={() => setOpen(false)}
                closeLabel="Close actions"
              >
                <DrawerTitle>This answer</DrawerTitle>
                <DrawerDescription className="sr-only">
                  Download or save it, try another model, or see how it was made
                </DrawerDescription>
              </SheetHead>
              <SheetRows {...props} close={() => setOpen(false)} />
            </DrawerContent>
          </Drawer>
        )}
      </>
    );
  return (
    <DropdownMenu open={open} onOpenChange={setOpen} modal={false}>
      <DropdownMenuTrigger asChild>
        <IconButton label="More actions">
          <Ellipsis />
        </IconButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="answer-menu">
        <MenuItems {...props} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

function SheetRows({
  message,
  onRegenerateWith,
  onSearch,
  close,
}: Props & { close: () => void }) {
  const { models, project, keep, finished, noLibrary, places, facts, save } =
    useAnswer(message);
  const then = (action: () => void) => () => {
    close();
    action();
  };
  return (
    <div className="drawer-body">
      {onSearch && (
        <div className="inset-group">
          <button type="button" className="drawer-row" onClick={then(onSearch)}>
            <Globe aria-hidden />
            <span className="drawer-row-text">
              Search the web and answer again
            </span>
          </button>
        </div>
      )}
      {finished && (
        <div className="inset-group">
          <a
            className="drawer-row"
            href={downloadUrl(message, "docx")}
            download
            onClick={close}
          >
            <FileText aria-hidden />
            <span className="drawer-row-text">Download as Word document</span>
          </a>
          {hasTable(message.content) && (
            <a
              className="drawer-row"
              href={downloadUrl(message, "xlsx")}
              download
              onClick={close}
            >
              <FileSpreadsheet aria-hidden />
              <span className="drawer-row-text">
                Download as Excel workbook
              </span>
            </a>
          )}
          {hasParts(message.content) && (
            <a
              className="drawer-row"
              href={downloadUrl(message, "pptx")}
              download
              onClick={close}
            >
              <Presentation aria-hidden />
              <span className="drawer-row-text">Download as PowerPoint</span>
            </a>
          )}
          {project && (
            <button
              type="button"
              className="drawer-row"
              disabled={noLibrary}
              onClick={then(keep)}
            >
              <ProjectIcon look={project} />
              <span className="drawer-row-text">Save to {project.name}</span>
            </button>
          )}
          {places.map((place) => (
            <button
              key={place?.id ?? "unfiled"}
              type="button"
              className="drawer-row"
              disabled={noLibrary}
              onClick={then(() => void save(place))}
            >
              <BookOpen aria-hidden />
              <span className="drawer-row-text">
                Save to {place ? place.name : "Library"}
                {noLibrary && <small>The Library isn’t available</small>}
              </span>
            </button>
          ))}
        </div>
      )}
      {onRegenerateWith && models.length > 0 && (
        <div className="inset-group" role="group" aria-label="Regenerate with">
          {models.map((model) => (
            <button
              key={model.connection_id + model.model_id}
              type="button"
              className="drawer-row"
              onClick={then(() => onRegenerateWith(model))}
            >
              <RefreshCw aria-hidden />
              <span className="drawer-row-text">
                Try again with {modelLabel(model)}
              </span>
            </button>
          ))}
        </div>
      )}
      <dl className="inset-group answer-facts">
        {facts.map(([label, value]) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </div>
  );
}

function MenuItems({ message, onRegenerateWith, onSearch }: Props) {
  const { models, project, keep, finished, noLibrary, places, facts, save } =
    useAnswer(message);
  return (
    <>
      {onSearch && (
        <DropdownMenuItem onSelect={onSearch}>
          <Globe />
          Search the web and answer again
        </DropdownMenuItem>
      )}
      {finished && (
        <>
          <DropdownMenuItem asChild>
            <a href={downloadUrl(message, "docx")} download>
              <FileText />
              Download as Word document
            </a>
          </DropdownMenuItem>
          {hasTable(message.content) && (
            <DropdownMenuItem asChild>
              <a href={downloadUrl(message, "xlsx")} download>
                <FileSpreadsheet />
                Download as Excel workbook
              </a>
            </DropdownMenuItem>
          )}
          {hasParts(message.content) && (
            <DropdownMenuItem asChild>
              <a href={downloadUrl(message, "pptx")} download>
                <Presentation />
                Download as PowerPoint
              </a>
            </DropdownMenuItem>
          )}
          {project && (
            <DropdownMenuItem disabled={noLibrary} onSelect={keep}>
              <ProjectIcon look={project} />
              Save to {project.name}
            </DropdownMenuItem>
          )}
          <DropdownMenuSub>
            <DropdownMenuSubTrigger disabled={noLibrary}>
              <BookOpen />
              Save to Library
            </DropdownMenuSubTrigger>
            <DropdownMenuPortal>
              <DropdownMenuSubContent aria-label="Save to Library">
                {places.map((place) => (
                  <DropdownMenuItem
                    key={place?.id ?? "unfiled"}
                    onSelect={() => void save(place)}
                  >
                    {place ? place.name : "Unfiled"}
                  </DropdownMenuItem>
                ))}
              </DropdownMenuSubContent>
            </DropdownMenuPortal>
          </DropdownMenuSub>
        </>
      )}
      {onRegenerateWith && models.length > 0 && (
        <DropdownMenuSub>
          <DropdownMenuSubTrigger>
            <RefreshCw />
            Try another model
          </DropdownMenuSubTrigger>
          <DropdownMenuPortal>
            <DropdownMenuSubContent>
              {models.map((model) => (
                <DropdownMenuItem
                  key={model.connection_id + model.model_id}
                  onSelect={() => onRegenerateWith(model)}
                >
                  {modelLabel(model)}
                </DropdownMenuItem>
              ))}
            </DropdownMenuSubContent>
          </DropdownMenuPortal>
        </DropdownMenuSub>
      )}
      {facts.length > 0 && (
        <>
          <DropdownMenuSeparator />
          <DropdownMenuSub>
            <DropdownMenuSubTrigger>
              <Info />
              Details
            </DropdownMenuSubTrigger>
            <DropdownMenuPortal>
              <DropdownMenuSubContent aria-label="Details">
                <dl className="answer-facts">
                  {facts.map(([label, value]) => (
                    <div key={label}>
                      <dt>{label}</dt>
                      <dd>{value}</dd>
                    </div>
                  ))}
                </dl>
              </DropdownMenuSubContent>
            </DropdownMenuPortal>
          </DropdownMenuSub>
        </>
      )}
    </>
  );
}
