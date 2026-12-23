import config from "../../../../shared/config.json";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogClose,
} from "@/components/ui/dialog";
import {
  Activity,
  AudioLines,
  Mic,
  Bell,
  BookOpen,
  Brain,
  Cable,
  Cpu,
  Database,
  Globe,
  PanelsTopLeft,
  Smartphone,
  Info,
  Keyboard,
  Palette,
  Plug,
  NotebookText,
  SlidersHorizontal,
  Volume2,
  X,
  ChevronLeft,
  ChevronRight,
  type LucideIcon,
} from "lucide-react";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { Input } from "@/components/ui/input";
import { useUI } from "@/stores/ui";
import type { ThemePreference } from "@/lib/theme";
import { paletteById } from "@/lib/palettes";
import { GreetingChoice, PalettePicker } from "./PalettePicker";
import { useCallback, useEffect, useRef, useState } from "react";
import { Choices, FieldRow, SelectRow, SettingGroup, SettingRow } from "./rows";
function centerActiveTab(nav: HTMLElement) {
  const selected = nav.querySelector<HTMLElement>('[aria-current="page"]');
  // A tall list beside the section (computers): keep the chosen one in view.
  // Measured in exact (fractional) pixels: clientHeight rounds, which can leave the
  // chosen row a fraction of a pixel under the edge.
  if (selected && nav.scrollHeight > nav.clientHeight + 1) {
    const box = nav.getBoundingClientRect();
    const row = selected.getBoundingClientRect();
    if (row.top < box.top)
      nav.scrollBy({ top: row.top - box.top - 8, behavior: "instant" });
    else if (row.bottom > box.bottom)
      nav.scrollBy({ top: row.bottom - box.bottom + 8, behavior: "instant" });
  }
  if (selected && nav.scrollWidth > nav.clientWidth)
    nav.scrollTo({
      left:
        selected.offsetLeft -
        nav.offsetLeft -
        (nav.clientWidth - selected.offsetWidth) / 2,
      behavior: "instant",
    });
}
const basePanes = [
  "Connections",
  "Models",
  "Presets",
  "Memory",
  "Websites",
  "Appearance",
  "Notifications",
  "iPhone",
  "Shortcuts",
  "Data",
  "Activity",
  "Connected apps",
  "About",
] as const;
const ICONS: Record<string, LucideIcon> = {
  Connections: Plug,
  Models: Cpu,
  Presets: SlidersHorizontal,
  Search: Globe,
  Library: BookOpen,
  Transcription: AudioLines,
  Dictation: Mic,
  Voice: Volume2,
  Memory: Brain,
  "Meeting notes": NotebookText,
  Websites: PanelsTopLeft,
  Appearance: Palette,
  Notifications: Bell,
  iPhone: Smartphone,
  Shortcuts: Keyboard,
  Data: Database,
  Activity: Activity,
  "Connected apps": Cable,
  About: Info,
};
/** The phone's Settings list, in groups. */
const PHONE_GROUPS: [string, string[]][] = [
  ["Engine", ["Models", "Connections", "Presets"]],
  ["Assistant", ["Search", "Library", "Memory", "Websites", "Connected apps"]],
  ["Voice", ["Voice", "Dictation", "Transcription", "Meeting notes"]],
  ["Look and feel", ["Appearance", "Notifications", "iPhone", "Shortcuts"]],
  ["System", ["Data", "Activity", "About"]],
];
const LABELS: Record<string, string> = {
  Search: "Web search",
  // Beside "iPhone", bare "Shortcuts" would be the app.
  Shortcuts: "Keyboard shortcuts",
};
const label = (name: string) => LABELS[name] ?? name;

/** Settings on a phone: one screen of grouped rows, each with its current value; a row
 * slides its section in. */
