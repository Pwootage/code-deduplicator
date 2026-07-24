"""Fixed-point pass loop: rebuild the corpus and re-run detection/selection/
extraction repeatedly until a pass makes no changes or `max_passes` is hit.

Later passes matter: extraction can expose new duplicates that didn't
exist before the previous pass's rewrite (e.g. two files ending up with
the same `#include` line, or code that was adjacent to a removed block
now lining up with code elsewhere).
"""

from __future__ import annotations

from code_deduplicator.config import Config
from code_deduplicator.corpus import build_corpus
from code_deduplicator.detection import find_repeated_runs
from code_deduplicator.extraction import ExtractionResult, apply_selections
from code_deduplicator.manifest import Manifest
from code_deduplicator.selection import select_non_overlapping


def run_pass(config: Config, manifest: Manifest) -> ExtractionResult:
    corpus = build_corpus(config)
    matches = find_repeated_runs(corpus.tokens, config.min_lines)
    selections = select_non_overlapping(matches)
    return apply_selections(config, corpus, selections, manifest)


def run_to_fixed_point(config: Config) -> list[ExtractionResult]:
    manifest_path = config.project_root / config.manifest_path
    manifest = Manifest.load(manifest_path)

    results: list[ExtractionResult] = []
    for _ in range(config.max_passes):
        result = run_pass(config, manifest)
        results.append(result)
        manifest.save(manifest_path)
        if not result.changed_files:
            break
    return results
