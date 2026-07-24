"""Command-line entry point for code-deduplicator."""

from __future__ import annotations

import argparse
import sys
from dataclasses import replace
from pathlib import Path

from code_deduplicator.config import Config
from code_deduplicator.pipeline import run_to_fixed_point


def _parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="code-deduplicator",
        description=(
            "Find duplicated runs of C/C++ source lines anywhere in a "
            "project and extract them into #include'd .incl files."
        ),
    )
    parser.add_argument(
        "project_root", nargs="?", default=".", type=Path, help="project root to scan (default: .)"
    )
    parser.add_argument("--config", type=Path, default=None, help="TOML config file")
    parser.add_argument("--min-lines", type=int, default=None, help="override min_lines")
    parser.add_argument("--max-passes", type=int, default=None, help="override max_passes")
    parser.add_argument(
        "--no-ollama",
        action="store_true",
        help="disable Ollama naming; use hash-based .incl filenames only",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = _parse_args(sys.argv[1:] if argv is None else argv)
    project_root = args.project_root.resolve()
    config = Config.load(project_root, args.config)

    overrides = {}
    if args.min_lines is not None:
        overrides["min_lines"] = args.min_lines
    if args.max_passes is not None:
        overrides["max_passes"] = args.max_passes
    if args.no_ollama:
        overrides["ollama_enabled"] = False
    if overrides:
        config = replace(config, **overrides)

    results = run_to_fixed_point(config)

    total_changed = sum(len(r.changed_files) for r in results)
    total_new_incl = sum(len(r.new_incl_files) for r in results)
    print(
        f"{len(results)} pass(es); {total_changed} file(s) rewritten; "
        f"{total_new_incl} .incl file(s) created"
    )
    for i, result in enumerate(results, start=1):
        if result.skipped_hand_edited:
            names = ", ".join(result.skipped_hand_edited)
            print(f"  pass {i}: skipped (hand-edited, left alone): {names}")
