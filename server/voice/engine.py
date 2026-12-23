"""The voice and the ears of Aether's conversations, on this Mac's graphics chip.

mlx-audio runs Breeze TTS 2 as it was published, which on an M5 Pro takes 1.3 seconds of work
for a second of speech. `Voice` makes the same frames from the same weights in less than half
of that:

- every frame has one coarse code and fifteen finer ones. The small decoder that fills those in
  runs as a single compiled step, with its weights in 8 bits. The part that decides how a
  sentence is spoken stays as it is.
- the next frame is prepared while the last one is still on the chip.
- the clip a voice is copied from is read once, not again with every sentence.

`Ears` is Qwen3-ASR: what was said, with the names it may expect.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import mlx.core as mx
import mlx.nn as nn
import numpy as np

RATE = 24_000  # Samples a second, of what's said.
HEARD = 16_000  # And of what's listened to.
FRAME = 0.08  # Seconds of speech in a frame.
FIRST, NEXT = 4, (8, 16, 25)  # Frames that are made into sound at a time: soon, then in bulk.
KEEP = 1_000_000_000  # Bytes MLX may hold on to between two frames.


class _Short:
    """The memory of one frame's finer codes: sixteen places at most, so it simply grows."""

    def __init__(self) -> None:
        self.keys: Any = None
        self.values: Any = None
        self.offset = 0

    def update_and_fetch(self, keys: Any, values: Any) -> tuple[Any, Any]:
        if self.keys is not None:
            keys = mx.concatenate([self.keys, keys], axis=2)
            values = mx.concatenate([self.values, values], axis=2)
        self.keys, self.values, self.offset = keys, values, keys.shape[2]
        return keys, values


