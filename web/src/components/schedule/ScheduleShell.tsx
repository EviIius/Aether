import type { ComponentProps } from "react";
import { FormSheet } from "@/components/app/FormSheet";
import { useScheduling } from "@/stores/scheduling";

/** The frame of the schedule sheets. The button that opened one gets the focus back. */
export function ScheduleShell(
  props: Omit<ComponentProps<typeof FormSheet>, "from">,
) {
  return <FormSheet {...props} from={() => useScheduling.getState().from} />;
}
