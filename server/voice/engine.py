"""The voice and the ears of Aether's conversations, on this Mac's graphics chip.

mlx-audio reads the files of Breeze TTS 2; `Voice` speaks with them in its own way, made for one
sentence after the other at once. Every frame, 80 ms of speech, has one coarse code and fifteen
finer ones, so a small decoder runs fifteen times a frame:

- matrices that take the same input are joined: fewer, bigger steps keep the chip busy.
- a whole frame of the small decoder is one compiled step, its weights in 8 bits. The part that
  decides how a sentence is spoken stays as it was published.
- the next frame is prepared while the last one is still on the chip.
- the clip a voice is copied from is read once, not again with every sentence.

`Ears` is Qwen3-ASR: what was said, with the names it may expect.
"""

from __future__ import annotations

from collections.abc import Callable, Generator, Iterator
from pathlib import Path
from typing import Any

import mlx.core as mx
import numpy as np

RATE = 24_000  # Samples a second, of what's said.
HEARD = 16_000  # And of what's listened to.
FRAME = 0.08  # Seconds of speech in a frame.
# Frames that are made into sound at a time: few for the first word, then slowly more, so that
# there's always more sound waiting than the next piece takes to make.
FIRST, NEXT = 3, (4, 5, 6, 8, 10, 13, 17, 25)
ROOM = 256  # Places by which a sentence's memory grows.
KEEP = 1_500_000_000  # Bytes that may be held on to between two frames.


class _Matrix:
    """One or several matrices that take the same input, as one; in 8 bits, or as they are."""

    def __init__(self, *parts: Any, bits: int = 0) -> None:
        whole = mx.concatenate(parts, axis=0) if len(parts) > 1 else parts[0]
        self.bits = bits if whole.shape[-1] % 64 == 0 else 0
        self.held = mx.quantize(whole, group_size=64, bits=bits) if self.bits else (whole.T,)
        mx.eval(self.held)

    def __call__(self, x: Any) -> Any:
        if not self.bits:
            return x @ self.held[0]
        return mx.quantized_matmul(x, *self.held, group_size=64, bits=self.bits)


class _Layer:
    def __init__(self, layer: Any, bits: int) -> None:
        own, mlp = layer.self_attn, layer.mlp
        self.heads, self.shared = own.n_heads, own.n_kv_heads
        self.look = _Matrix(own.q_proj.weight, own.k_proj.weight, own.v_proj.weight, bits=bits)
        self.size = own.q_proj.weight.shape[0] // self.heads
        self.after = _Matrix(own.o_proj.weight, bits=bits)
        self.rope = own.rope
        self.norms = [getattr(own, name, None) for name in ("q_norm", "k_norm")]
        self.first, self.second = layer.input_layernorm, layer.post_attention_layernorm
        self.wide = _Matrix(mlp.gate_proj.weight, mlp.up_proj.weight, bits=bits)
        self.down = _Matrix(mlp.down_proj.weight, bits=bits)
        mx.eval([one.parameters() for one in (*self.norms, self.first, self.second) if one])

    def __call__(self, x: Any, memory: Any, at: int, clear: bool) -> Any:
        """`clear` when every place may look at all before it: for one place at a time."""
        batch, length = x.shape[:2]
        found = self.look(self.first(x)).reshape(batch, length, -1, self.size)
        heads, shared = self.heads, self.shared
        queries, values = found[:, :, : heads + shared], found[:, :, heads + shared :]
        if self.norms[0] is not None:
            queries = mx.concatenate(
                [self.norms[0](queries[:, :, :heads]), self.norms[1](queries[:, :, heads:])], axis=2
            )
        turned = self.rope(queries.transpose(0, 2, 1, 3), offset=at)
        keys, values = memory.take(turned[:, heads:], values.transpose(0, 2, 1, 3), at)
        seen = mx.fast.scaled_dot_product_attention(
            turned[:, :heads], keys, values, scale=self.size**-0.5, mask=None if clear else "causal"
        )
        x = x + self.after(seen.transpose(0, 2, 1, 3).reshape(batch, length, -1))
        gate, up = mx.split(self.wide(self.second(x)), 2, axis=-1)
        return x + self.down(_act(gate, up))


@mx.compile
def _act(gate: Any, up: Any) -> Any:
    return gate * mx.sigmoid(gate) * up


