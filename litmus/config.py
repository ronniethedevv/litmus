"""Every tunable parameter from docs/02 §9, in one place.

Override any field with an environment variable prefixed ``LITMUS_`` (for example
``LITMUS_K_DECOYS=8``). Fields marked provisional are re-proposed after the
Phase 0 measurements or the Phase 1 sim (PROGRESS.md decisions D4, D5).
"""

from __future__ import annotations

from typing import Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

VARIANTS_SUBSTITUTED: tuple[str, ...] = (
    "quantized",
    "perturbed",
    "mixed",
    "evader",
    "other_family",
)


DEPLOYMENT_FIELDS = frozenset(
    {
        "models_dir",
        "network",
        "netuid",
        "wallet_name",
        "wallet_hotkey",
        "gateway_url",
        "benchmark_hashes_path",
        "upstream_timeout_s",
        "timelock_secret",
        "timelock_margin_s",
        "real_endpoints_path",
        "trust_window_epochs",
        "trust_consistent_p",
        "trust_inconsistent_p",
        "trust_min_verdicts",
    }
)


class LitmusConfig(BaseSettings):
    """Mechanism and deployment parameters (docs/02 §9)."""

    model_config = SettingsConfigDict(env_prefix="LITMUS_", env_file=".env", extra="ignore")

    # --- Models (§2) ---
    claimed_model: str = "Qwen2.5-0.5B-Instruct-Q8_0"
    models_dir: str = "./models"

    # --- Assignments (§3) --- budget set by D13 (Option A)
    k_decoys: int = Field(8, ge=1)
    m_real_min: int = Field(0, ge=0)
    m_real_max: int = Field(3, ge=0)
    n_max_audited: int = Field(5, ge=1)  # D12
    pi_min: float = Field(0.5, gt=0.0, lt=1.0)
    pi_max: float = Field(0.7, gt=0.0, lt=1.0)
    budget_b: int = Field(30, ge=1)
    max_tokens: int = Field(32, ge=1)
    audit_deadline_s: int = Field(45 * 60, ge=60)

    # --- Gateway (D9) ---
    t_min: float = Field(0.7, ge=0.0)  # temperature floor; provisional
    max_prompt_tokens: int = Field(512, ge=1)  # Gate 0 M3; provisional
    max_inflight_per_miner: int = Field(1, ge=1)  # fair queuing (M3)
    upstream_timeout_s: float = Field(120.0, gt=0)

    # --- Commitment (D11) ---
    commit_delta_blocks: int = Field(3, ge=1)  # randomness block = b + delta; provisional

    # --- Scoring (§5) ---
    clip_lo: float = 0.02
    clip_hi: float = 0.98
    missing_p: float = 0.5
    ema_alpha: float = Field(0.2, gt=0.0, le=1.0)

    # --- Evader (§2.3) --- burst and benchmark list provisional (D5)
    evader_repeat_r: int = Field(3, ge=1)
    evader_window_s: int = Field(10 * 60, ge=1)
    evader_burst_floor: int = Field(4, ge=1)
    evader_burst_factor: float = Field(2.0, gt=0.0)
    evader_burst_window_s: int = Field(60, ge=1)
    benchmark_prompts_per_source: int = Field(500, ge=0)
    benchmark_sources: tuple[str, ...] = (
        "alpaca_eval",
        "mt_bench",
        "gsm8k_test",
        "mmlu_test",
        "humaneval",
        "model_equality_testing",
        "llm_api_audit",
    )

    # --- Variants (§2.1) --- mix provisional (D5)
    mixed_p: tuple[float, ...] = (0.1, 0.3, 0.5)
    variant_mix: dict[str, float] = {  # D25: evader 0.35, the rest scaled from the D5 mix
        "quantized": 0.203125,
        "perturbed": 0.203125,
        "mixed": 0.1625,
        "evader": 0.35,
        "other_family": 0.08125,
    }
    other_family_enabled: bool = False  # no other-family model built yet (spec §2.1: optional)
    benchmark_hashes_path: str | None = "data/benchmark_hashes.txt"  # D5/D23
    # D23: evader thresholds drawn secretly per epoch from these committed ranges
    evader_repeat_r_choices: tuple[int, ...] = (2, 3, 4)
    evader_window_s_range: tuple[int, int] = (300, 1200)
    evader_burst_factor_range: tuple[float, float] = (1.5, 3.0)
    latency_window: int = Field(200, ge=1)  # generations kept for the latency profile (D22)
    latency_headroom: float = Field(0.25, ge=0.0)  # D22 padding target margin; provisional
    latency_calibration_requests: int = Field(4, ge=1)  # honest warm-up per epoch load
    latency_masked_share: float = Field(1.0, ge=0.0, le=1.0)  # D22: every substitute
    # Per-task secret LoRA (D10); b_std calibrated in the Phase 1 sim (None = not chosen).
    lora_rank: int = Field(8, ge=1)
    perturbed_b_stds: tuple[float, ...] = (0.02, 0.05)  # D15 ladder: hard, easy
    quantized_lora_b_std: float = Field(0.002, ge=0.0)  # D15: fingerprint breaker only
    quant_mix_bases: tuple[str, ...] = ("Q4_0", "Q3_K_M")  # D15
    honest_flash_attn_toggle: bool = True  # D9

    # --- Product (§7) ---
    trust_min_percentile: float = Field(25.0, ge=0.0, le=100.0)
    # product presentation only (not scoring); provisional, see PROGRESS open questions
    trust_window_epochs: int = Field(20, ge=1)
    trust_consistent_p: float = Field(0.1, gt=0.0, lt=0.5)
    trust_inconsistent_p: float = Field(0.9, gt=0.5, lt=1.0)
    trust_min_verdicts: int = Field(3, ge=1)

    # --- Deployment ---
    network: str = "test"
    netuid: int | None = None  # must be set for chain use; 0 is root
    wallet_name: str = "litmus-owner"
    wallet_hotkey: str = "default"
    gateway_url: str = "http://127.0.0.1:8100"
    # D28: also publish the epoch secret as a drand-timelocked channel commitment that the chain
    # reveals by itself after the audit deadline (+ margin). Off until the first plain testnet
    # run works (approved plan); turning it on doesn't change any schedule or score.
    timelock_secret: bool = False
    # §2.2 real endpoints (litmus/gateway/real.py); None = decoys only
    real_endpoints_path: str | None = None
    timelock_margin_s: int = Field(300, ge=0)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not 0.0 < self.clip_lo < self.clip_hi < 1.0:
            raise ValueError("need 0 < clip_lo < clip_hi < 1")
        if self.pi_min > self.pi_max:
            raise ValueError("pi_min must be <= pi_max")
        if self.m_real_min > self.m_real_max:
            raise ValueError("m_real_min must be <= m_real_max")
        if set(self.variant_mix) - set(VARIANTS_SUBSTITUTED):
            raise ValueError(f"unknown variant in variant_mix: {self.variant_mix}")
        if abs(sum(self.variant_mix.values()) - 1.0) > 1e-9:
            raise ValueError("variant_mix must sum to 1")
        if any(not 0.0 < p < 1.0 for p in self.mixed_p):
            raise ValueError("mixed_p values must be in (0, 1)")
        return self

    def mechanism_hash(self) -> str:
        """sha256 of the canonical mechanism parameters (D20). Deployment fields (network,
        wallet, paths, URLs) are excluded: they don't affect the schedule or the scoring."""
        import hashlib
        import json

        params = self.model_dump(mode="json", exclude=set(DEPLOYMENT_FIELDS))
        blob = json.dumps(params, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(blob.encode()).hexdigest()

    def effective_variant_mix(self) -> dict[str, float]:
        """Variant mix with other_family's share moved to perturbed when it is disabled."""
        mix = dict(self.variant_mix)
        if not self.other_family_enabled:
            mix["perturbed"] = mix.get("perturbed", 0.0) + mix.pop("other_family", 0.0)
        return mix

    def evader_burst_threshold(self, factor: float | None = None) -> int:
        """Max requests per burst window before a request counts as audit-like (§2.3).
        ``factor`` overrides the default burst factor (D23: drawn per epoch)."""
        even_rate = self.budget_b * self.evader_burst_window_s / self.audit_deadline_s
        f = self.evader_burst_factor if factor is None else factor
        return max(self.evader_burst_floor, int(f * even_rate))
