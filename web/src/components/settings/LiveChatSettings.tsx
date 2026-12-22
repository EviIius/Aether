import { lazy, Suspense, useEffect, useId, useRef, useState } from "react";
import {
  Brain,
  Check,
  ChevronDown,
  Scale,
  Sparkles,
  Undo2,
  X,
  Zap,
} from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectSeparator,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { Switch } from "@/components/ui/switch";
import { IconButton } from "@/components/app/IconButton";
import {
  api,
  type Chat,
  type Model,
  type Params,
  type Preset,
} from "@/lib/api";
import { modelLabel, thinkingName } from "@/lib/chat-presentation";
import { Autosaver, type SaveState } from "@/lib/autosave";
import {
  thinkingMode,
  thinkingModes,
  type ThinkingMode,
} from "@/lib/thinking-modes";
import { useUI } from "@/stores/ui";
import {
  controlsKey,
  useControlDrafts,
  type ControlDraft,
} from "@/stores/control-drafts";
import {
  SamplingFields,
  samplingDraft,
  samplingError,
  samplingParams,
  samplingValid,
  type SamplingKey,
} from "./SamplingFields";
import { segments } from "@/lib/segments";
const PresetEditor = lazy(() => import("./PresetEditor"));
type SaveResult = unknown;
type Change = { draft: ControlDraft; undo?: boolean };

const EVERYDAY: SamplingKey[] = ["temperature", "max_tokens"];
const ADVANCED: SamplingKey[] = ["top_p", "top_k", "seed"];
const MODE_ICONS: Record<ThinkingMode["id"], typeof Zap> = {
  quick: Zap,
  balanced: Scale,
  deep: Brain,
  ultra: Sparkles,
};

/** What each of the three saves sends, to compare a draft with what's saved. */
const chatPart = (d: ControlDraft) =>
  JSON.stringify([d.values, d.useDefault ? null : d.prompt, d.reasoning]);
const modelPart = (d: ControlDraft) => JSON.stringify(d.defaultValues ?? {});
const differs = (a: ControlDraft, b: ControlDraft) =>
  chatPart(a) !== chatPart(b) ||
  modelPart(a) !== modelPart(b) ||
  a.context !== b.context;
const chatParams = (d: ControlDraft): Params => ({
  ...samplingParams(d.values),
  ...(d.reasoning !== "default" ? { reasoning: d.reasoning } : {}),
});

/** Chat controls (and, with `defaultsOnly`, a model's defaults in Settings). Every change
 * saves itself: a tap at once, typing when it settles or the field is left. Undo steps
 * back through what was saved while the panel is open. */
