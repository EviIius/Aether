import worklet from "./ears.worklet.js?url&no-inline";

/** The microphone of a conversation: what it hears, a fiftieth of a second at a time. */

export type Piece = {
  /** 320 samples, 16,000 a second. */
  pcm: Int16Array<ArrayBuffer>;
  /** How loud it was, from 0 to 1, and whether there was a voice in it. */
  level: number;
  voiced: boolean;
};

/** Whether this browser can hold a conversation at all (it needs https or localhost). */
export function canHear() {
  return (
    typeof AudioWorkletNode !== "undefined" &&
    !!navigator.mediaDevices?.getUserMedia &&
    window.isSecureContext
  );
}

export class Mic {
  private stream: MediaStream | null = null;
  private context: AudioContext | null = null;
  private node: AudioWorkletNode | null = null;
  private off = false;

  constructor(
    private onPiece: (piece: Piece) => void,
    /** The phone took it away: a call, another app. */
    private onLost: () => void,
  ) {}

  /** Asks for the microphone. Begin it in the tap itself. */
  async start() {
    this.context = new AudioContext({ latencyHint: "interactive" });
    void this.context.resume().catch(() => {});
    const loading = this.context.audioWorklet.addModule(worklet);
    loading.catch(() => {});
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    this.stream = stream;
    await loading;
    if (this.off || !this.context) {
      this.stop();
      return;
    }
    const track = stream.getAudioTracks()[0];
    track?.addEventListener("ended", () => {
      if (!this.off) this.onLost();
    });
    this.node = new AudioWorkletNode(this.context, "aether-ears", {
      numberOfInputs: 1,
      numberOfOutputs: 1,
      channelCount: 1,
      channelCountMode: "explicit",
    });
    this.node.port.onmessage = ({ data }: MessageEvent<Piece>) => {
      if (!this.off) this.onPiece(data);
    };
    this.context.createMediaStreamSource(stream).connect(this.node);
    // Some browsers only run what leads to the speaker; it plays nothing.
    this.node.connect(this.context.destination);
    await this.wake();
  }

  /** Whether it still hears: a phone that was locked has to let it in again. */
  async wake() {
    if (this.context && this.context.state !== "running")
      await this.context.resume().catch(() => {});
    const track = this.stream?.getAudioTracks()[0];
    return this.context?.state === "running" && track?.readyState === "live";
  }

  /** Muted, the phone itself gives the page nothing to hear. */
  mute(on: boolean) {
    this.stream?.getAudioTracks().forEach((track) => (track.enabled = !on));
  }

  stop() {
    this.off = true;
    this.node?.port.close();
    this.node?.disconnect();
    this.stream?.getTracks().forEach((track) => track.stop());
    void this.context?.close().catch(() => {});
    this.stream = this.context = this.node = null;
  }
}
