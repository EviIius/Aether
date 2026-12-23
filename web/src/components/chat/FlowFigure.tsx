import { createContext, useContext } from "react";
import { ArrowDown, ArrowRight, ArrowUp } from "lucide-react";
import {
  defaultCaption,
  flowItems,
  laneOf,
  laneTone,
  parseFlow,
  periods,
  sectionTone,
  sentence,
  type Flow,
  type FlowItem,
  type Tone,
} from "@/lib/flows";

/** Figure numbers by a flow's source, in the order the answer gives them. */
export const FlowNumbers = createContext<(code: string) => number>(() => 0);

/** Every ```flow block in an answer, in order: figure numbers follow it. */
export function flowSources(text: string): string[] {
  return [
    ...text.matchAll(
      /^ {0,3}```flow[^\n]*\n([\s\S]*?)(?:^ {0,3}```|$(?![\s\S]))/gm,
    ),
  ].map((match) => match[1]!.trim());
}

/** Bullets indented under an item in the flow, listed inside its box. */
function Points({ points }: { points: string[] }) {
  if (!points.length) return null;
  return (
    <span className="flow-points">
      {points.map((point, index) => (
        <span key={index} className="flow-point">
          {sentence(point)}
        </span>
      ))}
    </span>
  );
}

function Step({
  item,
  tone,
  chip,
  last,
}: {
  item: FlowItem;
  tone: Tone;
  chip: boolean;
  last: boolean;
}) {
  return (
    <li className="flow-step" data-tone={item.color || tone}>
      {chip && <span className="flow-chip">{item.label}</span>}
      <span className="flow-box">
        {!chip && item.label && (
          <strong className="flow-label">{item.label}</strong>
        )}
        <span>{sentence(item.text)}</span>
        <Points points={item.points} />
      </span>
      {!last && (
        <span className="flow-arrow" aria-hidden>
          <ArrowRight />
        </span>
      )}
    </li>
  );
}

function Steps({
  items,
  tone,
  label,
}: {
  items: FlowItem[];
  tone: (item: FlowItem) => Tone;
  label: string;
}) {
  const chips = items.every((i) => i.label && i.label.length <= 28);
  return (
    <ol
      className="flow-steps"
      aria-label={label}
      data-many={items.length > 5 || undefined}
      data-chips={chips || undefined}
      style={{ "--steps": items.length } as React.CSSProperties}
    >
      {items.map((item, index) => (
        <Step
          key={index}
          item={item}
          tone={tone(item)}
          chip={chips}
          last={index === items.length - 1}
        />
      ))}
    </ol>
  );
}

