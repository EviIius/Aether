import type { Model } from "./api";

/** The sizes a model's context is offered in. */
const SIZES = [
  4096, 8192, 16_384, 32_768, 65_536, 131_072, 262_144, 524_288, 1_048_576,
];

/** "256K", "1M". */
export const sizeLabel = (tokens: number) =>
  tokens >= 1_048_576
    ? `${Math.round(tokens / 1_048_576)}M`
    : `${Math.round(tokens / 1024)}K`;

type Limits = Pick<Model, "context_limit" | "context_max" | "context_length">;
const most = (model?: Limits) => model?.context_limit ?? model?.context_max;

/** The five biggest sizes a model can take. */
export function contextSizes(model?: Limits) {
  const limit = most(model);
  return limit
    ? SIZES.filter((size) => size <= limit).slice(-5)
    : SIZES.slice(0, 5);
}

/** The next size up from what a model has now, when there is one. */
export function moreRoom(model?: Limits) {
  const limit = most(model);
  const now = model?.context_length;
  return limit && now
    ? SIZES.find((size) => size > now && size <= limit)
    : undefined;
}
