import {
  dayLabel,
  degrees,
  parseBrief,
  skyLine,
  type BriefInfo,
} from "@/lib/brief";
import { withoutMarks } from "@/lib/citations";
import { grouped, tidy, type Passage } from "./passages";

/** A few words of Markdown as they're said: without its signs, sources and addresses. */
const plain = (text: string) =>
  tidy(
    withoutMarks(text)
      .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
      .replace(/[*_`#>]+/g, ""),
  );

/** Today's brief as it's told: the day, how it begins, and each topic with its stories in
 * full, also those that are folded up on the screen. A topic is its passages' key. */
export function spokenBrief(info: BriefInfo, content: string): Passage[] {
  const told: Passage[] = [];
  const say = (text: string, rest: number, key?: string) => {
    const whole = plain(text);
    const parts = grouped(
      whole,
      told.reduce((sum, one) => sum + one.text.length, 0),
    );
    parts.forEach(([from, to], index) => {
      const words = whole.slice(from, to).trim();
      if (words)
        told.push({
          text: words,
          rest: index < parts.length - 1 ? 110 : rest,
          ...(key ? { key } : {}),
        });
    });
  };
  const { lead, sections } = parseBrief(
    content,
    info.topics?.map(({ topic }) => topic),
  );
  say(`${dayLabel(info.day)}.`, 300);
  const { weather } = info;
  if (lead) say(lead, 600);
  else if (weather)
    say(
      `It's ${degrees(weather.now, weather.fahrenheit)} in ${weather.place}. ${skyLine(weather)}.`,
      600,
    );
  for (const { topic, items } of sections) {
    if (!items.length) continue;
    say(`${topic}.`, 350, topic);
    items.forEach(({ headline, text }, index) =>
      say(
        `${headline.replace(/[.:]$/, "")}. ${text}`,
        index < items.length - 1 ? 450 : 650,
        topic,
      ),
    );
  }
  return told;
}