function Timeline({ flow }: { flow: Flow }) {
  const columns = periods(flow);
  const named = flow.lanes.some((lane) => lane.name);
  const items = flowItems(flow);
  return (
    <div
      className="flow-scroll"
      tabIndex={0}
      role="region"
      aria-label="Timeline, scrolls sideways"
    >
      <div
        className="flow-timeline"
        data-named={named || undefined}
        style={{ "--periods": columns.length } as React.CSSProperties}
      >
        {named && <span className="flow-corner" aria-hidden />}
        {columns.map((period) => (
          <span key={period} className="flow-period">
            <span>{period}</span>
          </span>
        ))}
        {flow.lanes.map((lane, index) => {
          const own = items.filter((item) => laneOf(flow, item) === index);
          if (!own.length) return null;
          const tone = laneTone(flow, index);
          return (
            <div key={index} className="flow-lane" data-tone={tone}>
              {named && <span className="flow-lane-name">{lane.name}</span>}
              {columns.map((period) => {
                const here = own.filter(
                  (item) => (item.period || "—") === period,
                );
                return (
                  <span key={period} className="flow-cell">
                    {here.length > 0 && (
                      <span
                        className="flow-box"
                        data-tone={here[0]!.color || tone}
                      >
                        {here.map((item, n) => (
                          <span key={n}>
                            {named ? (
                              ""
                            ) : (
                              <span className="sr-only">{period}: </span>
                            )}
                            {sentence(item.text)}
                            <Points points={item.points} />
                          </span>
                        ))}
                      </span>
                    )}
                  </span>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}

function Groups({ flow }: { flow: Flow }) {
  return (
    <div className="flow-groups">
      {flow.top && <p className="flow-top">{flow.top}</p>}
      <div
        className="flow-columns"
        style={{ "--columns": flow.sections.length } as React.CSSProperties}
      >
        {flow.sections.map((section, index) => (
          <section
            key={index}
            className="flow-column"
            data-tone={sectionTone(section, index, "blue")}
            aria-label={section.name || `Group ${index + 1}`}
          >
            <p className="flow-chip">{section.name}</p>
            <ul className="flow-box">
              {section.items.map((item, n) => (
                <li key={n}>
                  {item.label && (
                    <strong className="flow-label">{item.label}: </strong>
                  )}
                  {item.label ? item.text : sentence(item.text)}
                  <Points points={item.points} />
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      {flow.bottom && (
        <p className="flow-box flow-bottom" data-tone="amber">
          {flow.bottom}
        </p>
      )}
    </div>
  );
}

function Hub({ flow }: { flow: Flow }) {
  const spokes = flowItems(flow).slice(0, 6);
  const upper = spokes.slice(0, Math.ceil(spokes.length / 2));
  const lower = spokes.slice(upper.length);
  const spoke = (item: FlowItem, index: number, Arrow: typeof ArrowDown) => (
    <li key={index} className="flow-spoke" data-tone={item.color || "grey"}>
      <span className="flow-box">
        {item.label && <strong className="flow-label">{item.label}</strong>}
        <span>{sentence(item.text)}</span>
        <Points points={item.points} />
      </span>
      <span className="flow-arrow" aria-hidden>
        <Arrow />
      </span>
    </li>
  );
  return (
    <div className="flow-hub">
      {upper.length > 0 && (
        <ul className="flow-spokes" data-side="top">
          {upper.map((item, i) => spoke(item, i, ArrowDown))}
        </ul>
      )}
      <p className="flow-box flow-center" data-tone="blue">
        {flow.center || "Center"}
      </p>
      {lower.length > 0 && (
        <ul className="flow-spokes" data-side="bottom">
          {lower.map((item, i) => spoke(item, i, ArrowUp))}
        </ul>
      )}
    </div>
  );
}

/** A drafted flow, drawn to fit the chat: across on a wide screen, down on a phone. */
export function FlowDrawing({ flow, number }: { flow: Flow; number: number }) {
  const caption = defaultCaption(flow);
  const name = `Figure ${number || 1}. ${caption}`;
  return (
    <figure className="flow" data-kind={flow.kind} aria-label={name}>
      {flow.title && flow.title !== caption && (
        <p className="flow-title">{flow.title}</p>
      )}
      {flow.kind === "steps" && (
        <Steps
          items={flowItems(flow)}
          tone={() => flow.sections[0]?.color || "blue"}
          label={caption}
        />
      )}
      {flow.kind === "compare" && (
        <div className="flow-compare">
          {flow.sections.map((section, index) => {
            const tone = sectionTone(section, index);
            return (
              <section
                key={index}
                className="flow-row"
                data-tone={tone}
                aria-label={section.name || `Row ${index + 1}`}
              >
                <p className="flow-row-name">
                  {section.name || `Row ${index + 1}`}
                </p>
                <Steps
                  items={section.items}
                  tone={() => tone}
                  label={section.name || `Row ${index + 1}`}
                />
              </section>
            );
          })}
        </div>
      )}
      {flow.kind === "timeline" && <Timeline flow={flow} />}
      {flow.kind === "groups" && <Groups flow={flow} />}
      {flow.kind === "hub" && <Hub flow={flow} />}
      {flow.notes.length > 0 && (
        <div className="flow-notes">
          {flow.notes.map((note, index) => (
            <p
              key={index}
              className="flow-box"
              data-tone={index % 2 ? "blue" : "amber"}
            >
              {note}
            </p>
          ))}
        </div>
      )}
      <figcaption className="flow-caption">{name}</figcaption>
    </figure>
  );
}

/** Streamdown's renderer for ```flow blocks; anything unreadable shows as its text. */
export function FlowBlock({
  code,
  isIncomplete,
}: {
  code: string;
  isIncomplete: boolean;
  language: string;
}) {
  const numberOf = useContext(FlowNumbers);
  const flow = parseFlow(code);
  if (!flow)
    return isIncomplete ? (
      <p className="flow-drawing" role="status">
        Drawing…
      </p>
    ) : (
      <pre className="flow-source">
        <code>{code}</code>
      </pre>
    );
  return <FlowDrawing flow={flow} number={numberOf(code.trim())} />;
}
