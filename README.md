# NOTE

Other than this comment, this was entirely written by Claude Sonnet 5.

I recommend running this with `--min-lines 1`, just to be safe. :)

# code-deduplicator

A CLI tool that scans a C/C++ project, finds duplicated runs of source
lines anywhere in the tree, and extracts each duplicate into a `.incl`
file pulled back in via `#include`. It runs in passes until a full pass
makes no further changes.

Matches must be byte-for-byte identical (no identifier renaming or
parameterization). Correctness follows from that: `#include` is a literal
text splice, so replacing N identical occurrences of a line-run with
`#include "x.incl"` (where the file contains exactly that text)
reproduces identical preprocessor output by construction.

## Usage

```sh
uv run code-deduplicator [project_root] [--config path.toml] [--min-lines N] [--max-passes N]
```

Config can also be supplied via a TOML file (see `Config` in
`src/code_deduplicator/config.py` for all fields: `min_lines`, file
`extensions`, `exclude_globs`, `output_dir`, `max_passes`,
`manifest_path`, and the `ollama_*` options used for naming extracted
snippets). Copy `config.example.toml` to `config.local.toml` (gitignored)
to set up your own local overrides:

```sh
cp config.example.toml config.local.toml
uv run code-deduplicator --config config.local.toml
```

A `.dedup-manifest.json` file is written to the project root to track
which content hash maps to which generated `.incl` filename, so re-runs
are idempotent and hand-edited `.incl` files are detected and left alone.

## Architecture

- `lexer.py` — splits source into "atomic units" (merging backslash
  continuations and multi-line comments/raw strings) so a match can never
  straddle into or out of one.
- `corpus.py` — whole-codebase token array over those units, with a
  unique sentinel between files so matches can't span a file boundary.
- `detection.py` — suffix array + LCP array finds every maximal repeated
  run of tokens.
- `selection.py` — greedy longest-match-first, non-overlapping selection
  of which runs to extract in a given pass.
- `manifest.py` / `naming.py` / `ollama_client.py` — persistent
  hash→filename manifest, Ollama-based naming with a hash fallback.
- `extraction.py` — writes `.incl` files and rewrites sources to
  `#include` them.
- `pipeline.py` / `cli.py` — the fixed-point pass loop and CLI.

Note: `.incl` files never get a marker comment, deliberately — adding any
byte not present in the original would break the "identical preprocessor
output" correctness guarantee above. Hand-edit detection instead lives
entirely in the manifest (see `manifest.py`'s docstring).

## Development

```sh
uv run pytest -q
```

`tests/test_smoke.py` verifies correctness for real by diffing actual
`cc -E -P` preprocessor output before and after extraction, not just by
reconstructing text by hand.
