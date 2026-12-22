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
}: {
  composer: ReactNode;
  feed?: ReactNode;
  docked?: boolean;
}) {
  const hello = (
    <div className="hello">
      <AtelierMark once />
      <AnimatedGreeting />
    </div>
  );
  return docked ? (
    <section className="empty-chat" data-docked="">
      <PaletteScene />
      <div className="empty-chat-stage">
        {hello}
        {feed}
      </div>
      <div className="composer-row">{composer}</div>
    </section>
  ) : (
    <section className="empty-chat">
      <PaletteScene />
      {hello}
      {composer}
      {feed}
    </section>
  );
}