function SettingsHome({
  panes,
  onOpen,
  back,
  values,
}: {
  panes: string[];
  onOpen: (pane: string) => void;
  back: boolean;
  values: Record<string, string | undefined>;
}) {
  const palette = useUI((ui) => paletteById(ui.palette).name);
  return (
    <div className="settings-home" data-back={back || undefined}>
      {PHONE_GROUPS.map(([title, names]) => {
        const shown = names.filter((name) => panes.includes(name));
        if (!shown.length) return null;
        return (
          <section key={title} className="inset-group" aria-label={title}>
            {shown.map((name) => {
              const Icon = ICONS[name];
              const value = name === "Appearance" ? palette : values[name];
              return (
                <button
                  key={name}
                  type="button"
                  className="drawer-row"
                  aria-label={label(name)}
                  onClick={() => onOpen(name)}
                >
                  {Icon && <Icon aria-hidden />}
                  <span className="drawer-row-text">{label(name)}</span>
                  {value && <span className="set-end">{value}</span>}
                  <ChevronRight className="set-chevron" aria-hidden />
                </button>
              );
            })}
          </section>
        );
      })}
    </div>
  );
}

/** Where a new group starts in the wide layout's list. */
const STARTS = new Set(["Search", "Library", "Appearance", "Data"]);
export function SettingsDialog({
  renderPane,
  searchEnabled = false,
  values = {},
}: {
  renderPane?: (pane: string) => import("react").ReactNode;
  searchEnabled?: boolean;
  /** What to show beside a section's name in the phone's list. */
  values?: Record<string, string | undefined>;
}) {
  const panes: string[] = searchEnabled
    ? [
        ...basePanes.slice(0, 3),
        "Search",
        "Library",
        "Transcription",
        "Dictation",
        "Voice",
        "Meeting notes",
        ...basePanes.slice(3),
      ]
    : [
        ...basePanes.slice(0, 3),
        "Library",
        "Transcription",
        "Dictation",
        "Voice",
        "Meeting notes",
        ...basePanes.slice(3),
      ];
  const ui = useUI();
  const darkOnly = !paletteById(ui.palette).modes.includes("light");
  const reduced = useReducedMotion();
  const pane = ui.settingsPane;
  const navigation = useRef<HTMLElement>(null);
  const bindNavigation = useCallback((element: HTMLElement | null) => {
    navigation.current = element;
    if (element) centerActiveTab(element);
  }, []);
  useEffect(() => {
    if (!ui.settings || !navigation.current) return;
    centerActiveTab(navigation.current);
  }, [pane, ui.settings]);
  const setPane = (settingsPane: string) => ui.set({ settingsPane });
  const phone = useMediaQuery("(max-width: 639px)");
  const home = phone && ui.settingsHome;
  // Which way the phone's screens slide: forward into a section, or back to the list.
  const [back, setBack] = useState(false);
  const open = (name: string) => {
    setBack(false);
    ui.set({ settingsPane: name });
  };
  const goBack = () => {
    setBack(true);
    ui.set({ settingsHome: true });
  };
  return (
    <Dialog
      open={ui.settings}
      onOpenChange={(settings) => ui.set({ settings })}
    >
      <DialogContent
        showCloseButton={false}
        className="settings-dialog"
        aria-describedby={undefined}
      >
        <header className="settings-head">
          {phone && !home ? (
            <button
              type="button"
              className="settings-back"
              onClick={goBack}
              aria-label="Back to Settings"
            >
              <ChevronLeft aria-hidden />
            </button>
          ) : (
            <span />
          )}
          <DialogTitle className={phone && !home ? "sr-only" : undefined}>
            Settings
          </DialogTitle>
          {phone && !home && (
            <span key={pane} className="settings-title" aria-hidden>
              {label(pane)}
            </span>
          )}
          <DialogClose asChild>
            <button
              type="button"
              className="drawer-close"
              aria-label="Close settings"
            >
              <span aria-hidden>
                <X />
              </span>
            </button>
          </DialogClose>
        </header>
        <div className="settings-body">
          {home && (
            <SettingsHome
              panes={panes}
              onOpen={open}
              back={back}
              values={values}
            />
          )}
          <nav
            hidden={phone}
            ref={bindNavigation}
            aria-label="Settings sections"
            className="settings-nav"
          >
            {panes.map((name, index) => {
              const Icon = ICONS[name];
              return (
                <button
                  key={name}
                  type="button"
                  className="side-row"
                  onClick={() => setPane(name)}
                  // Library starts the group only when Web search isn't there.
                  data-starts={
                    (STARTS.has(name) &&
                      !(name === "Library" && panes[index - 1] === "Search")) ||
                    undefined
                  }
                  aria-current={pane === name ? "page" : undefined}
                >
                  {Icon && <Icon aria-hidden />}
                  <span>{label(name)}</span>
                </button>
              );
            })}
          </nav>
          {!home && (
            <section
              key={pane}
              data-push={phone || undefined}
              aria-label={label(pane)}
              // Panes with nothing to focus still scroll from the keyboard.
              tabIndex={
                pane === "Shortcuts" || pane === "About" ? 0 : undefined
              }
              className="settings-pane"
            >
              <h2>{label(pane)}</h2>
              {pane === "Appearance" ? (
                <>
                  <SettingGroup label="Theme">
                    <SettingRow title="Theme">
                      <Choices
                        value={darkOnly ? "dark" : ui.theme}
                        options={[
                          { value: "system", label: "System" },
                          { value: "light", label: "Light" },
                          { value: "dark", label: "Dark" },
                        ]}
                        disabled={darkOnly ? ["system", "light"] : []}
                        onChange={(theme) =>
                          ui.set({ theme: theme as ThemePreference })
                        }
                      />
                    </SettingRow>
                  </SettingGroup>
                  <PalettePicker />
                  <SettingGroup
                    title="Reading"
                    note={
                      ui.palette === "paper"
                        ? "Paper uses Newsreader throughout. Your answer font choice returns when you pick another palette."
                        : undefined
                    }
                  >
                    <SettingRow title="Answer font">
                      <Choices
                        value={ui.answerFont}
                        options={[
                          {
                            value: "serif",
                            label: "Serif",
                            name: "Serif · Newsreader",
                          },
                          {
                            value: "sans",
                            label: "Sans",
                            name: "Sans · Geist",
                          },
                        ]}
                        disabled={
                          ui.palette === "paper" ? ["serif", "sans"] : []
                        }
                        onChange={(answerFont) =>
                          ui.set({
                            answerFont: answerFont as "serif" | "sans",
                          })
                        }
                      />
                    </SettingRow>
                    <SettingRow title="Text size">
                      <Choices
                        value={ui.textSize}
                        options={[
                          { value: "S", label: "S" },
                          { value: "M", label: "M" },
                          { value: "L", label: "L" },
                        ]}
                        onChange={(textSize) =>
                          ui.set({ textSize: textSize as "S" | "M" | "L" })
                        }
                      />
                    </SettingRow>
                  </SettingGroup>
                  <SettingGroup
                    title="Little things"
                    note={
                      <span role="status">
                        {ui.reduceMotion === "always"
                          ? "Animations are off. Choose Follow system to use your device’s preference."
                          : reduced
                            ? "Animations are off because Reduce motion is enabled on this device."
                            : "Brief animations are enabled."}
                      </span>
                    }
                  >
                    <GreetingChoice />
                    <SettingRow title="Status words">
                      <Choices
                        value={ui.statusWords}
                        options={[
                          { value: "playful", label: "Playful" },
                          { value: "plain", label: "Plain" },
                        ]}
                        onChange={(statusWords) =>
                          ui.set({
                            statusWords: statusWords as "playful" | "plain",
                          })
                        }
                      />
                    </SettingRow>
                    <SelectRow
                      title="Reduce motion"
                      value={ui.reduceMotion}
                      options={[
                        { value: "system", label: "Follow system" },
                        { value: "always", label: "Always" },
                      ]}
                      onChange={(value) =>
                        ui.set({ reduceMotion: value as "system" | "always" })
                      }
                    />
                    <FieldRow
                      title={`What should ${config.APP_NAME} call you?`}
                    >
                      <Input
                        value={ui.name}
                        onChange={(event) =>
                          ui.set({ name: event.target.value })
                        }
                        placeholder="Your name"
                      />
                    </FieldRow>
                  </SettingGroup>
                </>
              ) : (
                renderPane?.(pane)
              )}
            </section>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
