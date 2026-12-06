import type { ReactNode } from "react";
import { AnimatedGreeting } from "./AnimatedGreeting";
import { PaletteScene } from "./PaletteScene";
export function EmptyState({
  composer,
  feed,
}: {
  composer: ReactNode;
  feed?: ReactNode;
}) {
  return (
    <section className="empty-chat">
      <PaletteScene />
      <AnimatedGreeting />
      {composer}
      <p className="mt-4 text-center text-xs text-fg-3">
        Your models. Your Mac.
      </p>
      {feed}
    </section>
  );
}
