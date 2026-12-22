import { useState } from "react";
import { Choices } from "@/components/settings/rows";
import { Input } from "@/components/ui/input";
import {
  DAY_NAMES,
  EVERY_DAY,
  WEEKDAYS,
  dateKey,
  firstRun,
  momentLabel,
  type When,
} from "@/lib/routines";

type Mode = "once" | "daily" | "weekdays" | "some";
const LABELS: Record<Mode, string> = {
  once: "Once",
  daily: "Every day",
  weekdays: "Weekdays",
  some: "Some days",
};
const same = (a: number[], b: number[]) =>
  a.length === b.length && b.every((day) => a.includes(day));

/** Which days, and what time. Says when that is next, so a mistake shows before it's saved. */
export function WhenField({
  value,
  onChange,
  once = true,
  first = (moment) => `First run ${moment}`,
}: {
  value: When;
  onChange: (when: When) => void;
  /** Whether a single date can be chosen. */
  once?: boolean;
  /** Says when a repeating one starts: "First run tomorrow at 7:00 AM". */
  first?: (moment: string) => string;
}) {
  // "Some days" stays chosen while its days happen to be all of them, or the weekdays.
  const [some, setSome] = useState(false);
  const now = new Date();
  const mode: Mode = value.date
    ? "once"
    : some
      ? "some"
      : same(value.days, EVERY_DAY)
        ? "daily"
        : same(value.days, WEEKDAYS)
          ? "weekdays"
          : "some";
  const { time } = value;
  const choose = (next: Mode) => {
    setSome(next === "some");
    if (next === "daily") onChange({ days: EVERY_DAY, time });
    if (next === "weekdays") onChange({ days: WEEKDAYS, time });
    if (next === "some")
      onChange({
        days: value.days.length ? value.days : [(now.getDay() + 6) % 7],
        time,
      });
    if (next === "once") {
      const at = firstRun({ days: EVERY_DAY, time }, now) ?? now;
      onChange({ days: [], date: dateKey(at), time });
    }
  };
  const next = firstRun(value, now);
  return (
    <div className="when">
      <Choices
        value={mode}
        options={(Object.keys(LABELS) as Mode[])
          .filter((name) => once || name !== "once")
          .map((name) => ({ value: name, label: LABELS[name] }))}
        onChange={(name) => choose(name as Mode)}
      />
      <div className="inset-group">
        {mode === "some" && (
          <div className="when-days" role="group" aria-label="Days">
            {DAY_NAMES.map((name, day) => {
              const on = value.days.includes(day);
              return (
                <button
                  key={name}
                  type="button"
                  aria-pressed={on}
                  onClick={() => {
                    setSome(true);
                    onChange({
                      days: on
                        ? value.days.filter((d) => d !== day)
                        : [...value.days, day].sort((a, b) => a - b),
                      time,
                    });
                  }}
                >
                  {name}
                </button>
              );
            })}
          </div>
        )}
        {mode === "once" && (
          <label className="inset-row">
            <span className="inset-row-text">
              <span className="inset-row-title">Date</span>
            </span>
            <Input
              type="date"
              aria-label="Date"
              className="when-value"
              value={value.date ?? ""}
              min={dateKey(now)}
              onChange={(event) => {
                if (event.target.value)
                  onChange({ days: [], date: event.target.value, time });
              }}
            />
          </label>
        )}
        <label className="inset-row">
          <span className="inset-row-text">
            <span className="inset-row-title">Time</span>
          </span>
          <Input
            type="time"
            aria-label="Time"
            className="when-value"
            value={time}
            onChange={(event) => {
              if (event.target.value)
                onChange({ ...value, time: event.target.value });
            }}
          />
        </label>
      </div>
      <p className="when-next" role="status" data-problem={!next || undefined}>
        {next
          ? mode === "once"
            ? `Runs ${momentLabel(next.toISOString(), now)}`
            : first(momentLabel(next.toISOString(), now))
          : value.date
            ? "That time has already passed. Pick a later one."
            : "Choose at least one day."}
      </p>
    </div>
  );
}
