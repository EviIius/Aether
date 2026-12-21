import { lazy, Suspense, useEffect, useId, useRef, useState } from "react";
import { Check, X } from "lucide-react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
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
import { modelLabel } from "@/lib/chat-presentation";
import { useUI } from "@/stores/ui";
import {
  controlsKey,
  useControlDrafts,
  type ControlDraft,
} from "@/stores/control-drafts";
import {
  SamplingFields,
  samplingDraft,
  samplingParams,
  samplingValid,
} from "./SamplingFields";
import { segments } from "@/lib/segments";
const PresetEditor = lazy(() => import("./PresetEditor"));
type SaveResult = unknown;
const signature = (d: ControlDraft) =>
  JSON.stringify([d.values, d.useDefault ? null : d.prompt, d.reasoning]);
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
  const key = controlsKey(
      chat?.id,
      model?.connection_id,
      model?.model_id,
      defaultsOnly,
    ),
    query = useQueryClient();
  const initialParams = defaultsOnly
    ? (model?.params_defaults ?? {})
    : (chat?.params ?? draftParams ?? {});
  const initialPrompt = chat?.system_prompt ?? draftPrompt;
  const initial: ControlDraft = {
    values: samplingDraft(initialParams),
    defaultValues: samplingDraft(model?.params_defaults ?? {}),
    prompt: initialPrompt ?? "",
    useDefault: initialPrompt == null,
    reasoning:
      typeof initialParams.reasoning === "string"
        ? initialParams.reasoning
        : "default",
    context: String(model?.context_length ?? 8192),
    preset: initialPreset,
  };
  const kept = useControlDrafts.getState().drafts[key];
  const sourceReasoning =
    typeof initialParams.reasoning === "string"
      ? initialParams.reasoning
      : "default";
  const restored =
    kept && kept.sourceReasoning !== sourceReasoning
      ? {
          ...kept,
          draft: { ...kept.draft, reasoning: sourceReasoning },
          baseline: JSON.stringify([
            ...(JSON.parse(kept.baseline) as unknown[]).slice(0, 2),
            sourceReasoning,
          ]),
        }
      : kept;
  const [draft, setDraft] = useState(restored?.draft ?? initial),
    [baseline, setBaseline] = useState(
      restored?.baseline ?? signature(initial),
    ),
    [contextBaseline, setContextBaseline] = useState(
      kept?.contextBaseline ?? initial.context,
    ),
    [saved, setSaved] = useState(false),
    [busy, setBusy] = useState(false),
    [defaultsBaseline, setDefaultsBaseline] = useState(
      kept?.defaultsBaseline ?? JSON.stringify(initial.defaultValues),
    ),
    [editor, setEditor] = useState(false),
    [presetOpen, setPresetOpen] = useState(false);
  const externalReasoning =
    typeof initialParams.reasoning === "string"
      ? initialParams.reasoning
      : "default";
  const previousReasoning = useRef(externalReasoning);
  useEffect(() => {
    if (externalReasoning === previousReasoning.current) return;
    previousReasoning.current = externalReasoning;
    setDraft((old) => ({ ...old, reasoning: externalReasoning }));
    setBaseline((old) => {
      const [values, prompt] = JSON.parse(old) as [
        ControlDraft["values"],
        string | null,
      ];
      return JSON.stringify([values, prompt, externalReasoning]);
    });
  }, [externalReasoning]);
  const choosePreset = useUI((s) => s.choosePreset);
  useEffect(() => {
    if (choosePreset && !defaultsOnly) {
      setPresetOpen(true);
      useUI.getState().set({ choosePreset: false });
    }
  }, [choosePreset, defaultsOnly]);
  const chatDirty = signature(draft) !== baseline,
    defaultsDirty =
      !defaultsOnly && JSON.stringify(draft.defaultValues) !== defaultsBaseline,
    dirty = chatDirty || defaultsDirty,
    contextDirty = draft.context !== contextBaseline;
  useEffect(() => {
    useControlDrafts.getState().keep(
      key,
      dirty || contextDirty
        ? {
            draft,
            baseline,
            contextBaseline,
            defaultsBaseline,
            sourceReasoning,
          }
        : undefined,
    );
  }, [
    key,
    draft,
    baseline,
    contextBaseline,
    defaultsBaseline,
    sourceReasoning,
    dirty,
    contextDirty,
  ]);
  useEffect(() => {
    if (!saved) return;
    const timer = setTimeout(() => setSaved(false), 1500);
    return () => clearTimeout(timer);
  }, [saved]);
  const presets = useQuery({
    queryKey: ["presets", ...queryScope],
    queryFn: () => request<Preset[]>("/presets"),
    enabled: !defaultsOnly,
  });
  const change = (patch: Partial<ControlDraft>) => {
    setSaved(false);
    setDraft((d) => ({ ...d, ...patch }));
  };
  const params: Params = {
    ...samplingParams(draft.values),
    ...(draft.reasoning !== "default" ? { reasoning: draft.reasoning } : {}),
  };
  const valid = samplingValid(draft.values),
    limit = model?.context_limit ?? model?.context_max,
    context = Number(draft.context);
  const validContext =
    !!draft.context.trim() &&
    Number.isSafeInteger(context) &&
    context >= 1024 &&
    (!limit || context <= limit);
  const save = async () => {
    if (
      busy ||
      !model ||
      !valid ||
      !validContext ||
      !samplingValid(draft.defaultValues ?? {})
    )
      return;
    setBusy(true);
    try {
      if (chatDirty && !imageOnly) {
        const result = defaultsOnly
          ? await onDefaults(params)
          : await onSave(draft.useDefault ? null : draft.prompt, params);
        if (result === false) return;
        setBaseline(signature(draft));
      }
      if (defaultsDirty && !imageOnly) {
        const next = {
          ...samplingParams(draft.defaultValues ?? {}),
          ...(typeof model.params_defaults?.reasoning === "string"
            ? { reasoning: model.params_defaults?.reasoning }
            : {}),
        };
        if ((await onDefaults(next)) === false) return;
        setDefaultsBaseline(JSON.stringify(draft.defaultValues));
      }
      if (contextDirty) {
        if ((await onContext(context)) === false) return;
        setContextBaseline(draft.context);
      }
      setSaved(true);
    } finally {
      setBusy(false);
    }
  };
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
  return (
    <section className="ctl p-5" aria-label="Chat controls">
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
      <fieldset disabled={busy} className="ctl-body min-w-0">
        {drawer && modelLine}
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
                <p role="alert" className="mb-3 text-sm text-danger">
                  Couldn't load presets.{" "}
                  <Button
                    variant="ghost"
                    onClick={() => void presets.refetch()}
                  >
                    Retry
                  </Button>
                </p>
              )}
              <label className="inset-row">
                <span className="inset-row-text">
                  <span className="inset-row-title">System prompt</span>
                  <span className="inset-row-hint">
                    {draft.useDefault
                      ? "Uses your default from Settings"
                      : "Written for this chat"}
                  </span>
                </span>
                <span className="ctl-default">
                  Default
                  <Switch
                    aria-label="Use default system prompt"
                    checked={draft.useDefault}
                    onCheckedChange={(useDefault) => change({ useDefault })}
                  />
                </span>
              </label>
              {!draft.useDefault && (
                <div className="ctl-prompt">
                  <Textarea
                    aria-label="System prompt"
                    placeholder="How should the model behave in this chat?"
                    value={draft.prompt}
                    onChange={(e) => change({ prompt: e.target.value })}
                    className="min-h-24"
                  />
                </div>
              )}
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
              {defaultsOnly ? "Every chat with this model" : "Sampling"}
            </h3>
            <div className="inset-group">
              <SamplingFields
                values={draft.values}
                onChange={(values) => change({ values })}
              />
            </div>
            {!defaultsOnly && (
              <details className="ctl-more">
                <summary>Every chat with this model</summary>
                <p className="ctl-note">
                  Saved model defaults. Explicit chat and preset values take
                  precedence.
                </p>
                <div className="inset-group">
                  <SamplingFields
                    prefix="model-sampling"
                    labelPrefix="Model "
                    values={draft.defaultValues ?? {}}
                    onChange={(defaultValues) => change({ defaultValues })}
                  />
                </div>
              </details>
            )}
          </div>
        )}
        <fieldset disabled={busy} className="ctl-section">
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
                onChange={(e) => change({ context: e.target.value })}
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
        <footer className="ctl-foot sticky bottom-0 -mx-5 -mb-5 flex flex-col gap-2 border-t border-line bg-surface px-5 pt-4 pb-5">
          {(dirty || contextDirty) && (
            <p className="ctl-unsaved" role="status">
              Unsaved changes
            </p>
          )}
          <Button
            aria-label={
              defaultsOnly ? "Save as model defaults" : "Save settings"
            }
            disabled={
              !model ||
              !valid ||
              !validContext ||
              (!dirty && !contextDirty) ||
              busy ||
              !samplingValid(draft.defaultValues ?? {}) ||
              (imageOnly && !contextDirty)
            }
            onClick={() => void save()}
          >
            {saved ? (
              <>
                <Check className="size-4" />
                Saved
              </>
            ) : busy ? (
              "Saving…"
            ) : defaultsOnly ? (
              "Save as model defaults"
            ) : (
              "Save settings"
            )}
          </Button>
          <Button
            variant="ghost"
            disabled={!model || busy || imageOnly}
            onClick={() => change({ values: {} })}
          >
            Reset to model defaults
          </Button>
        </footer>
      </fieldset>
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
