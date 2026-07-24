"""stdlib-only HTTP client for asking a local Ollama instance to name a
short extracted code snippet.

Naming is best-effort: any failure (unreachable host, timeout, malformed
JSON, an unexpected response shape) must never block extraction, since a
hash-based fallback name is always available (see naming.py). This module
therefore never raises -- it returns None on any problem.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request

from code_deduplicator.config import Config


def query_ollama_name(config: Config, snippet_text: str) -> str | None:
    prompt = config.ollama_prompt_template.format(code=snippet_text)
    payload_dict = {"model": config.ollama_model, "prompt": prompt, "stream": False}
    if config.ollama_think is not None:
        payload_dict["think"] = config.ollama_think
    payload = json.dumps(payload_dict).encode("utf-8")
    request = urllib.request.Request(
        f"{config.ollama_host.rstrip('/')}/api/generate",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=config.ollama_timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None

    text = body.get("response") if isinstance(body, dict) else None
    if not isinstance(text, str):
        return None
    text = text.strip()
    return text or None
