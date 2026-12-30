"""Load documents and recorded responses."""
from __future__ import annotations

import gzip
import json
from pathlib import Path


def load_spec(path: Path) -> dict:
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(spec, dict) or not str(spec.get("openapi", "")).startswith("3.") or "paths" not in spec:
        raise ValueError(f"{path} is not an OpenAPI 3 document in JSON")
    return spec


def load_responses(path: Path) -> list[dict]:
    raw = Path(path).read_bytes()
    text = (gzip.decompress(raw) if str(path).endswith(".gz") else raw).decode()
    return [json.loads(line) for line in text.splitlines() if line.strip()]
