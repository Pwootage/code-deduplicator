"""Corpus builder: turn a project tree into one whole-codebase token array.

Each file is split into atomic units (see `lexer.py`). Every unit's exact
text is interned to a small integer id, so two tokens are equal iff the
underlying unit text is byte-identical -- there's no hash-collision risk,
which matters because the whole correctness model depends on matches being
exact-text matches.

A unique negative sentinel token is inserted between files so a repeated
run detected later (suffix array/LCP) can never span a file boundary --
without it, the last unit of file A and the first unit of file B could
appear adjacent in the token array and look like part of a match.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from code_deduplicator.config import Config
from code_deduplicator.lexer import AtomicUnit, build_atomic_units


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

    for file in files:
        # surrogateescape: decode/re-encode round-trips exact original bytes
        # even if a file isn't valid utf-8, since we may write it back later.
        text = file.read_text(encoding="utf-8", errors="surrogateescape")
        units = build_atomic_units(text)
        file_units[file] = units

        for idx, unit in enumerate(units):
            uid = text_to_id.get(unit.text)
            if uid is None:
                uid = next_id
                text_to_id[unit.text] = uid
                next_id += 1
            tokens.append(uid)
            positions.append(UnitPosition(file=file, index=idx))

        tokens.append(next_sentinel)
        positions.append(None)
        next_sentinel -= 1

    return Corpus(tokens=tokens, positions=positions, file_units=file_units)
