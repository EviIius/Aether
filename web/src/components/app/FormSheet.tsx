import type { FormEvent, ReactNode } from "react";
import { ChevronLeft } from "lucide-react";
import { SheetHead } from "./SheetHead";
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

/** A form on its own: a bottom sheet on a phone, a dialog on a computer. What's filled in
 * scrolls; the button that saves it stays in reach. */
export function FormSheet({
  open,
  title,
  description,
  children,
  foot,
  tall = false,
  from,
  onBack,
  onClose,
  onSubmit,
}: {
  open: boolean;
  title: string;
  description: string;
  children: ReactNode;
  foot?: ReactNode;
  /** It keeps its height while what's in it changes. */
  tall?: boolean;
  /** What opened it, which gets the focus back. */
  from?: () => Element | null | undefined;
  /** One step back, in a sheet that has more than one page. */
  onBack?: () => void;
  onClose: () => void;
  onSubmit?: () => void;
}) {
  const phone = useMediaQuery("(max-width: 639px)");
  /** What's marked with `data-first` can be written in at once. Not with `autoFocus`: a sheet
   * under this one would only take the focus back before this one is there. */
  const begin = (event: Event) => {
    const sheet = event.currentTarget as HTMLElement;
    const first = sheet.querySelector<HTMLElement>("[data-first]");
    if (!first) return;
    event.preventDefault();
    first.focus({ preventScroll: true });
  };
  const focus = (event: Event) => {
    if (!from) return;
    event.preventDefault();
    const back = from();
    if (back?.isConnected && back instanceof HTMLElement)
      back.focus({ preventScroll: true });
  };
  const form = (
    <form
      className="form-frame"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        onSubmit?.();
      }}
      onKeyDown={(event) => {
        if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
          event.preventDefault();
          onSubmit?.();
        }
      }}
    >
      <div className="form-body">{children}</div>
      {foot && <footer className="form-foot">{foot}</footer>}
    </form>
  );
  const change = (next: boolean) => {
    if (!next) onClose();
  };
  const back = onBack && (
    <button
      type="button"
      className="form-back"
      aria-label="Back"
      onClick={onBack}
    >
      <ChevronLeft aria-hidden />
    </button>
  );
  return phone ? (
    <Drawer open={open} onOpenChange={change}>
      <DrawerContent
        className="drawer-sheet form-sheet"
        data-tall={tall || undefined}
        onOpenAutoFocus={begin}
        onCloseAutoFocus={focus}
      >
        <SheetHead start={back} onClose={onClose} closeLabel="Close">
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
      <DialogContent
        className="form-dialog"
        data-tall={tall || undefined}
        data-back={onBack ? "" : undefined}
        onOpenAutoFocus={begin}
        onCloseAutoFocus={focus}
      >
        {back}
        <DialogTitle>{title}</DialogTitle>
        <DialogDescription>{description}</DialogDescription>
        {form}
      </DialogContent>
    </Dialog>
  );
}