export function LiveChatSettings({
  chat,
  model,
  onSave,
  onDefaults,
  onContext,
  draftParams,
  draftPrompt,
  defaultsOnly = false,
  drawer = false,
  request = api,
  queryScope = [],
  initialPreset = "none",
  imageOnly = false,
}: {
  chat?: Chat;
  model?: Model;
  onSave: (prompt: string | null, params: Params) => SaveResult;
  onDefaults: (params: Params) => SaveResult;
  onContext: (context: number) => SaveResult;
  draftParams?: Params;
  draftPrompt?: string | null;
  defaultsOnly?: boolean;
  drawer?: boolean;
  request?: typeof api;
  queryScope?: string[];
  initialPreset?: string;
  imageOnly?: boolean;
}) {
  const contextId = useId();
  const query = useQueryClient();
  const key = controlsKey(
    chat?.id,
    model?.connection_id,
    model?.model_id,
    defaultsOnly,
  );
  const initialParams = defaultsOnly
    ? (model?.params_defaults ?? {})
    : (chat?.params ?? draftParams ?? {});
  const sourceReasoning =
    typeof initialParams.reasoning === "string"
      ? initialParams.reasoning
      : "default";
  const [start] = useState(() => {
    const prompt = chat?.system_prompt ?? draftPrompt;
    const saved: ControlDraft = {
      values: samplingDraft(initialParams),
      defaultValues: samplingDraft(model?.params_defaults ?? {}),
      prompt: prompt ?? "",
      useDefault: prompt == null,
      reasoning: sourceReasoning,
      context: String(model?.context_length ?? 8192),
      preset: initialPreset,
    };
    const kept = useControlDrafts.getState().drafts[key];
    if (!kept) return { draft: saved, saved };
    // Thinking changed in Tools meanwhile: that choice is the newer one.
    return kept.sourceReasoning === sourceReasoning
      ? { draft: kept.draft, saved: kept.saved }
      : {
          draft: { ...kept.draft, reasoning: sourceReasoning },
          saved: { ...kept.saved, reasoning: sourceReasoning },
        };
  });
  const [draft, setDraft] = useState(start.draft);
  const [saved, setSaved] = useState(start.saved);
  const [history, setHistory] = useState<ControlDraft[]>([]);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [editor, setEditor] = useState(false);
  const [presetOpen, setPresetOpen] = useState(false);
  // The newest draft and saved values, for saves that finish between renders.
  const newest = useRef(start.draft);
  const stored = useRef(start.saved);

  const limit = model?.context_limit ?? model?.context_max;
  const contextValid = (value: string) => {
    const tokens = Number(value);
    return (
      !!value.trim() &&
      Number.isSafeInteger(tokens) &&
      tokens >= 1024 &&
      (!limit || tokens <= limit)
    );
  };
  const draftValid = (d: ControlDraft) =>
    samplingValid(d.values) &&
    samplingValid(d.defaultValues ?? {}) &&
    contextValid(d.context);

  const write = async ({ draft: next, undo }: Change): Promise<boolean> => {
    if (!model) return false;
    const before = stored.current;
    const settle = (patch: Partial<ControlDraft>) => {
      stored.current = { ...stored.current, ...patch };
      setSaved(stored.current);
    };
    if (chatPart(next) !== chatPart(stored.current) && !imageOnly) {
      const ok = defaultsOnly
        ? await onDefaults(chatParams(next))
        : await onSave(next.useDefault ? null : next.prompt, chatParams(next));
      if (ok === false) return false;
      settle({
        values: next.values,
        prompt: next.prompt,
        useDefault: next.useDefault,
        reasoning: next.reasoning,
        preset: next.preset,
      });
    }
    if (
      !defaultsOnly &&
      !imageOnly &&
      modelPart(next) !== modelPart(stored.current)
    ) {
      const thinking = model.params_defaults?.reasoning;
      const ok = await onDefaults({
        ...samplingParams(next.defaultValues ?? {}),
        ...(typeof thinking === "string" ? { reasoning: thinking } : {}),
      });
      if (ok === false) return false;
      settle({ defaultValues: next.defaultValues });
    }
    if (next.context !== stored.current.context) {
      if ((await onContext(Number(next.context))) === false) return false;
      settle({ context: next.context });
    }
    if (!undo && differs(before, stored.current))
      setHistory((old) => [...old.slice(-19), before]);
    // The panel may be closed by now, so the kept copy is cleared here too.
    if (!differs(newest.current, stored.current))
      useControlDrafts.getState().keep(key, undefined);
    return true;
  };
  const latestWrite = useRef(write);
  useEffect(() => {
    latestWrite.current = write;
  });
  const [saver] = useState(
    () =>
      new Autosaver<Change>(
        (change) => latestWrite.current(change),
        setSaveState,
      ),
  );
  // Closing the panel or changing chats saves what was still settling; opening it again
  // tries once more to save what failed.
  const [retry] = useState(
    () =>
      !!model && differs(start.draft, start.saved) && draftValid(start.draft),
  );
  useEffect(() => {
    if (retry) saver.push({ draft: newest.current });
    return () => void saver.flush();
  }, [saver, retry]);

  const apply = (
    next: ControlDraft,
    delay: number | null = 0,
    undo = false,
  ) => {
    newest.current = next;
    setDraft(next);
    if (model && draftValid(next)) saver.push({ draft: next, undo }, delay);
    else {
      saver.drop();
      setSaveState("idle");
    }
  };
  const change = (patch: Partial<ControlDraft>, delay?: number | null) =>
    apply({ ...newest.current, ...patch }, delay);

  // Thinking chosen in the composer's Tools menu shows here too.
  const previousReasoning = useRef(sourceReasoning);
  useEffect(() => {
    if (sourceReasoning === previousReasoning.current) return;
    previousReasoning.current = sourceReasoning;
    // Our own save coming back round, while a newer choice is on its way.
    if (saver.pending) return;
    newest.current = { ...newest.current, reasoning: sourceReasoning };
    stored.current = { ...stored.current, reasoning: sourceReasoning };
    setDraft(newest.current);
    setSaved(stored.current);
  }, [sourceReasoning, saver]);

  const choosePreset = useUI((s) => s.choosePreset);
  useEffect(() => {
    if (choosePreset && !defaultsOnly) {
      setPresetOpen(true);
      useUI.getState().set({ choosePreset: false });
    }
  }, [choosePreset, defaultsOnly]);

  const dirty = differs(draft, saved);
  const valid = draftValid(draft);
  const stuck = dirty && (!valid || saveState === "failed");
  useEffect(() => {
    useControlDrafts
      .getState()
      .keep(key, dirty ? { draft, saved, sourceReasoning, stuck } : undefined);
  }, [key, draft, saved, sourceReasoning, dirty, stuck]);

  // "Saved" says so for a moment, then the line goes back to its quiet self.
  useEffect(() => {
    if (saveState !== "saved") return;
    const timer = setTimeout(() => setSaveState("idle"), 2400);
    return () => clearTimeout(timer);
  }, [saveState]);

  const undo = () => {
    if (stuck) {
      saver.drop();
      setSaveState("idle");
      newest.current = saved;
      setDraft(saved);
      return;
    }
    const previous = history.at(-1);
    if (!previous) return;
    setHistory(history.slice(0, -1));
    apply(previous, 0, true);
  };

  const presets = useQuery({
    queryKey: ["presets", ...queryScope],
    queryFn: () => request<Preset[]>("/presets"),
    enabled: !defaultsOnly,
  });
  useEffect(() => {
    const escape = (event: KeyboardEvent) => {
      if (
        event.key === "Escape" &&
        !event.defaultPrevented &&
        !document.querySelector(
          '[data-slot="select-content"], [data-slot="dialog-content"], [data-slot="dropdown-menu-content"]',
        )
      )
        useUI.getState().set({ panel: false });
    };
    window.addEventListener("keydown", escape);
    return () => window.removeEventListener("keydown", escape);
  }, []);

  const params = chatParams(draft);
  const context = Number(draft.context);
  const validContext = contextValid(draft.context);
  const modes =
    defaultsOnly || imageOnly ? [] : thinkingModes(model?.reasoning);
  const mode = thinkingMode(model?.reasoning, draft.reasoning);
  const levels = model?.reasoning?.options ?? [];
  const advancedSet = ADVANCED.filter(
    (name) => draft.values[name] !== undefined,
  ).length;
  const modelSet = Object.keys(draft.defaultValues ?? {}).length;
  const atDefaults =
    !Object.keys(draft.values).length &&
    (defaultsOnly || draft.reasoning === "default");
  const modelLine = (
    <p className="ctl-model" aria-label="Settings model">
      <span
        className="ctl-model-led"
        data-loaded={model?.loaded || undefined}
      />
      <span className="truncate">
        {model ? modelLabel(model) : "Choose a model"}
      </span>
    </p>
  );
  const status = !valid
    ? "Fix the marked value to save it"
    : saveState === "failed"
      ? "Couldn’t save"
      : saveState === "saving" || saveState === "waiting"
        ? "Saving…"
        : saveState === "saved"
          ? "Saved"
          : "Changes save themselves";
  return (
    <section
      className="ctl p-5"
      aria-label="Chat controls"
      onBlur={() => {
        if (saver.pending) void saver.flush();
      }}
      onKeyDown={(event) => {
        if (
          event.key === "Enter" &&
          (event.target as HTMLElement).tagName === "INPUT"
        )
          void saver.flush();
      }}
    >
      {!drawer && (
        <header className="ctl-head sticky top-0 z-10 -mx-5 -mt-5 mb-5 flex items-center justify-between gap-3 bg-surface px-5 py-3">
          <div className="min-w-0">
            <h2 className="ctl-title">
              {defaultsOnly ? "Model defaults" : "Chat controls"}
            </h2>
            {modelLine}
          </div>
          {!defaultsOnly && (
            <IconButton
              label="Close chat controls"
              onClick={() => useUI.getState().set({ panel: false })}
            >
              <X />
            </IconButton>
          )}
        </header>
      )}
      <div className="ctl-body min-w-0">
        {drawer && modelLine}
        {modes.length > 0 && (
          <div className="ctl-section">
            <h3 className="micro-label">Mode</h3>
            <div
              className="ctl-modes"
              data-segments
              ref={segments}
              role="group"
              aria-label="Mode"
              data-mode={mode?.id}
            >
              {modes.map((item) => {
                const Icon = MODE_ICONS[item.id];
                return (
                  <button
                    key={item.id}
                    type="button"
                    aria-pressed={mode?.id === item.id}
                    onClick={() =>
                      change({ reasoning: item.level ?? "default" })
                    }
                  >
                    <Icon aria-hidden />
                    {item.label}
                  </button>
                );
              })}
            </div>
            <p className="ctl-note ctl-mode-note" key={mode?.id ?? "custom"}>
              {mode?.hint ??
                `Thinking is set to ${thinkingName(draft.reasoning, levels)}, from Tools.`}
            </p>
          </div>
        )}
        {!defaultsOnly && !imageOnly && (
          <div className="ctl-section">
            <h3 className="micro-label">This chat</h3>
            <div className="inset-group">
              <label className="inset-row">
                <span className="inset-row-title">Preset</span>
                <Select
                  open={presetOpen}
                  onOpenChange={setPresetOpen}
                  value={draft.preset}
                  onValueChange={(id) => {
                    if (id === "save") {
                      setEditor(true);
                      return;
                    }
                    if (id === "manage") {
                      useUI
                        .getState()
                        .set({ settings: true, settingsPane: "Presets" });
                      return;
                    }
                    const p = presets.data?.find((p) => p.id === id);
                    change({
                      preset: id,
                      reasoning:
                        typeof p?.params?.reasoning === "string"
                          ? p.params!.reasoning
                          : "default",
                      values: samplingDraft(p?.params ?? {}),
                      prompt: p?.system_prompt ?? "",
                      useDefault: p?.system_prompt == null,
                    });
                  }}
                >
                  <SelectTrigger aria-label="Preset" className="ctl-select">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="none">None</SelectItem>
                    {presets.data?.map((p) => (
                      <SelectItem key={p.id} value={p.id}>
                        {p.name}
                      </SelectItem>
                    ))}
                    <SelectSeparator />
                    <SelectItem value="save" disabled={!valid}>
                      Save as preset…
                    </SelectItem>
                    <SelectItem value="manage">Manage presets…</SelectItem>
                  </SelectContent>
                </Select>
              </label>
              {presets.isError && (
                <p role="alert" className="px-3.5 py-2 text-sm text-danger">
                  Couldn't load presets.{" "}
                  <Button
                    variant="ghost"
                    onClick={() => void presets.refetch()}
                  >
                    Retry
                  </Button>
                </p>
              )}
              <Collapsible open={!draft.useDefault}>
                <label className="inset-row">
                  <span className="inset-row-text">
                    <span className="inset-row-title">Own instructions</span>
                    <span className="inset-row-hint">
                      {draft.useDefault
                        ? "Uses your system prompt from Settings"
                        : "Replace your system prompt in this chat"}
                    </span>
                  </span>
                  <Switch
                    aria-label="Own instructions for this chat"
                    checked={!draft.useDefault}
                    onCheckedChange={(own) => change({ useDefault: !own })}
                  />
                </label>
                <CollapsibleContent>
                  <div className="ctl-prompt">
                    <Textarea
                      aria-label="System prompt"
                      placeholder="How should the model behave in this chat?"
                      value={draft.prompt}
                      onChange={(e) => change({ prompt: e.target.value }, 1200)}
                      className="min-h-24"
                    />
                  </div>
                </CollapsibleContent>
              </Collapsible>
            </div>
          </div>
        )}
        {imageOnly ? (
          <p className="mb-5 text-sm text-fg-2">
            Image turns use the image engine's settings. Your text model
            settings are kept.
          </p>
        ) : (
          <div className="ctl-section">
            <h3 className="micro-label">
              {defaultsOnly ? "Every chat with this model" : "Answers"}
            </h3>
            <div className="inset-group">
              <SamplingFields
                keys={EVERYDAY}
                values={draft.values}
                onChange={(values, delay) => change({ values }, delay)}
                onCommit={() => void saver.flush()}
              />
              <Collapsible
                className="ctl-more"
                defaultOpen={ADVANCED.some((name) =>
                  samplingError(name, start.draft.values[name]),
                )}
              >
                <CollapsibleTrigger>
                  Advanced sampling
                  {advancedSet > 0 && (
                    <span className="ctl-value" data-custom>
                      {advancedSet} set
                    </span>
                  )}
                  <ChevronDown aria-hidden />
                </CollapsibleTrigger>
                <CollapsibleContent>
                  <SamplingFields
                    keys={ADVANCED}
                    values={draft.values}
                    onChange={(values, delay) => change({ values }, delay)}
                    onCommit={() => void saver.flush()}
                  />
                </CollapsibleContent>
              </Collapsible>
            </div>
          </div>
        )}
        <fieldset className="ctl-section">
          <legend className="micro-label">Context length</legend>
          <div className="inset-group">
            <div className="inset-row">
              <span className="inset-row-text">
                <span className="inset-row-title">Tokens</span>
                <span className="inset-row-hint">
                  For {model ? modelLabel(model) : "this model"} in every chat
                </span>
              </span>
              <Input
                aria-label="Context length"
                type="number"
                min={1024}
                max={limit ?? undefined}
                aria-invalid={!validContext}
                aria-describedby={contextId}
                value={draft.context}
                // Half a number is a valid, tiny context: wait for the field to be left.
                onChange={(e) => change({ context: e.target.value }, null)}
                className="ctl-number"
              />
            </div>
            <div
              className="ctl-segments"
              data-segments
              ref={segments}
              role="group"
              aria-label="Context sizes"
            >
              {[4096, 8192, 16384, 32768, 65536]
                .filter((n) => !limit || n <= limit)
                .map((n) => (
                  <button
                    key={n}
                    type="button"
                    aria-pressed={context === n}
                    onClick={() => change({ context: String(n) })}
                  >
                    {n / 1024}K
                  </button>
                ))}
            </div>
          </div>
          <p
            id={contextId}
            className={`ctl-note ${validContext ? "" : "text-danger"}`}
          >
            {limit
              ? `Configured limit: ${limit / 1024}K tokens.`
              : "Minimum: 1K tokens."}
            {!validContext &&
              " Choose a whole-number context within this limit."}
          </p>
        </fieldset>
        {!defaultsOnly && !imageOnly && (
          <div className="ctl-section">
            <div className="inset-group">
              <Collapsible
                className="ctl-more"
                defaultOpen={!samplingValid(start.draft.defaultValues ?? {})}
              >
                <CollapsibleTrigger>
                  Every chat with this model
                  {modelSet > 0 && (
                    <span className="ctl-value" data-custom>
                      {modelSet} set
                    </span>
                  )}
                  <ChevronDown aria-hidden />
                </CollapsibleTrigger>
                <CollapsibleContent>
                  <p className="ctl-note">
                    This model's own defaults. A value set for a chat or by a
                    preset comes first.
                  </p>
                  <SamplingFields
                    prefix="model-sampling"
                    labelPrefix="Model "
                    values={draft.defaultValues ?? {}}
                    onChange={(defaultValues, delay) =>
                      change({ defaultValues }, delay)
                    }
                    onCommit={() => void saver.flush()}
                  />
                </CollapsibleContent>
              </Collapsible>
            </div>
          </div>
        )}
        <footer className="ctl-foot sticky bottom-0 -mx-5 -mb-5 flex items-center gap-1 border-t border-line bg-surface px-5 py-3">
          <p
            className="ctl-status"
            role="status"
            data-state={!valid ? "invalid" : saveState}
          >
            {valid && saveState === "saved" && <Check aria-hidden />}
            {status}
          </p>
          {valid && saveState === "failed" && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => apply(newest.current)}
            >
              Try again
            </Button>
          )}
          {(history.length > 0 || stuck) && (
            <Button
              variant="ghost"
              size="sm"
              className="ctl-undo"
              onClick={undo}
            >
              <Undo2 aria-hidden />
              Undo
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            aria-label="Reset to model defaults"
            disabled={!model || imageOnly || atDefaults}
            onClick={() =>
              change({
                values: {},
                preset: "none",
                ...(defaultsOnly ? {} : { reasoning: "default" }),
              })
            }
          >
            Reset
          </Button>
        </footer>
      </div>
      {editor && (
        <Suspense fallback={<p role="status">Opening preset editor…</p>}>
          <PresetEditor
            request={request}
            params={params}
            prompt={draft.useDefault ? null : draft.prompt}
            onClose={() => setEditor(false)}
            onSaved={() =>
              void query.invalidateQueries({
                queryKey: ["presets", ...queryScope],
              })
            }
          />
        </Suspense>
      )}
    </section>
  );
}

export function ChatControlsUnavailable({
  failed = false,
  drawer = false,
  retry,
}: {
  failed?: boolean;
  drawer?: boolean;
  retry: () => void;
}) {
  return (
    <section className="p-5" aria-label="Chat controls">
      {!drawer && (
        <header className="mb-5 flex items-center justify-between">
          <h2 className="font-medium">Chat controls</h2>
          <IconButton
            label="Close chat controls"
            onClick={() => useUI.getState().set({ panel: false })}
          >
            <X />
          </IconButton>
        </header>
      )}
      <p role={failed ? "alert" : "status"} className="text-sm text-fg-2">
        {failed ? "Couldn't load chat controls." : "Loading chat controls…"}
      </p>
      {failed && (
        <Button variant="outline" onClick={retry}>
          Retry
        </Button>
      )}
    </section>
  );
}
