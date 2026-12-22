import type { FormEvent, ReactNode } from "react";
import { SheetHead } from "@/components/app/SheetHead";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Drawer,
  DrawerContent,
  DrawerDescription,
  DrawerTitle,
} from "@/components/ui/drawer";
import { useMediaQuery } from "@/hooks/useMediaQuery";
import { useScheduling } from "@/stores/scheduling";

/** The frame of the schedule sheets: a bottom sheet on a phone, a dialog on a computer.
 * What's filled in scrolls; the button that saves it stays in reach. */
export function ScheduleShell({
  open,
  title,
  description,
  children,
  foot,
  onClose,
  onSubmit,
}: {
  open: boolean;
  title: string;
  description: string;
  children: ReactNode;
  foot: ReactNode;
  onClose: () => void;
  onSubmit: () => void;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  const focus = (event: Event) => {
    event.preventDefault();
    const { from } = useScheduling.getState();
    if (from?.isConnected) from.focus({ preventScroll: true });
  };
  const form = (
    <form
      className="schedule-form"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        onSubmit();
      }}
      onKeyDown={(event) => {
        if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
          event.preventDefault();
          onSubmit();
        }
      }}
    >
      <div className="schedule-body">{children}</div>
      <footer className="schedule-foot">{foot}</footer>
    </form>
  );
  const change = (next: boolean) => {
    if (!next) onClose();
  };
  return phone ? (
    <Drawer open={open} onOpenChange={change}>
      <DrawerContent
        className="drawer-sheet schedule-sheet"
        onCloseAutoFocus={focus}
      >
        <SheetHead onClose={onClose} closeLabel="Close">
          <DrawerTitle>{title}</DrawerTitle>
          <DrawerDescription className="sr-only">
            {description}
          </DrawerDescription>
        </SheetHead>
        {form}
      </DrawerContent>
    </Drawer>
  ) : (
    <Dialog open={open} onOpenChange={change}>
      <DialogContent className="schedule-dialog" onCloseAutoFocus={focus}>
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{description}</DialogDescription>
        {form}
      </DialogContent>
    </Dialog>
  );
}
