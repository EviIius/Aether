import { useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link2, Trash2, X } from "lucide-react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import { Choices, SwitchRow } from "@/components/settings/rows";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useTaskActions } from "@/hooks/useTasks";
import { api } from "@/lib/api";
import { localZone, type Routine } from "@/lib/routines";
import { CADENCES, everyLabel, splitAddress, whereLabel } from "@/lib/watches";
import type { Opening } from "@/stores/scheduling";
import { ScheduleShell } from "./ScheduleShell";

const ANYTHING = "Tell me when something on this page changes";

/** Make a watch or change one: what to tell you about, on which page, and how often to look.
 * An address typed or pasted with the words moves to its own field. */
export function WatchSheet({
  opening,
  open,
  onClose,
}: {
  opening: Extract<Opening, { kind: "watch" }>;
  open: boolean;
  onClose: () => void;
}) {
  const { routine } = opening;
  const actions = useTaskActions();
  const query = useQueryClient();
  const navigate = useNavigate();
  const [given] = useState(() => splitAddress(opening.text ?? ""));
  const [text, setText] = useState(routine?.watch.what ?? given.text);
  const [address, setAddress] = useState(routine?.watch.url ?? given.url);
  const [every, setEvery] = useState(routine?.schedule.every ?? 60);
  const [once, setOnce] = useState(routine?.watch.once ?? false);
  const [saving, setSaving] = useState(false);
  const field = useRef<HTMLInputElement>(null);
  const url = address.trim();
  const what = text.trim() || (url ? ANYTHING : "");
  const valid = what.length >= 3;
  /** Take an address out of the words, once it's all there. */
  const move = (words: string, whole: boolean) => {
    const found = splitAddress(words);
    const complete = whole || /https?:\/\/\S+\s/i.test(words);
    if (!found.url || !complete || url) return setText(words);
    setText(found.text);
    setAddress(found.url);
  };
  const save = async () => {
    if (!valid || saving) return;
    setSaving(true);
    const body = {
      settings: { what, url: url || null, once },
      every,
      tz: localZone(),
      enabled: true,
    };
    const saved = await actions.guard(async () => {
      if (!routine) {
        const made = await api<Routine>("/watches", body);
        void query.invalidateQueries({ queryKey: ["chats"] });
        void query.invalidateQueries({ queryKey: ["active"] });
        // Its chat shows the first look at work.
        void navigate("/c/" + made.chat_id);
        return;
      }
      await api(`/watches/${routine.id}`, body, "PUT");
      const over =
        what !== routine.watch.what || (url || null) !== routine.watch.url;
      if (over) {
        void query.invalidateQueries({ queryKey: ["active"] });
        void query.invalidateQueries({ queryKey: ["chat", routine.chat_id] });
      }
      toast(
        "Saved",
        over
          ? {
              description: "It looks again now, in its chat.",
              action: {
                label: "Open",
                onClick: () => void navigate("/c/" + routine.chat_id),
              },
            }
          : undefined,
      );
    });
    setSaving(false);
    if (saved) onClose();
  };
  const paces = CADENCES.some((pace) => pace.value === every)
    ? CADENCES
    : // One that was asked for in words: "every 30 minutes".
      [...CADENCES, { value: every, label: everyLabel(every).slice(6) }].sort(
        (a, b) => a.value - b.value,
      );
  return (
    <ScheduleShell
      open={open}
      title={routine ? "Edit watch" : "New watch"}
      description="Aether looks by itself, and only says something when it happens."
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
            {routine ? "Save" : "Start watching"}
          </Button>
        </>
      }
    >
      <div className="schedule-ask">
        <Textarea
          autoFocus={!routine && !text}
          aria-label="What should Aether tell you about?"
          placeholder={
            "What should Aether tell you about?\nTry “Tell me when it’s back in stock”"
          }
          rows={3}
          maxLength={400}
          value={text}
          onChange={(event) =>
            move(
              event.target.value,
              (event.nativeEvent as InputEvent).inputType === "insertFromPaste",
            )
          }
          onBlur={(event) => move(event.target.value, true)}
        />
      </div>
      <section className="schedule-part" aria-label="Where it looks">
        <label className="schedule-address">
          <Link2 aria-hidden />
          <input
            ref={field}
            // Not a url field: a browser refuses "larch.example/bikes" there.
            type="text"
            inputMode="url"
            aria-label="Address of the page"
            aria-describedby="watch-where"
            placeholder="Address of the page, if there is one"
            autoCapitalize="none"
            autoCorrect="off"
            autoComplete="off"
            spellCheck={false}
            enterKeyHint="done"
            maxLength={2000}
            value={address}
            onChange={(event) => setAddress(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== "Enter" || event.metaKey || event.ctrlKey)
                return;
              event.preventDefault();
              event.currentTarget.blur();
            }}
          />
          {address && (
            <button
              type="button"
              aria-label="Clear the address"
              onClick={() => {
                setAddress("");
                field.current?.focus();
              }}
            >
              <X aria-hidden />
            </button>
          )}
        </label>
        <p id="watch-where" className="when-next">
          {url
            ? `Looks at ${whereLabel(url.includes("://") ? url : "https://" + url)}`
            : "Without an address it follows the news on this"}
        </p>
      </section>
      <section className="schedule-part" aria-label="How often it looks">
        <h3>Look every</h3>
        <div className="when">
          <Choices
            value={String(every)}
            options={paces.map((pace) => ({
              value: String(pace.value),
              label: pace.label,
              name: everyLabel(pace.value),
            }))}
            onChange={(value) => setEvery(Number(value))}
          />
        </div>
      </section>
      <div className="inset-group">
        <SwitchRow
          title="Only tell me once"
          hint="Then it stops looking."
          checked={once}
          onChange={setOnce}
        />
      </div>
    </ScheduleShell>
  );
}
