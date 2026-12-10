import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Globe,
  Link2,
  Lock,
  RotateCw,
  ShieldAlert,
  X,
} from "lucide-react";
import { toast } from "sonner";
import { IconButton } from "@/components/app/IconButton";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
} from "@/components/ui/sheet";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerHeader,
  DrawerTitle,
} from "@/components/ui/drawer";
import { Loading } from "@/components/ui/loading";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import {
  api,
  type BrowserState,
  type PageAction,
  type PageView,
} from "@/lib/api";
import { useUI } from "@/stores/ui";

/** Aether's browser as the app knows it; kept fresh by the sheet's event stream. */
export function useBrowserState(enabled = true) {
  return useQuery({
    queryKey: ["browser-state"],
    queryFn: () => api<BrowserState>("/browser/state"),
    staleTime: 60_000,
    enabled,
  });
}

function where(url: string) {
  try {
    const { hostname, pathname } = new URL(url);
    return hostname + (pathname === "/" ? "" : pathname);
  } catch {
    return url;
  }
}

/** The sheet where Jake follows and moves through a site from anywhere: a picture of the
 * page, Back and Reload, and the page's own buttons and links. Aether presses only the one
 * he taps, and never one that finishes something (the server refuses those too). */
export default function BrowserSheet() {
  const open = useUI((ui) => ui.browser);
  const set = useUI((ui) => ui.set);
  const phone = useMediaQuery("(max-width: 639px)");
  const close = () => set({ browser: false });
  const title = "Aether's browser";
  const description =
    "A separate browser on your Mac. It goes only to sites on your list, and you press every button.";
  return phone ? (
    <Drawer open={open} onOpenChange={(value) => set({ browser: value })}>
      <DrawerContent className="max-h-[92dvh] overflow-hidden">
        <DrawerHeader className="relative px-14">
          <IconButton
            label="Close the browser view"
            className="absolute top-2 right-3"
            onClick={close}
          >
            <X />
          </IconButton>
          <DrawerTitle>{title}</DrawerTitle>
          <DrawerDescription>{description}</DrawerDescription>
        </DrawerHeader>
        <div className="min-h-0 flex-1 overflow-y-auto">
          {open && <BrowserBody />}
        </div>
      </DrawerContent>
    </Drawer>
  ) : (
    <Sheet open={open} onOpenChange={(value) => set({ browser: value })}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <div className="px-5 pt-5 pr-12">
          <SheetTitle>{title}</SheetTitle>
          <SheetDescription>{description}</SheetDescription>
        </div>
        {open && <BrowserBody />}
      </SheetContent>
    </Sheet>
  );
}

