"""Likelihood test (reference-miner candidate; P1-T07 finding).

The miner scores each endpoint completion under its own local copy of the claimed model:
the mean per-token log-probability at the audit's sampling temperature. Honest samples are
draws from that very distribution; a substitute's samples are systematically less (or, for a
more peaked substitute, more) likely under it. This is the idea behind the rank-based
uniformity test (arXiv 2506.06975), here as a two-sided permutation test on the mean
difference between endpoint and reference scores within each prompt.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from litmus.miner.engines.met_mmd import TestResult


class LoglikScorer:
    """Mean log p(completion | prompt) under the local claimed model at temperature T."""

    def __init__(self, model_path: str, temperature: float, n_threads: int = 4) -> None:
        from llama_cpp import Llama
        from llama_cpp.llama_chat_format import Jinja2ChatFormatter

        self.llm: Any = Llama(
            model_path=model_path, n_ctx=1024, n_threads=n_threads, logits_all=True, verbose=False
        )
        meta = self.llm.metadata
        eos = self.llm.detokenize([self.llm.token_eos()]).decode(errors="ignore")
        bos = self.llm.detokenize([self.llm.token_bos()]).decode(errors="ignore")
        self.fmt = Jinja2ChatFormatter(
            template=meta["tokenizer.chat_template"], eos_token=eos, bos_token=bos
        )
        self.t = temperature

    def prompt_tokens(self, prompt: str) -> list[int]:
        text = self.fmt(messages=[{"role": "user", "content": prompt}]).prompt
        toks: list[int] = self.llm.tokenize(text.encode(), add_bos=False, special=True)
        return toks

    def score(self, prompt: str, completion: list[int]) -> float:
        return self.scores(prompt, completion)[0]

    def scores(self, prompt: str, completion: list[int]) -> tuple[float, float]:
        """(mean log-likelihood at temperature T, mean log token-rank). Rank 1 = the most
        likely next token; ranks don't depend on temperature (D18 / RUT log-rank)."""
        if not completion:
            return 0.0, 0.0
        pt = self.prompt_tokens(prompt)
        toks = pt + list(completion)
        self.llm.reset()
        self.llm.eval(toks)
        logits = np.asarray(self.llm.scores[len(pt) - 1 : len(toks) - 1], dtype=np.float64)
        idx = np.arange(len(completion))
        chosen = logits[idx, completion]
        ranks = 1.0 + np.sum(logits > chosen[:, None], axis=1)
        logits /= self.t
        logits -= logits.max(axis=1, keepdims=True)
        logp = logits - np.log(np.exp(logits).sum(axis=1, keepdims=True))
        return float(logp[idx, completion].mean()), float(np.log(ranks).mean())


def loglik_test(
    lx: np.ndarray,
    px: np.ndarray,
    ly: np.ndarray,
    py: np.ndarray,
    *,
    n_perm: int = 300,
    seed: int = 0,
) -> TestResult:
    """Two-sided permutation test that endpoint scores ``lx`` and reference scores ``ly``
    come from the same distribution, permuting within prompts. Statistic: mean over endpoint
    samples of (score - mean reference score for its prompt). ``z`` is |standardised|."""
    if len(lx) == 0 or len(ly) == 0:
        raise ValueError("need samples on both sides")
    scores = np.concatenate([lx, ly])
    prompts = np.concatenate([px, py])
    is_x = np.concatenate([np.ones(len(lx), bool), np.zeros(len(ly), bool)])
    uniq = np.unique(prompts)

    def stat(mask: np.ndarray) -> float:
        diffs = []
        for p in uniq:
            sel = prompts == p
            xs, ys = scores[sel & mask], scores[sel & ~mask]
            if len(xs) and len(ys):
                diffs.extend(xs - ys.mean())
        return float(np.mean(diffs)) if diffs else 0.0

    obs = stat(is_x)
    rng = np.random.default_rng(seed)
    strata = [np.flatnonzero(prompts == p) for p in uniq]
    null = np.empty(n_perm)
    for t in range(n_perm):
        perm = is_x.copy()
        for idx in strata:
            perm[idx] = rng.permutation(is_x[idx])
        null[t] = stat(perm)
    mu, sd = float(null.mean()), float(null.std())
    p_value = (1 + np.sum(np.abs(null - mu) >= abs(obs - mu))) / (1 + n_perm)
    z = abs(obs - mu) / sd if sd > 0 else 0.0
    return TestResult(mmd2=obs, p_value=float(p_value), z=z, two_sided=True)
