import { useState } from "react";
import { closeSchedule, useScheduling } from "@/stores/scheduling";
import { BriefSheet } from "./BriefSheet";
import { TaskSheet } from "./TaskSheet";
import { WatchSheet } from "./WatchSheet";

/** The one place the schedule sheets are drawn (LiveAppShell). What was open stays drawn
 * while its sheet slides away. */
export default function ScheduleHost() {
  const { opening, key } = useScheduling();
  const [shown, setShown] = useState(opening);
  if (opening && opening !== shown) setShown(opening);
  if (!shown) return null;
  const open = !!opening;
  return shown.kind === "brief" ? (
    <BriefSheet key={key} open={open} onClose={closeSchedule} />
  ) : shown.kind === "watch" ? (
    <WatchSheet key={key} opening={shown} open={open} onClose={closeSchedule} />
  ) : (
    <TaskSheet key={key} opening={shown} open={open} onClose={closeSchedule} />
  );
}
