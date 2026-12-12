import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ChevronRight,
  Sparkles,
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
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import {
  api,
  type BrowserFocus,
  type BrowserInput,
  type BrowserState,
  type PageAction,
  type PageView,
} from "@/lib/api";
import { useUI } from "@/stores/ui";
import {
  ConfirmPress,
  LivePage,
  TypeBar,
  type Ask,
  type Frame,
} from "./LivePage";
import { NativePage } from "./NativePage";
import { aetherApp } from "@/lib/desktop";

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

/** The sheet where Jake uses a site from anywhere: the page live, to tap, swipe and type
 * into (passwords included: passed to the page and forgotten), Back and Reload, and the
 * page's own buttons and links. A button that finishes something waits for his yes. */
export default function BrowserSheet() {
  const open = useUI((ui) => ui.browser);
  const set = useUI((ui) => ui.set);
  const phone = useMediaQuery("(max-width: 639px)");
  const close = () => set({ browser: false });
  const title = "Aether's browser";
  const description =
    "Aether's own browser, running on your Mac, for sites on your list. You tap and type; Aether asks before a button that sends, signs or pays.";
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
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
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
  layout = "sheet",
  closing = false,
}: {
  /** The panel is closing (the Mac app tucks its browser view away at once). */
  closing?: boolean;
  /** Beside the chat (a computer): the page fills the height, the button list folds. */
  layout?: "sheet" | "panel";
  /** Only for /design: a state and page instead of asking the server. */
  preview?: {
    state: BrowserState;
    page?: PageView;
    picture?: Frame;
    focus?: BrowserFocus;
    ask?: string;
    /** Show it as the Mac app does: the page is the app's own browser view. */
    native?: boolean;
  };
}) {
  const query = useQueryClient();
  const live = useBrowserState(!preview);
  const [version, setVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const [focus, setFocus] = useState<BrowserFocus | null>(
    preview?.focus ?? null,
  );
  const [ask, setAsk] = useState<Ask | null>(
    preview?.ask
      ? { name: preview.ask, how: "tap", press: async () => undefined }
      : null,
  );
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

  /** A tap or key on the page. One that would press a button that finishes something
   * comes back unpressed, by name; it's sent again with that name once Jake says yes. */
  const input = (
    path: "/browser/tap" | "/browser/key",
    body: Record<string, unknown>,
  ): Promise<void> =>
    act(async () => {
      const result = await api<BrowserInput>(path, body);
      if (result.confirm) {
        const name = result.confirm;
        setAsk({
          name,
          how: path === "/browser/tap" ? "tap" : "key",
          press: () => input(path, { ...body, confirm: name }),
        });
      }
      if (result.note) toast(result.note);
      if (result.done) setFocus(result.focus ?? null);
    });
  const typeText = (text: string) =>
    void act(async () => {
      const result = await api<BrowserInput>("/browser/type", { text });
      if (result.note) toast(result.note);
      if (result.focus) setFocus(result.focus);
    });

  if (!state) return <Loading label="Checking Aether's browser…" />;
  const sites = state.sites ?? [];
  if (!state.enabled || !sites.length)
    return (
      <div className="space-y-3 p-5 text-sm text-fg-2">
        <p>
          Turn on Websites in Settings and list the sites Aether may use. You
          sign in to each one yourself, once, at the Mac or here.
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

  const panel = layout === "panel";
  // In the Aether app on the Mac, the page is the app's own browser view, drawn natively.
  const native = panel && (preview ? !!preview.native : !!aetherApp);
  // Elsewhere (the phone, a browser tab), the browser needs the Mac app open.
  const appClosed = state.mode === "desktop" && !state.app && !aetherApp;
  const lists = view && (
    <div className="space-y-4">
      <Actions
        title="Buttons on this page"
        actions={(view.actions ?? []).filter((a) => a.kind === "button")}
        view={view}
        busy={busy}
        act={act}
        onAsk={setAsk}
      />
      <Actions
        title="Links"
        actions={(view.actions ?? []).filter((a) => a.kind === "link")}
        view={view}
        busy={busy}
        act={act}
        onAsk={setAsk}
        icon
      />
      <p className="text-xs text-fg-3">
        To fill this page, ask in a chat (“fill this page from my W-2”). You
        review every value before it's typed.
      </p>
    </div>
  );
  const buttons = (view?.actions ?? []).filter((a) => a.kind === "button");
  const links = (view?.actions ?? []).filter((a) => a.kind === "link");
  return (
    <div
      className={panel ? "browser-body" : "space-y-4 p-5"}
      data-slot="browser-body"
      data-layout={layout}
    >
      {showing ? (
        <div className="space-y-2">
          <p className="browser-address" title={state.url}>
            <Lock aria-hidden className="size-3.5 shrink-0" />
            <span className="min-w-0 truncate">{where(state.url)}</span>
          </p>
          {state.loading && (
            <div
              className="browser-loading"
              data-slot="browser-loading"
              role="progressbar"
              aria-label="Loading the page"
            />
          )}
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
      {showing && native ? (
        <>
          {/* One steady line above the page, so the page never jumps when Aether starts. */}
          <div className="browser-status" data-slot="browser-status">
            {state.agent ? (
              <p
                className="browser-agent-line"
                role="status"
                data-slot="browser-agent"
              >
                <Sparkles aria-hidden />
                <span className="truncate">Aether · {state.agent}</span>
              </p>
            ) : (
              <p className="truncate text-xs text-fg-3">
                Click, type and scroll as usual. Aether asks before a button
                that sends, signs or pays.
              </p>
            )}
          </div>
          <div className="browser-body-page">
            <NativePage
              title={view?.title || where(state.url)}
              picture={
                preview?.picture?.src ?? `/api/browser/picture?v=${version}`
              }
              working={state.agent ?? ""}
              off={closing}
            />
          </div>
        </>
      ) : showing ? (
        <>
          <TypeBar
            focus={focus}
            busy={busy}
            onType={typeText}
            onKey={(key) => void input("/browser/key", { key })}
          />
          <div className={panel ? "browser-body-page" : undefined}>
            <LivePage
              title={view?.title || where(state.url)}
              fallback={`/api/browser/picture?v=${version}`}
              preview={preview?.picture}
              fill={panel}
              working={state.agent ?? ""}
              onTap={(x, y) => void input("/browser/tap", { x, y })}
              onScroll={(x, y, dy) =>
                api<BrowserInput>("/browser/scroll", { x, y, dy })
              }
            />
          </div>
          {view && (view.sensitive ?? []).length > 0 && (
            <p className="browser-notice">
              <Lock aria-hidden />
              <span>
                Type these yourself:{" "}
                {(view.sensitive ?? []).map((s) => s.label).join(", ")}. Tap the
                field on the page, then type above. It goes straight to the
                page; Aether doesn't keep it or show it to a model.
              </span>
            </p>
          )}
          {page.isError && !preview ? (
            <p className="text-sm text-fg-2">
              Couldn't read this page's buttons. It may be off your list, or
              still loading.
            </p>
          ) : !view ? (
            <Loading label="Reading the page…" rows={2} />
          ) : panel ? (
            <Collapsible className="browser-body-list">
              <CollapsibleTrigger className="browser-body-list-trigger">
                <ChevronRight aria-hidden className="size-4" />
                Buttons and links on this page ({buttons.length + links.length})
              </CollapsibleTrigger>
              <CollapsibleContent className="browser-body-list-content">
                {lists}
              </CollapsibleContent>
            </Collapsible>
          ) : (
            lists
          )}
        </>
      ) : appClosed ? (
        <section className="space-y-2" data-slot="browser-app-closed">
          <h3 className="font-medium">Open Aether on your Mac</h3>
          <p className="text-sm text-fg-2">
            Aether's browser lives in the Aether app on your Mac, so your
            sign-ins stay in one place. Open the app there (it can stay open in
            the background, window closed), and the browser works here too.
          </p>
        </section>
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
            {aetherApp
              ? "The page opens right here, in a real browser: click, type and sign in as you would anywhere. Aether keeps the sign-in for next time and never saves what you type."
              : "The page opens here. Sign in once it's open: tap a field and type. What you type goes straight to the page; Aether doesn't save it or show it to a model, and keeps the sign-in for next time."}
          </p>
        </section>
      )}
      <ConfirmPress ask={ask} onClose={() => setAsk(null)} />
    </div>
  );
}

function Actions({
  title,
  actions,
  view,
  busy,
  act,
  onAsk,
  icon = false,
}: {
  title: string;
  actions: PageAction[];
  view: PageView;
  busy: boolean;
  act: (work: () => Promise<unknown>) => Promise<void>;
  onAsk: (ask: Ask) => void;
  icon?: boolean;
}) {
  if (!actions.length) return null;
  const allowed = actions.filter((a) => !a.blocked || a.final);
  const held = actions.filter((a) => a.blocked && !a.final);
  const press = (action: PageAction, confirmed = false) =>
    act(() =>
      api("/browser/press", {
        fingerprint: view.fingerprint,
        action_id: action.id,
        name: action.name,
        confirmed,
      }),
    );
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
              data-final={action.final ? "yes" : undefined}
              onClick={() =>
                action.final
                  ? onAsk({
                      name: action.name,
                      how: "button",
                      press: () => press(action, true),
                    })
                  : void press(action)
              }
            >
              {icon && <Link2 aria-hidden />}
              {action.name}
            </Button>
          ))}
        </div>
      )}
      {held.length > 0 && (
        <ul className="browser-held" aria-label={`${title} Aether can't press`}>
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
