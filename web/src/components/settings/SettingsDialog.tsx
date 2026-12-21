import config from "../../../../shared/config.json";
import { useReducedMotion } from "@/hooks/useReducedMotion";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogDescription,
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
  Info,
  Keyboard,
  Palette,
  Plug,
  Repeat,
  SlidersHorizontal,
  X,
  ChevronLeft,
  ChevronRight,
  type LucideIcon,
} from "lucide-react";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useUI } from "@/stores/ui";
import type { ThemePreference } from "@/lib/theme";
import { paletteById } from "@/lib/palettes";
import { GreetingChoice, PalettePicker } from "./PalettePicker";
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { segments } from "@/lib/segments";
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
  "Routines",
  "Websites",
  "Appearance",
  "Notifications",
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
  Memory: Brain,
  Routines: Repeat,
  Websites: PanelsTopLeft,
  Appearance: Palette,
  Notifications: Bell,
  Shortcuts: Keyboard,
  Data: Database,
  Activity: Activity,
  "Connected apps": Cable,
  About: Info,
};
/** The phone's Settings list, grouped like the iPhone's own Settings. */
const PHONE_GROUPS: [string, string, string[]][] = [
  ["Engine", "engine", ["Connections", "Models", "Presets"]],
  [
    "Assistant",
    "assistant",
    ["Search", "Library", "Memory", "Routines", "Websites", "Connected apps"],
  ],
  ["Voice", "voice", ["Transcription", "Dictation"]],
  ["Look and feel", "look", ["Appearance", "Notifications", "Shortcuts"]],
  ["System", "system", ["Data", "Activity", "About"]],
];
const label = (name: string) => (name === "Search" ? "Web search" : name);

/** Settings on a phone: one screen of grouped rows; a row slides its section in. */
function SettingsHome({
  panes,
  onOpen,
  back,
}: {
  panes: string[];
  onOpen: (pane: string) => void;
  back: boolean;
}) {
  const palette = useUI((ui) => paletteById(ui.palette).name);
  return (
    <div
      className="settings-home min-h-0 flex-1 overflow-y-auto pb-[max(24px,calc(env(safe-area-inset-bottom)+16px))]"
      data-back={back || undefined}
    >
      {PHONE_GROUPS.map(([title, tint, names]) => {
        const shown = names.filter((name) => panes.includes(name));
        if (!shown.length) return null;
        return (
          <section
            key={title}
            className="settings-home-group"
            aria-label={title}
          >
            <h3 className="settings-home-title">{title}</h3>
            <div className="settings-home-rows" data-tint={tint}>
              {shown.map((name) => {
                const Icon = ICONS[name];
                return (
                  <button
                    key={name}
                    type="button"
                    className="settings-home-row"
                    aria-label={label(name)}
                    onClick={() => onOpen(name)}
                  >
                    <span className="settings-home-icon" aria-hidden>
                      {Icon && <Icon />}
                    </span>
                    <span className="settings-home-name">{label(name)}</span>
                    {name === "Appearance" && (
                      <span className="settings-home-hint">{palette}</span>
                    )}
                    <ChevronRight
                      className="settings-home-chevron"
                      aria-hidden
                    />
                  </button>
                );
              })}
            </div>
          </section>
        );
      })}
    </div>
  );
}

