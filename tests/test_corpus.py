from pathlib import Path

from code_deduplicator.config import Config
from code_deduplicator.corpus import build_corpus, discover_files


def _write(root: Path, rel: str, content: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def test_discover_files_filters_by_extension(tmp_path):
    _write(tmp_path, "a.c", "int a;\n")
    _write(tmp_path, "b.py", "a = 1\n")
    _write(tmp_path, "sub/c.h", "int c;\n")
    config = Config(project_root=tmp_path)
    found = discover_files(config)
    assert found == sorted([tmp_path / "a.c", tmp_path / "sub" / "c.h"])


def test_discover_files_respects_exclude_globs(tmp_path):
    _write(tmp_path, "keep.c", "int a;\n")
    _write(tmp_path, "build/skip.c", "int b;\n")
    _write(tmp_path, "gen/thing.incl", "int c;\n")
    config = Config(
        project_root=tmp_path,
        extensions=(".c", ".incl"),
    )
    found = discover_files(config)
    assert found == [tmp_path / "keep.c"]


def test_build_corpus_identical_units_share_token_id(tmp_path):
    _write(tmp_path, "a.c", "foo();\nbar();\n")
    _write(tmp_path, "b.c", "foo();\nbaz();\n")
    config = Config(project_root=tmp_path)
    corpus = build_corpus(config)

    # "foo();\n" appears in both files and must map to the same token id.
    a_units = corpus.file_units[tmp_path / "a.c"]
    b_units = corpus.file_units[tmp_path / "b.c"]
    assert a_units[0].text == "foo();\n" == b_units[0].text

    a_foo_idx = corpus.positions.index(
        next(p for p in corpus.positions if p and p.file.name == "a.c" and p.index == 0)
    )
    b_foo_idx = corpus.positions.index(
        next(p for p in corpus.positions if p and p.file.name == "b.c" and p.index == 0)
    )
    assert corpus.tokens[a_foo_idx] == corpus.tokens[b_foo_idx]

    # "bar();\n" and "baz();\n" differ and must get different token ids.
    bar_token = corpus.tokens[corpus.positions.index(
        next(p for p in corpus.positions if p and p.file.name == "a.c" and p.index == 1)
    )]
    baz_token = corpus.tokens[corpus.positions.index(
        next(p for p in corpus.positions if p and p.file.name == "b.c" and p.index == 1)
    )]
    assert bar_token != baz_token


def test_build_corpus_ignores_leading_trailing_whitespace_differences(tmp_path):
    _write(tmp_path, "a.c", "foo();\n")
    _write(tmp_path, "b.c", "    foo();  \n")
    config = Config(project_root=tmp_path)
    corpus = build_corpus(config)

    # Text differs (indentation), but the units must still intern to the
    # same token since matching ignores per-line leading/trailing whitespace.
    a_units = corpus.file_units[tmp_path / "a.c"]
    b_units = corpus.file_units[tmp_path / "b.c"]
    assert a_units[0].text != b_units[0].text  # exact bytes are preserved...

    a_idx = corpus.positions.index(
        next(p for p in corpus.positions if p and p.file.name == "a.c" and p.index == 0)
    )
    b_idx = corpus.positions.index(
        next(p for p in corpus.positions if p and p.file.name == "b.c" and p.index == 0)
    )
    assert corpus.tokens[a_idx] == corpus.tokens[b_idx]  # ...but tokens still match


def test_build_corpus_inserts_unique_sentinel_between_files(tmp_path):
    _write(tmp_path, "a.c", "foo();\n")
    _write(tmp_path, "b.c", "bar();\n")
    config = Config(project_root=tmp_path)
    corpus = build_corpus(config)

    # 2 real units + 2 sentinels (one per file) = 4 tokens.
    assert len(corpus.tokens) == 4
    assert len(corpus.positions) == 4

    sentinels = [t for t, p in zip(corpus.tokens, corpus.positions) if p is None]
    assert len(sentinels) == 2
    assert len(set(sentinels)) == 2  # sentinels are unique, not shared
    # sentinels must never collide with a real (non-negative) token id
    assert all(s < 0 for s in sentinels)


def test_build_corpus_text_at_round_trips(tmp_path):
    src = "int a = 1;\nint b = 2;\n"
    _write(tmp_path, "a.c", src)
    config = Config(project_root=tmp_path)
    corpus = build_corpus(config)

    reconstructed = "".join(
        corpus.text_at(p) for p in corpus.positions if p is not None
    )
    assert reconstructed == src


def test_build_corpus_preserves_non_utf8_bytes(tmp_path):
    # A byte sequence that is not valid utf-8 (lone 0xFF) must round-trip
    # exactly via surrogateescape, since we may write this file back later.
    raw = b"int a; // bad byte: \xff\n"
    path = tmp_path / "a.c"
    path.write_bytes(raw)
    config = Config(project_root=tmp_path)
    corpus = build_corpus(config)

    reconstructed = "".join(
        corpus.text_at(p) for p in corpus.positions if p is not None
    )
    assert reconstructed.encode("utf-8", errors="surrogateescape") == raw
