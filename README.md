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
snippets).

A `.dedup-manifest.json` file is written to the project root to track
which content hash maps to which generated `.incl` filename, so re-runs
are idempotent and hand-edited `.incl` files are detected and left alone.

## Development

```sh
uv run pytest -q
```

See `PROGRESS.md` for design notes and architecture.
