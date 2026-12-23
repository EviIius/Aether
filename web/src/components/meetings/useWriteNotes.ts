import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import { ask } from "@/lib/ask";
import { meetings, type Meeting } from "@/lib/meetings";

/** Have a recording's notes written on the Mac. They show up when they're done; the phone
 * hears about it too. */
export function useWriteNotes() {
  const client = useQueryClient();
  const [busy, setBusy] = useState<string | null>(null);
  const write = async (meeting: Pick<Meeting, "id" | "title" | "notes">) => {
    if (
      meeting.notes &&
      !(await ask({
        title: "Write the notes again?",
        text: "A new set is written in a chat of its own. The notes there are now stay in their chat.",
        confirm: "Write them",
      }))
    )
      return;
    setBusy(meeting.id);
    try {
      await meetings.write(meeting.id);
      toast.success("Writing the notes", {
        id: "meeting-notes",
        description: `This takes a few minutes. You'll find them here and under Waiting for you.`,
      });
    } catch (problem) {
      toast.error(
        problem instanceof Error
          ? problem.message
          : "Couldn't start the notes. Try again.",
      );
    } finally {
      setBusy(null);
      // The run that writes them is followed from here on (LiveAppShell).
      void client.invalidateQueries({ queryKey: ["active"] });
      void client.invalidateQueries({ queryKey: ["meetings"] });
      void client.invalidateQueries({ queryKey: ["meeting", meeting.id] });
    }
  };
  return { write, busy };
}
