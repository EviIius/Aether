import {
  Book,
  Briefcase,
  Car,
  ChartColumn,
  CodeXml,
  Dumbbell,
  Folder as FolderIcon,
  Gamepad2,
  GraduationCap,
  Hammer,
  HeartPulse,
  House,
  Music,
  NotebookText,
  Palette,
  Plane,
  Sprout,
  Users,
  Utensils,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import type { Folder, ProjectIcon as Name } from "@/lib/projects";

/** In the order they're offered. */
export const ICONS: { id: Name; label: string; Icon: LucideIcon }[] = [
  { id: "folder", label: "Folder", Icon: FolderIcon },
  { id: "briefcase", label: "Work", Icon: Briefcase },
  { id: "home", label: "Home", Icon: House },
  { id: "school", label: "School", Icon: GraduationCap },
  { id: "book", label: "Reading", Icon: Book },
  { id: "notes", label: "Notes", Icon: NotebookText },
  { id: "chart", label: "Numbers", Icon: ChartColumn },
  { id: "code", label: "Code", Icon: CodeXml },
  { id: "money", label: "Money", Icon: Wallet },
  { id: "people", label: "People", Icon: Users },
  { id: "plane", label: "Travel", Icon: Plane },
  { id: "car", label: "Car", Icon: Car },
  { id: "health", label: "Health", Icon: HeartPulse },
  { id: "fitness", label: "Fitness", Icon: Dumbbell },
  { id: "food", label: "Food", Icon: Utensils },
  { id: "garden", label: "Garden", Icon: Sprout },
  { id: "tools", label: "Tools", Icon: Hammer },
  { id: "art", label: "Art", Icon: Palette },
  { id: "music", label: "Music", Icon: Music },
  { id: "game", label: "Games", Icon: Gamepad2 },
];
const BY_NAME = Object.fromEntries(
  ICONS.map(({ id, Icon }) => [id, Icon]),
) as Record<Name, LucideIcon>;

/** A project's icon in its colour; on a tile where it stands for the project on its own. */
export function ProjectIcon({
  look,
  tile = false,
}: {
  look: Pick<Folder, "icon" | "color">;
  tile?: boolean;
}) {
  const Icon = BY_NAME[look.icon ?? "folder"] ?? FolderIcon;
  return (
    <span
      className={tile ? "project-icon project-tile" : "project-icon"}
      data-color={look.color ?? "gray"}
      aria-hidden="true"
    >
      <Icon />
    </span>
  );
}
