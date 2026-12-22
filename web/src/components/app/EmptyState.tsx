import type { ReactNode } from "react";
import { AtelierMark } from "@/components/chat/AtelierMark";
import { AnimatedGreeting } from "./AnimatedGreeting";
import { PaletteScene } from "./PaletteScene";

/** A new chat. On a computer the message box sits under the greeting; on a phone
 * (`docked`) it stays at the bottom, by the thumb, where it is in every chat, so sending
 * the first message moves nothing. */
export function EmptyState({
  composer,
  feed,
  docked = false,
  settled = true,
}: {
  composer: ReactNode;
  feed?: ReactNode;
  docked?: boolean;
  /** Whether it's known if there's a brief to read. The greeting and the message box stand
   * higher with one, and shouldn't move once they're there. */
  settled?: boolean;
}) {
  const hello = (
    <div className="hello">
      <AtelierMark once />
      <AnimatedGreeting />
    </div>
  );
  return docked ? (
    <section
      className="empty-chat"
      data-docked=""
      data-settling={!settled || undefined}
    >
      <PaletteScene />
      <div className="empty-chat-stage">
        {hello}
        {feed}
      </div>
      <div className="composer-row">{composer}</div>
    </section>
  ) : (
    <section className="empty-chat" data-settling={!settled || undefined}>
      <PaletteScene />
      {hello}
      {composer}
      {feed}
    </section>
  );
}
