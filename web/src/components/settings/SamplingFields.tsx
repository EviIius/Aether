import { useState } from "react";
import { ChevronDown, RotateCcw } from "lucide-react";
import { IconButton } from "@/components/app/IconButton";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Slider } from "@/components/ui/slider";
import type { Params } from "@/lib/api";
export const samplingControls = [
  ["temperature", "Temperature", 0, 2, 0.05],
  ["top_p", "Top P", 0, 1, 0.05],
  ["top_k", "Top K", 1, 200, 1],
  ["max_tokens", "Max output tokens", 1, 32768, 1],
  ["seed", "Seed", -Number.MAX_SAFE_INTEGER, Number.MAX_SAFE_INTEGER, 1],
] as const;
export type SamplingKey = (typeof samplingControls)[number][0];
export type SamplingDraft = Partial<Record<SamplingKey, string>>;
export function samplingDraft(params: Params): SamplingDraft {
  return Object.fromEntries(
    samplingControls.flatMap(([key]) =>
      params[key] == null ? [] : [[key, String(params[key])]],
    ),
  );
}
export function samplingError(key: SamplingKey, value?: string) {
  if (value === undefined) return "";
  const control = samplingControls.find(([k]) => k === key)!;
  const n = Number(value);
  if (!value.trim() || !Number.isFinite(n)) return "Enter a number.";
  if (control[4] === 1 && !Number.isSafeInteger(n))
    return "Enter a whole number.";
  if (n < control[2] || n > control[3])
    return key === "seed"
      ? "Enter a safe whole number."
      : `Choose a value from ${control[2]} to ${control[3]}.`;
  return "";
}
export function samplingValid(values: SamplingDraft) {
  return samplingControls.every(([key]) => !samplingError(key, values[key]));
}
export function samplingParams(values: SamplingDraft): Params {
  return Object.fromEntries(
    Object.entries(values).map(([key, value]) => [key, Number(value)]),
  );
}
/** One line each, in plain words, under the parameter's name. */
const HINTS: Record<SamplingKey, string> = {
  temperature: "Lower is steadier, higher is freer",
  top_p: "Share of likely words kept",
  top_k: "Number of likely words kept",
  max_tokens: "Longest an answer can run",
  seed: "Same seed, same answer",
};
/** Where a slider's thumb rests while the value is the model's own. */
const RESTING: Record<SamplingKey, number> = {
  temperature: 1,
  top_p: 0.95,
  top_k: 40,
  max_tokens: 4096,
  seed: 0,
};
/** How long typing or dragging has to settle before it's saved. */
const SETTLE = 900;

function SamplingField({
  control: [key, name, min, max, step],
  label,
  id,
  value,
  onChange,
  onCommit,
}: {
  control: (typeof samplingControls)[number];
  label: string;
  id: string;
  value?: string;
  onChange: (value: string | undefined, delay: number) => void;
  onCommit?: () => void;
}) {
  const error = samplingError(key, value);
  // A value that needs fixing shows its field, also after closing the panel.
  const [open, setOpen] = useState(!!error);
  const custom = value !== undefined;
  const number = Number(value);
  const shown = !custom
    ? "Default"
    : error || key === "seed"
      ? value
      : number.toLocaleString();
  // Long answers in useful steps; the field takes any whole number.
  const [low, by] = key === "max_tokens" ? [256, 256] : [min, step];
  return (
    <Collapsible
      open={open}
      onOpenChange={setOpen}
      className="ctl-param"
      data-custom={custom || undefined}
    >
      <CollapsibleTrigger
        className="inset-row ctl-param-row"
        aria-label={`${label}: ${custom ? shown : "model default"}`}
      >
        <span className="inset-row-text">
          <span className="inset-row-title">{name}</span>
          <span className="inset-row-hint">{HINTS[key]}</span>
        </span>
        <span className="ctl-value">{shown}</span>
        <ChevronDown aria-hidden />
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="ctl-param-edit">
          {key !== "seed" && (
            <Slider
              className="ctl-slider"
              aria-label={`${label} slider`}
              data-resting={!custom || undefined}
              min={low}
              max={max}
              step={by}
              value={[!custom || error ? RESTING[key] : Math.max(low, number)]}
              onValueChange={([next]) => onChange(String(next), SETTLE)}
              onValueCommit={onCommit}
            />
          )}
          <Input
            type="number"
            inputMode="decimal"
            aria-label={label}
            placeholder="Default"
            min={min}
            max={max}
            step={step}
            value={value ?? ""}
            aria-invalid={!!error}
            aria-describedby={error ? id : undefined}
            onChange={(e) => onChange(e.target.value || undefined, SETTLE)}
            className="ctl-number"
            data-wide={key === "seed" || undefined}
          />
          <IconButton
            label={`Use model default for ${label}`}
            className="ctl-param-reset"
            disabled={!custom}
            onClick={() => onChange(undefined, 0)}
          >
            <RotateCcw />
          </IconButton>
          {error && (
            <p id={id} className="ctl-error">
              {error}
            </p>
          )}
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}

/** One row per parameter with its value; a tap opens its slider and field. Nothing is
 * sent for a row left at Default. */
export function SamplingFields({
  values,
  onChange,
  onCommit,
  keys,
  prefix = "sampling",
  labelPrefix = "",
}: {
  values: SamplingDraft;
  /** `delay`: how long to let the value settle before saving it. */
  onChange: (values: SamplingDraft, delay: number) => void;
  /** A slider was let go: save now. */
  onCommit?: () => void;
  keys?: readonly SamplingKey[];
  prefix?: string;
  labelPrefix?: string;
}) {
  return samplingControls
    .filter(([key]) => !keys || keys.includes(key))
    .map((control) => {
      const [key, name] = control;
      return (
        <SamplingField
          key={key}
          control={control}
          label={labelPrefix + name}
          id={`${prefix}-${key}-error`}
          value={values[key]}
          onCommit={onCommit}
          onChange={(value, delay) => {
            const next = { ...values };
            if (value === undefined) delete next[key];
            else next[key] = value;
            onChange(next, delay);
          }}
        />
      );
    });
}
