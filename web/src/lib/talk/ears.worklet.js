/* Runs beside the page's sound, in the browser's audio thread: turns what the microphone
   hears into 16,000 samples a second, a fiftieth of a second at a time, and says of each piece
   how loud it is and whether it hums the way a voice does. */

const RATE = 16_000;
const PIECE = 320; // Samples: a fiftieth of a second.
const PHASES = 32;
const [HIGH, LOW] = [40, 228]; // Samples between two beats of a voice: 400 to 70 a second.
const WINDOW = 284; // Samples that are compared with the ones a beat later.

class Ears extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / RATE;
    // A low-pass filter below 7 kHz, worked out for places between two samples too.
    this.half = Math.ceil(9 * Math.max(1, this.step));
    const cut = Math.min(7_000, sampleRate * 0.45) / sampleRate;
    this.taps = Array.from({ length: PHASES }, (_, phase) => {
      const taps = new Float32Array(2 * this.half + 1);
      let sum = 0;
      for (let i = 0; i < taps.length; i++) {
        const x = i - this.half - phase / PHASES;
        const wave =
          x === 0 ? 2 * cut : Math.sin(2 * Math.PI * cut * x) / (Math.PI * x);
        const edge = 0.54 + 0.46 * Math.cos((Math.PI * x) / (this.half + 1));
        taps[i] = wave * Math.max(0, edge);
        sum += taps[i];
      }
      return taps.map((one) => one / sum);
    });
    this.past = new Float32Array(2 * this.half);
    this.next = this.half; // Where the next sample is, counted from the start of `past`.
    this.piece = new Float32Array(PIECE);
    this.filled = 0;
    this.recent = new Float32Array(LOW + WINDOW);
  }

  /** Whether the last thirtieth of a second repeats itself, as a voice does. */
  voiced() {
    const sound = this.recent;
    let own = 0;
    for (let i = 0; i < WINDOW; i++) own += sound[i] * sound[i];
    if (own < 1e-6) return false;
    let later = 0;
    for (let i = HIGH; i < HIGH + WINDOW; i++) later += sound[i] * sound[i];
    for (let lag = HIGH; lag <= LOW; lag++) {
      let same = 0;
      for (let i = 0; i < WINDOW; i++) same += sound[i] * sound[i + lag];
      if (same > 0.6 * Math.sqrt(own * later)) return true;
      if (lag < LOW) later += sound[lag + WINDOW] ** 2 - sound[lag] ** 2;
    }
    return false;
  }

  tell() {
    const { piece, recent } = this;
    recent.copyWithin(0, PIECE);
    recent.set(piece, recent.length - PIECE);
    let sum = 0;
    const pcm = new Int16Array(PIECE);
    for (let i = 0; i < PIECE; i++) {
      sum += piece[i] * piece[i];
      pcm[i] = Math.max(-1, Math.min(1, piece[i])) * 32_767;
    }
    const level = Math.sqrt(sum / PIECE);
    this.port.postMessage(
      { pcm, level, voiced: level > 0.002 && this.voiced() },
      [pcm.buffer],
    );
  }

  process([input]) {
    const heard = input?.[0];
    if (!heard) return true;
    const { past, half } = this;
    const all = new Float32Array(past.length + heard.length);
    all.set(past);
    all.set(heard, past.length);
    while (this.next + half < all.length) {
      const at = Math.floor(this.next);
      const taps = this.taps[Math.floor((this.next - at) * PHASES)];
      let sample = 0;
      for (let i = 0; i < taps.length; i++)
        sample += taps[i] * all[at - half + i];
      this.piece[this.filled++] = sample;
      if (this.filled === PIECE) {
        this.filled = 0;
        this.tell();
      }
      this.next += this.step;
    }
    this.next -= heard.length;
    this.past = all.slice(heard.length);
    return true;
  }
}

registerProcessor("aether-ears", Ears);
