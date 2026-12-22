import type { ReactNode } from "react";
import { X } from "lucide-react";

/** The top of every bottom sheet: the title in the middle, a round close button at the
 * right, room at the left for one more action. */
export function SheetHead({
  children,
  start,
  onClose,
  closeLabel,
}: {
  /** The sheet's title (DrawerTitle), and a description for screen readers. */
  children: ReactNode;
  start?: ReactNode;
  onClose: () => void;
  closeLabel: string;
}) {
  return (
    <header className="drawer-head">
      <span className="drawer-head-start">{start}</span>
      <div className="drawer-head-title">{children}</div>
      <button
        type="button"
        className="drawer-close"
        aria-label={closeLabel}
        onClick={onClose}
      >
        <span aria-hidden>
          <X />
        </span>
      </button>
    </header>
  );
}
