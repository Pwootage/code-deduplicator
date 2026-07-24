"""Corpus builder: turn a project tree into one whole-codebase token array.

Each file is split into atomic units (see `lexer.py`). Each unit is
interned to a small integer id keyed by its whitespace-normalized text
(`lexer.normalize_for_matching`: leading/trailing whitespace stripped per
physical line) -- there's no hash-collision risk, since interning is a
dict keyed on the normalized string itself, not a hash of it. Matching is
therefore insensitive to indentation, but extraction still splices in the
exact original bytes of whichever occurrence the snippet is drawn from
(see `extraction._snippet_text`), so this only widens what counts as a
duplicate, never what ends up on disk.

A unique negative sentinel token is inserted between files so a repeated
run detected later (suffix array/LCP) can never span a file boundary --
without it, the last unit of file A and the first unit of file B could
appear adjacent in the token array and look like part of a match.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from code_deduplicator.config import Config
from code_deduplicator.lexer import AtomicUnit, build_atomic_units, normalize_for_matching


@dataclass(frozen=True, slots=True)
class UnitPosition:
    file: Path
    index: int  # index into file_units[file]


@dataclass(frozen=True, slots=True)
class Corpus:
    tokens: list[int]
    positions: list[UnitPosition | None]  # None at file-boundary sentinels
    file_units: dict[Path, list[AtomicUnit]]

    def text_at(self, pos: UnitPosition) -> str:
        return self.file_units[pos.file][pos.index].text


def discover_files(config: Config) -> list[Path]:
    """Walk project_root for files matching `extensions`, skipping `exclude_globs`."""
    root = config.project_root
    exts = set(config.extensions)
    files = []
    for path in root.rglob("*"):
        if not path.is_file() or path.suffix not in exts:
            continue
        rel = path.relative_to(root)
        if any(rel.match(pattern) for pattern in config.exclude_globs):
            continue
        files.append(path)
    return sorted(files)


def build_corpus(config: Config) -> Corpus:
    files = discover_files(config)
    tokens: list[int] = []
    positions: list[UnitPosition | None] = []
    file_units: dict[Path, list[AtomicUnit]] = {}

    text_to_id: dict[str, int] = {}
    next_id = 0
    next_sentinel = -1

    for i, file in enumerate(files, start=1):
        if i % 50 == 0:
            print(f"  scanning: {i}/{len(files)} file(s)...", flush=True)

        # surrogateescape: decode/re-encode round-trips exact original bytes
        # even if a file isn't valid utf-8, since we may write it back later.
        text = file.read_text(encoding="utf-8", errors="surrogateescape")
        units = build_atomic_units(text)
        file_units[file] = units

        for idx, unit in enumerate(units):
            key = normalize_for_matching(unit.text)
            uid = text_to_id.get(key)
            if uid is None:
                uid = next_id
                text_to_id[key] = uid
                next_id += 1
            tokens.append(uid)
            positions.append(UnitPosition(file=file, index=idx))

        tokens.append(next_sentinel)
        positions.append(None)
        next_sentinel -= 1

    return Corpus(tokens=tokens, positions=positions, file_units=file_units)
