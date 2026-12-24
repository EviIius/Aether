import { useState, type ReactNode } from "react";
import { TriangleAlert, type LucideIcon } from "lucide-react";
import { Breakable } from "./AnswerFiles";
import { Done, Tick } from "./FileDrafts";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import type { Row } from "@/hooks/useCardRows";
import { isLong, whose } from "@/lib/forms";

/** Values shown before "Show all". The marked ones are always among them. */
const FIRST = 8;

/** The card for values a model drafted: for a form, or for the page in Aether's browser. It
 * looks like the one for changes to a file (FileDrafts). */
export function ValueCard({
  name,
  state,
  kind,
  Icon,
  title,
  about,
  marked = 0,
  action,
  children,
  note,
  foot,
}: {
  /** What a screen reader calls it. */
  name: string;
  state: "pending" | "applied";
  /** Its icon's colour (`.edit-icon`). */
  kind: string;
  Icon: LucideIcon;
  title: string;
  about: string;
  /** How many values the checks marked. */
  marked?: number;
  action?: ReactNode;
  children?: ReactNode;
  note?: ReactNode;
  foot?: ReactNode;
}) {
  return (
    <section
      className="edit-card value-card"
      data-state={state}
      data-slot="value-card"
      aria-label={name}
    >
      <header className="edit-head">
        <span className="files-icon edit-icon" data-kind={kind} aria-hidden>
          <Icon />
          {state === "applied" && <Done />}
        </span>
        <span className="edit-title">
          <b>
            <Breakable name={title} />
          </b>
          <small aria-live="polite">
            {about}
            {marked > 0 && (
              <>
                {" · "}
                <span className="value-marked">{marked} marked to check</span>
              </>
            )}
          </small>
        </span>
        {action}
      </header>
      {children}
      {note && <div className="value-note">{note}</div>}
      {foot && <footer className="edit-foot">{foot}</footer>}
    </section>
  );
}

export type Value = {
  id: string;
  label: string;
  /** Said before where it's from: "page 2". */
  place?: string | false;
  /** Where the model has it from; left out when it's the same for all. */
  source?: string | false;
  /** What the checks that don't trust the model said about it. */
  check?: string;
  drafted: string;
  /** A box to tick has its tick already; one that's to be empty gets a switch. */
  kind: "text" | "tick" | "switch" | "choice";
  choices?: { value: string; label: string }[];
  longest?: number | null;
};

/** The drafted values, each to untick or change. */
export function Values({
  values,
  verb,
  row,
  set,
  onLeave,
}: {
  values: Value[];
  /** What ticking one means: "Fill" it, "Type" it. */
  verb: string;
  row: (id: string) => Row;
  set: (id: string, change: Partial<Row>) => void;
  /** A field was left: what's in it can be kept. */
  onLeave: () => void;
}) {
  const [all, setAll] = useState(false);
  const few =
    values.length > FIRST + 2
      ? values.filter((value, index) => index < FIRST || value.check)
      : values;
  return (
    <>
      <ul
        className="value-list"
        data-all={all || undefined}
        aria-label="Drafted values"
        onBlur={onLeave}
      >
        {(all ? values : few).map((value) => (
          <ValueRow
            key={value.id}
            value={value}
            verb={verb}
            row={row(value.id)}
            onChange={(change) => set(value.id, change)}
          />
        ))}
      </ul>
      {few.length < values.length && (
        <button
          type="button"
          className="edit-more value-more"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer" : `Show all ${values.length} values`}
        </button>
      )}
    </>
  );
}

function ValueRow({
  value,
  verb,
  row,
  onChange,
}: {
  value: Value;
  verb: string;
  row: Row;
  onChange: (change: Partial<Row>) => void;
}) {
  const id = `value-${value.id.replace(/\W+/g, "-")}`;
  const changed = row.value !== value.drafted;
  // The checks were about what the model drafted: once it's changed, the value is his own.
  const check = changed ? "" : value.check;
  const about = [
    value.place,
    changed && value.source !== false
      ? "changed by you"
      : value.source && `from ${whose(value.source)}`,
  ].filter(Boolean);
  const long = value.kind === "text" && isLong(value.drafted);
  const field = {
    id,
    "aria-describedby": check ? `${id}-check` : undefined,
    disabled: !row.keep,
  };
  return (
    <li
      className="value-row"
      data-field={value.kind === "text" || value.kind === "choice" || undefined}
      data-kept={row.keep || undefined}
      data-check={check ? "" : undefined}
    >
      <Tick
        id={value.kind === "tick" ? id : undefined}
        checked={row.keep}
        aria-label={`${verb} ${value.label}`}
        aria-describedby={
          value.kind === "tick" && check ? `${id}-check` : undefined
        }
        onChange={(event) => onChange({ keep: event.target.checked })}
      />
      <span className="value-words">
        <label htmlFor={id}>{value.label}</label>
        {about.length > 0 && <small>{about.join(" · ")}</small>}
      </span>
      {value.kind === "tick" ? null : value.kind === "switch" ? (
        <Switch
          {...field}
          checked={row.value === "Yes"}
          onCheckedChange={(on) => onChange({ value: on ? "Yes" : "No" })}
        />
      ) : value.kind === "choice" ? (
        <select
          {...field}
          value={row.value}
          onChange={(event) => onChange({ value: event.target.value })}
          className="value-field value-select"
        >
          {value.choices?.map((choice) => (
            <option key={choice.value} value={choice.value}>
              {choice.label}
            </option>
          ))}
        </select>
      ) : long ? (
        <textarea
          {...field}
          value={row.value}
          maxLength={value.longest ?? 2000}
          rows={Math.min(5, Math.ceil(value.drafted.length / 60) + 1)}
          onChange={(event) => onChange({ value: event.target.value })}
          className="value-field value-area"
        />
      ) : (
        <Input
          {...field}
          value={row.value}
          maxLength={value.longest ?? 2000}
          onChange={(event) => onChange({ value: event.target.value })}
          className="value-field"
        />
      )}
      {check && (
        <span id={`${id}-check`} className="value-check">
          <TriangleAlert aria-hidden />
          Check: {check}
        </span>
      )}
    </li>
  );
}

/** How a box on a form is shown: ticked it's only a tick, and "No" is a switch that's off. */
export const boxKind = (drafted: string) =>
  drafted === "Yes" ? "tick" : "switch";

/** "1 value", "19 values". */
export const valuesCopy = (count: number) =>
  `${count} ${count === 1 ? "value" : "values"}`;
