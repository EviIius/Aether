import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MoreHorizontal } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";

type Site = components["schemas"]["LibrarySite"];
type Collection = components["schemas"]["LibraryCollectionInfo"];

const REFRESH: Record<string, string> = {
  never: "Only when I ask",
  "1": "Every day",
  "7": "Every week",
  "30": "Every month",
};

/** How a site or feed is doing, in a few words. */
export function siteStatus(site: Site): string {
  const pages = `${site.pages} ${site.kind === "feed" ? (site.pages === 1 ? "item" : "items") : site.pages === 1 ? "page" : "pages"}`;
  if (site.status === "queued") return "Waiting to read";
  if (site.status === "reading") return `Reading… ${pages} so far`;
  if (site.status === "failed") return site.detail || "Couldn't read it";
  const when = site.last_read_at
    ? new Date(site.last_read_at).toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
      })
    : "";
  return when ? `${pages} · read ${when}` : pages;
}

/** Settings › Library: sites read into the Library, and feeds whose items land there. */
export function LibrarySites({ collections }: { collections: Collection[] }) {
  const query = useQueryClient();
  const sites = useQuery({
    queryKey: ["library", "sites"],
    queryFn: () => api<Site[]>("/library/sites"),
    // While something is being read, show its progress.
    refetchInterval: (state) =>
      state.state.data?.some(
        (s) => s.status === "reading" || s.status === "queued",
      )
        ? 2000
        : false,
  });
  const [adding, setAdding] = useState(false);
  const [removing, setRemoving] = useState<Site | null>(null);
  const [kind, setKind] = useState<"site" | "feed">("site");
  const [url, setUrl] = useState("");
  const [collection, setCollection] = useState("unfiled");
  const [pages, setPages] = useState("50");
  const [refresh, setRefresh] = useState("7");
  const [busy, setBusy] = useState(false);
  const names = new Map(collections.map((c) => [c.id, c.name]));
  const refetch = () => void query.invalidateQueries({ queryKey: ["library"] });
  const run = async (work: () => Promise<unknown>, done: string) => {
    setBusy(true);
    try {
      await work();
      toast.success(done);
      refetch();
      return true;
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "That didn't work");
      return false;
    } finally {
      setBusy(false);
    }
  };
  const add = async () => {
    const ok = await run(
      () =>
        api("/library/sites", {
          kind,
          url: url.trim(),
          collection_id: collection === "unfiled" ? null : collection,
          max_pages: Number(pages),
          refresh_days: refresh === "never" ? null : Number(refresh),
        }),
      kind === "site" ? "Reading the site" : "Reading the feed",
    );
    if (ok) {
      setAdding(false);
      setUrl("");
    }
  };
  if (sites.isError) return null;
  const list = sites.data ?? [];
  return (
    <section aria-label="Sites and feeds" className="space-y-2">
      <div className="flex flex-wrap items-center gap-3">
        <h3 className="font-medium">Sites and feeds</h3>
        <Button variant="outline" onClick={() => setAdding(true)}>
          Add a site or feed
        </Button>
      </div>
      <p className="text-sm text-fg-2">
        Aether reads a site's pages on the same host, as its robots.txt allows,
        or a feed's new items, into the Library, and reads them again on
        schedule.
      </p>
      {list.map((site) => (
        <div key={site.id} className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <p className="break-words">
              {site.title || new URL(site.url).hostname}
            </p>
            <p
              className={
                "text-xs break-words " +
                (site.status === "failed" ? "text-danger" : "text-fg-3")
              }
            >
              {site.kind === "feed" ? "Feed" : "Site"} · {siteStatus(site)} ·{" "}
              {site.collection_id
                ? (names.get(site.collection_id) ?? "A collection")
                : "Unfiled"}
            </p>
          </div>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Actions for ${site.title || site.url}`}
              >
                <MoreHorizontal />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent>
              <DropdownMenuItem
                className="min-h-11"
                disabled={site.status === "reading" || busy}
                onSelect={() =>
                  void run(
                    () => api(`/library/sites/${site.id}/read`, {}),
                    "Reading it again",
                  )
                }
              >
                Read again now
              </DropdownMenuItem>
              <DropdownMenuItem
                className="min-h-11 text-danger"
                onSelect={() => setRemoving(site)}
              >
                Remove
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      ))}
      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent inert={!adding}>
          <DialogTitle>Add a site or feed</DialogTitle>
          <DialogDescription>
            Pages are read one at a time, never off the site's own host, and
            saved into the Library so Aether can search them.
          </DialogDescription>
          <div className="flex gap-2" role="group" aria-label="What to add">
            {(["site", "feed"] as const).map((value) => (
              <Button
                key={value}
                type="button"
                variant={kind === value ? "default" : "outline"}
                aria-pressed={kind === value}
                onClick={() => setKind(value)}
              >
                {value === "site" ? "A site" : "A feed (RSS or Atom)"}
              </Button>
            ))}
          </div>
          <label className="block space-y-2 text-sm">
            <span className="block">
              {kind === "site" ? "Page to start from" : "Feed address"}
            </span>
            <Input
              type="url"
              inputMode="url"
              placeholder="https://"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
            />
          </label>
          <div className="grid gap-3 sm:grid-cols-3">
            <Select value={collection} onValueChange={setCollection}>
              <SelectTrigger
                className="min-h-11 w-full"
                aria-label="Collection"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="unfiled">Unfiled</SelectItem>
                {collections.map((c) => (
                  <SelectItem key={c.id} value={c.id}>
                    {c.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={pages} onValueChange={setPages}>
              <SelectTrigger
                className="min-h-11 w-full"
                aria-label={kind === "site" ? "Most pages" : "Most items"}
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {["25", "50", "100", "200"].map((n) => (
                  <SelectItem key={n} value={n}>
                    {`Up to ${n} ${kind === "site" ? "pages" : "items"}`}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={refresh} onValueChange={setRefresh}>
              <SelectTrigger
                className="min-h-11 w-full"
                aria-label="Read again"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(REFRESH).map(([value, label]) => (
                  <SelectItem key={value} value={value}>
                    {label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setAdding(false)}>
              Cancel
            </Button>
            <Button
              disabled={busy || !/^https:\/\/\S+\.\S+/.test(url.trim())}
              onClick={() => void add()}
            >
              {kind === "site" ? "Read this site" : "Follow this feed"}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
      <Dialog
        open={!!removing}
        onOpenChange={(open) => {
          if (!open) setRemoving(null);
        }}
      >
        <DialogContent inert={!removing}>
          <DialogTitle>
            Remove {removing?.title || removing?.url || "this"}?
          </DialogTitle>
          <DialogDescription>
            Aether stops reading it, and its {removing?.pages ?? 0}{" "}
            {removing?.kind === "feed" ? "items" : "pages"} leave your Library.
          </DialogDescription>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setRemoving(null)}>
              Cancel
            </Button>
            <Button
              variant="destructive"
              disabled={busy}
              onClick={() =>
                removing &&
                void run(
                  () =>
                    api(`/library/sites/${removing.id}`, undefined, "DELETE"),
                  "Removed",
                ).then((ok) => ok && setRemoving(null))
              }
            >
              Remove
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </section>
  );
}
