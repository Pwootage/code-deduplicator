"""Extraction/rewrite: turn selected duplicate runs into `.incl` files plus
`#include` lines in the original sources.

Ties together corpus (exact text + positions), selection (which
non-overlapping runs to extract this pass), manifest (persistent hash ->
filename, and hand-edit detection), and naming (Ollama + fallback) into
one pass's worth of filesystem changes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from code_deduplicator.config import Config
from code_deduplicator.corpus import Corpus
from code_deduplicator.manifest import Manifest, content_hash
from code_deduplicator.naming import choose_filename
from code_deduplicator.ollama_client import query_ollama_name
from code_deduplicator.selection import Selection


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    changed_files: frozenset[Path]
    new_incl_files: frozenset[Path]
    skipped_hand_edited: tuple[str, ...]  # filenames whose expected content was tampered with


def _include_path(source_file: Path, incl_file: Path) -> str:
    rel = os.path.relpath(incl_file, start=source_file.parent)
    return Path(rel).as_posix()


def _snippet_text(corpus: Corpus, selection: Selection) -> str:
    pos0 = corpus.positions[selection.occurrences[0]]
    assert pos0 is not None
    units = corpus.file_units[pos0.file]
    return "".join(u.text for u in units[pos0.index : pos0.index + selection.length])


def apply_selections(
    config: Config,
    corpus: Corpus,
    selections: list[Selection],
    manifest: Manifest,
) -> ExtractionResult:
    output_root = config.project_root / config.output_dir
    existing_on_disk = (
        {p.name for p in output_root.iterdir() if p.is_file()} if output_root.is_dir() else set()
    )

    # Resolve each selection to (snippet_text, filename), skipping any whose
    # manifest-registered .incl file was hand-edited to different content --
    # reusing it would silently swap in the wrong text at every occurrence.
    resolved: list[tuple[Selection, str, str]] = []
    skipped: list[str] = []
    ollama_calls = 0

    for selection in selections:
        snippet_text = _snippet_text(corpus, selection)
        h = content_hash(snippet_text)

        filename = manifest.filename_for(h)
        if filename is not None:
            incl_path = output_root / filename
            if incl_path.exists():
                on_disk = incl_path.read_text(encoding="utf-8", errors="surrogateescape")
                if on_disk != snippet_text:
                    skipped.append(filename)
                    continue
        else:
            raw_name = None
            if config.ollama_enabled:
                raw_name = query_ollama_name(config, snippet_text)
                ollama_calls += 1
                if ollama_calls % 50 == 0:
                    print(f"  ollama: named {ollama_calls} snippet(s) so far...", flush=True)
            used = manifest.filenames() | existing_on_disk
            filename = choose_filename(h, raw_name, used)
            manifest.register(h, filename)

        resolved.append((selection, snippet_text, filename))

    new_incl_files: set[Path] = set()
    if resolved:
        output_root.mkdir(parents=True, exist_ok=True)
    for _selection, snippet_text, filename in resolved:
        incl_path = output_root / filename
        if not incl_path.exists():
            incl_path.write_text(snippet_text, encoding="utf-8", errors="surrogateescape")
            new_incl_files.add(incl_path)

    # Group by source file: (unit_start, unit_end_exclusive, incl_filename)
    # per occurrence, across all resolved selections. Selection guarantees
    # these are non-overlapping in the shared corpus-index space, so
    # per-file unit ranges here are non-overlapping too.
    by_file: dict[Path, list[tuple[int, int, str]]] = {}
    for selection, _text, filename in resolved:
        for occ in selection.occurrences:
            pos = corpus.positions[occ]
            assert pos is not None
            by_file.setdefault(pos.file, []).append(
                (pos.index, pos.index + selection.length, filename)
            )

    changed_files: set[Path] = set()
    for file, ranges in by_file.items():
        ranges.sort()
        units = corpus.file_units[file]
        parts: list[str] = []
        idx = 0
        range_iter = iter(ranges)
        current = next(range_iter, None)
        n = len(units)
        while idx < n:
            if current is not None and idx == current[0]:
                start, end, filename = current
                original_text = "".join(u.text for u in units[start:end])
                rel = _include_path(file, output_root / filename)
                include_line = f'#include "{rel}"'
                if original_text.endswith("\n"):
                    include_line += "\n"
                parts.append(include_line)
                idx = end
                current = next(range_iter, None)
            else:
                parts.append(units[idx].text)
                idx += 1
        file.write_text("".join(parts), encoding="utf-8", errors="surrogateescape")
        changed_files.add(file)

    return ExtractionResult(
        changed_files=frozenset(changed_files),
        new_incl_files=frozenset(new_incl_files),
        skipped_hand_edited=tuple(skipped),
    )
