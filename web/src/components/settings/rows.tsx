import { useId, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { segments } from "@/lib/segments";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";

/** One card of rows under a quiet heading, with an optional note below it: the layout
 * every Settings page shares. */
export function SettingGroup({
  title,
  label,
  action,
  note,
  children,
}: {
  title?: ReactNode;
  /** The group's name for screen readers when it has no heading. */
  label?: string;
  /** A small button at the end of the heading. */
  action?: ReactNode;
  note?: ReactNode;
  children: ReactNode;
}) {
  const id = useId();
  // Only a group with a heading is a place to jump to; the rest just belong together.
  const Group = title ? "section" : "div";
  return (
    <Group
      className="set-group"
      role={title ? undefined : "group"}
      aria-labelledby={title ? id : undefined}
      aria-label={title ? undefined : label}
    >
      {title && (
        <header>
          <h3 id={id}>{title}</h3>
          {action}
        </header>
      )}
      <div className="inset-group">{children}</div>
      {note && <p className="set-note">{note}</p>}
    </Group>
  );
}

function RowText({
  title,
  hint,
  hintId,
}: {
  title: ReactNode;
  hint?: ReactNode;
  hintId?: string;
}) {
  return (
    <span className="inset-row-text">
      <span className="inset-row-title">{title}</span>
      {hint && (
        <small className="inset-row-hint" id={hintId}>
          {hint}
        </small>
      )}
    </span>
  );
}

/** A name, a line about it, and whatever belongs at the end. */
export function SettingRow({
  title,
  hint,
  children,
}: {
  title: ReactNode;
  hint?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="inset-row">
      <RowText title={title} hint={hint} />
      {children}
    </div>
  );
}

/** A setting that's on or off. The whole row switches it. */
export function SwitchRow({
  title,
  hint,
  label,
  checked,
  disabled,
  onChange,
}: {
  title: string;
  hint?: ReactNode;
  label?: string;
  checked: boolean;
  disabled?: boolean;
  onChange?: (value: boolean) => void;
}) {
  const id = useId();
  return (
    <label className="inset-row" data-disabled={disabled || undefined}>
      <RowText title={title} hint={hint} hintId={id} />
      <Switch
        aria-label={label ?? title}
        aria-describedby={hint ? id : undefined}
        checked={checked}
        disabled={disabled}
        onCheckedChange={onChange}
      />
    </label>
  );
}

/** One choice from a list: the chosen value sits at the end of the row, and the whole row
 * opens the list. */
export function SelectRow({
  title,
  hint,
  label,
  value,
  options,
  placeholder,
  disabled,
  onChange,
}: {
  title: string;
  hint?: ReactNode;
  label?: string;
  value: string;
  options: { value: string; label: string }[];
  placeholder?: string;
  disabled?: boolean;
  onChange: (value: string) => void;
}) {
  return (
    <div className="inset-row set-select">
      <RowText title={title} hint={hint} />
      <Select value={value} disabled={disabled} onValueChange={onChange}>
        <SelectTrigger aria-label={label ?? title} className="set-value">
          <SelectValue placeholder={placeholder} />
        </SelectTrigger>
        <SelectContent align="end">
          {options.map((option) => (
            <SelectItem key={option.value} value={option.value}>
              {option.label}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  );
}

/** Something to type: beside its name, or under it when it needs the width. */
export function FieldRow({
  title,
  hint,
  wide = false,
  children,
}: {
  title: ReactNode;
  hint?: ReactNode;
  wide?: boolean;
  children: ReactNode;
}) {
  return (
    <label className="inset-row set-field" data-wide={wide || undefined}>
      <RowText title={title} hint={hint} />
      {children}
    </label>
  );
}

/** Two to four choices side by side, one of them on; the mark slides between them. */
export function Choices({
  value,
  options,
  disabled = [],
  onChange,
}: {
  value: string;
  /** `name` is what a screen reader says when the label alone isn't enough. */
  options: { value: string; label: string; name?: string }[];
  disabled?: string[];
  onChange: (value: string) => void;
}) {
  return (
    <span className="segmented" data-segments ref={segments}>
      {options.map((option) => (
        <Button
          key={option.value}
          type="button"
          variant="outline"
          data-slot="segmented-choice"
          aria-label={option.name}
          aria-pressed={option.value === value}
          disabled={disabled.includes(option.value)}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Button>
      ))}
    </span>
  );
}
