/** What an editor has written down about itself: its panels, its recent colors, its theme. Its page
 * can keep nothing, so it's kept here, for this browser. */
const MOST = 1_500_000;
const keyOf = (app: string) => `aether-craft-${app}`;

export function settingsOf(app: string): Record<string, string> {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(keyOf(app)) ?? "{}");
    return kept && typeof kept === "object"
      ? (kept as Record<string, string>)
      : {};
  } catch {
    return {};
  }
}

export function keepSetting(app: string, key: string, value: string | null) {
  const all = settingsOf(app);
  if (value === null) delete all[key];
  else all[key] = value;
  const said = JSON.stringify(all);
  if (said.length > MOST) return;
  try {
    localStorage.setItem(keyOf(app), said);
  } catch {
    /* It starts as new the next time. */
  }
}
