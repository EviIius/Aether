import { useQuery } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import { environment } from "@/lib/push";
import { useUI } from "@/stores/ui";
import { SettingGroup, SettingRow } from "./rows";

type ShareState = components["schemas"]["ShareState"];
type Shortcut = components["schemas"]["ShareShortcut"];
const TAKES: Record<Shortcut["id"], string> = {
  files: "For photos, screenshots, PDFs, documents and voice memos",
  links: "For links, and text you've selected",
};

/** The iPhone lets a web app into its share sheet only through Shortcuts (server:
 * share/shortcut.py). They're made and signed on the Mac, and added here. */
export function IPhonePane({
  preview,
  ios = environment().ios,
}: {
  preview?: ShareState;
  ios?: boolean;
}) {
  const state = useQuery({
    queryKey: ["share"],
    queryFn: () => api<ShareState>("/share"),
    enabled: !preview,
  });
  const data = preview ?? state.data;
  if (state.isError)
    return (
      <p role="alert" className="set-empty">
        This couldn't be loaded.{" "}
        <button
          type="button"
          className="underline"
          onClick={() => void state.refetch()}
        >
          Try again
        </button>
      </p>
    );
  if (!data) return null;
  const home = data.address.replace(/\/api\/share$/, "");
  const file = (id: string) => `${home}/api/share/${id}.shortcut`;
  // On the phone, Shortcuts gets it by itself. On a Mac the file opens in Shortcuts, which
  // brings it to the phone.
  const add = ({ id, name }: Shortcut) =>
    ios
      ? `shortcuts://import-shortcut?url=${encodeURIComponent(file(id))}&name=${encodeURIComponent(name)}`
      : `/api/share/${id}.shortcut`;
  return (
    <>
      <p className="set-intro">
        Send Aether a photo, a PDF, a page or some text from any app: tap Share,
        say what you'd like to know, and the answer comes as a notification. The
        iPhone keeps a place for this in Shortcuts, so add these two once.
      </p>
      {data.ready && (
        <SettingGroup
          title="In the share sheet"
          note={
            ios
              ? "Shortcuts opens and shows you what each one does. If you don't see them when you share something, scroll down to Edit Actions there."
              : "Open the file that's downloaded, and Shortcuts brings it to your iPhone through iCloud. Or open this page on the iPhone."
          }
        >
          {data.shortcuts.map((one) => (
            <SettingRow key={one.id} title={one.name} hint={TAKES[one.id]}>
              <Button asChild variant="outline" className="set-tap">
                <a href={add(one)} aria-label={`Add ${one.name}`}>
                  <Plus aria-hidden /> Add
                </a>
              </Button>
            </SettingRow>
          ))}
        </SettingGroup>
      )}
      {!data.notifies && (
        <SettingGroup label="Notifications">
          <SettingRow
            title="Notifications are off"
            hint="Without them, the answer waits for you in Aether."
          >
            <Button
              variant="outline"
              onClick={() =>
                useUI.getState().set({ settingsPane: "Notifications" })
              }
            >
              Turn on
            </Button>
          </SettingRow>
        </SettingGroup>
      )}
      {data.address.startsWith("http:") && (
        <p className="set-note" role="status">
          <b>Your iPhone can't reach {home}.</b> Open Aether at its https://
          address (your Tailscale link) and add them there.
        </p>
      )}
      <details className="set-more" open={!data.ready || undefined}>
        <summary>
          {data.ready ? "Something didn't work?" : "Make one yourself"}
        </summary>
        <div className="grid gap-3">
          {data.ready && ios && (
            <p className="set-note">
              If nothing opens, download the file, then tap it in Safari's
              downloads:{" "}
              {data.shortcuts.map((one, index) => (
                <span key={one.id}>
                  {index > 0 && ", "}
                  <a className="underline" href={file(one.id)} download>
                    {one.name}
                  </a>
                </span>
              ))}
              .
            </p>
          )}
          <p className="set-note">
            {data.ready
              ? "You can also make one yourself in Shortcuts:"
              : "Only a Mac can make these for you. By hand, in Shortcuts:"}
          </p>
          <ol className="set-list set-steps">
            <li>
              Tap +, then the name at the top, then Details, and turn on{" "}
              <b>Show in Share Sheet</b>.
            </li>
            <li>
              Add <b>Ask for Input</b>: "What would you like to know?"
            </li>
            <li>
              Add <b>Get Contents of URL</b> with this address:
              <code className="set-address">{data.address}</code>
              Under Show More, choose POST and Form. Add a File called{" "}
              <b>file</b> with Shortcut Input, and a Text called <b>ask</b> with
              Provided Input. For links and text, add a Text called <b>text</b>{" "}
              instead of the file.
            </li>
            <li>
              Add <b>Get Dictionary Value</b> for <b>said</b>, and{" "}
              <b>Show Notification</b> with it.
            </li>
          </ol>
        </div>
      </details>
    </>
  );
}