export function BrowserBody({
  preview,
}: {
  /** Only for /design: a state and page instead of asking the server. */
  preview?: { state: BrowserState; page?: PageView; picture?: string };
}) {
  const query = useQueryClient();
  const live = useBrowserState(!preview);
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (preview) return;
    const source = new EventSource("/api/browser/events");
    source.addEventListener("browser.state", (event) => {
      query.setQueryData(
        ["browser-state"],
        JSON.parse((event as MessageEvent).data) as BrowserState,
      );
      setVersion((value) => value + 1);
    });
    return () => source.close();
  }, [preview, query]);
  const state = preview?.state ?? live.data;
  const showing = !!state?.running && !!state.url;
  const page = useQuery({
    queryKey: ["browser-page", state?.url, version],
    queryFn: () => api<PageView>("/browser/page"),
    enabled: !preview && showing,
    retry: false,
  });
  const view = preview?.page ?? page.data;
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await work();
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "The browser couldn't do that.",
      );
    } finally {
      setBusy(false);
      setVersion((value) => value + 1);
      void query.invalidateQueries({ queryKey: ["browser-state"] });
    }
  };

  if (!state) return <Loading label="Checking Aether's browser…" />;
  const sites = state.sites ?? [];
  if (!state.enabled || !sites.length)
    return (
      <div className="space-y-3 p-5 text-sm text-fg-2">
        <p>
          Turn on Websites in Settings and list the sites Aether may use. You
          sign in to each one yourself, once, at the Mac.
        </p>
        <Button
          variant="outline"
          onClick={() =>
            useUI
              .getState()
              .set({ browser: false, settings: true, settingsPane: "Websites" })
          }
        >
          Open Settings › Websites
        </Button>
      </div>
    );

  const buttons = (view?.actions ?? []).filter((a) => a.kind === "button");
  const links = (view?.actions ?? []).filter((a) => a.kind === "link");
  return (
    <div className="space-y-4 p-5" data-slot="browser-body">
      {showing ? (
        <div className="space-y-2">
          <p className="browser-address" title={state.url}>
            <Lock aria-hidden className="size-3.5 shrink-0" />
            <span className="min-w-0 truncate">{where(state.url)}</span>
          </p>
          <div className="flex items-center gap-1">
            <IconButton
              label="Back"
              disabled={busy}
              onClick={() => void act(() => api("/browser/back", {}))}
            >
              <ArrowLeft />
            </IconButton>
            <IconButton
              label="Reload"
              disabled={busy}
              onClick={() => void act(() => api("/browser/reload", {}))}
            >
              <RotateCw />
            </IconButton>
            <Button
              variant="ghost"
              size="sm"
              className="ml-auto"
              disabled={busy}
              onClick={() => void act(() => api("/browser/close", {}))}
            >
              Close browser
            </Button>
          </div>
        </div>
      ) : null}
      {state.blocked && (
        <p role="status" className="browser-notice" data-tone="warning">
          <ShieldAlert aria-hidden />
          Aether stopped a page on {state.blocked}: it isn't on your list. If
          you trust it (a sign-in page, say), add it in Settings › Websites.
        </p>
      )}
      {state.notice && (
        <p role="status" className="browser-notice">
          {state.notice}
        </p>
      )}
      {showing ? (
        <>
          <figure className="browser-picture">
            <img
              src={preview?.picture ?? `/api/browser/picture?v=${version}`}
              alt={`The page as it looks now: ${view?.title || where(state.url)}`}
            />
          </figure>
          {view && (view.sensitive ?? []).length > 0 && (
            <p className="browser-notice">
              <Lock aria-hidden />
              Type these yourself at the Mac:{" "}
              {(view.sensitive ?? []).map((s) => s.label).join(", ")}.
            </p>
          )}
          {page.isError && !preview ? (
            <p className="text-sm text-fg-2">
              Couldn't read this page's buttons. It may be off your list, or
              still loading.
            </p>
          ) : !view ? (
            <Loading label="Reading the page…" rows={2} />
          ) : (
            <>
              <Actions
                title="Buttons on this page"
                actions={buttons}
                view={view}
                busy={busy}
                act={act}
              />
              <Actions
                title="Links"
                actions={links}
                view={view}
                busy={busy}
                act={act}
                icon
              />
              <p className="text-xs text-fg-3">
                To fill this page, ask in a chat (“fill this page from my W-2”).
                You review every value before it's typed.
              </p>
            </>
          )}
        </>
      ) : (
        <section className="space-y-2">
          <h3 className="font-medium">Open a site</h3>
          <div className="inset-group">
            {sites.map((site) => (
              <div key={site.host} className="inset-row">
                <div className="inset-row-text">
                  <span className="inset-row-title">{site.host}</span>
                  <span className="inset-row-hint break-all">{site.start}</span>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={busy}
                  aria-label={`Open ${site.host}`}
                  onClick={() =>
                    void act(() => api("/browser/open", { url: site.start }))
                  }
                >
                  <Globe aria-hidden />
                  Open
                </Button>
              </div>
            ))}
          </div>
          <p className="text-xs text-fg-3">
            The browser opens on the Mac. Sign in there (or over Screen
            Sharing); Aether keeps the session and never sees your password.
          </p>
        </section>
      )}
    </div>
  );
}

function Actions({
  title,
  actions,
  view,
  busy,
  act,
  icon = false,
}: {
  title: string;
  actions: PageAction[];
  view: PageView;
  busy: boolean;
  act: (work: () => Promise<unknown>) => Promise<void>;
  icon?: boolean;
}) {
  if (!actions.length) return null;
  const allowed = actions.filter((a) => !a.blocked);
  const held = actions.filter((a) => a.blocked);
  return (
    <section className="space-y-2" aria-label={title}>
      <h3 className="font-medium">{title}</h3>
      {allowed.length > 0 && (
        <div className="browser-actions">
          {allowed.slice(0, 30).map((action) => (
            <Button
              key={action.id}
              variant="outline"
              size="sm"
              disabled={busy}
              onClick={() =>
                void act(() =>
                  api("/browser/press", {
                    fingerprint: view.fingerprint,
                    action_id: action.id,
                    name: action.name,
                  }),
                )
              }
            >
              {icon && <Link2 aria-hidden />}
              {action.name}
            </Button>
          ))}
        </div>
      )}
      {held.length > 0 && (
        <ul
          className="browser-held"
          aria-label={`${title} for you to press at the Mac`}
        >
          {held.slice(0, 20).map((action) => (
            <li key={action.id}>
              <span className="font-medium">{action.name || "Unnamed"}</span>
              <span className="text-fg-3"> · {action.blocked}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
