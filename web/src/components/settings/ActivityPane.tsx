import { useInfiniteQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  BookOpen,
  Brain,
  Calculator,
  ClipboardPen,
  Clock,
  CloudSun,
  Eye,
  FileAudio,
  FileText,
  Globe,
  Keyboard,
  ListMusic,
  MousePointerClick,
  OctagonAlert,
  PanelsTopLeft,
  TextSearch,
  Newspaper,
  Wrench,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { api, type ActivityItem, type ActivityPage } from "@/lib/api";
import { host } from "@/lib/work";
import { Loading } from "@/components/ui/loading";

const ICONS: Record<string, typeof Globe> = {
  web_search: Globe,
  read_page: FileText,
  calculate: Calculator,
  current_time: Clock,
  library_search: BookOpen,
  list_recordings: ListMusic,
  search_transcripts: TextSearch,
  read_transcript: FileAudio,
  remember: Brain,
  weather: CloudSun,
  news: Newspaper,
  form_fields: ClipboardPen,
  fill_form: ClipboardPen,
  open_page: PanelsTopLeft,
  page_fields: ClipboardPen,
  look_at_page: Eye,
  scroll_page: Eye,
  fill_page: ClipboardPen,
  type_into_page: Keyboard,
  press: MousePointerClick,
  tap: MousePointerClick,
};

const STATUS: Record<ActivityItem["status"], string> = {
  done: "Done",
  failed: "Failed",
  refused: "Refused",
  skipped: "Skipped",
};

export function activityLine(item: ActivityItem) {
  switch (item.tool) {
    case "web_search":
      return `Searched “${item.summary}”`;
    case "read_page":
      return `Read ${host(item.summary)}`;
    case "calculate":
      return `Calculated ${item.summary}`;
    case "current_time":
      return "Checked the date and time";
    case "library_search":
      return `Searched your Library for “${item.summary}”`;
    case "list_recordings":
      return item.summary
        ? `Listed recordings matching “${item.summary}”`
        : "Listed recordings";
    case "search_transcripts":
      return `Searched transcripts for “${item.summary}”`;
    case "read_transcript":
      return item.summary
        ? `Read the transcript of “${item.summary}”`
        : "Tried to read a transcript";
    case "form_fields":
      return item.status === "done"
        ? `Read the fields of ${item.summary}`
        : `Couldn't read the fields of ${item.summary}`;
    case "fill_form":
      return item.status === "done"
        ? `Drafted values for ${item.summary}`
        : `Couldn't draft values for ${item.summary}`;
    case "open_page":
      return item.status === "done"
        ? `Opened ${item.summary} in Aether's browser`
        : `Couldn't open a page: ${item.summary}`;
    case "page_fields":
      return item.status === "done"
        ? `Read the fields of ${item.summary}`
        : `Couldn't read the page: ${item.summary}`;
    case "look_at_page":
      return item.status === "done"
        ? `Looked at ${item.summary}`
        : `Couldn't see the page: ${item.summary}`;
    case "scroll_page":
      return item.status === "done"
        ? `Scrolled through ${item.summary}`
        : `Couldn't scroll the page: ${item.summary}`;
    case "fill_page":
      return item.status === "done"
        ? `Drafted values for ${item.summary}`
        : `Couldn't draft values: ${item.summary}`;
    case "type_into_page":
      return item.status === "done"
        ? `Typed your values into ${item.summary}`
        : `Couldn't type everything into ${item.summary}`;
    case "press":
    case "tap":
      return item.status === "done"
        ? `You pressed “${item.summary}”`
        : item.status === "refused"
          ? `Didn't press “${item.summary}”`
          : `Couldn't press “${item.summary}”`;
    case "weather":
      return item.status === "done"
        ? `Checked the weather in ${item.summary}`
        : `Couldn't get the weather for ${item.summary}`;
    case "news":
      return item.status === "done"
        ? `Read the news on ${item.summary}`
        : `Couldn't look up the news on ${item.summary}`;
    case "remember":
      return item.status === "done"
        ? `Suggested remembering “${item.summary}”`
        : `Couldn't suggest “${item.summary}”`;
    default:
      return `Invalid tool call: ${item.summary}`;
  }
}

function when(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString(undefined, {
        month: "short",
        day: "numeric",
        hour: "numeric",
        minute: "2-digit",
      });
}

export function ActivityList({
  items,
  onOpen,
}: {
  items: ActivityItem[];
  onOpen?: () => void;
}) {
  return (
    <ol className="divide-y divide-line" aria-label="Tool calls">
      {items.map((item) => {
        const Icon =
          ICONS[item.tool] ?? (item.tool === "invalid" ? OctagonAlert : Wrench);
        return (
          <li
            key={item.id}
            data-slot="activity-item"
            data-status={item.status}
            className="flex min-h-11 items-start gap-3 py-2 text-sm"
          >
            <Icon className="mt-0.5 size-4 shrink-0 text-fg-3" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="break-words">{activityLine(item)}</p>
              <p className="text-xs text-fg-3">
                {when(item.created_at)}
                {" · "}
                {STATUS[item.status]}
                {item.detail &&
                (item.status !== "done" ||
                  item.tool === "press" ||
                  item.tool === "tap")
                  ? ` · ${item.detail}`
                  : ""}
                {item.ms != null ? ` · ${(item.ms / 1000).toFixed(1)} s` : ""}
                {item.client ? ` · via ${item.client}` : ""}
                {item.chat_id && (
                  <>
                    {" · "}
                    <Link
                      to={"/c/" + item.chat_id}
                      onClick={onOpen}
                      className="underline underline-offset-2"
                    >
                      {item.chat_title || "Open chat"}
                    </Link>
                  </>
                )}
              </p>
            </div>
          </li>
        );
      })}
    </ol>
  );
}

export function ActivityPane({ onOpen }: { onOpen?: () => void }) {
  const query = useInfiniteQuery({
    queryKey: ["activity"],
    queryFn: ({ pageParam }) =>
      api<ActivityPage>(
        "/activity" +
          (pageParam ? "?before=" + encodeURIComponent(pageParam) : ""),
      ),
    initialPageParam: "",
    getNextPageParam: (page) => page.next ?? undefined,
  });
  const items = query.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <div className="space-y-4">
      <p className="text-sm text-fg-2">
        What the model searched, read and calculated, and which transcripts
        connected apps like Claude read. It stays on this Mac; deleting a chat
        deletes that chat's activity.
      </p>
      {query.isPending ? (
        <Loading label="Loading activity…" rows={4} height="h-11" />
      ) : query.isError ? (
        <p role="alert" className="text-sm text-fg-2">
          Couldn't load activity.{" "}
          <Button
            variant="link"
            className="px-0"
            onClick={() => void query.refetch()}
          >
            Try again
          </Button>
        </p>
      ) : items.length ? (
        <>
          <ActivityList items={items} onOpen={onOpen} />
          {query.hasNextPage && (
            <Button
              variant="outline"
              className="min-h-11"
              disabled={query.isFetchingNextPage}
              onClick={() => void query.fetchNextPage()}
            >
              {query.isFetchingNextPage ? "Loading…" : "Show older"}
            </Button>
          )}
        </>
      ) : (
        <p className="rounded-lg border border-line p-4 text-sm text-fg-2">
          Nothing yet. When a model searches the web, reads a page or calculates
          something, or a connected app reads a transcript, it shows up here.
        </p>
      )}
    </div>
  );
}
