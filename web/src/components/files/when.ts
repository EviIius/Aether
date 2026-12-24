/** "Today, 2:05 PM", "Mon, 2:05 PM", "Nov 3", "Nov 3, 2025". */
export function when(iso: string, now = new Date()) {
  const at = new Date(iso);
  const day = (value: Date) =>
    new Date(value.getFullYear(), value.getMonth(), value.getDate()).getTime();
  const days = Math.round((day(now) - day(at)) / 86_400_000);
  const time = at.toLocaleTimeString(undefined, {
    hour: "numeric",
    minute: "2-digit",
  });
  if (days === 0) return `Today, ${time}`;
  if (days === 1) return `Yesterday, ${time}`;
  if (days > 1 && days < 7)
    return `${at.toLocaleDateString(undefined, { weekday: "short" })}, ${time}`;
  return at.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    ...(at.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}),
  });
}
