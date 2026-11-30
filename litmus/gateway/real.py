"""Real third-party endpoints (docs/02 §2.2: mixed into assignments, never scored).

Configured in a JSON file (LITMUS_REAL_ENDPOINTS_PATH), one object per endpoint:
  {"id": "short-public-name", "base_url": "https://…/v1", "model": "provider model id",
   "api_key_env": "OPENROUTER_API_KEY", "extra_body": {...optional request fields...}}
Keys are never in the file: only the name of the environment variable that holds one.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


@dataclass(frozen=True)
class RealEndpoint:
    id: str
    base_url: str
    model: str
    api_key_env: str | None = None
    extra_body: dict[str, Any] = field(default_factory=dict, hash=False)


def load_real_endpoints(path: str | Path | None) -> list[RealEndpoint]:
    if not path:
        return []
    raw = json.loads(Path(path).read_text())
    out: list[RealEndpoint] = []
    for d in raw:
        ep = RealEndpoint(
            id=str(d["id"]),
            base_url=str(d["base_url"]),
            model=str(d["model"]),
            api_key_env=d.get("api_key_env"),
            extra_body=dict(d.get("extra_body") or {}),
        )
        if not ID_RE.match(ep.id):
            raise ValueError(f"bad endpoint id {ep.id!r} (lowercase letters, digits, . _ -)")
        if not ep.base_url.startswith("https://"):
            raise ValueError(f"{ep.id}: base_url must be https")
        if any(k in ep.extra_body for k in ("messages", "prompt", "temperature", "seed", "n")):
            raise ValueError(f"{ep.id}: extra_body can't override the audited request")
        out.append(ep)
    if len({e.id for e in out}) != len(out):
        raise ValueError("duplicate endpoint id")
    return out
