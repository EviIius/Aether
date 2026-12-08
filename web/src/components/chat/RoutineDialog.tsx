import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import {
  DAY_NAMES,
  EVERY_DAY,
  WEEKDAYS,
  localZone,
  type Routine,
  type RoutineSchedule,
} from "@/lib/routines";

export type RoutineDraft = {
  prompt: string;
  schedule: RoutineSchedule;
  enabled: boolean;
  web: boolean;
  /** File each result into the Library: unfiled (null) or into a collection. */
  library: boolean;
  collection_id: string | null;
};

/** Make a chat a routine, or edit its routine: what to ask, which days, what time. */
export function RoutineDialog({
  open,
  routine,
  defaultPrompt,
  defaultWeb = true,
  defaultSchedule,
  onClose,
  onSave,
  onRemove,
}: {
  open: boolean;
  routine?: Routine;
  defaultPrompt: string;
  defaultWeb?: boolean;
  /** From a typed "every weekday at 7…": the days and time to start with. */
  defaultSchedule?: { days: number[]; time: string };
  onClose: () => void;
  onSave: (draft: RoutineDraft) => Promise<boolean>;
  onRemove?: () => void;
}) {
  const [prompt, setPrompt] = useState(routine?.prompt ?? defaultPrompt);
  const [days, setDays] = useState<number[]>(
    routine?.schedule.days ?? defaultSchedule?.days ?? WEEKDAYS,
  );
  const [time, setTime] = useState(
    routine?.schedule.time ?? defaultSchedule?.time ?? "07:00",
  );
  const [web, setWeb] = useState(routine?.web ?? defaultWeb);
  const [library, setLibrary] = useState(routine?.library ?? false);
  const [collection, setCollection] = useState(
    routine?.collection_id ?? "unfiled",
  );
  const collections = useQuery({
    queryKey: ["library", "save"],
    queryFn: () =>
      api<components["schemas"]["LibraryIndex"]>("/library").then(
        (index) => index.collections,
      ),
    enabled: open && library,
    staleTime: 30_000,
  });
  const [saving, setSaving] = useState(false);
  const valid = !!prompt.trim() && days.length > 0 && /^\d\d:\d\d$/.test(time);
  const toggle = (day: number) =>
    setDays((current) =>
      current.includes(day)
        ? current.filter((d) => d !== day)
        : [...current, day].sort((a, b) => a - b),
    );
  const same = (preset: number[]) =>
    days.length === preset.length && preset.every((d) => days.includes(d));
  const save = async () => {
    if (!valid) return;
    setSaving(true);
    const ok = await onSave({
      prompt: prompt.trim(),
      schedule: { days, time, tz: routine?.schedule.tz ?? localZone() },
      enabled: routine?.enabled ?? true,
      web,
      library,
      collection_id: library && collection !== "unfiled" ? collection : null,
    });
    setSaving(false);
    if (ok) onClose();
  };
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) onClose();
      }}
    >
      <DialogContent inert={!open}>
        <DialogTitle>
          {routine ? "Edit routine" : "Repeat on a schedule"}
        </DialogTitle>
        <DialogDescription>
          Aether asks this in this chat on schedule. Each run adds a turn here,
          and your phone gets a notification if you've turned them on.
        </DialogDescription>
        <label className="block space-y-2 text-sm">
          <span className="block">What to ask each time</span>
          <Textarea
            aria-label="What to ask each time"
            value={prompt}
            rows={4}
            onChange={(e) => setPrompt(e.target.value)}
          />
        </label>
        <fieldset className="space-y-2">
          <legend className="text-sm">Days</legend>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant={same(EVERY_DAY) ? "default" : "outline"}
              aria-pressed={same(EVERY_DAY)}
              onClick={() => setDays(EVERY_DAY)}
            >
              Every day
            </Button>
            <Button
              type="button"
              variant={same(WEEKDAYS) ? "default" : "outline"}
              aria-pressed={same(WEEKDAYS)}
              onClick={() => setDays(WEEKDAYS)}
            >
              Weekdays
            </Button>
          </div>
          <div className="flex flex-wrap gap-1" role="group" aria-label="Days">
            {DAY_NAMES.map((name, day) => (
              <Button
                key={name}
                type="button"
                className="min-w-11"
                variant={days.includes(day) ? "default" : "outline"}
                aria-pressed={days.includes(day)}
                onClick={() => toggle(day)}
              >
                {name}
              </Button>
            ))}
          </div>
        </fieldset>
        <label className="block space-y-2 text-sm">
          <span className="block">Time</span>
          <Input
            type="time"
            aria-label="Time"
            value={time}
            onChange={(e) => setTime(e.target.value)}
            className="w-40"
          />
        </label>
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <Switch className="mt-1" checked={web} onCheckedChange={setWeb} />
          <span>
            Search the web each time
            <small className="block text-xs text-fg-3">
              For news and anything current. Turn off for routines that only
              need your files or recordings.
            </small>
          </span>
        </label>
        <label className="flex min-h-11 items-start gap-3 text-sm">
          <Switch
            className="mt-1"
            checked={library}
            onCheckedChange={setLibrary}
          />
          <span>
            Save each result to the Library
            <small className="block text-xs text-fg-3">
              So Aether can look back at past results from any chat.
            </small>
          </span>
        </label>
        {library && (
          <Select value={collection} onValueChange={setCollection}>
            <SelectTrigger
              className="min-h-11 w-full"
              aria-label="Collection for results"
            >
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="unfiled">Unfiled</SelectItem>
              {(collections.data ?? []).map((c) => (
                <SelectItem key={c.id} value={c.id}>
                  {c.name}
                </SelectItem>
              ))}
              {/* A collection not loaded yet still shows as chosen. */}
              {collection !== "unfiled" &&
                !(collections.data ?? []).some((c) => c.id === collection) && (
                  <SelectItem value={collection}>Saved collection</SelectItem>
                )}
            </SelectContent>
          </Select>
        )}
        <div className="flex flex-wrap justify-end gap-2">
          {routine && onRemove && (
            <Button
              type="button"
              variant="ghost"
              className="mr-auto"
              onClick={onRemove}
            >
              Remove routine
            </Button>
          )}
          <Button type="button" variant="outline" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            disabled={!valid || saving}
            onClick={() => void save()}
          >
            {routine ? "Save routine" : "Make it a routine"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
