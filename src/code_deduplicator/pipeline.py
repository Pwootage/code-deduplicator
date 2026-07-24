"""Fixed-point pass loop: rebuild the corpus and re-run detection/selection/
extraction repeatedly until a pass makes no changes or `max_passes` is hit.

Later passes matter: extraction can expose new duplicates that didn't
exist before the previous pass's rewrite (e.g. two files ending up with
the same `#include` line, or code that was adjacent to a removed block
now lining up with code elsewhere).
"""

from __future__ import annotations

import re

from code_deduplicator.config import Config
from code_deduplicator.corpus import Corpus, build_corpus
from code_deduplicator.detection import Match, find_repeated_runs
from code_deduplicator.extraction import ExtractionResult, apply_selections
from code_deduplicator.manifest import Manifest
from code_deduplicator.selection import select_non_overlapping

_INCLUDE_DIRECTIVE = re.compile(r"^\s*#\s*include\b")


def _is_bare_include_directive(match: Match, corpus: Corpus) -> bool:
    """True if `match` is a single atomic unit consisting of an `#include`
    directive on its own.

    At min_lines > 1 this can never arise -- a single-unit match never
    reaches the length threshold. It matters at min_lines == 1: extracting
    a bare `#include` line replaces it with *another* `#include` line
    pointing at the new `.incl` file, which is exactly as duplicate-prone
    as the line it replaced (every occurrence becomes byte-identical
    again). Left unfiltered, every pass would re-wrap the previous pass's
    replacement line in one more layer of indirection, forever, without
    ever reaching a fixed point -- this is what stops that.
    """
    if match.length != 1:
        return False
    pos = corpus.positions[match.occurrences[0]]
    assert pos is not None
    return bool(_INCLUDE_DIRECTIVE.match(corpus.text_at(pos)))


def _is_blank_only(match: Match, corpus: Corpus) -> bool:
    """True if every atomic unit in `match` is blank (whitespace-only).

    A run of blank lines can be byte-identical across files without being
    meaningful duplication -- extracting it just replaces free whitespace
    with an `#include` indirection, and gives the namer (naming.py /
    ollama_client.py) nothing to describe. Cheaper to never select these
    than to special-case naming for content with no content.
    """
    pos = corpus.positions[match.occurrences[0]]
    assert pos is not None
    units = corpus.file_units[pos.file]
    return all(units[pos.index + i].text.strip() == "" for i in range(match.length))


def run_pass(config: Config, manifest: Manifest) -> ExtractionResult:
    corpus = build_corpus(config)
    matches = find_repeated_runs(corpus.tokens, config.min_lines)
    matches = [
        m
        for m in matches
        if not _is_bare_include_directive(m, corpus) and not _is_blank_only(m, corpus)
    ]
    selections = select_non_overlapping(matches)
    return apply_selections(config, corpus, selections, manifest)


def run_to_fixed_point(config: Config) -> list[ExtractionResult]:
    manifest_path = config.project_root / config.manifest_path
    manifest = Manifest.load(manifest_path)

    results: list[ExtractionResult] = []
    for pass_num in range(1, config.max_passes + 1):
        print(f"pass {pass_num}/{config.max_passes}: scanning...", flush=True)
        result = run_pass(config, manifest)
        results.append(result)
        manifest.save(manifest_path)
        print(
            f"pass {pass_num}/{config.max_passes}: "
            f"{len(result.changed_files)} file(s) rewritten, "
            f"{len(result.new_incl_files)} .incl file(s) created",
            flush=True,
        )
        if not result.changed_files:
            break
    return results
