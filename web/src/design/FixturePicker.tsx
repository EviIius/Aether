import { useState } from "react";
import { ModelPicker } from "@/components/app/ModelPicker";
import type { Model } from "@/lib/api";

const thinker: Model = {
  connection_id: "design",
  model_id: "fake-thinker",
  display_name: "Fake 35B",
  loaded: true,
  chat_capable: true,
  embedding: false,
  hidden: false,
  vision: true,
  tools: true,
  params_defaults: {},
  context_length: 65536,
  context_limit: 65536,
  reasoning: {
    options: ["off", "minimal", "low", "medium", "high", "xhigh", "max"],
  },
};

/** The message box's model pill with an invented model, for the design pages. */
export function FixturePicker({
  models = [thinker],
  level = "high",
  onLevel,
}: {
  models?: Model[];
  level?: string | null;
  onLevel?: (level: string | null) => void;
}) {
  const [current, choose] = useState(models[0]);
  const [value, setValue] = useState<string | null>(level);
  return (
    <ModelPicker
      models={models}
      current={current}
      onChoose={choose}
      thinkValue={value}
      onThinkChange={(next) => {
        setValue(next);
        onLevel?.(next);
      }}
    />
  );
}
