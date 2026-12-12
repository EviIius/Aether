import { useState } from "react";
import { Globe, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { api, type BrowserSite } from "@/lib/api";
import { useUI } from "@/stores/ui";

/** The host a start address is on, or "" when it isn't one Aether can use. */
export function siteFor(address: string, everySubdomain: boolean) {
  try {
    const url = new URL(address.trim());
    const local = ["localhost", "127.0.0.1"].includes(url.hostname);
    if (url.protocol !== "https:" && !(local && url.protocol === "http:"))
      return null;
    const host = url.hostname.toLowerCase();
    // "forms.example.gov" widens to "*.example.gov": only the first label goes.
    const parts = host.split(".");
    const base = parts.length > 2 ? parts.slice(1).join(".") : host;
    return {
      host: everySubdomain && !local ? `*.${base}` : host,
      start: url.toString(),
    };
  } catch {
    return null;
  }
}

/** Settings › Websites: which sites Aether's own browser may use, and the rules it keeps. */
export function WebsitesPane({
  enabled,
  sites,
  showWindow,
  onEnabledChange,
  onSitesChange,
  onShowWindowChange,
  desktop = false,
}: {
  enabled: boolean;
  sites: BrowserSite[];
  showWindow: boolean;
  /** The browser is the Aether app's own view on the Mac (no separate window to show). */
  desktop?: boolean;
  onEnabledChange: (value: boolean) => void;
  onSitesChange: (sites: BrowserSite[]) => Promise<boolean>;
  onShowWindowChange: (value: boolean) => void;
}) {
  const [address, setAddress] = useState("");
  const [wide, setWide] = useState(false);
  const site = siteFor(address, wide);
  const add = async () => {
    if (!site) return;
    if (sites.some((s) => s.host === site.host)) {
      toast.error(`${site.host} is already on your list.`);
      return;
    }
    if (await onSitesChange([...sites, site])) {
      setAddress("");
      setWide(false);
    }
  };
  const open = async (start: string) => {
    try {
      await api("/browser/open", { url: start });
      useUI.getState().set({ settings: false, browser: true });
    } catch (error) {
      toast.error(
        error instanceof Error && error.message
          ? error.message
          : "Couldn't open the site.",
      );
    }
  };
  return (
    <div className="space-y-6">
      <p className="text-sm text-fg-2">
        Aether can fill in forms on websites you list, in its own browser
        (running on your Mac, not your everyday Chrome; you see it here). It
        reads a page's fields, drafts values with their sources, and types only
        what you approve. You press every button yourself.
      </p>
      <label className="flex min-h-11 items-start gap-3 text-sm">
        <Switch
          className="mt-1"
          checked={enabled}
          onCheckedChange={onEnabledChange}
        />
        <span>
          Let Aether fill forms on these sites
          <small className="block text-xs text-fg-3">
            Off: the browser doesn't open, and the model can't read pages.
          </small>
        </span>
      </label>
      {desktop ? (
        <p className="text-xs text-fg-3">
          The browser lives in the Aether app on your Mac: one browser, one set
          of sign-ins. From your phone it works while the app is open there.
        </p>
      ) : (
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <Switch
            className="mt-1"
            checked={showWindow}
            disabled={!enabled}
            onCheckedChange={onShowWindowChange}
          />
          <span>
            Also show the browser in a window on the Mac
            <small className="block text-xs text-fg-3">
              Off: you see and use it here in Aether (Show the page), from any
              device. On: it also opens as “Google Chrome for Testing” on the
              Mac, for a site that won't sign you in without a window.
            </small>
          </span>
        </label>
      )}

      <section className="space-y-2">
        <h3 className="font-medium">Your sites</h3>
        {sites.length > 0 ? (
          <div className="inset-group">
            {sites.map((s) => (
              <div key={s.host} className="inset-row">
                <div className="inset-row-text">
                  <span className="inset-row-title">{s.host}</span>
                  <span className="inset-row-hint break-all">{s.start}</span>
                </div>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!enabled}
                  aria-label={`Open ${s.host}`}
                  onClick={() => void open(s.start)}
                >
                  <Globe aria-hidden />
                  Open
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  aria-label={`Remove ${s.host}`}
                  onClick={() =>
                    void onSitesChange(sites.filter((x) => x.host !== s.host))
                  }
                >
                  <Trash2 aria-hidden />
                </Button>
              </div>
            ))}
          </div>
        ) : (
          <p className="text-sm text-fg-3">No sites yet.</p>
        )}
        <form
          className="space-y-2"
          onSubmit={(event) => {
            event.preventDefault();
            void add();
          }}
        >
          <label className="block text-sm" htmlFor="website-address">
            Add a site by the address where you start
          </label>
          <div className="flex gap-2">
            <Input
              id="website-address"
              type="url"
              inputMode="url"
              placeholder="https://forms.example.gov/start"
              value={address}
              onChange={(e) => setAddress(e.target.value)}
              aria-invalid={address.trim() !== "" && !site}
              aria-describedby="website-address-hint"
            />
            <Button type="submit" disabled={!site}>
              Add
            </Button>
          </div>
          <p id="website-address-hint" className="text-xs text-fg-3">
            {address.trim() && !site
              ? "Use a full https:// address."
              : site
                ? `Aether may use ${site.host}.`
                : "An https:// address. Its site is the only one Aether may open."}
          </p>
          <label className="flex min-h-11 items-center gap-3 text-sm">
            <input
              type="checkbox"
              checked={wide}
              onChange={(e) => setWide(e.target.checked)}
            />
            Include the site's other subdomains (for a separate sign-in page)
          </label>
        </form>
      </section>

      <section className="space-y-2">
        <h3 className="font-medium">What Aether never does</h3>
        <ul className="list-disc space-y-1 pl-5 text-sm text-fg-2">
          <li>
            Press a button that finishes something (submit, pay, file, sign,
            agree, delete) without asking you first, even when you tap it.
          </li>
          <li>
            Let the model see or draft passwords, codes, full Social Security
            numbers, or bank and card numbers. You type those yourself, at the
            Mac or in the browser sheet; what you type goes to the page and
            isn't saved.
          </li>
          <li>
            Open a site that isn't on your list, download or upload files, or
            open more than one window.
          </li>
          <li>
            Act on its own: it presses only the button you tap, and types only
            the values you approve.
          </li>
        </ul>
        <p className="text-xs text-fg-3">
          Sign in to a site yourself, in the browser window on the Mac or in the
          browser sheet from anywhere. The session is kept in Aether's browser;
          your password goes to the page and nowhere else. Every page read,
          value typed from a draft and button pressed is listed in Activity.
        </p>
      </section>
    </div>
  );
}
