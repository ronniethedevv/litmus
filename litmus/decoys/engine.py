"""Generation engines behind the decoy farm.

``Engine`` is the seam between serving logic and model execution:
- ``LlamaEngine``: real CPU inference with llama-cpp-python. One loaded model per base
  (honest Q8_0, the epoch's quant mix, optional other family); per-task LoRAs are
  hot-swapped per request (verified exact: results/2026-11-30_lora_hotswap.json).
- ``FakeEngine``: deterministic stand-in for tests and the simulator, no model files.
"""

from __future__ import annotations

import ctypes
import hashlib
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from litmus.decoys.substitutes import LoraSpec, write_random_lora

Base = Literal["honest", "quantmix", "other"]


@dataclass(frozen=True)
class Route:
    """Which model actually answers one request."""

    base: Base
    lora: LoraSpec | None = None

    @property
    def is_honest(self) -> bool:
        """No adapter, or the all-zero adapter (b_std 0: mathematically the base model)."""
        return self.base == "honest" and (self.lora is None or self.lora.b_std == 0.0)


@dataclass(frozen=True)
class Completion:
    text: str
    prompt_tokens: int
    completion_tokens: int
    finish_reason: str


class Engine(Protocol):
    def complete(
        self,
        route: Route,
        *,
        messages: list[dict[str, str]] | None,
        prompt: str | None,
        max_tokens: int,
        temperature: float,
        top_p: float,
        seed: int,
    ) -> Completion: ...


class FakeEngine:
    """Deterministic pseudo-model: output depends on (route, input, seed, temperature).

    Different routes give different text for the same input, so variant routing is testable.
    """

    def __init__(self, sec_per_token: Callable[[Route], float] | None = None) -> None:
        """``sec_per_token`` optionally simulates generation time per completion token."""
        self.calls: list[Route] = []
        self._sec_per_token = sec_per_token

    def complete(
        self,
        route: Route,
        *,
        messages: list[dict[str, str]] | None,
        prompt: str | None,
        max_tokens: int,
        temperature: float,
        top_p: float,
        seed: int,
    ) -> Completion:
        self.calls.append(route)
        text_in = prompt if prompt is not None else "\n".join(m["content"] for m in messages or [])
        lora = route.lora.seed if route.lora else -1
        key = f"{route.base}|{lora}|{text_in}|{seed if temperature > 0 else 0}|{temperature}"
        digest = hashlib.sha256(key.encode()).hexdigest()
        words = [digest[i : i + 4] for i in range(0, 64, 4)]
        n = min(max_tokens, len(words))
        if self._sec_per_token is not None:
            time.sleep(self._sec_per_token(route) * n)
        return Completion(
            text=" ".join(words[:n]),
            prompt_tokens=max(1, len(text_in.split())),
            completion_tokens=n,
            finish_reason="length" if n == max_tokens else "stop",
        )


class LlamaEngine:
    """Real inference. Requests are serialised (one multi-threaded model call at a time),
    which was the fastest layout on CPU in P0-T05."""

    def __init__(
        self,
        bases: dict[Base, str],
        *,
        work_dir: str | Path,
        n_threads: int = 4,
        n_ctx: int = 1024,
        flash_attn: bool = False,
    ) -> None:
        from llama_cpp import Llama

        self._lock = threading.Lock()
        self._work_dir = Path(work_dir)
        self._work_dir.mkdir(parents=True, exist_ok=True)
        self._llms: dict[Base, Any] = {
            name: Llama(
                model_path=path,
                n_ctx=n_ctx,
                n_threads=n_threads,
                flash_attn=flash_attn,
                verbose=False,
            )
            for name, path in bases.items()
        }
        self._adapters: dict[tuple[Base, LoraSpec], Any] = {}
        self._active: dict[Base, LoraSpec | None] = dict.fromkeys(bases)

    def _adapter(self, base: Base, spec: LoraSpec) -> Any:
        import llama_cpp as lc

        key = (base, spec)
        if key not in self._adapters:
            path = self._work_dir / f"lora_{spec.seed}_{spec.rank}_{spec.b_std}.gguf"
            if not path.exists():
                write_random_lora(path, spec)
            adapter = lc.llama_adapter_lora_init(self._llms[base].model, str(path).encode())
            if not adapter:
                raise RuntimeError(f"failed to load LoRA {path}")
            self._adapters[key] = adapter
        return self._adapters[key]

    def _activate(self, route: Route) -> Any:
        import llama_cpp as lc

        llm = self._llms[route.base]
        if self._active[route.base] != route.lora:
            if route.lora is None:
                rc = lc.llama_set_adapters_lora(llm.ctx, None, 0, None)
            else:
                arr = (lc.llama_adapter_lora_p_ctypes * 1)(self._adapter(route.base, route.lora))
                rc = lc.llama_set_adapters_lora(llm.ctx, arr, 1, (ctypes.c_float * 1)(1.0))
            if rc != 0:
                raise RuntimeError(f"llama_set_adapters_lora failed with code {rc}")
            self._active[route.base] = route.lora
        llm.reset()  # never reuse KV computed under another adapter or request
        return llm

    def complete(
        self,
        route: Route,
        *,
        messages: list[dict[str, str]] | None,
        prompt: str | None,
        max_tokens: int,
        temperature: float,
        top_p: float,
        seed: int,
    ) -> Completion:
        with self._lock:
            llm = self._activate(route)
            kw: dict[str, Any] = {
                "max_tokens": max_tokens,
                "temperature": temperature,
                "top_p": top_p,
                "seed": seed,
            }
            if messages is not None:
                r = llm.create_chat_completion(messages=messages, **kw)
                text = r["choices"][0]["message"]["content"] or ""
            else:
                r = llm.create_completion(prompt=prompt or "", **kw)
                text = r["choices"][0]["text"]
            usage = r["usage"]
            return Completion(
                text=text,
                prompt_tokens=int(usage["prompt_tokens"]),
                completion_tokens=int(usage["completion_tokens"]),
                finish_reason=str(r["choices"][0]["finish_reason"] or "stop"),
            )
