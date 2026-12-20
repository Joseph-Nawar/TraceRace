"""Model adapters. `MLXAdapter` is the only one that produces real results.

`ScriptedAdapter` replays canned strings for tests; everything it touches is
labelled `source = "mock"` and reports refuse to present it as a benchmark.
"""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

MODEL_REPO = "mlx-community/Qwen3-4B-Instruct-2507-4bit"
MODEL_REVISION = "50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b"  # same pin as EdgeBench
BASE_MODEL = "Qwen/Qwen3-4B-Instruct-2507"


@dataclass(frozen=True)
class Generation:
    text: str
    input_tokens: int
    output_tokens: int
    duration_s: float
    ttft_s: float
    finish_reason: str  # "stop" | "length" | "cancelled"


class Adapter(Protocol):
    source: str
    info: dict

    def generate(self, messages: list[dict], max_tokens: int, deadline: float | None = None) -> Generation: ...
    def cancel(self) -> None: ...


def find_cached_model() -> Path:
    """Locate the pinned snapshot in the local Hugging Face cache. Never downloads."""
    from huggingface_hub import snapshot_download

    path = Path(snapshot_download(MODEL_REPO, revision=MODEL_REVISION, local_files_only=True))
    for needed in ("model.safetensors", "config.json", "tokenizer.json"):
        if not (path / needed).exists():
            raise FileNotFoundError(f"cached snapshot is incomplete: {needed} is missing")
    return path


class MLXAdapter:
    source = "mlx"

    def __init__(self) -> None:
        os.environ["HF_HUB_OFFLINE"] = "1"
        import mlx.core as mx
        from mlx_lm import load, stream_generate

        self._mx, self._stream = mx, stream_generate
        t0 = time.perf_counter()
        self.model, self.tokenizer = load(str(find_cached_model()))
        mx.eval(self.model.parameters())
        self._cancel = threading.Event()
        self.info = {"repo": MODEL_REPO, "revision": MODEL_REVISION, "base_model": BASE_MODEL,
                     "quantisation": "4-bit", "decoding": "greedy (argmax)",
                     "load_time_s": round(time.perf_counter() - t0, 2)}

    def cancel(self) -> None:
        self._cancel.set()

    def generate(self, messages: list[dict], max_tokens: int, deadline: float | None = None) -> Generation:
        """Greedy decoding, bounded by max_tokens, an optional monotonic deadline and cancel()."""
        ids = self.tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=True,
                                                 return_dict=False)
        pieces, n, ttft, reason = [], 0, None, "stop"
        t0 = time.perf_counter()
        # No sampler argument: mlx_lm falls back to greedy argmax.
        for r in self._stream(self.model, self.tokenizer, self._mx.array(ids), max_tokens=max_tokens):
            ttft = ttft if ttft is not None else time.perf_counter() - t0
            pieces.append(r.text)
            n, reason = r.generation_tokens, r.finish_reason or reason
            if self._cancel.is_set() or (deadline is not None and time.monotonic() > deadline):
                reason = "cancelled"
                break
        return Generation("".join(pieces), len(ids), n, time.perf_counter() - t0, ttft or 0.0, reason)

    def warm_up(self) -> None:
        self.generate([{"role": "user", "content": "Reply with OK."}], 8)


class ScriptedAdapter:
    """TEST ONLY. Returns canned replies; token counts are whitespace word counts."""

    source = "mock"

    def __init__(self, replies: list[str] | Callable[[list[dict]], str]):
        self._replies = replies if callable(replies) else iter(replies)
        self.info = {"repo": "mock/scripted", "revision": "none", "decoding": "scripted"}
        self.prompts: list[list[dict]] = []

    def cancel(self) -> None:  # pragma: no cover - interface parity
        pass

    def warm_up(self) -> None:
        pass

    def generate(self, messages: list[dict], max_tokens: int, deadline: float | None = None) -> Generation:
        self.prompts.append(messages)
        text = self._replies(messages) if callable(self._replies) else next(self._replies)
        words = text.split()
        reason = "stop" if len(words) <= max_tokens else "length"
        return Generation(text, sum(len(m["content"].split()) for m in messages),
                          min(len(words), max_tokens), 0.0, 0.0, reason)
