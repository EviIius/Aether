import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { CalendarClock, Eye, Trash2 } from "lucide-react";
import { toast } from "sonner";
import { SelectRow, SwitchRow } from "@/components/settings/rows";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useTaskActions } from "@/hooks/useTasks";
import { api } from "@/lib/api";
import type { components } from "@/lib/api-types";
import {
  WEEKDAYS,
  describeSchedule,
  firstRun,
  parseWhen,
  toSchedule,
  type Routine,
  type When,
} from "@/lib/routines";
import { asksToWatch } from "@/lib/watches";
import { openSchedule, type Opening } from "@/stores/scheduling";
import { ScheduleShell } from "./ScheduleShell";
import { WhenField } from "./WhenField";

/** Make a scheduled task or change one: what to do, when, and what to do with the answer.
 * "Every weekday at 7" can be typed with the rest; the days and time below follow it. */
export function TaskSheet({
  opening,
  open,
  onClose,
}: {
  opening: Extract<Opening, { kind: "task" }>;
  open: boolean;
  onClose: () => void;
}) {
  const { routine, chatId } = opening;
  const actions = useTaskActions();
  const [text, setText] = useState(routine?.prompt ?? opening.prompt ?? "");
  const [chosen, setChosen] = useState<When>();
  // Typed words that aren't meant as a schedule after all.
  const [literal, setLiteral] = useState(false);
  const typed = routine || literal ? null : parseWhen(text);
  // What's picked below counts most, then what's typed, then what the sheet opened with.
  const when: When = chosen ??
    typed?.schedule ??
    routine?.schedule ??
    opening.when ?? { days: WEEKDAYS, time: "08:00" };
  const prompt = (typed?.prompt ?? text).trim();
  const [web, setWeb] = useState(routine?.web ?? opening.web ?? true);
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
  const valid = !!prompt && !!firstRun(when);
  const save = async () => {
    if (!valid || saving) return;
    setSaving(true);
    const body = {
      prompt,
      schedule: toSchedule(when, routine?.schedule.tz),
      enabled: true,
      web,
      library,
      collection_id: library && collection !== "unfiled" ? collection : null,
    };
    const saved = await actions.guard(async () => {
      if (routine) {
        await api(`/routines/${routine.id}`, body, "PATCH");
        toast("Saved");
        return;
      }
      const made = await (chatId
        ? api<Routine>(`/chats/${chatId}/routine`, body, "PUT")
        : api<Routine>("/routines", body));
      // Seeing the first answer now is the best way to know it asks the right thing.
      toast(`Scheduled: ${describeSchedule(made.schedule)}`, {
        action: {
          label: "Try it now",
          onClick: () => void actions.runNow(made),
        },
      });
    });
    setSaving(false);
    if (saved) onClose();
  };
  return (
    <ScheduleShell
      open={open}
      title={routine ? "Edit scheduled task" : "New scheduled task"}
      description={
        chatId || routine
          ? "Aether asks this in its chat on schedule, and your phone gets a note when it's done."
          : "It gets a chat of its own, and your phone gets a note when it's done."
      }
      onClose={onClose}
      onSubmit={() => void save()}
      foot={
        <>
          {routine && (
            <Button
              type="button"
              variant="ghost"
              className="schedule-remove"
              onClick={() => {
                onClose();
                void actions.remove(routine);
              }}
            >
              <Trash2 aria-hidden />
              Remove
            </Button>
          )}
          <Button type="submit" disabled={!valid || saving}>
            {routine ? "Save" : "Schedule it"}
          </Button>
        </>
      }
    >
      <div className="schedule-ask">
        <Textarea
          autoFocus={!routine && !text}
          aria-label="What should Aether do?"
          placeholder={
            "What should Aether do?\nTry “Every weekday at 7, tell me what's new in …”"
          }
          rows={4}
          maxLength={4000}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            setLiteral(false);
          }}
        />
        {!routine && !chatId && asksToWatch(text) && (
          <p className="schedule-typed" role="status">
            <Eye aria-hidden />
            <span>Aether can look by itself, and only tell you when</span>
            <button
              type="button"
              onClick={() => openSchedule({ kind: "watch", text })}
            >
              Make it a watch
            </button>
          </p>
        )}
        {typed && (
          <p className="schedule-typed" role="status">
            <CalendarClock aria-hidden />
            <span>Aether will ask “{typed.prompt}”</span>
            <button type="button" onClick={() => setLiteral(true)}>
              Keep all the words
            </button>
          </p>
        )}
      </div>
      <WhenField
        value={when}
        onChange={setChosen}
        first={(moment) => `${routine ? "Next" : "First"} run ${moment}`}
      />
      <div className="inset-group">
        <SwitchRow
          title="Search the web"
          hint="For news and anything current. Off when it only needs your files or recordings."
          checked={web}
          onChange={setWeb}
        />
        <SwitchRow
          title="Save each answer to the Library"
          hint="So Aether can look back at past answers from any chat."
          checked={library}
          onChange={setLibrary}
        />
        {library && (
          <SelectRow
            title="Collection"
            label="Collection for answers"
            value={collection}
            onChange={setCollection}
            options={[
              { value: "unfiled", label: "Unfiled" },
              ...(collections.data ?? []).map((one) => ({
                value: one.id,
                label: one.name,
              })),
              // One that hasn't loaded yet still shows as chosen.
              ...(collection !== "unfiled" &&
              !(collections.data ?? []).some((one) => one.id === collection)
                ? [{ value: collection, label: "Saved collection" }]
                : []),
            ]}
          />
        )}
      </div>
    </ScheduleShell>
  );
}
