import { useState, type ComponentProps } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { MeetingBody } from "@/components/meetings/MeetingBody";
import { MeetingsPage } from "@/components/meetings/MeetingsPage";
import type { Meeting, MeetingDetail, MeetingFound } from "@/lib/meetings";

/** Meetings in every state (SPEC §F24), at /design?meetings: the page, what its field finds,
 * and one of them open with its notes, its words or neither. Invented people and gardens. */

const at = (daysAgo: number, hour: number, minute = 0) => {
  const day = new Date();
  day.setDate(day.getDate() - daysAgo);
  day.setHours(hour, minute, 0, 0);
  return day.toISOString();
};
const meeting = (
  id: string,
  title: string,
  when: string,
  more = {},
): Meeting => ({
  id: `design-${id}`,
  title,
  filename: `${title}.m4a`,
  at: when,
  timed: true,
  added: false,
  writing: false,
  status: "ready",
  duration_seconds: 1080,
  chat_id: "design",
  message_id: "design",
  ...more,
});
const notes: Meeting["notes"] = {
  chat_id: "design",
  message_id: "design",
  gist: "Alder Fencing gets the fence. They start in the first week of March. The plot fee goes up to $45.",
  decisions: [
    "Alder Fencing builds the fence",
    "The plot fee is $45 from March",
  ],
  actions: [
    { owner: "Blake", what: "Call Alder Fencing", when: "Monday" },
    { owner: "Avery", what: "Buy a lock with numbers", when: "" },
    { owner: "Mara", what: "Find out when the water is off", when: "" },
  ],
};
const list: Meeting[] = [
  meeting("rota", "Rota for January", at(0, 9, 5), {
    status: "transcribing",
    duration_seconds: 540,
  }),
  meeting("call", "Call with the seed shop", at(0, 8, 30), { writing: true }),
  meeting("fence", "Garden co-op 12: The Fence and the Fees", at(1, 14, 30), {
    notes,
  }),
  meeting("note", "Voice note", at(4, 20, 12), { duration_seconds: 42 }),
  meeting("old", "Tool shed walk", at(12, 10), { timed: false, added: true }),
  meeting("lost", "Phone call", at(12, 9), { status: "failed" }),
];
const said = [
  [
    "Welcome everybody. First, thank you for the soup. So, the fence. We have two quotes now.",
    2,
  ],
  [
    "Larch and Sons say 1,450 dollars, and Alder Fencing says 1,180, but without taking the old fence away. That would be another 150.",
    9,
  ],
  ["So 1,330. That's still cheaper. And when could they do it?", 21],
  [
    "Alder says the first week of March. I'd rather wait and save the money. Who's for Alder? Okay, that's everybody except Jim.",
    27,
  ],
  [
    "Good, so Alder Fencing in March. I'll call them on Monday, says Blake.",
    44,
  ],
  [
    "Then the plot fee. We said forty dollars last year. With the fence we need 45.",
    52,
  ],
] as const;
const lines = said.map(([text, start], n) => ({
  n,
  text,
  start,
  end: start + 6,
  speaker: "",
}));
const found: MeetingFound[] = [
  {
    id: "design-fence",
    moments: [
      {
        n: 0,
        text: said
          .slice(0, 3)
          .map(([text]) => text)
          .join(" "),
        start: 2,
        end: 26,
        speaker: "",
      },
      {
        n: 4,
        text: said
          .slice(4)
          .map(([text]) => text)
          .join(" "),
        start: 44,
        end: 60,
        speaker: "",
      },
    ],
  },
  {
    id: "design-old",
    moments: [
      {
        n: 3,
        text: "The shed door drags on the fence post, so somebody should plane it a little before the winter.",
        start: 131,
        end: 138,
        speaker: "",
      },
    ],
  },
];
const written = `# Garden co-op 12: The Fence and the Fees

| Item | Detail |
|---|---|
| **Meeting date** | Sunday, December 20, 2026, starting at 2:30 PM, 18 minutes long |
| **Garden co-op** | Avery, Blake, Mara, Jim |

## 1. Summary

1. **Alder Fencing gets the fence.** They start in the first week of March.
2. **The plot fee goes up to $45.** Whoever asks keeps the old one.

## 2. Action items

| Action | Owner | When |
|---|---|---|
| Call Alder Fencing | Blake | Monday |
| Buy a lock with numbers | Avery | Not stated |
`;
const detail = (
  one: Meeting,
  more: Partial<MeetingDetail> = {},
): MeetingDetail => ({
  ...one,
  lines,
  written: "",
  cleaned: true,
  ...more,
});
const OPEN: [string, MeetingDetail, { at: number; until: number }?][] = [
  ["Its notes", detail(list[2]!, { id: "design-open-notes", written })],
  [
    "At the moment an answer rests on",
    detail(list[2]!, { id: "design-open-moment", written }),
    { at: 22, until: 34 },
  ],
  ["No notes yet", detail(list[3]!, { id: "design-open-none" })],
  [
    "Its notes are being written",
    detail(list[1]!, { id: "design-open-writing" }),
  ],
  [
    "Two sides, with their names",
    detail(list[3]!, {
      id: "design-open-sides",
      title: "Call with the seed shop",
      written,
      lines: lines.map((line, n) => ({
        ...line,
        speaker: n % 3 ? "Them" : "Me",
      })),
    }),
    { at: 1, until: 1 },
  ],
  [
    "Still being written down",
    detail(list[0]!, { id: "design-open-wait", lines: [] }),
  ],
];

type Fixture = NonNullable<ComponentProps<typeof MeetingsPage>["fixture"]>;
const PAGES: [string, Fixture, boolean?][] = [
  ["Day by day", { list }],
  ["On a phone", { list }, true],
  ["What the field finds", { list, typed: "fence", found }],
  ["Nothing like it", { list, typed: "parking", found: [] }],
  ["Nothing yet", { list: [] }],
];

export default function MeetingsPreview() {
  const client = useQueryClient();
  useState(() => {
    for (const [, one] of OPEN) {
      const key = ["meeting", one.id];
      client.setQueryDefaults(key, { staleTime: Infinity, gcTime: Infinity });
      client.setQueryData(key, one);
    }
    return true;
  });
  const [key] = useState(() => performance.now());
  return (
    <main className="design-page">
      <h1 className="mb-5 text-lg font-medium">Meetings · invented ones</h1>
      <div className="grid gap-4 lg:grid-cols-2">
        {PAGES.map(([name, fixture, docked]) => (
          <figure key={name} className="min-w-0">
            <figcaption className="meta mb-1">{name}</figcaption>
            <div
              className="flex h-[640px] overflow-hidden rounded-xl border border-line bg-bg"
              style={docked ? { maxWidth: 390 } : undefined}
            >
              <MeetingsPage
                docked={docked}
                fixture={fixture}
                onAsk={async () => false}
                onRecord={() => {}}
              />
            </div>
          </figure>
        ))}
        {OPEN.map(([name, one, moment]) => (
          <figure key={one.id} className="min-w-0">
            <figcaption className="meta mb-1">{name}</figcaption>
            <div className="h-[560px] overflow-hidden rounded-xl border border-line">
              <MeetingBody
                id={one.id}
                name={one.title}
                moment={moment && { ...moment, key }}
              />
            </div>
          </figure>
        ))}
      </div>
    </main>
  );
}
