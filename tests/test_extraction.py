from unittest.mock import patch

from code_deduplicator.config import Config
from code_deduplicator.corpus import Corpus, UnitPosition, build_corpus
from code_deduplicator.detection import find_repeated_runs
from code_deduplicator.extraction import apply_selections
from code_deduplicator.lexer import AtomicUnit
from code_deduplicator.manifest import Manifest, content_hash
from code_deduplicator.selection import Selection, select_non_overlapping

A_C = (
    "int swap(int a, int b) {\n"
    "    int tmp = a;\n"
    "    a = b;\n"
    "    b = tmp;\n"
    "    return a;\n"
    "}\n"
)

B_C = (
    "void other(int a, int b) {\n"
    "    int tmp = a;\n"
    "    a = b;\n"
    "    b = tmp;\n"
    "}\n"
)

DUP_TEXT = "    int tmp = a;\n    a = b;\n    b = tmp;\n"


def _pipeline(config):
    corpus = build_corpus(config)
    matches = find_repeated_runs(corpus.tokens, config.min_lines)
    selections = select_non_overlapping(matches)
    return corpus, selections


def test_extracts_duplicate_across_two_files(tmp_path):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "b.c").write_text(B_C)

    config = Config(project_root=tmp_path, min_lines=3)
    corpus, selections = _pipeline(config)
    assert len(selections) == 1

    manifest = Manifest()
    with patch("code_deduplicator.extraction.query_ollama_name", return_value="swap_two_ints"):
        result = apply_selections(config, corpus, selections, manifest)

    incl_path = tmp_path / "incl" / "swap_two_ints.incl"
    assert incl_path.read_text() == DUP_TEXT
    assert result.new_incl_files == {incl_path}
    assert result.changed_files == {tmp_path / "a.c", tmp_path / "sub" / "b.c"}
    assert result.skipped_hand_edited == ()

    new_a = (tmp_path / "a.c").read_text()
    assert new_a == (
        "int swap(int a, int b) {\n"
        '#include "incl/swap_two_ints.incl"\n'
        "    return a;\n"
        "}\n"
    )

    new_b = (tmp_path / "sub" / "b.c").read_text()
    assert new_b == (
        "void other(int a, int b) {\n"
        '#include "../incl/swap_two_ints.incl"\n'
        "}\n"
    )

    h = content_hash(DUP_TEXT)
    assert manifest.filename_for(h) == "swap_two_ints.incl"


def test_falls_back_to_hash_name_when_ollama_returns_none(tmp_path):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)
    config = Config(project_root=tmp_path, min_lines=3)
    corpus, selections = _pipeline(config)

    manifest = Manifest()
    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        result = apply_selections(config, corpus, selections, manifest)

    h = content_hash(DUP_TEXT)
    expected_filename = f"dup_{h[:12]}.incl"
    assert manifest.filename_for(h) == expected_filename
    assert (tmp_path / "incl" / expected_filename).exists()
    assert result.skipped_hand_edited == ()


def test_ollama_disabled_uses_hash_name_without_calling_ollama(tmp_path):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)
    config = Config(project_root=tmp_path, min_lines=3, ollama_enabled=False)
    corpus, selections = _pipeline(config)

    manifest = Manifest()
    with patch("code_deduplicator.extraction.query_ollama_name") as mock_ollama:
        result = apply_selections(config, corpus, selections, manifest)
    mock_ollama.assert_not_called()

    h = content_hash(DUP_TEXT)
    expected_filename = f"dup_{h[:12]}.incl"
    assert manifest.filename_for(h) == expected_filename
    assert (tmp_path / "incl" / expected_filename).exists()
    assert result.skipped_hand_edited == ()


def test_reuses_existing_manifest_entry_without_calling_ollama(tmp_path):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)
    config = Config(project_root=tmp_path, min_lines=3)
    corpus, selections = _pipeline(config)

    manifest = Manifest()
    h = content_hash(DUP_TEXT)
    manifest.register(h, "existing_name.incl")
    (tmp_path / "incl").mkdir()
    (tmp_path / "incl" / "existing_name.incl").write_text(DUP_TEXT)

    with patch("code_deduplicator.extraction.query_ollama_name") as mock_ollama:
        result = apply_selections(config, corpus, selections, manifest)
    mock_ollama.assert_not_called()

    assert manifest.filename_for(h) == "existing_name.incl"
    # file already existed and matched -- not reported as newly created
    assert result.new_incl_files == frozenset()
    new_a = (tmp_path / "a.c").read_text()
    assert '#include "incl/existing_name.incl"' in new_a


def test_skips_extraction_when_manifest_file_was_hand_edited(tmp_path):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)
    config = Config(project_root=tmp_path, min_lines=3)
    corpus, selections = _pipeline(config)

    manifest = Manifest()
    h = content_hash(DUP_TEXT)
    manifest.register(h, "existing_name.incl")
    (tmp_path / "incl").mkdir()
    # on-disk content no longer matches what the manifest expects for this hash
    (tmp_path / "incl" / "existing_name.incl").write_text("HAND EDITED CONTENT\n")

    original_a = (tmp_path / "a.c").read_text()
    original_b = (tmp_path / "b.c").read_text()

    with patch("code_deduplicator.extraction.query_ollama_name") as mock_ollama:
        result = apply_selections(config, corpus, selections, manifest)
    mock_ollama.assert_not_called()

    assert result.skipped_hand_edited == ("existing_name.incl",)
    assert result.changed_files == frozenset()
    # sources must be left untouched -- extracting would splice the wrong text
    assert (tmp_path / "a.c").read_text() == original_a
    assert (tmp_path / "b.c").read_text() == original_b


def test_prints_progress_every_50_ollama_naming_calls(tmp_path, capsys):
    # 60 distinct never-before-seen snippets, each occurring twice, so all
    # 60 require a naming call (no manifest reuse possible).
    units = []
    occurrences_by_snippet = []
    for i in range(60):
        line = f"unique_line_{i};\n"
        for _ in range(2):
            occurrences_by_snippet.append(len(units))
            units.append(AtomicUnit(text=line, start_line=1, end_line=1))

    fake_file = tmp_path / "fake.c"
    corpus = Corpus(
        tokens=[],
        positions=[UnitPosition(file=fake_file, index=idx) for idx in range(len(units))],
        file_units={fake_file: units},
    )
    selections = [
        Selection(length=1, occurrences=(occurrences_by_snippet[2 * i], occurrences_by_snippet[2 * i + 1]))
        for i in range(60)
    ]

    config = Config(project_root=tmp_path, min_lines=1)
    manifest = Manifest()
    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        apply_selections(config, corpus, selections, manifest)

    out = capsys.readouterr().out
    assert out.count("ollama: named 50 snippet(s) so far...") == 1
    assert "named 60" not in out


def test_no_selections_is_a_no_op(tmp_path):
    (tmp_path / "a.c").write_text("int x;\n")
    config = Config(project_root=tmp_path, min_lines=3)
    corpus, selections = _pipeline(config)
    assert selections == []

    manifest = Manifest()
    result = apply_selections(config, corpus, selections, manifest)
    assert result.changed_files == frozenset()
    assert result.new_incl_files == frozenset()
    assert not (tmp_path / "incl").exists()
