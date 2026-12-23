import { createContext } from "react";
import type { components } from "./api-types";

/* Projects (SPEC §F22): chats that share instructions and files. The API still calls them
   folders, which is what they began as. */

export type Folder = components["schemas"]["Folder"];
export type Project = components["schemas"]["Project"];
export type ProjectFile = components["schemas"]["ProjectFile"];
export type ProjectIcon = NonNullable<Folder["icon"]>;
export type ProjectColor = NonNullable<Folder["color"]>;

export const projectPath = (id: string) => `/p/${id}`;

/** The project of the open chat, for what's inside an answer. */
export const ChatProject = createContext<Folder | undefined>(undefined);

export const COLORS: { id: ProjectColor; label: string }[] = [
  { id: "gray", label: "Gray" },
  { id: "red", label: "Red" },
  { id: "orange", label: "Orange" },
  { id: "yellow", label: "Yellow" },
  { id: "green", label: "Green" },
  { id: "teal", label: "Teal" },
  { id: "blue", label: "Blue" },
  { id: "purple", label: "Purple" },
  { id: "pink", label: "Pink" },
];

/** What a name says about the project, for the icon it starts with. */
const GUESSES: [ProjectIcon, ProjectColor, RegExp][] = [
  [
    "plane",
    "blue",
    /\b(?:travel|trips?|vacation|holidays?|flights?|itinerary|visit)\b/,
  ],
  [
    "garden",
    "green",
    /\b(?:gardens?|gardening|plants?|planting|yard|lawn|compost|seeds?|farm)\b/,
  ],
  [
    "food",
    "orange",
    /\b(?:recipes?|cooking|meals?|food|restaurants?|baking|menu)\b/,
  ],
  [
    "health",
    "red",
    /\b(?:health|medical|doctor|medicine|therapy|sleep|nutrition|dentist)\b/,
  ],
  [
    "fitness",
    "red",
    /\b(?:fitness|gym|workouts?|training plan|running|marathon|yoga|cycling)\b/,
  ],
  [
    "money",
    "green",
    /\b(?:money|budgets?|tax|taxes|finances?|invest(?:ing|ments?)?|savings?|bills|insurance|mortgage)\b/,
  ],
  ["car", "gray", /\b(?:cars?|truck|van|motorcycle|vehicle)\b/],
  [
    "tools",
    "orange",
    /\b(?:remodel|renovation|repairs?|diy|woodwork(?:ing)?|build(?:ing)?|workshop|fix)\b/,
  ],
  [
    "home",
    "teal",
    /\b(?:home|house|apartment|moving|family|household|kitchen|rent)\b/,
  ],
  [
    "school",
    "purple",
    /\b(?:school|class(?:es)?|course|homework|study|studies|exams?|college|university|thesis|lessons?|learn(?:ing)?)\b/,
  ],
  [
    "code",
    "blue",
    /\b(?:code|coding|software|app|website|python|api|github|programming|dev)\b/,
  ],
  [
    "chart",
    "blue",
    /\b(?:data|metrics|analytics|reports?|reporting|dashboard|numbers|sales|risk|research)\b/,
  ],
  [
    "book",
    "yellow",
    /\b(?:books?|reading|novel|writing|story|stories|memoir|essays?|blog)\b/,
  ],
  [
    "art",
    "pink",
    /\b(?:art|design|drawing|painting|photos?|photography|logo|branding)\b/,
  ],
  [
    "music",
    "purple",
    /\b(?:music|songs?|guitar|piano|band|album|playlist|podcast)\b/,
  ],
  ["game", "purple", /\b(?:games?|gaming|campaign|d&d|chess)\b/],
  [
    "people",
    "pink",
    /\b(?:wedding|party|birthday|team|club|committee|friends|people|hiring|event)\b/,
  ],
  ["notes", "yellow", /\b(?:notes?|journal|minutes|ideas|lists?)\b/],
  [
    "briefcase",
    "gray",
    /\b(?:work|job|business|clients?|office|meetings?|company|career|quarter|contracts?)\b/,
  ],
];

/** An icon and colour to start with, from the words of the name. The first word that says
 * something decides: a "Trip budget" is a trip. */
export function guessLook(
  name: string,
): { icon: ProjectIcon; color: ProjectColor } | undefined {
  const text = name.toLowerCase();
  let best: { at: number; icon: ProjectIcon; color: ProjectColor } | undefined;
  for (const [icon, color, words] of GUESSES) {
    const at = text.search(words);
    if (at >= 0 && (!best || at < best.at)) best = { at, icon, color };
  }
  return best && { icon: best.icon, color: best.color };
}

/** "12 pages · always at hand", and what else there is to say about a file. */
export function fileFacts(file: ProjectFile) {
  if (file.status === "reading") return "Reading it…";
  if (file.status === "failed") return file.problem ?? "Couldn't be read";
  const size =
    file.pages && file.pages > 1
      ? `${file.pages.toLocaleString()} pages`
      : file.tokens
        ? words(file.tokens)
        : "";
  return [size, file.along ? "always at hand" : "looked up when needed"]
    .filter(Boolean)
    .join(" · ");
}

/** Tokens as words, near enough: "1,200 words". */
export function words(tokens: number) {
  const count = tokens * 0.75;
  const step =
    count < 100 ? 10 : count < 1000 ? 50 : count < 10_000 ? 100 : 1000;
  return `${Math.max(10, Math.round(count / step) * step).toLocaleString()} words`;
}

/** When a chat was last used, as short as it can be: "5:12 PM", "Yesterday", "Mon", "Dec 3". */
export function lately(iso: string, now = new Date()) {
  const at = new Date(iso);
  const day = (value: Date) =>
    new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime();
  const days = Math.round((day(now) - day(at)) / 86_400_000);
  if (days <= 0)
    return at.toLocaleTimeString(undefined, {
      hour: "numeric",
      minute: "2-digit",
    });
  if (days === 1) return "Yesterday";
  if (days < 7) return at.toLocaleDateString(undefined, { weekday: "short" });
  return at.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    ...(at.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}

/** What's said before a project is deleted. */
export function goodbye(project: Folder) {
  const chats =
    project.count === 1
      ? "Its chat goes back to your history."
      : project.count
        ? `Its ${project.count.toLocaleString()} chats go back to your history.`
        : "";
  const own = [project.instructions && "instructions", project.files && "files"]
    .filter(Boolean)
    .join(" and ");
  const gone =
    own &&
    `Its ${own} are deleted${project.files ? ", except files that are in your Library too" : ""}.`;
  return [chats, gone].filter(Boolean).join(" ") || "There's nothing in it.";
}