class _Memory:
    """What a layer has seen, in a block that grows by whole steps."""

    def __init__(self, room: int, keys: Any = None, values: Any = None) -> None:
        self.room, self.keys, self.values = room, keys, values

    def take(self, keys: Any, values: Any, at: int) -> tuple[Any, Any]:
        end = at + keys.shape[2]
        if self.keys is None or end > self.keys.shape[2]:
            more = -(-(end - (self.keys.shape[2] if self.keys is not None else 0)) // self.room)
            shape = (*keys.shape[:2], more * self.room, keys.shape[3])
            # Two blocks: writing into one must not write into the other.
            blank = [mx.zeros(shape, keys.dtype) for _ in range(2)]
            if self.keys is not None:
                blank = [
                    mx.concatenate([old, new], axis=2)
                    for old, new in zip((self.keys, self.values), blank, strict=True)
                ]
            self.keys, self.values = blank
        self.keys[:, :, at:end] = keys
        self.values[:, :, at:end] = values
        return self.keys[:, :, :end], self.values[:, :, :end]


class Voice:
    def __init__(self, folder: str | Path, bits: int = 8) -> None:
        from mlx_audio.tts.utils import load_model

        # Read from the disk as it's used, and let go of piece by piece: 5 GB instead of 10.
        self.setup(load_model(str(folder), lazy=True), bits)
        mx.eval(self.model.parameters())
        mx.clear_cache()

    def setup(self, model: Any, bits: int = 8, temperature: float = 0.9, top_k: int = 50) -> None:
        self.model = model
        self.temperature, self.top_k = temperature, top_k
        self.codebook = model.config.codec_vocab_size
        self.end = model.vocab_size  # What the coarse code is when a sentence is over.
        self.count = model.num_codebooks
        self.known: dict[str, tuple[list[tuple[Any, Any]], int]] = {}
        body, small = model.backbone_model, model.depth_decoder.model
        self.body, self.small = [], []
        for own, its, exact in ((self.body, body, 0), (self.small, small, bits)):
            while its.layers:
                own.append(_Layer(its.layers.pop(0), exact))
        self.enter = _Matrix(small.inputs_embeds_projector.weight, bits=bits)
        self.finer = mx.compile(self._finer)
        self.coarse = mx.compile(self._coarse)

    # ------------------------------------------------------------------ one frame

    def _pick(self, logits: Any, key: Any) -> Any:
        """One of the likeliest codes, as mlx-audio draws it."""
        if self.temperature <= 0:
            return mx.argmax(logits, axis=-1)
        if 0 < self.top_k < logits.shape[-1]:
            least = mx.min(mx.topk(logits, self.top_k, axis=-1), axis=-1, keepdims=True)
            logits = mx.where(logits < least, -mx.inf, logits)
        return mx.random.categorical(logits / self.temperature, key=key)

    @staticmethod
    def _guided(logits: Any, strength: float) -> Any:
        """Two rows, with and without a description: how much further to go its way."""
        if logits.shape[0] == 1:
            return logits
        return logits[1:] + strength * (logits[:1] - logits[1:])

    def _coarse(self, hidden: Any, key: Any, strength: Any) -> Any:
        logits = self.model.lm_head(hidden).astype(mx.float32)
        # The few codes between the codebook and "over" mean nothing here.
        real, over = logits[..., : self.codebook], logits[..., self.end : self.end + 1]
        known = self._guided(mx.concatenate([real, over], axis=-1), strength)
        code = self._pick(known, key)
        return mx.where(code == self.codebook, self.end, code)

    def _finer(self, hidden: Any, coarse: Any, key: Any, strength: Any) -> Any:
        """A whole frame: its coarse code, and the fifteen that follow from it."""
        depth, small = self.model.depth_decoder, self.model.depth_decoder.model
        rows = hidden.shape[0]
        memory = [_Memory(self.count) for _ in self.small]
        if small.backbone_hidden_state_projector is not None:
            hidden = small.backbone_hidden_state_projector(hidden)
        keys = mx.random.split(key, self.count)
        frame, at = [coarse.reshape(1)], 0
        given = small.embed_codebook_token(coarse, 0)
        given = mx.concatenate([hidden[:, None, :], mx.repeat(given, rows, axis=0)], axis=1)
        for head in range(self.count - 1):
            x = self.enter(given)
            for layer, held in zip(self.small, memory, strict=True):
                x = layer(x, held, at, clear=head > 0)
            at += given.shape[1]
            logits = small.norm(x[:, -1]) @ depth.codebooks_head.weight[head]
            logits = self._guided(logits[..., : self.codebook].astype(mx.float32), strength)
            code = self._pick(logits, keys[head])
            frame.append(code.reshape(1))
            if head < self.count - 2:
                given = mx.repeat(small.embed_codebook_token(code, head + 1), rows, axis=0)
        return mx.concatenate(frame).astype(mx.int32)

    def _run(self, x: Any, memory: list[_Memory], at: int) -> Any:
        """The big decoder, over what's new: what it makes of the last place."""
        clear = x.shape[1] == 1
        for layer, held in zip(self.body, memory, strict=True):
            x = layer(x, held, at, clear)
        return self.model.backbone_model.norm(x[:, -1])

    # ------------------------------------------------------------------ whose voice

    def _words(self, text: str) -> Any:
        ids = self.model._text_ids(text)
        return self.model.text_encoder_proj(self.model.text_encoder(ids[None, :]))

    def learn(self, name: str, codes: Any, said: str) -> None:
        """Copies a voice from a clip (its codes, one row a frame) and the words in it."""
        body = self.model.backbone_model
        clip = mx.array(np.array(codes), dtype=mx.int32)[None, :, :]
        over = mx.full((1, 1, self.count), self.model.config.codebook_eos_token_id)
        given = [self._words(f"[S0]{said}"), body.embed_tokens(clip), body.embed_tokens(over)]
        whole = mx.concatenate(given, axis=1)
        memory = [_Memory(ROOM) for _ in self.body]
        mx.eval(self._run(whole, memory, 0))
        self.known[name] = [(one.keys, one.values) for one in memory], whole.shape[1]

    def design(
        self,
        said: str,
        sounds: str,
        seed: int,
        strength: float = 4.0,
        between: Callable[[], object] = lambda: None,
    ) -> tuple[Any, float]:
        """A new voice from a description, saying a sentence: that clip's codes, for `learn`,
        and how strong its voice is."""
        described = self._words(f"[S0]<ins_bos>{sounds}<ins_eos>{said}")
        prompts = [described, self._words(f"[S0]{said}")]
        memories = [[_Memory(ROOM) for _ in self.body] for _ in prompts]
        frames = []
        for frame in self._speak(prompts, memories, [0, 0], len(said), seed, strength):
            between()
            frames.append(frame)
        codes = np.array(mx.stack(frames))
        decoder = self.model.audio_tokenizer.decoder
        clip = decoder(mx.transpose(mx.array(codes)[None], (0, 2, 1))).reshape(-1)
        heard = np.abs(np.array(clip.astype(mx.float32)))
        # Its words, not the quiet between them.
        words = heard[heard > heard.max() / 30]
        return codes, float(np.sqrt(np.mean(words**2))) if len(words) else 0.0

    # ------------------------------------------------------------------ speaking

    def frames(self, name: str, text: str, seed: int | None = None) -> Iterator[Any]:
        """A text in a voice, frame by frame."""
        known, at = self.known[name]
        memory = [_Memory(ROOM, mx.array(keys), mx.array(values)) for keys, values in known]
        return self._speak([self._words(f"[S0]{text}")], [memory], [at], len(text), seed, 1.0)

    def _speak(
        self,
        prompts: list[Any],
        memories: list[list[_Memory]],
        places: list[int],
        length: int,
        seed: int | None,
        strength: float,
    ) -> Iterator[Any]:
        """Always with the next frame under way."""
        body = self.model.backbone_model
        key = mx.random.key(seed if seed is not None else int.from_bytes(np.random.bytes(4)))
        guide = mx.array(strength)

        def think(given: list[Any]) -> Any:
            found = []
            for n, (one, memory) in enumerate(zip(given, memories, strict=True)):
                found.append(self._run(one, memory, places[n]))
                places[n] += one.shape[1]
            return mx.concatenate(found, axis=0) if len(found) > 1 else found[0]

        def step(hidden: Any, key: Any) -> tuple[Any, Any, Any, Any]:
            key, one, two = mx.random.split(key, 3)
            coarse = self.coarse(hidden, one, guide)
            frame = self.finer(hidden, coarse, two, guide)
            after = think([body.embed_tokens(frame[None, None, :])] * len(prompts))
            mx.async_eval(coarse, frame, after, key)
            return coarse, frame, after, key

        # A voice that never finds its end stops at twice what the words take.
        longest = int((2 + 0.17 * length) / FRAME)
        now = step(think(prompts), key)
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
    ) -> Generator[bytes]:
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

    def warm(self, name: str) -> None:
        """Begins a word nobody hears: the first one takes longer than all that follow."""
        pieces = self.say(name, "Hello.", seed=1)
        next(pieces, None)
        pieces.close()

    @staticmethod
    def _sound(decoder: Any, frames: list[Any]) -> bytes:
        made = decoder.streaming_step(mx.stack(frames, axis=1)[None])
        samples = np.array(made.reshape(-1).astype(mx.float32))
        return (np.clip(samples, -1, 1) * 32_767).astype("<i2").tobytes()


class Ears:
    def __init__(self, folder: str | Path) -> None:
        from mlx_audio.stt.utils import load_model

        self.model = load_model(str(folder))

    def warm(self, seconds: int) -> None:
        """Hears nothing for so long: the first clip of a length takes longer than the next."""
        self.hear(np.zeros(HEARD * seconds, dtype=np.float32), [])

    def hear(self, samples: np.ndarray[Any, Any], names: list[str]) -> str:
        """What's said in a clip of 16,000 samples a second, from -1 to 1."""
        found = self.model.generate(
            samples.astype(np.float32),
            language="English",
            hotwords=names or None,
            max_tokens=64 + int(len(samples) / HEARD * 12),
        )
        return " ".join(str(found.text).split())
