import {
  useCallback,
  useState,
  useEffect,
  useRef,
  type ComponentProps,
} from "react";
import { Check, ChevronDown, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  Command,
  CommandInput,
  CommandItem,
  CommandList,
} from "@/components/ui/command";
import {
  Popover,
  PopoverContent,
  PopoverTrigger,
} from "@/components/ui/popover";
import {
  Drawer,
  DrawerContent,
  DrawerTitle,
  DrawerDescription,
} from "@/components/ui/drawer";
import { ThinkingSlider } from "@/components/chat/ThinkingSlider";
import { SheetHead } from "./SheetHead";
import { modelLabel } from "@/lib/chat-presentation";
import { thinkingGlow, thinkingStops, thinkingTag } from "@/lib/thinking";
import { focusBack } from "@/lib/focus-back";
import { modelRows } from "@/lib/model-groups";
import { useUI } from "@/stores/ui";
import { useMediaQuery } from "@/hooks/useMediaQuery";
function GridElement(props: ComponentProps<"div">) {
  return <div {...props} role="grid" aria-label="Models" />;
}
function CellElement(props: ComponentProps<"div">) {
  return <div {...props} role="gridcell" />;
}
function GridSearch(props: ComponentProps<"input">) {
  return <input {...props} aria-haspopup="grid" />;
}
// cmdk fixes listbox/option roles after spreading props. Its asChild slot lets
// this richer picker use a grid: action buttons are cells, never option descendants.
function ModelGrid({
  children,
  tabIndex,
  ...props
}: ComponentProps<typeof CommandList>) {
  return (
    <CommandList {...props} asChild>
      {/* On the element itself: cmdk sets its own over whatever it's given. */}
      <GridElement tabIndex={tabIndex}>{children}</GridElement>
    </CommandList>
  );
}
function ModelChoice({
  children,
  ...props
}: ComponentProps<typeof CommandItem>) {
  return (
    <CommandItem {...props} asChild>
      <CellElement>{children}</CellElement>
    </CommandItem>
  );
}
export type PickerState =
  "ready" | "loading" | "offline" | "empty" | "loading-model";
/** With this many models or fewer, the picker is one plain list: no search box (typing
 * still finds a model on a computer), no filters, no folded variants. */
const FEW = 8;
/** What a model is like, in a few plain words under its name. */
function modelNote(model: import("@/lib/api").Model) {
  return [
    model.loaded == null
      ? "Status unknown"
      : model.loaded
        ? "Loaded"
        : "Not loaded",
    model.context_length
      ? `${(model.context_length / 1024).toFixed(0)}K context`
      : null,
    model.reasoning ? "thinks" : null,
    model.vision ? "sees pictures" : null,
    model.tools ? "uses tools" : null,
  ]
    .filter(Boolean)
    .join(" · ");
}
const choiceValue = (model: import("@/lib/api").Model) =>
  `${model.display_name} ${model.model_id} ${model.connection_id}`.trim();
/** The model and how hard it thinks, in one pill in the message box ("Qwen4 35B High").
 * It opens both choices: a sheet on a phone, a popover on a computer. */
