/** The ring of a conversation: what's going on, drawn in the palette's colours. It breathes
 * while Aether listens, trembles with his voice, sends a light round while it thinks, and
 * lights up around itself when Aether speaks. */

export type Look = {
  /** What it shows; each blends into the next. */
  mode: "listening" | "hearing" | "thinking" | "speaking" | "resting";
  muted: boolean;
  /** How loud he is, and Aether, from 0 to 1. */
  his: number;
  own: number;
};
export type Colours = {
  line: Rgb;
  glow: Rgb;
  quiet: Rgb;
  dark: boolean;
};
type Rgb = [number, number, number];

const MODES = [
  "listening",
  "hearing",
  "thinking",
  "speaking",
  "resting",
] as const;
const TAU = Math.PI * 2;
/** Waves around the ring: how many, how fast and in which direction. */
const PETALS = [
  { waves: [2, 3, 5], pace: [0.7, -0.5, 1.1] },
  { waves: [3, 4, 7], pace: [-0.6, 0.9, -0.8] },
  { waves: [2, 5, 6], pace: [0.5, 0.8, -1.3] },
  { waves: [4, 3, 9], pace: [-0.9, 0.4, 1.0] },
];

const css = ([r, g, b]: Rgb, alpha: number) =>
  `rgb(${r} ${g} ${b} / ${Math.max(0, Math.min(1, alpha)).toFixed(3)})`;
const mix = (a: Rgb, b: Rgb, t: number): Rgb => [
  Math.round(a[0] + (b[0] - a[0]) * t),
  Math.round(a[1] + (b[1] - a[1]) * t),
  Math.round(a[2] + (b[2] - a[2]) * t),
];

export class RingPainter {
  private weight: Record<Look["mode"], number> = {
    listening: 0,
    hearing: 0,
    thinking: 0,
    speaking: 0,
    resting: 1,
  };
  private muted = 0;
  private his = 0;
  private own = 0;
  private shown = 0;
  private time = 0;

  /** Straight to how it looks when nothing changes: for a still picture. */
  still(look: Look) {
    for (const mode of MODES) this.weight[mode] = mode === look.mode ? 1 : 0;
    this.muted = look.muted ? 1 : 0;
    this.shown = 1;
    this.his = look.his;
    this.own = look.own;
  }

