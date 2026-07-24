"""Manifest: persistent JSON record of content-hash -> generated .incl filename.

Deliberately no in-file marker comment (unlike the original architecture
sketch): adding any extra bytes to a `.incl` file, even a comment, would
make the post-`#include` preprocessor output at each call site diverge
from the pre-extraction original -- exactly what this project's
correctness model depends on staying unchanged (an `#include` is a literal
text splice; the `.incl` file must contain *only* the matched text).
Instead the manifest itself is the single source of truth for "this exact
filename should contain exactly this hash's content"; a mismatch on disk
means the file was edited outside the tool, so it's left alone and
excluded from further splitting.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path


def content_hash(text: str) -> str:
    """Stable content hash for manifest keys.

    Must NOT be Python's built-in `hash()`: that's randomized per-process
    (via PYTHONHASHSEED) and would make the manifest useless across runs.
    """
    return hashlib.sha256(text.encode("utf-8", errors="surrogateescape")).hexdigest()


@dataclass
class Manifest:
    entries: dict[str, str] = field(default_factory=dict)  # content_hash -> filename

    @classmethod
    def load(cls, path: Path) -> "Manifest":
        if not path.exists():
            return cls()
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return cls(entries=dict(data))

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.entries, fh, indent=2, sort_keys=True)
            fh.write("\n")

    def filename_for(self, hash_: str) -> str | None:
        return self.entries.get(hash_)

    def hash_for_filename(self, filename: str) -> str | None:
        for h, f in self.entries.items():
            if f == filename:
                return h
        return None

    def register(self, hash_: str, filename: str) -> None:
        self.entries[hash_] = filename

    def filenames(self) -> set[str]:
        return set(self.entries.values())

    def is_current(self, filename: str, text: str) -> bool:
        """True iff `filename` is a manifest-tracked file whose expected
        content hash matches `text`'s hash -- i.e. it's safe to treat as
        tool-owned and still in sync with what the tool generated.
        """
        expected = self.hash_for_filename(filename)
        return expected is not None and expected == content_hash(text)
