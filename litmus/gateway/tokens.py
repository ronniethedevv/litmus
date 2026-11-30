"""Token counting with the claimed model's own tokenizer (docs/02 §2.1: usage is recomputed
with the claimed tokenizer, so a substitute with another tokenizer can't leak through it)."""

from __future__ import annotations

from litmus.gateway.normalize import TokenCounter


def claimed_tokenizer(model_path: str) -> TokenCounter:
    """Load only the vocabulary of the claimed GGUF (no weights) and return a counter."""
    from llama_cpp import Llama

    vocab = Llama(model_path=model_path, vocab_only=True, verbose=False)

    def count(text: str) -> int:
        if not text:
            return 0
        return len(vocab.tokenize(text.encode(), add_bos=False, special=False))

    return count
