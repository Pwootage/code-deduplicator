# Progress log — code-deduplicator

Working notes for resuming this project in a different session/environment
(e.g. the CLI in a VM). The pipeline is now feature-complete end to end;
this file mainly exists to record *why* things are the way they are, since
that context doesn't show up in a `git log` skim. Fold anything still
useful into README.md and delete this file once it stops earning its keep.

## What this is

A Python CLI tool that scans a C/C++ project, finds duplicated runs of
source lines anywhere in the tree, and extracts each duplicate into a
`.incl` file pulled back in via `#include`, naming the file descriptively
using a local Ollama model. Runs in passes until a full pass makes no
further changes (fixed point). Managed with `uv`.

## Locked-in design decisions

- **Match strictness**: exact text only. No identifier-renaming/parameterized
  dedup — occurrences must be byte-identical.
- **Correctness model**: no build-check step. `#include` is a literal text
  splice performed by the preprocessor, so replacing N byte-identical
  occurrences of a line-run with `#include "x.incl"` (where the file
  contains exactly that text) reproduces identical preprocessor output by
  construction. Correctness comes from the algorithm, not from compiling.
  Verified for real in `tests/test_smoke.py` by diffing actual `cc -E -P`
  output before/after extraction, not just by reconstructing text by hand.
- **Match scope**: whole-codebase, any-length matches (not per-file/
  per-function only), with a configurable minimum line count.
- **Dependencies**: zero third-party runtime dependencies — stdlib
  `urllib` for the Ollama HTTP API, stdlib everywhere else (suffix
  array/lexer logic). `pytest` is the one approved dev-only dependency.
- **Manifest storage**: JSON file (`.dedup-manifest.json`), not SQLite —
  small (hash→filename), git-diff-friendly (sorted keys on save).
- **No in-file marker comment** (deviates from the original architecture
  sketch): a marker comment inside a `.incl` file would add bytes not
  present in the pre-extraction original, breaking the "identical
  preprocessor output" correctness guarantee above. Instead the manifest
  itself (external JSON) is the sole source of truth for "this filename
  should contain exactly this hash's content" — see `manifest.py`'s
  docstring and `is_current()`.
- **User preference**: always ask before adding a new dependency so it can
  be audited first — don't `uv add` anything without checking in chat.

## Architecture — all 10 pieces implemented, all tested

Module map (`src/code_deduplicator/`):

1. `corpus.py::discover_files` — walk project root, configurable
   extensions/exclude globs.
2. `lexer.py::build_atomic_units` — classifies byte ranges (comment/
   string/raw-string/code), merges backslash-continuations and multi-line
   comment/raw-string spans into single "atomic units" so a match can
   never straddle into/out of one. This is the trickiest correctness piece
   and was finished first.
3. `corpus.py::build_corpus` — per-file atomic units → whole-codebase
   array of interned content-ids (token equality == exact text equality,
   no hash-collision risk) with unique negative sentinel tokens between
   files, so a match can never span a file boundary. Reads with
   `errors="surrogateescape"` so non-utf8 bytes round-trip exactly when
   written back out later.
4. `detection.py::find_repeated_runs` — suffix array (prefix-doubling) +
   Kasai LCP array + monotonic-stack decomposition into every *maximal*
   repeated run (>=2 occurrences, length >= `min_lines`). Nested groups
   (a subset sharing an even longer common prefix) are reported as
   separate matches; selection decides what to keep. Cross-checked
   against an independent O(n^2) brute-force reference over 300 random
   inputs in `tests/test_detection.py`.
5. `selection.py::select_non_overlapping` — per pass, longest-match-first
   greedy selection using a sorted disjoint-interval structure; a match
   left with <2 non-overlapping occurrences after conflicts are removed is
   dropped. Non-globally-optimal but simple, as planned.
6. `manifest.py` — JSON `content_hash -> filename` (sha256, not Python's
   randomized `hash()`), plus `is_current()` for hand-edit detection.
7. `naming.py` + `ollama_client.py` — `ollama_client.query_ollama_name`
   does the stdlib-`urllib` HTTP call to Ollama and never raises (returns
   None on any failure — unreachable/timeout/malformed response).
   `naming.sanitize_name` pulls alphanumeric words out of arbitrary model
   output (LLMs ignore "reply with only the name" constantly), falls back
   to `dup_<hash prefix>` on garbage/None, and `dedupe_filename` appends a
   numeric suffix on collision.
8. `extraction.py::apply_selections` — the integration point: resolves
   each selection to (snippet text, filename) via the manifest cache
   (skip Ollama entirely on a cache hit — needed for cross-pass
   determinism, not just perf) or fresh naming; **skips** any selection
   whose manifest-registered `.incl` file was hand-edited away from the
   expected content (reusing it would splice the wrong text at every
   occurrence — a correctness issue, not just politeness); writes new
   `.incl` files flat under `output_dir`; rewrites source files replacing
   matched ranges with a single `#include "<relative-path>"` line, path
   computed per including file via `os.path.relpath`.
9. Manifest & idempotency — covered by 6 + 8 together; verified in
   `tests/test_smoke.py` that a second full run makes zero changes and a
   hand-edited `.incl` file survives a rerun untouched.
10. `pipeline.py::run_to_fixed_point` + `cli.py::main` — loads the
    manifest once, repeats `run_pass` (rebuild corpus → detect → select →
    extract) until a pass changes zero files or `max_passes` is hit,
    saving the manifest after every pass. CLI takes `project_root`,
    `--config`, `--min-lines`, `--max-passes`.

## Status

`uv run pytest -q` → **81 passed** (as of this log). No known failing or
skipped tests (the smoke test module skips only if no `cc`/C compiler is
on PATH, which isn't the case in the usual dev container).

Manually verified the installed CLI entry point too (`uv run
code-deduplicator <dir> --min-lines 3`), including graceful fallback to
hash-based naming when Ollama is unreachable, and a no-op second
invocation.

Everything from the original 10-piece plan is implemented. Nothing is
currently in progress.

## Possible follow-ups (not started, not blocking)

- `config.py` has no dedicated test file (only exercised indirectly via
  `tests/test_corpus.py`); low-risk so far, revisit if it grows logic
  beyond straightforward TOML loading.
- Suffix array construction is O(n log^2 n) prefix-doubling; fine for the
  project sizes exercised so far, but could be swapped for a linear-time
  construction (DC3/SA-IS) if it ever becomes a bottleneck on very large
  codebases — no evidence yet that it needs to.
- No `--dry-run` CLI flag (report what would change without writing
  anything) — straightforward to add if wanted, deliberately left out
  since nothing in the current design needed it.

## Repo state note

Nothing has been committed to git yet as of this log (`git status` shows
everything untracked, "No commits yet" on `main`). Commit when ready so
this travels with the repo to another checkout/VM.