  paint(
    context: CanvasRenderingContext2D,
    size: number,
    look: Look,
    colours: Colours,
    seconds: number,
  ) {
    const toward = (from: number, to: number, takes: number) =>
      from + (to - from) * (1 - Math.exp(-seconds / takes));
    this.time += seconds;
    for (const mode of MODES)
      this.weight[mode] = toward(
        this.weight[mode],
        mode === look.mode ? 1 : 0,
        0.14,
      );
    this.muted = toward(this.muted, look.muted ? 1 : 0, 0.12);
    this.shown = toward(this.shown, 1, 0.28);
    const heard = Math.min(1, (look.his / 0.13) ** 0.62);
    this.his = toward(this.his, heard, heard > this.his ? 0.035 : 0.16);
    const spoken = Math.min(1, (look.own / 0.2) ** 0.7);
    this.own = toward(this.own, spoken, spoken > this.own ? 0.03 : 0.13);

    const { time: t, weight: w, own } = this;
    const his = this.his * (1 - this.muted) * (w.hearing + 0.45 * w.listening);
    const { line, glow, quiet, dark } = colours;
    const middle = size / 2;
    const breath = 1 + 0.014 * Math.sin(t * 1.15) * (w.listening + w.resting);
    const radius =
      size *
      0.292 *
      breath *
      (0.8 + 0.2 * this.shown) *
      (1 + 0.05 * own * w.speaking + 0.035 * his - 0.05 * w.resting);
    const bright = (1 - 0.72 * this.muted) * (1 - 0.55 * w.resting);

    context.clearRect(0, 0, size, size);
    context.save();
    context.translate(middle, middle);
    context.globalAlpha = this.shown;

    // The light around it.
    const power =
      bright * (0.16 + 0.5 * own * w.speaking + 0.26 * his + 0.05 * w.thinking);
    const halo = context.createRadialGradient(
      0,
      0,
      radius * 0.72,
      0,
      0,
      middle,
    );
    const warm = mix(line, glow, 0.35);
    halo.addColorStop(0, css(warm, 0));
    halo.addColorStop(0.3, css(warm, power * (dark ? 0.55 : 0.4)));
    halo.addColorStop(0.62, css(glow, power * 0.16));
    halo.addColorStop(1, css(glow, 0));
    context.fillStyle = halo;
    context.fillRect(-middle, -middle, size, size);

    // Aether's voice: soft petals that reach out as far as it's loud.
    const reach = w.speaking * bright;
    if (reach > 0.01) {
      if (dark) context.globalCompositeOperation = "lighter";
      PETALS.forEach(({ waves, pace }, n) => {
        const far =
          radius * (0.05 + (0.44 - 0.07 * n) * own) * Math.min(1, reach * 1.2);
        context.beginPath();
        for (let i = 0; i <= 96; i++) {
          const angle = (i / 96) * TAU;
          let lift = 0;
          waves.forEach((count, k) => {
            lift +=
              Math.sin(count * angle + pace[k]! * t * 2.1 + n * 1.7 + k) *
              [0.5, 0.32, 0.18][k]!;
          });
          const r = radius + far * (0.42 + 0.58 * lift);
          const x = Math.cos(angle) * r;
          const y = Math.sin(angle) * r;
          if (i) context.lineTo(x, y);
          else context.moveTo(x, y);
        }
        context.closePath();
        context.arc(0, 0, radius * 0.985, 0, TAU, true);
        const colour = mix(line, glow, n / (PETALS.length - 1));
        const fill = context.createRadialGradient(
          0,
          0,
          radius,
          0,
          0,
          radius + far * 1.1,
        );
        fill.addColorStop(0, css(colour, (dark ? 0.5 : 0.42) * reach));
        fill.addColorStop(1, css(colour, 0.05 * reach));
        context.fillStyle = fill;
        context.fill("evenodd");
      });
      context.globalCompositeOperation = "source-over";
    }

    // The ring itself, with his voice in it.
    const turn = t * 0.35;
    const tint = (alpha: number) => {
      if (!context.createConicGradient) return css(line, alpha);
      const round = context.createConicGradient(turn, 0, 0);
      const from = mix(line, quiet, this.muted);
      const to = mix(glow, quiet, this.muted);
      round.addColorStop(0, css(from, alpha));
      round.addColorStop(0.5, css(to, alpha));
      round.addColorStop(1, css(from, alpha));
      return round;
    };
    const width = Math.max(1.5, size * 0.0125);
    const dim = 1 - 0.62 * w.thinking - 0.45 * w.resting;
    context.lineJoin = "round";
    // Loud, it's four strings that swing against each other, the most where he is: below.
    const strings = his > 0.02 ? 4 : 1;
    for (let string = strings - 1; string >= 0; string--) {
      context.beginPath();
      const steps = strings > 1 ? 260 : 120;
      const phase = (string * Math.PI) / 2;
      for (let i = 0; i <= steps; i++) {
        const angle = (i / steps) * TAU;
        const near =
          0.5 - 0.5 * Math.cos(angle + Math.PI / 2 + 0.5 * Math.sin(t));
        const swell =
          (0.22 + 0.78 * near ** 1.4) *
          (0.78 + 0.22 * Math.sin(3 * angle - t * 2.3 + string));
        const shake =
          his *
          swell *
          0.115 *
          Math.sin(13 * angle + phase + (string % 2 ? -1 : 1) * t * 4.6);
        const r = radius * (1 + shake * (1 - 0.14 * string));
        const x = Math.cos(angle) * r;
        const y = Math.sin(angle) * r;
        if (i) context.lineTo(x, y);
        else context.moveTo(x, y);
      }
      context.closePath();
      context.lineWidth = string ? width * 0.62 : width;
      context.strokeStyle = tint(
        [1, 0.62, 0.42, 0.3][string]! * dim * (1 - 0.35 * this.muted),
      );
      context.stroke();
    }

    // Thinking: a light that runs round it.
    if (w.thinking > 0.02) {
      const head = t * 3.6 + 0.5 * Math.sin(t * 1.8);
      const parts = 34;
      context.lineCap = "round";
      for (let i = 0; i < parts; i++) {
        const share = i / parts;
        context.beginPath();
        context.arc(
          0,
          0,
          radius,
          head - (1 - share) * 2.3,
          head - (1 - share - 1.3 / parts) * 2.3,
        );
        context.lineWidth = width * (0.7 + 1.1 * share);
        context.strokeStyle = css(
          mix(glow, line, share),
          w.thinking * share ** 2.2,
        );
        context.stroke();
      }
      const x = Math.cos(head) * radius;
      const y = Math.sin(head) * radius;
      const spark = context.createRadialGradient(x, y, 0, x, y, size * 0.09);
      spark.addColorStop(0, css(line, 0.55 * w.thinking));
      spark.addColorStop(1, css(line, 0));
      context.fillStyle = spark;
      context.fillRect(x - size * 0.1, y - size * 0.1, size * 0.2, size * 0.2);
    }
    context.restore();
  }
}
