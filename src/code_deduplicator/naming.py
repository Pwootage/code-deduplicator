"""Turn a raw Ollama response (or its absence) into a final `.incl` filename.

Pure/no I/O: doesn't call Ollama and doesn't touch the manifest -- the
caller looks up an existing name for a content hash first (manifest
cache, needed for cross-pass determinism so extraction converges instead
of renaming the same snippet differently every pass), and only reaches
here to mint a *new* name.
"""

from __future__ import annotations

import re

_WORD_RE = re.compile(r"[a-z0-9]+")


def sanitize_name(raw: str | None, max_words: int = 5, max_len: int = 60) -> str | None:
    """Extract a lower_snake_case name from arbitrary model output.

    LLMs often ignore "reply with only the name" and wrap the answer in
    code fences, punctuation, or a full sentence -- pull out alphanumeric
    words and ignore everything else rather than trying to validate a
    strict format.
    """
    if not raw:
        return None
    words = _WORD_RE.findall(raw.lower())
    if not words:
        return None
    return "_".join(words[:max_words])[:max_len].strip("_") or None


def fallback_name(content_hash: str) -> str:
    return f"dup_{content_hash[:12]}"


def dedupe_filename(base_name: str, used_filenames: set[str]) -> str:
    """Append a numeric suffix until `<base_name>[_N].incl` is unused."""
    candidate = f"{base_name}.incl"
    suffix = 2
    while candidate in used_filenames:
        candidate = f"{base_name}_{suffix}.incl"
        suffix += 1
    return candidate


def choose_filename(
    content_hash: str, raw_model_name: str | None, used_filenames: set[str]
) -> str:
    base = sanitize_name(raw_model_name) or fallback_name(content_hash)
    return dedupe_filename(base, used_filenames)
