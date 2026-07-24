# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A CLI tool that scans a C/C++ project, finds duplicated runs of source
lines anywhere in the tree, and extracts each duplicate into a `.incl`
file pulled back in via `#include`. It runs in passes until a full pass
makes no further changes.

Matches must be identical up to leading/trailing per-line whitespace (no
identifier renaming or parameterization) — see
`lexer.normalize_for_matching`. Correctness follows from that: `#include`
is a literal text splice, so replacing N occurrences of a line-run that
are byte-identical modulo indentation with `#include "x.incl"` (where the
file contains the exact bytes of whichever occurrence the snippet was
drawn from) reproduces equivalent preprocessor output by construction —
C/C++ preprocessing is insensitive to leading/trailing whitespace outside
string/char literals and comments, which is exactly the whitespace this
normalization touches (atomic units keep those constructs intact; see
`lexer.py`). This near-byte-identity invariant is the thing to protect
above all else when touching `lexer.py`, `corpus.py`, `extraction.py`, or
`manifest.py` — see the docstrings in those files for why each
precaution exists before changing them.

## Commands

```sh
uv run code-deduplicator [project_root] [--config path.toml] [--min-lines N] [--max-passes N]
uv run pytest -q                       # full suite
uv run pytest tests/test_detection.py  # single file
uv run pytest tests/test_detection.py::test_name -q  # single test
```

`tests/test_smoke.py` is skipped automatically if no C compiler (`cc`) is
on PATH — it verifies correctness by diffing actual `cc -E -P`
preprocessor output before and after extraction, not just by
reconstructing text by hand. If you change `lexer.py`, `selection.py`, or
`extraction.py`, make sure this test actually runs (check `cc` is
available) rather than trusting the other unit tests alone.

Config can also be supplied via a TOML file; see `Config` in
`src/code_deduplicator/config.py` for all fields (`min_lines`,
`extensions`, `exclude_globs`, `output_dir`, `max_passes`,
`manifest_path`, and the `ollama_*` options used for naming extracted
snippets).

## Pipeline architecture

Each run executes `pipeline.run_to_fixed_point`, which repeats a full
pass — rebuild corpus, detect, select, extract — until a pass changes no
files or `max_passes` is hit. Later passes matter: extraction can expose
new duplicates that didn't exist before the previous pass's rewrite (e.g.
two files ending up with the same `#include` line).

Data flows through these stages, each in its own module:

1. **`lexer.py`** — splits one file's source into "atomic units": normally
   one physical line, but consecutive physical lines are merged whenever
   splitting them would be unsafe (backslash-newline continuations,
   multi-line block comments, raw string literals). Matches are only ever
   made of whole atomic units, so a match can never straddle into or out
   of a comment/string/continuation and silently change meaning.
2. **`corpus.py`** — walks the project, lexes every file, and interns each
   atomic unit's exact text into a whole-codebase token array (equal
   tokens iff byte-identical text — no hash-collision risk). A unique
   negative sentinel token is inserted between files so a detected match
   can never span a file boundary.
3. **`detection.py`** — suffix array (Manber-Myers prefix doubling) + LCP
   array (Kasai's algorithm) finds every maximal repeated run of tokens,
   decomposed via a monotonic stack over the LCP array (the implicit
   suffix tree's internal nodes). Reports all matches, including nested/
   overlapping ones — filtering is `selection.py`'s job.
4. **`selection.py`** — greedy longest-match-first (ties broken by more
   occurrences, then first occurrence, for determinism), picking
   non-overlapping corpus ranges to extract this pass. A match left with
   fewer than 2 non-overlapping occurrences is dropped.
5. **`manifest.py`** / **`naming.py`** / **`ollama_client.py`** —
   `manifest.py` is the persistent JSON record (`.dedup-manifest.json` in
   the project root) mapping content hash -> generated `.incl` filename,
   the single source of truth for "this filename should contain exactly
   this hash's content." `naming.py` turns a raw Ollama response (or its
   absence) into a sanitized lower_snake_case filename, falling back to
   `dup_<hash prefix>` when naming is unavailable or unparsable.
   `ollama_client.py` is a best-effort, stdlib-only HTTP client that never
   raises — any failure (unreachable host, timeout, bad JSON) returns
   `None` and extraction proceeds with the hash fallback.
6. **`extraction.py`** — ties it all together: resolves each selection to
   `(snippet_text, filename)` via the manifest (skipping any whose
   on-disk `.incl` file was hand-edited to different content — reusing it
   would silently swap in the wrong text at every call site), writes new
   `.incl` files, and rewrites source files to `#include` them.
7. **`pipeline.py`** / **`cli.py`** — the fixed-point loop and argument
   parsing / result reporting.

## Key invariants to preserve

- **No marker comments in `.incl` files.** Deliberately: adding any byte
  not present in the original would break the "identical preprocessor
  output" guarantee. Hand-edit detection lives entirely in the manifest
  (hash comparison against on-disk content), not in-file markers.
- **Content hashing must be stable across processes.** `manifest.py`
  explicitly uses `hashlib.sha256`, never Python's built-in `hash()`
  (randomized per-process via `PYTHONHASHSEED`), since the manifest must
  stay meaningful across separate runs.
- **File I/O uses `errors="surrogateescape"`** throughout (corpus
  reading, extraction writing, manifest comparison) so files that aren't
  valid UTF-8 still round-trip byte-for-byte.
- **Sentinel tokens between files** (`corpus.py`) are what makes it safe
  for `detection.py` to not special-case file boundaries at all.
