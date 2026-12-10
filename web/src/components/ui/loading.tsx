import { cn } from "@/lib/utils";

const WIDTHS = ["100%", "86%", "72%", "92%", "64%"];

/**
 * What a list or pane shows while it loads: quiet bars in the shape of the rows to come,
 * so nothing jumps when they arrive. Screen readers hear the label; the bars are hidden.
 */
export function Loading({
  label,
  rows = 3,
  height = "h-9",
  className,
}: {
  label: string;
  rows?: number;
  height?: string;
  className?: string;
}) {
  return (
    <div role="status" className={cn("loading-rows", className)}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, index) => (
        <div
          key={index}
          aria-hidden
          className={cn("skeleton", height)}
          style={{ width: WIDTHS[index % WIDTHS.length] }}
        />
      ))}
    </div>
  );
}
