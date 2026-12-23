import { useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { SheetHead } from "@/components/app/SheetHead";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import type { Message, Source, WebRead } from "@/lib/api";
import { focusBack } from "@/lib/focus-back";
import { clock } from "@/lib/meetings";
import { own, sourceTitle } from "@/lib/source-name";
import { host } from "@/lib/work";
import { SaveToLibrary } from "./SaveToLibrary";
import { SourceIcons } from "./SourceIcon";
import {
  LeaveSources,
  RecordingLink,
  SourceSite,
  sourcePages,
} from "./SourceCards";

function SourceEntry({
  source,
  message,
}: {
  source: Source;
  message: Message;
}) {
  return (
    <section className="source-entry">
      <div className="source-entry-head">
        {source.kind === "recording" && source.url ? (
          <RecordingLink source={source}>
            <SourceSite source={source} />
            <h4>{sourceTitle(source)}</h4>
          </RecordingLink>
        ) : source.url ? (
          <a href={source.url} target="_blank" rel="noopener noreferrer">
            <SourceSite source={source} />
            <h4>{sourceTitle(source)}</h4>
          </a>
        ) : (
          <div>
            <SourceSite source={source} />
            <h4>{source.title}</h4>
            <p className="source-gone">
              {source.kind === "recording"
                ? "The recording was deleted"
                : "Original file removed; saved passages retained"}
            </p>
          </div>
        )}
        {!own(source) && source.url && (
          <SaveToLibrary
            messageId={message.id}
            source={source.n}
            label={`Save source ${source.n} to Library`}
          />
        )}
      </div>
      <Collapsible>
        <CollapsibleTrigger className="source-saw">
          What the model saw
          <ChevronDown aria-hidden />
        </CollapsibleTrigger>
        <CollapsibleContent>
          {source.passages.map((passage) => (
            <div key={passage.ord} className="source-saw-passage">
              {(passage.heading ||
                passage.page_start != null ||
                passage.start != null) && (
                <h5>
                  {[
                    passage.heading,
                    sourcePages(passage),
                    passage.start != null ? clock(passage.start) : "",
                  ]
                    .filter(Boolean)
                    .join(" · ")}
                </h5>
              )}
              <pre className="source-passage">{passage.text}</pre>
            </div>
          ))}
        </CollapsibleContent>
      </Collapsible>
    </section>
  );
}

function Group({
  title,
  children,
}: {
  title?: string;
  children: React.ReactNode;
}) {
  return (
    <div className="source-group">
      {title && <h3>{title}</h3>}
      <div>{children}</div>
    </div>
  );
}

function SourceList({
  message,
  sources,
  reads,
}: {
  message: Message;
  sources: Source[];
  reads: WebRead[];
}) {
  const cited = sources.filter((source) => source.cited);
  const others = sources.filter((source) => !source.cited);
  const missed = reads.filter(
    (read) => !sources.some((source) => source.url === read.url),
  );
  const queries = message.library?.queries ?? message.web?.queries ?? [];
  const { timings, providers, plan_fallback } = message.web ?? {};
  const how = [
    message.library
      ? "In your Library, on this Mac"
      : providers?.length
        ? `With ${providers.join(", ")}`
        : "",
    ...(["plan", "search", "fetch", "read"] as const).flatMap((key) =>
      timings?.[key]
        ? [
            `${key === "fetch" ? "read" : key} ${(timings[key] / 1000).toFixed(1)} s`,
          ]
        : [],
    ),
    plan_fallback ? "planner fallback used" : "",
  ].filter(Boolean);
  return (
    <div className="source-list">
      {cited.length > 0 && (
        <Group title={others.length ? "In the answer" : undefined}>
          {cited.map((source) => (
            <SourceEntry key={source.n} source={source} message={message} />
          ))}
        </Group>
      )}
      {others.length > 0 && (
        <Group title={cited.length ? "Also read" : undefined}>
          {others.map((source) => (
            <SourceEntry key={source.n} source={source} message={message} />
          ))}
        </Group>
      )}
      {missed.length > 0 && (
        <Group
          title={
            missed.every((read) => read.status === "failed")
              ? "Couldn’t be read"
              : "Looked at, not used"
          }
        >
          {missed.map((read) => (
            <p key={read.url} className="source-missed">
              <span>{read.title || host(read.url)}</span>
              <small>
                {[
                  read.title ? host(read.url) : "",
                  read.status === "failed"
                    ? read.reason || "Couldn’t read it"
                    : "",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </small>
            </p>
          ))}
        </Group>
      )}
      {(queries.length > 0 || how.length > 0) && (
        <div className="source-how">
          {queries.length > 0 && (
            <p>Searched for {queries.map((q) => `“${q}”`).join(", ")}</p>
          )}
          {how.length > 0 && <p>{how.join(" · ")}</p>}
        </div>
      )}
    </div>
  );
}

/** "7 sources" under an answer, and what opens from it: every page or file it drew on, with
 * the passages the model was given. */
export function SourcesSheet({
  message,
  sources,
  reads,
}: {
  message: Message;
  sources: Source[];
  reads: WebRead[];
}) {
  const [open, setOpen] = useState(false);
  const [wanted, setWanted] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const phone = useMediaQuery("(max-width: 639px)");
  const list = (
    <LeaveSources.Provider value={() => setOpen(false)}>
      <SourceList message={message} sources={sources} reads={reads} />
    </LeaveSources.Provider>
  );
  const about = "The exact passages supplied for this answer.";
  // The ones the answer cites come first.
  const ordered = [...sources].sort(
    (a, b) => Number(!!b.cited) - Number(!!a.cited),
  );
  return (
    <>
      <button
        ref={button}
        type="button"
        data-slot="sources-trigger"
        className="sources-button"
        aria-haspopup="dialog"
        aria-expanded={open}
        onClick={() => {
          setWanted(true);
          setOpen(true);
        }}
      >
        <SourceIcons sources={ordered} />
        {sources.length} {sources.length === 1 ? "source" : "sources"}
      </button>
      {wanted &&
        (phone ? (
          <Drawer open={open} onOpenChange={setOpen}>
            <DrawerContent
              className="drawer-sheet sources-sheet"
              onCloseAutoFocus={focusBack(button)}
            >
              <SheetHead
                onClose={() => setOpen(false)}
                closeLabel="Close sources"
              >
                <DrawerTitle>Sources</DrawerTitle>
                <DrawerDescription className="sr-only">
                  {about}
                </DrawerDescription>
              </SheetHead>
              <div className="sources-sheet-body">{list}</div>
            </DrawerContent>
          </Drawer>
        ) : (
          <Sheet open={open} onOpenChange={setOpen}>
            <SheetContent
              className="sources-panel w-full overflow-y-auto sm:max-w-md"
              onCloseAutoFocus={focusBack(button)}
            >
              <div className="sources-panel-head">
                <SheetTitle>Sources</SheetTitle>
                <SheetDescription className="sr-only">{about}</SheetDescription>
              </div>
              {list}
            </SheetContent>
          </Sheet>
        ))}
    </>
  );
}
