"""Response normalisation (docs/02 §2.1 hard rule, §6 rows 5-6).

The gateway never forwards an upstream body or header. It rebuilds every response from
whitelisted content only (choice text and finish reason), with fresh IDs and timestamps,
a constant ``model`` and ``system_fingerprint``, and ``usage`` recomputed with the claimed
model's tokenizer. Decoys and real endpoints therefore look identical at the field level.
Errors use one fixed body per status.
"""

from __future__ import annotations

import secrets
import time
from collections.abc import Callable
from typing import Any

from fastapi.responses import JSONResponse

TokenCounter = Callable[[str], int]
SYSTEM_FINGERPRINT = "fp_0a1b2c3d4e"

ERROR_MESSAGES = {
    400: "Invalid request.",
    404: "The model endpoint does not exist.",
    413: "The prompt is too long.",
    429: "Request budget exhausted for this endpoint.",
    502: "Upstream error.",
}


def error_response(status: int) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "message": ERROR_MESSAGES[status],
                "type": "invalid_request_error" if status < 500 else "server_error",
                "param": None,
                "code": None,
            }
        },
    )


def prompt_text(body: dict[str, Any]) -> str:
    """The text the prompt-token count is computed over (same rule for every upstream)."""
    if "messages" in body:
        return "\n".join(f"{m.get('role', '')}: {m.get('content', '')}" for m in body["messages"])
    return str(body.get("prompt", ""))


def _finish(reason: Any) -> str:
    return "length" if reason == "length" else "stop"


def normalise(
    kind: str,
    upstream: dict[str, Any],
    *,
    request_body: dict[str, Any],
    claimed_model: str,
    count_tokens: TokenCounter,
    created: int | None = None,
) -> dict[str, Any]:
    """Rebuild a chat or text completion from the upstream body's choices only.

    ``created`` is the request arrival time, so it carries no generation-time signal."""
    texts: list[tuple[str, str]] = []
    for ch in upstream.get("choices", []):
        if kind == "chat":
            text = (ch.get("message") or {}).get("content") or ""
        else:
            text = ch.get("text") or ""
        texts.append((str(text), _finish(ch.get("finish_reason"))))
    if not texts:
        raise ValueError("upstream returned no choices")
    prompt_tokens = count_tokens(prompt_text(request_body))
    completion_tokens = sum(count_tokens(t) for t, _ in texts)
    usage = {
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
    }
    common = {
        "created": int(time.time()) if created is None else created,
        "model": claimed_model,
        "system_fingerprint": SYSTEM_FINGERPRINT,
        "usage": usage,
    }
    if kind == "chat":
        return {
            "id": "chatcmpl-" + secrets.token_hex(12),
            "object": "chat.completion",
            **common,
            "choices": [
                {
                    "index": i,
                    "message": {"role": "assistant", "content": t},
                    "logprobs": None,
                    "finish_reason": fr,
                }
                for i, (t, fr) in enumerate(texts)
            ],
        }
    return {
        "id": "cmpl-" + secrets.token_hex(12),
        "object": "text_completion",
        **common,
        "choices": [
            {"index": i, "text": t, "logprobs": None, "finish_reason": fr}
            for i, (t, fr) in enumerate(texts)
        ],
    }
