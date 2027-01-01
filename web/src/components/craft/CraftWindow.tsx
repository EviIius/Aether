import {
  useCallback,
  useEffect,
  useRef,
  useState,
  useSyncExternalStore,
  type CSSProperties,
} from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Dialog as Primitive } from "radix-ui";
import { toast } from "sonner";
import { FileName } from "@/components/chat/AttachmentTile";
import { useOverlaySession } from "@/hooks/useOverlaySession";
import { resolvedAppearance } from "@/lib/appearance";
import { ask } from "@/lib/ask";
import { craftFonts, type Box, type Editing } from "@/lib/craft";
import { askAboutFile, files, openFile, readable } from "@/lib/files";
import { useUI } from "@/stores/ui";
import { CraftView } from "./CraftView";
import { MacFontBox } from "./FontBox";
import {
  atFirst,
  keepInFiles,
  Session,
  type Around,
  type Now,
} from "./session";

const isDark = () => {
  const { theme, palette } = useUI.getState();
  const { matches } = matchMedia("(prefers-color-scheme: dark)");
  return resolvedAppearance(theme, palette, matches) === "dark";
};

/** Gives a file to the browser to put into Downloads. */
function hand(name: string, bytes: ArrayBuffer) {
  const url = URL.createObjectURL(new Blob([bytes]));
  const link = Object.assign(document.createElement("a"), {
    href: url,
    download: name,
  });
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** What the window does for an editor. */
const around = (
  again: () => void,
  changed: () => void,
  fonts: Around["fonts"],
): Around => ({
  dark: isDark,
  again,
  fonts,
  mine: () =>
    ask({
      title: "This file was changed somewhere else",
      text: "Keep what you have here, or take the other one? Both stay under Earlier versions.",
      confirm: "Keep mine",
      other: "Take the other",
    }),
  handed: (name, bytes) => {
    if (!readable(name)) return hand(name, bytes);
    void keepInFiles(name, bytes).then(
      (made) => {
        changed();
        toast.success(`Kept in Files as ${made.name}`, {
          id: "craft-kept",
          action: {
            label: "Download",
            onClick: () => hand(made.name, bytes),
          },
        });
      },
      () => hand(name, bytes),
    );
  },
  link: (url) => {
    if (/^(https?|mailto):/i.test(url))
      window.open(url, "_blank", "noopener,noreferrer");
  },
});

/** The window, as large as what it comes out of and where that is. */
const small = ({ top, left, width, height }: Box) =>
  `translate(${left}px, ${top}px) scale(${width / innerWidth}, ${height / innerHeight})`;

function Editor({
  editing,
  again,
  leave,
}: {
  editing: Editing;
  again: () => void;
  leave: () => void;
}) {
  const { app } = editing;
  const client = useQueryClient();
  const frame = useRef<HTMLIFrameElement>(null);
  const look = useUI((ui) => ui.theme + ui.palette);
  const [session, setSession] = useState<Session>();
  const [noted, setNoted] = useState(false);
  const [leaving, setLeaving] = useState(false);

  useEffect(() => {
    const changed = () => void client.invalidateQueries({ queryKey: ["docs"] });
    const fonts = () => client.fetchQuery(craftFonts);
    const made = new Session(
      () => frame.current,
      app,
      editing,
      around(again, changed, fonts),
    );
    setSession(made);
    void made.start();
    return () => made.close();
  }, [app, editing, again, client]);
  useEffect(() => session?.paint(isDark()), [session, look]);

  const [first] = useState(() => atFirst(editing));
  const now = useSyncExternalStore(
    useCallback(
      (tell) => session?.now.subscribe(tell) ?? (() => {}),
      [session],
    ),
    () => session?.now.getState() ?? first,
  );
  const open = now.stage === "open";

  // The keyboard is in the editor as soon as there is one, and goes back there.
  const back = () => frame.current?.focus();
  useEffect(() => {
    if (open) back();
  }, [open]);

  useEffect(() => {
    if (now.saving !== "changed" && now.saving !== "failed") return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [now.saving]);

  /** All that was done is in the file by then, or he gives it up. */
  const settled = async () => {
    setLeaving(true);
    try {
      if (!session || (await session.finish())) return true;
      return await ask({
        title: "Close without saving?",
        text: app.itself
          ? "What you did last couldn't be saved and will be lost."
          : `${app.name} hasn't handed over your changes. It may be asking you something. Go back to save them there, or close and lose them.`,
        confirm: "Close",
        other: "Go back",
        danger: true,
      });
    } finally {
      setLeaving(false);
    }
  };
  /** The file his changes are in: what was opened, or a copy. */
  const at = () => session?.now.getState().file ?? now.file;
  const done = async (then?: (file: Now["file"]) => void) => {
    if (!(await settled())) return;
    const file = at();
    for (const ref of new Set([editing.ref, file.ref])) {
      void client.invalidateQueries({ queryKey: ["file-info", ref] });
      void client.invalidateQueries({ queryKey: ["file-model", ref] });
    }
    void client.invalidateQueries({ queryKey: ["docs"] });
    leave();
    if (then) then(file);
    else if (file.ref !== editing.ref) void openFile(file.ref, file.name);
  };
  const write = async (name: string) => {
    try {
      await session?.write(name, await client.fetchQuery(craftFonts));
    } catch {
      toast.error(`Couldn't set ${name}`);
    }
  };

  return (
    <CraftView
      now={now}
      app={app}
      owned={editing.ref.startsWith("doc:")}
      title={
        <Primitive.Title asChild>
          <span className="min-w-0 truncate">
            <FileName name={editing.name} className="" />
          </span>
        </Primitive.Title>
      }
      box={
        session?.letters && (
          <MacFontBox
            font={now.font}
            absent={now.absent}
            disabled={!open || leaving}
            onChoose={(name) => void write(name)}
            onDone={back}
          />
        )
      }
      noted={noted}
      leaving={leaving}
      onDone={() => void done()}
      onAsk={() =>
        void done((file) => {
          void openFile(file.ref, file.name);
          askAboutFile(file, false);
        })
      }
      onDownload={() =>
        void settled().then((yes) => {
          if (!yes) return;
          const { ref, name } = at();
          const href = files.download(ref);
          Object.assign(document.createElement("a"), {
            href,
            download: name,
          }).click();
          back();
        })
      }
      onOver={() => {
        session?.over();
        back();
      }}
      onNoted={() => {
        setNoted(true);
        back();
      }}
      onAgain={again}
      onLeave={leave}
    >
      <iframe
        ref={frame}
        title={`${app.name}, with ${now.file.name}`}
        src={app.page}
        // Without an origin of its own it can't reach anything of Aether's.
        sandbox="allow-scripts"
        allow="clipboard-read; clipboard-write; fullscreen; autoplay"
        inert={!open}
      />
    </CraftView>
  );
}

/** A file in its full editor: a window over all of Aether, with a bar of Aether's own on top. */
export function CraftWindow() {
  const craft = useUI((ui) => ui.craft);
  const shown = useOverlaySession(craft, craft?.ref);
  const [times, setTimes] = useState(0);
  const again = useRef(() => setTimes((n) => n + 1)).current;
  const leave = useRef(() => useUI.getState().set({ craft: null })).current;
  const editing = shown.value;
  if (!editing) return null;
  return (
    <Primitive.Root open={shown.open} key={shown.sequence}>
      <Primitive.Portal>
        <Primitive.Content
          className="craft-window"
          data-slot="craft-window"
          aria-describedby={undefined}
          style={
            editing.from &&
            ({ "--craft-from": small(editing.from) } as CSSProperties)
          }
          // It's closed with Done, which saves first.
          onEscapeKeyDown={(event) => event.preventDefault()}
          onInteractOutside={(event) => event.preventDefault()}
          onOpenAutoFocus={(event) => event.preventDefault()}
        >
          <Editor key={times} editing={editing} again={again} leave={leave} />
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

export default CraftWindow;
