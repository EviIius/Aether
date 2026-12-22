import { useMediaQuery } from "@/hooks/useMediaQuery";
import { resolvedAppearance } from "@/lib/appearance";
import type { GreetingMode } from "@/lib/greetings";
import { PALETTES, paletteById } from "@/lib/palettes";
import { useUI } from "@/stores/ui";
import { SelectRow } from "./rows";

/** TH1 · Each swatch renders in its own palette, in the mode it would open in. */
export function PalettePicker() {
  const ui = useUI();
  const systemDark = useMediaQuery("(prefers-color-scheme: dark)");
  const current = paletteById(ui.palette);
  return (
    <fieldset className="set-group">
      <legend>Palette</legend>
      <div className="palette-grid">
        {PALETTES.map((palette) => (
          <button
            key={palette.id}
            type="button"
            className="palette-option"
            aria-pressed={palette.id === ui.palette}
            data-palette-option={palette.id}
            onClick={() => ui.set({ palette: palette.id })}
          >
            <span
              className="palette-sample"
              data-palette={palette.id}
              data-theme={resolvedAppearance(ui.theme, palette.id, systemDark)}
              aria-hidden="true"
            >
              <span className="palette-sample-bubble" />
              <span className="palette-sample-text" />
              <span className="palette-sample-text" />
              <span className="palette-sample-link" />
              <span className="palette-sample-send" />
            </span>
            <span className="palette-name">{palette.name}</span>
          </button>
        ))}
      </div>
      <p className="set-note" aria-live="polite">
        <b>{current.name}.</b> {current.description}
        {!current.modes.includes("light") &&
          " Always dark; your theme comes back when you pick another palette."}{" "}
        The Home Screen icon may keep its earlier look.
      </p>
    </fieldset>
  );
}

const GREETING_LABELS: Record<GreetingMode, string> = {
  languages: "Five languages",
  surprise: "Surprise me",
  english: "English only",
};

export function GreetingChoice() {
  const ui = useUI();
  return (
    <SelectRow
      title="New-chat greeting"
      hint="Plays once in a new chat, then settles on English."
      value={ui.greeting}
      options={(Object.keys(GREETING_LABELS) as GreetingMode[]).map(
        (value) => ({ value, label: GREETING_LABELS[value] }),
      )}
      onChange={(greeting) => ui.set({ greeting: greeting as GreetingMode })}
    />
  );
}