/** Where each group starts in the sidebar of the wide layout. */
const GROUPS: Record<string, string> = {
  Connections: "Engine",
  Search: "Assistant",
  Library: "Assistant",
  Appearance: "Interface",
  Data: "System",
};
export function SettingsDialog({
  renderPane,
  searchEnabled = false,
}: {
  renderPane?: (pane: string) => import("react").ReactNode;
  searchEnabled?: boolean;
}) {
  const panes: string[] = searchEnabled
    ? [
        ...basePanes.slice(0, 3),
        "Search",
        "Library",
        "Transcription",
        "Dictation",
        ...basePanes.slice(3),
      ]
    : [
        ...basePanes.slice(0, 3),
        "Library",
        "Transcription",
        "Dictation",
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
        className="settings-dialog flex max-h-[min(760px,90dvh)] max-w-[920px] sm:max-w-[920px] flex-col overflow-hidden p-6 sm:w-[calc(100vw-48px)]"
      >
        <header className="settings-head shrink-0">
          {phone && !home ? (
            <div className="settings-back-row min-w-0">
              <Button
                variant="ghost"
                className="settings-back -ml-3 min-h-11 gap-1 px-2 text-brand"
                onClick={goBack}
                aria-label="Back to Settings"
              >
                <ChevronLeft aria-hidden />
                Settings
              </Button>
              <DialogTitle className="sr-only">Settings</DialogTitle>
              <DialogDescription className="sr-only">
                {label(pane)}
              </DialogDescription>
            </div>
          ) : (
            <div className="min-w-0">
              <DialogTitle>Settings</DialogTitle>
              <DialogDescription>
                Local models · your preferences
              </DialogDescription>
            </div>
          )}
          <DialogClose asChild>
            <Button variant="ghost" size="icon" aria-label="Close settings">
              <X />
            </Button>
          </DialogClose>
        </header>
        <div className="settings-body mt-4 flex min-h-0 flex-1 flex-col gap-6 sm:flex-row">
          {home && <SettingsHome panes={panes} onOpen={open} back={back} />}
          <nav
            hidden={phone}
            ref={bindNavigation}
            aria-label="Settings sections"
            className="settings-nav flex shrink-0 gap-1 overflow-x-auto px-2 py-1 sm:w-40 sm:flex-col sm:overflow-x-visible sm:overflow-y-auto sm:px-0"
          >
            {panes.map((name, index) => {
              const Icon = ICONS[name];
              const group = GROUPS[name];
              // Library starts the Assistant group only when Web search isn't there.
              const starts =
                group && !(name === "Library" && panes[index - 1] === "Search");
              return (
                <Fragment key={name === "Search" ? "Web search" : name}>
                  {starts && (
                    <span className="settings-nav-label" aria-hidden="true">
                      {group}
                    </span>
                  )}
                  <Button
                    variant="ghost"
                    onClick={() => setPane(name)}
                    className="min-h-11 shrink-0 justify-start sm:min-h-9 pointer-coarse:min-h-11"
                    aria-current={pane === name ? "page" : undefined}
                  >
                    {Icon && <Icon />}
                    {name === "Search" ? "Web search" : name}
                  </Button>
                </Fragment>
              );
            })}
          </nav>
          {!home && (
            <section
              key={pane}
              data-push={phone || undefined}
              aria-label={pane === "Search" ? "Web search" : pane}
              // Panes with nothing to focus still scroll from the keyboard.
              tabIndex={
                pane === "Shortcuts" || pane === "About" ? 0 : undefined
              }
              className="settings-pane min-h-0 min-w-0 flex-1 space-y-5 overflow-y-auto pb-[max(24px,calc(env(safe-area-inset-bottom)+16px))]"
            >
              <h2 className="text-lg font-medium">
                {pane === "Search" ? "Web search" : pane}
              </h2>
              {pane === "Appearance" ? (
                <>
                  <fieldset>
                    <legend className="mb-2 font-medium">Theme</legend>
                    <div className="segmented" data-segments ref={segments}>
                      {(["system", "light", "dark"] as ThemePreference[]).map(
                        (theme) => (
                          <Button
                            key={theme[0].toUpperCase() + theme.slice(1)}
                            variant={theme === ui.theme ? "default" : "outline"}
                            data-slot="segmented-choice"
                            className="min-h-11 capitalize"
                            aria-pressed={theme === ui.theme}
                            disabled={darkOnly && theme !== "dark"}
                            onClick={() => ui.set({ theme })}
                          >
                            {theme[0].toUpperCase() + theme.slice(1)}
                          </Button>
                        ),
                      )}
                    </div>
                    {darkOnly && (
                      <p className="mt-2 text-xs text-fg-3">
                        {paletteById(ui.palette).name} is always dark. Your
                        choice comes back when you pick another palette.
                      </p>
                    )}
                  </fieldset>
                  <PalettePicker />
                  <GreetingChoice />
                  <fieldset>
                    <legend className="mb-2 font-medium">Answer font</legend>
                    <div className="segmented" data-segments ref={segments}>
                      {(["serif", "sans"] as const).map((answerFont) => (
                        <Button
                          key={answerFont}
                          variant={
                            answerFont === ui.answerFont
                              ? "secondary"
                              : "outline"
                          }
                          data-slot="segmented-choice"
                          className="min-h-11 capitalize"
                          aria-pressed={answerFont === ui.answerFont}
                          disabled={ui.palette === "paper"}
                          onClick={() => ui.set({ answerFont })}
                        >
                          {answerFont === "serif"
                            ? "Serif · Newsreader"
                            : "Sans · Geist"}
                        </Button>
                      ))}
                    </div>
                    {ui.palette === "paper" && (
                      <p className="mt-2 text-xs text-fg-3">
                        Paper uses Newsreader throughout. Your answer font
                        choice returns when you pick another palette.
                      </p>
                    )}
                  </fieldset>
                  <fieldset>
                    <legend className="mb-2 font-medium">Text size</legend>
                    <div className="segmented" data-segments ref={segments}>
                      {(["S", "M", "L"] as const).map((textSize) => (
                        <Button
                          key={textSize}
                          variant={
                            textSize === ui.textSize ? "secondary" : "outline"
                          }
                          data-slot="segmented-choice"
                          className="min-h-11 min-w-11"
                          aria-pressed={textSize === ui.textSize}
                          onClick={() => ui.set({ textSize })}
                        >
                          {textSize}
                        </Button>
                      ))}
                    </div>
                  </fieldset>
                  <fieldset>
                    <legend className="mb-2 font-medium">Status words</legend>
                    <div className="segmented" data-segments ref={segments}>
                      {(["playful", "plain"] as const).map((statusWords) => (
                        <Button
                          key={statusWords}
                          variant={
                            statusWords === ui.statusWords
                              ? "secondary"
                              : "outline"
                          }
                          data-slot="segmented-choice"
                          className="min-h-11 capitalize"
                          aria-pressed={statusWords === ui.statusWords}
                          onClick={() => ui.set({ statusWords })}
                        >
                          {statusWords === "playful" ? "Playful" : "Plain"}
                        </Button>
                      ))}
                    </div>
                  </fieldset>
                  <label className="block space-y-2">
                    <span className="font-medium">Reduce motion</span>
                    <Select
                      value={ui.reduceMotion}
                      onValueChange={(value) =>
                        ui.set({ reduceMotion: value as "system" | "always" })
                      }
                    >
                      <SelectTrigger
                        className="h-11 w-full"
                        aria-label="Reduce motion"
                      >
                        <SelectValue />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="system">Follow system</SelectItem>
                        <SelectItem value="always">Always</SelectItem>
                      </SelectContent>
                    </Select>
                    <span className="block text-sm text-fg-2" role="status">
                      {ui.reduceMotion === "always"
                        ? "Animations are off. Choose Follow system to use your device’s preference."
                        : reduced
                          ? "Animations are off because Reduce motion is enabled on this device."
                          : "Brief animations are enabled."}
                    </span>
                  </label>
                  <label className="block space-y-2">
                    <span className="font-medium">
                      What should {config.APP_NAME} call you?
                    </span>
                    <Input
                      className="h-11"
                      value={ui.name}
                      onChange={(event) => ui.set({ name: event.target.value })}
                      placeholder="Your name (optional)"
                    />
                  </label>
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
