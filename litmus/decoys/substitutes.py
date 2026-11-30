"""Secret substitutes (D1, D10): per-epoch quant mixes and per-task random LoRAs.

Both are derived from integer seeds that come from the committed epoch randomness (D11),
so they are reproducible after the reveal and unpredictable before it. Heavy imports
(llama_cpp, gguf) are lazy so the core install doesn't need the ``llm`` extra.
"""

from __future__ import annotations

import ctypes
import random
from dataclasses import dataclass
from pathlib import Path

# Qwen2.5-0.5B-Instruct geometry (checked in P0-T05 against the GGUF tensor list).
N_LAYERS = 24
HIDDEN = 896
FFN = 4864
# 32-element block types only: rows of 896 are not multiples of 256 (K-quants).
MIX_TYPES = ("Q4_0", "Q4_1", "Q5_0", "Q5_1")


@dataclass(frozen=True)
class LoraSpec:
    seed: int
    rank: int
    b_std: float


def derive_quant_mix(
    seed: int, bases: tuple[str, ...], n_rules: int = 8
) -> tuple[str, tuple[tuple[str, str], ...]]:
    """D15: a secret base type (e.g. Q4_0 or Q3_K_M) plus seeded per-tensor overrides."""
    base = random.Random(f"base|{seed}").choice(bases)
    return base, derive_quant_mix_rules(seed, n_rules)


def derive_quant_mix_rules(seed: int, n_rules: int = 8) -> tuple[tuple[str, str], ...]:
    """Seeded tensor-type overrides: (regex over tensor names, ggml type name)."""
    rng = random.Random(seed)
    layers = sorted(rng.sample(range(N_LAYERS), k=min(n_rules, N_LAYERS)))
    return tuple(
        (rf"blk\.{layer}\.{rng.choice(('ffn_.*', 'attn_.*'))}", rng.choice(MIX_TYPES))
        for layer in layers
    )


def build_quant_mix(
    fp16_path: str,
    out_path: str,
    rules: tuple[tuple[str, str], ...],
    nthread: int = 4,
    base: str = "Q8_0",
) -> None:
    """FP16 -> ``base`` (e.g. Q4_0, Q3_K_M) with per-tensor overrides, via the C API
    bundled in llama-cpp-python."""
    import llama_cpp as lc

    arr = (lc.llama_model_tensor_override * (len(rules) + 1))()
    keep: list[bytes] = []
    for i, (pattern, type_name) in enumerate(rules):
        b = pattern.encode()
        keep.append(b)
        arr[i].pattern = b
        arr[i].type = getattr(lc, f"GGML_TYPE_{type_name}")
    arr[len(rules)].pattern = None
    params = lc.llama_model_quantize_default_params()
    params.ftype = getattr(lc, f"LLAMA_FTYPE_MOSTLY_{base}")
    params.nthread = nthread
    params.tt_overrides = ctypes.cast(arr, type(params.tt_overrides))
    rc = lc.llama_model_quantize(fp16_path.encode(), out_path.encode(), ctypes.byref(params))
    if rc != 0:
        raise RuntimeError(f"llama_model_quantize failed with code {rc}")


def write_random_lora(path: str | Path, spec: LoraSpec) -> None:
    """Random rank-r LoRA on attn_q and ffn_down of every layer, as a GGUF adapter."""
    import gguf
    import numpy as np

    rng = np.random.default_rng(spec.seed)
    w = gguf.GGUFWriter(str(path), "qwen2")
    w.add_string("general.type", "adapter")
    w.add_string("adapter.type", "lora")
    w.add_float32("adapter.lora.alpha", float(spec.rank))
    for layer in range(N_LAYERS):
        for name, in_dim in (("attn_q", HIDDEN), ("ffn_down", FFN)):
            a = rng.normal(0, 1 / np.sqrt(in_dim), size=(spec.rank, in_dim)).astype(np.float32)
            b = rng.normal(0, spec.b_std, size=(HIDDEN, spec.rank)).astype(np.float32)
            w.add_tensor(f"blk.{layer}.{name}.weight.lora_a", a)
            w.add_tensor(f"blk.{layer}.{name}.weight.lora_b", b)
    w.write_header_to_file()
    w.write_kv_data_to_file()
    w.write_tensors_to_file()
    w.close()