export function ModelPicker({
  state = "ready",
  models,
  current,
  onChoose,
  connections,
  onModelAction,
  loadingModel,
  thinkValue,
  onThinkChange,
}: {
  loadingModel?: string | null;
  thinkValue?: string | null;
  onThinkChange?: (value: string | null) => void;
  state?: PickerState;
  models?: import("@/lib/api").Model[];
  current?: import("@/lib/api").Model;
  connections?: import("@/lib/api").Bootstrap["connections"];
  onChoose?: (model: import("@/lib/api").Model) => void;
  onModelAction?: (model: import("@/lib/api").Model) => Promise<void>;
}) {
  const [open, setOpenState] = useState(false);
  const [filter, setFilter] = useState("All");
  const [search, setSearch] = useState("");
  const [expanded, setExpanded] = useState<string[]>([]);
  const [opening, setOpening] = useState(0);
  const setOpen = useCallback((next: boolean) => {
    // The last search or filter would hide models the next time.
    if (next) {
      setSearch("");
      setFilter("All");
      setExpanded([]);
      setOpening((count) => count + 1);
    }
    setOpenState(next);
  }, []);
  const [more, setMore] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  const pill = useRef<HTMLButtonElement>(null);
  const measure = () => {
    const node = list.current;
    setMore(
      !!node && node.scrollHeight - node.clientHeight - node.scrollTop > 2,
    );
  };
  useEffect(() => {
    const frame = requestAnimationFrame(measure);
    const observer = new ResizeObserver(measure);
    if (list.current) {
      observer.observe(list.current);
      if (list.current.firstElementChild)
        observer.observe(list.current.firstElementChild);
    }
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [open, filter, search, expanded, models]);
  const matches = (model: import("@/lib/api").Model) =>
    filter === "All" ||
    (filter === "Loaded" && model.loaded === true) ||
    (filter === "Vision" && model.vision === true) ||
    (filter === "Reasoning" && !!model.reasoning) ||
    (filter === "Tools" && model.tools === true);
  const available = models?.filter(
    (model) =>
      matches(model) &&
      (modelLabel(model) + " " + model.model_id + " " + model.connection_id)
        .toLocaleLowerCase()
        .includes(search.toLocaleLowerCase()),
  );

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener("workbench:choose-model", show);
    return () => window.removeEventListener("workbench:choose-model", show);
  }, [setOpen]);
  const [busy, setBusy] = useState<string | null>(null),
    [elapsed, setElapsed] = useState(0);
  const started = useRef(0);
  useEffect(() => {
    if (!busy && !loadingModel) return;
    if (loadingModel) started.current = Date.now();
    setElapsed(0);
    const timer = setInterval(
      () => setElapsed(Math.floor((Date.now() - started.current) / 1000)),
      1000,
    );
    return () => clearInterval(timer);
  }, [busy, loadingModel]);
  const phone = useMediaQuery("(max-width: 639px)");
  const previousLoad = useRef(loadingModel);
  const [loadedPulse, setLoadedPulse] = useState<string | null>(null);
  useEffect(() => {
    const loaded = previousLoad.current;
    previousLoad.current = loadingModel;
    if (
      loaded &&
      !loadingModel &&
      models?.some(
        (model) =>
          model.connection_id + model.model_id === loaded &&
          model.loaded === true,
      )
    ) {
      setLoadedPulse(loaded);
    }
  }, [loadingModel, models]);
  useEffect(() => {
    if (!loadedPulse) return;
    const timer = setTimeout(() => setLoadedPulse(null), 200);
    return () => clearTimeout(timer);
  }, [loadedPulse]);
  const loading =
    loadingModel === (current?.connection_id ?? "") + (current?.model_id ?? "");
  const tag = onThinkChange
    ? thinkingTag(current?.reasoning ?? null, thinkValue)
    : undefined;
  const thinks =
    !!onThinkChange && thinkingStops(current?.reasoning ?? null).length > 1;
  const many = (models?.length ?? 0) > FEW;
  const trigger = (
    <Button
      ref={pill}
      type="button"
      variant="ghost"
      className="model-pill"
      aria-label="Choose model"
      data-loading={loading || undefined}
      data-glow={
        tag ? thinkingGlow(current?.reasoning ?? null, thinkValue) : undefined
      }
      title={
        current?.loaded === false ? "Not loaded · loads on send" : undefined
      }
      onClick={phone ? () => setOpen(true) : undefined}
    >
      <span
        data-slot="model-status"
        data-loaded={current?.loaded ?? undefined}
        data-loaded-fresh={
          loadedPulse ===
            (current?.connection_id ?? "") + (current?.model_id ?? "") ||
          undefined
        }
        aria-hidden
      >
        {loading ? <LoaderCircle data-activity="spin" /> : <i />}
      </span>
      <span className="model-pill-name">
        {current
          ? modelLabel(current)
          : state === "loading"
            ? "Loading models…"
            : "Choose model"}
      </span>
      {loadingModel ? (
        <span role="status" className="model-pill-tag">
          Loading… {elapsed}s
        </span>
      ) : (
        tag && (
          <span key={tag} className="model-pill-tag">
            {tag}
          </span>
        )
      )}
    </Button>
  );
  const content = (
    <Command
      // Opened again while it's still fading out, it starts over all the same.
      key={opening}
      shouldFilter={false}
      // The arrow keys start from the model in use, and Enter on its own keeps it.
      defaultValue={current && choiceValue(current)}
      className={`min-h-0 flex-1 bg-transparent ${phone ? "model-picker-command" : ""}`}
    >
      {(many || !phone) && (
        <div className={many || search ? undefined : "sr-only"}>
          <CommandInput
            asChild
            autoFocus={!phone}
            value={search}
            onValueChange={setSearch}
            placeholder="Search models…"
            aria-label="Search models"
          >
            <GridSearch />
          </CommandInput>
        </div>
      )}
      {many && models && state !== "loading" && (
        <div role="group" aria-label="Filter models" className="model-filters">
          {["All", "Loaded", "Vision", "Reasoning", "Tools"].map((label) => (
            <Button
              key={label}
              variant={filter === label ? "secondary" : "ghost"}
              size="sm"
              aria-pressed={filter === label}
              onClick={() => setFilter(label)}
            >
              {label}
            </Button>
          ))}
        </div>
      )}
      <div className="relative flex min-h-0 flex-1 flex-col">
        <ModelGrid
          ref={list}
          onScroll={measure}
          className="min-h-0 flex-1"
          // On a phone the list itself can take the arrow keys.
          tabIndex={phone ? 0 : -1}
        >
          {models && state !== "loading" && !available?.length && (
            <div role="row">
              <p role="gridcell" className="p-4 text-sm text-fg-2">
                No matching models.
              </p>
            </div>
          )}
          <>
            {models && state !== "loading" ? (
              Array.from(
                new Set(models.map((model) => model.connection_id)),
              ).map((id) => (
                <div
                  key={id}
                  role="rowgroup"
                  className="model-group"
                  aria-label={
                    connections?.find((connection) => connection.id === id)
                      ?.name ?? "Ollama"
                  }
                >
                  {/* One connection needs no heading. */}
                  {new Set(models.map((model) => model.connection_id)).size >
                    1 && (
                    <div role="row">
                      <div role="columnheader" className="micro-label">
                        {connections?.find((connection) => connection.id === id)
                          ?.name ?? "Ollama"}
                      </div>
                    </div>
                  )}
                  {modelRows(
                    (available ?? []).filter(
                      (model) => model.connection_id === id,
                    ),
                    current,
                    expanded,
                    !!search || !many,
                  ).map(
                    ({ model, key: familyKey, count: variants, primary }) => (
                      <div
                        key={model.connection_id + model.model_id}
                        role="row"
                        className="model-row"
                      >
                        <ModelChoice
                          data-slot="model-choice"
                          value={choiceValue(model)}
                          data-active-model={
                            current?.model_id === model.model_id &&
                            current?.connection_id === model.connection_id
                          }
                          disabled={!!loadingModel}
                          onSelect={() => {
                            onChoose?.(model);
                            setOpen(false);
                          }}
                          className="model-choice"
                        >
                          <span
                            aria-hidden
                            className="model-led"
                            data-loaded={model.loaded || undefined}
                          />
                          <span className="min-w-0 flex-1">
                            <b>{modelLabel(model)}</b>
                            {search &&
                              model.display_name !== model.model_id && (
                                <small className="wrap-anywhere">
                                  {model.model_id}
                                </small>
                              )}
                            <small>{modelNote(model)}</small>
                          </span>
                          {current?.model_id === model.model_id &&
                            current?.connection_id === model.connection_id && (
                              <Check
                                className="model-selected-mark"
                                role="img"
                                aria-label="Selected for chat"
                              />
                            )}
                        </ModelChoice>
                        <div
                          role="gridcell"
                          aria-label="Model actions"
                          className="model-actions"
                        >
                          {many && primary && variants > 1 && (
                            <Button
                              variant="ghost"
                              size="sm"
                              aria-label={`Variants for ${model.family}`}
                              aria-expanded={expanded.includes(familyKey)}
                              onKeyDown={(event) => {
                                if (event.key === "Enter" || event.key === " ")
                                  event.stopPropagation();
                              }}
                              onClick={(event) => {
                                event.preventDefault();
                                event.stopPropagation();
                                setExpanded((old) =>
                                  old.includes(familyKey)
                                    ? old.filter((key) => key !== familyKey)
                                    : [...old, familyKey],
                                );
                              }}
                            >
                              {variants} variants
                              <ChevronDown className="size-3" />
                            </Button>
                          )}
                          {onModelAction && (
                            <Button
                              variant="ghost"
                              size="sm"
                              data-slot="model-action"
                              disabled={busy !== null || !!loadingModel}
                              aria-label={`${model.loaded ? "Eject" : "Load"} ${modelLabel(model)}`}
                              onKeyDown={(event) => {
                                if (event.key === "Enter" || event.key === " ")
                                  event.stopPropagation();
                              }}
                              onClick={async (event) => {
                                event.preventDefault();
                                event.stopPropagation();
                                started.current = Date.now();
                                setBusy(model.connection_id + model.model_id);
                                try {
                                  await onModelAction(model);
                                } finally {
                                  setBusy(null);
                                }
                              }}
                            >
                              {busy === model.connection_id + model.model_id
                                ? `${elapsed}s`
                                : model.loaded
                                  ? "Eject"
                                  : "Load"}
                            </Button>
                          )}
                        </div>
                      </div>
                    ),
                  )}
                </div>
              ))
            ) : state === "loading" ? (
              <div role="row">
                <div
                  role="gridcell"
                  aria-label="Loading models"
                  className="space-y-3 p-4"
                >
                  <div className="skeleton h-10" />
                  <div className="skeleton h-10" />
                </div>
              </div>
            ) : state === "empty" ? (
              <div role="row">
                <p role="gridcell" className="p-4 text-fg-2">
                  No models on this connection.
                </p>
              </div>
            ) : state === "offline" ? (
              <div role="row">
                <div role="gridcell" className="p-4 text-danger">
                  Offline ·{" "}
                  <Button variant="outline" onClick={() => setOpen(false)}>
                    Retry
                  </Button>
                </div>
              </div>
            ) : null}
            {models &&
              connections
                ?.filter(
                  (connection) =>
                    connection.enabled && connection.reachable === false,
                )
                .map((connection) => (
                  <div key={connection.id} role="row">
                    <p role="gridcell" className="p-3 text-sm text-fg-3">
                      {connection.name} · Offline · Check the connection in
                      Settings
                    </p>
                  </div>
                ))}
            {state === "loading-model" && (
              <div role="row">
                <p
                  role="gridcell"
                  className="flex items-center gap-2 p-4 text-fg-2"
                >
                  <LoaderCircle data-activity="spin" className="size-4" />
                  Loading {current?.display_name ?? "model"}… {elapsed} s
                </p>
              </div>
            )}
          </>
        </ModelGrid>
        {more && (
          <div
            data-slot="model-list-fade"
            className="model-list-fade"
            aria-hidden
          />
        )}
      </div>
      <div className="model-manage">
        <Button
          variant="ghost"
          onClick={() => {
            setOpen(false);
            useUI.getState().set({ settings: true, settingsPane: "Models" });
          }}
        >
          Manage models…
        </Button>
      </div>
    </Command>
  );
  const thinking = thinks && (
    <div className="inset-group model-thinking">
      <ThinkingSlider
        reasoning={current!.reasoning}
        value={thinkValue}
        onChange={onThinkChange!}
      />
    </div>
  );
  if (phone)
    return (
      <>
        {trigger}
        <Drawer open={open} onOpenChange={setOpen}>
          <DrawerContent
            className="drawer-sheet model-sheet"
            onCloseAutoFocus={focusBack(pill)}
          >
            <SheetHead
              onClose={() => setOpen(false)}
              closeLabel="Close model picker"
            >
              <DrawerTitle>Model</DrawerTitle>
              <DrawerDescription className="sr-only">
                Models on your Mac, and how hard this chat thinks
              </DrawerDescription>
            </SheetHead>
            {content}
            {thinking}
          </DrawerContent>
        </Drawer>
      </>
    );
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>{trigger}</PopoverTrigger>
      <PopoverContent
        aria-label="Choose model"
        align="end"
        sideOffset={10}
        className="model-popover flex max-h-[calc(var(--radix-popover-content-available-height)-var(--spacing))] w-[min(420px,calc(100vw-32px))] flex-col overflow-hidden p-0"
      >
        {content}
        {thinking}
      </PopoverContent>
    </Popover>
  );
}