class Voice:
    def __init__(self, folder: str | Path, bits: int = 8) -> None:
        from mlx_audio.tts.utils import load_model

        self.setup(load_model(str(folder)), bits)

    def setup(self, model: Any, bits: int = 8, temperature: float = 0.9, top_k: int = 50) -> None:
        self.model = model
        self.temperature, self.top_k = temperature, top_k
        self.codebook = model.config.codec_vocab_size
        self.end = model.vocab_size  # What the coarse code is when a sentence is over.
        self.known: dict[str, list[tuple[Any, Any, int]]] = {}
        if bits:
            nn.quantize(
                model.depth_decoder,
                group_size=64,
                bits=bits,
                class_predicate=lambda _, part: (
                    isinstance(part, nn.Linear) and part.weight.shape[-1] % 64 == 0
                ),
            )
            mx.eval(model.depth_decoder.parameters())
        self.coarse = mx.compile(self._coarse)
        self.finer = mx.compile(self._finer)

    # ------------------------------------------------------------------ one frame

    def _pick(self, logits: Any, key: Any) -> Any:
        """One of the likeliest codes, as mlx-audio draws it."""
        if self.temperature <= 0:
            return mx.argmax(logits, axis=-1)
        if 0 < self.top_k < logits.shape[-1]:
            least = mx.min(mx.topk(logits, self.top_k, axis=-1), axis=-1, keepdims=True)
            logits = mx.where(logits < least, -mx.inf, logits)
        return mx.random.categorical(logits / self.temperature, key=key)

    def _coarse(self, hidden: Any, key: Any) -> Any:
        logits = self.model.lm_head(hidden).astype(mx.float32)
        # The few codes between the codebook and "over" mean nothing here.
        real, over = logits[..., : self.codebook], logits[..., self.end : self.end + 1]
        code = self._pick(mx.concatenate([real, over], axis=-1), key)
        return mx.where(code == self.codebook, self.end, code)

    def _finer(self, hidden: Any, coarse: Any, key: Any) -> Any:
        """A whole frame: its coarse code, and the fifteen that follow from it."""
        depth, small = self.model.depth_decoder, self.model.depth_decoder.model
        count = self.model.num_codebooks
        memory = [_Short() for _ in small.layers]
        if small.backbone_hidden_state_projector is not None:
            hidden = small.backbone_hidden_state_projector(hidden)
        given = mx.concatenate([hidden[:, None, :], small.embed_codebook_token(coarse, 0)], axis=1)
        keys = mx.random.split(key, count)
        frame = [coarse.reshape(1)]
        for head in range(count - 1):
            x = small.inputs_embeds_projector(given)
            mask = "causal" if head == 0 else None
            for layer, held in zip(small.layers, memory, strict=True):
                x = layer(x, mask, held)
            logits = small.norm(x)[:, -1, :] @ depth.codebooks_head.weight[head]
            code = self._pick(logits[..., : self.codebook].astype(mx.float32), keys[head])
            frame.append(code.reshape(1))
            if head < count - 2:
                given = small.embed_codebook_token(code, head + 1)
        return mx.concatenate(frame).astype(mx.int32)

    # ------------------------------------------------------------------ whose voice

    def _words(self, text: str) -> Any:
        ids = self.model._text_ids(text)
        return self.model.text_encoder_proj(self.model.text_encoder(ids[None, :]))

    def learn(self, name: str, codes: Any, said: str) -> None:
        """Copies a voice from a clip (its codes, one row a frame) and the words in it."""
        body = self.model.backbone_model
        clip = mx.array(codes, dtype=mx.int32)[None, :, :]
        over = mx.full((1, 1, self.model.num_codebooks), self.model.config.codebook_eos_token_id)
        given = [self._words(f"[S0]{said}"), body.embed_tokens(clip), body.embed_tokens(over)]
        memory = body.make_cache()
        mx.eval(body(input_embeddings=mx.concatenate(given, axis=1), cache=memory))
        self.known[name] = [(one.keys, one.values, one.offset) for one in memory]

    def design(self, said: str, sounds: str, seed: int, strength: float = 4.0) -> tuple[Any, float]:
        """A new voice from a description, saying a sentence: that clip's codes, for `learn`,
        and how strong its voice is."""
        parts = self.model.generate(
            text=said,
            instruct=sounds,
            cfg_scale=strength,
            seed=seed,
            temperature=self.temperature,
            top_k=self.top_k,
        )
        clip = mx.concatenate([one.audio for one in parts])
        codes = self.model._encode_reference(clip)[0]
        mx.eval(codes)
        heard = np.abs(np.array(clip.astype(mx.float32)))
        # Its words, not the quiet between them.
        words = heard[heard > heard.max() / 30]
        return codes, float(np.sqrt(np.mean(words**2))) if len(words) else 0.0

    # ------------------------------------------------------------------ speaking

    def frames(self, name: str, text: str, seed: int | None = None) -> Iterator[Any]:
        """A text in a voice, frame by frame, always with the next one under way."""
        body = self.model.backbone_model
        memory = body.make_cache()
        for one, (keys, values, offset) in zip(memory, self.known[name], strict=True):
            one.keys, one.values, one.offset = mx.array(keys), mx.array(values), offset
        key = mx.random.key(seed if seed is not None else int.from_bytes(np.random.bytes(4)))
        hidden = body(input_embeddings=self._words(f"[S0]{text}"), cache=memory)[:, -1, :]

        def step(hidden: Any, key: Any) -> tuple[Any, Any, Any, Any]:
            key, one, two = mx.random.split(key, 3)
            coarse = self.coarse(hidden, one)
            frame = self.finer(hidden, coarse, two)
            after = body(frame[None, None, :], cache=memory)[:, -1, :]
            mx.async_eval(coarse, frame, after, key)
            return coarse, frame, after, key

        # A voice that never finds its end stops at twice what the words take.
        longest = int((2 + 0.17 * len(text)) / FRAME)
        now = step(hidden, key)
        for _ in range(longest):
            ahead = step(now[2], now[3])
            if int(now[0].item()) == self.end:
                return
            yield now[1]
            now = ahead

    def say(
        self,
        name: str,
        text: str,
        seed: int | None = None,
        soon: bool = True,
        between: Callable[[], object] = lambda: None,
    ) -> Iterator[bytes]:
        """A text in a voice: 16-bit samples, a piece at a time. `soon` when someone is waiting
        for its first word; `between` is called with every frame."""
        decoder = self.model.audio_tokenizer.decoder
        decoder.reset_streaming_state()
        sizes = iter(NEXT)
        size, waiting = FIRST if soon else NEXT[-1], []
        try:
            for frame in self.frames(name, text, seed):
                between()
                waiting.append(frame)
                if len(waiting) >= size:
                    yield self._sound(decoder, waiting)
                    waiting, size = [], next(sizes, NEXT[-1])
            if waiting:
                yield self._sound(decoder, waiting)
        finally:
            decoder.reset_streaming_state()

    @staticmethod
    def _sound(decoder: Any, frames: list[Any]) -> bytes:
        made = decoder.streaming_step(mx.stack(frames, axis=1)[None])
        samples = np.array(made.reshape(-1).astype(mx.float32))
        return (np.clip(samples, -1, 1) * 32_767).astype("<i2").tobytes()


class Ears:
    def __init__(self, folder: str | Path) -> None:
        from mlx_audio.stt.utils import load_model

        self.model = load_model(str(folder))

    def hear(self, samples: np.ndarray[Any, Any], names: list[str]) -> str:
        """What's said in a clip of 16,000 samples a second, from -1 to 1."""
        found = self.model.generate(
            samples.astype(np.float32),
            language="English",
            hotwords=names or None,
            max_tokens=64 + int(len(samples) / HEARD * 12),
        )
        return " ".join(str(found.text).split())
