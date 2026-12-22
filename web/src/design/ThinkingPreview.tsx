/** The thinking slider in every palette, and for each kind of model. Open at
 * /design?thinking. */
import { useState } from "react";
import { ThinkingSlider } from "@/components/chat/ThinkingSlider";
import { PALETTES } from "@/lib/palettes";
import type { Model } from "@/lib/api";

const QWEN4: Model["reasoning"] = {
  options: ["off", "low", "medium", "high", "xhigh", "max"],
  default: "high",
};
const KINDS: [string, Model["reasoning"], string | undefined][] = [
  ["Six levels", QWEN4, undefined],
  [
    "Three levels",
    { options: ["low", "medium", "high"], default: "medium" },
    "high",
  ],
  [
    "The model decides",
    { options: ["off", "low", "medium", "high"], default: null },
    undefined,
  ],
  ["On or off", { options: ["off", "on"], default: "on" }, undefined],
];

function Sample({
  label,
  reasoning,
  start,
}: {
  label: string;
  reasoning: Model["reasoning"];
  start?: string;
}) {
  const [value, setValue] = useState<string | null | undefined>(start);
  return (
    <div className="inset-group">
      <ThinkingSlider
        label={label}
        reasoning={reasoning}
        value={value}
        onChange={setValue}
      />
    </div>
  );
}

export default function ThinkingPreview() {
  return (
    <main className="design-page space-y-8">
      <h1 className="text-lg font-medium">Thinking slider</h1>
      <section aria-label="Kinds of model" className="grid max-w-md gap-4">
        {KINDS.map(([label, reasoning, start]) => (
          <Sample
            key={label}
            label={label}
            reasoning={reasoning}
            start={start}
          />
        ))}
      </section>
      <section aria-label="Every palette" className="grid gap-4 md:grid-cols-2">
        {PALETTES.flatMap((palette) =>
          palette.modes.map((mode) => (
            <div
              key={palette.id + mode}
              data-palette={palette.id}
              data-theme={mode}
              className="space-y-3 rounded-xl p-4"
              style={{ background: "var(--bg)", color: "var(--text)" }}
            >
              <Sample
                label={`${palette.name}, ${mode}`}
                reasoning={QWEN4}
                start="low"
              />
              <Sample
                label={`${palette.name}, ${mode}, top`}
                reasoning={QWEN4}
                start="max"
              />
            </div>
          )),
        )}
      </section>
    </main>
  );
}
