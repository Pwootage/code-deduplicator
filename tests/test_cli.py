from unittest.mock import patch

from code_deduplicator.cli import _parse_args, main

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


def test_parse_args_defaults():
    args = _parse_args([])
    assert str(args.project_root) == "."
    assert args.config is None
    assert args.min_lines is None
    assert args.max_passes is None
    assert args.no_ollama is False


def test_parse_args_overrides():
    args = _parse_args(["some/dir", "--min-lines", "5", "--max-passes", "3", "--no-ollama"])
    assert str(args.project_root) == "some/dir"
    assert args.min_lines == 5
    assert args.max_passes == 3
    assert args.no_ollama is True


def test_main_runs_end_to_end_and_reports_results(tmp_path, capsys):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)

    with patch("code_deduplicator.extraction.query_ollama_name", return_value="swap_two_ints"):
        main([str(tmp_path), "--min-lines", "3"])

    out = capsys.readouterr().out
    assert "pass(es)" in out
    assert (tmp_path / "incl" / "swap_two_ints.incl").exists()
    assert '#include "incl/swap_two_ints.incl"' in (tmp_path / "a.c").read_text()


def test_main_no_ollama_flag_skips_ollama_and_uses_hash_name(tmp_path, capsys):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)

    with patch("code_deduplicator.extraction.query_ollama_name") as mock_ollama:
        main([str(tmp_path), "--min-lines", "3", "--no-ollama"])
    mock_ollama.assert_not_called()

    out = capsys.readouterr().out
    assert "pass(es)" in out
    incl_files = list((tmp_path / "incl").iterdir())
    assert len(incl_files) == 1
    assert incl_files[0].name.startswith("dup_")


def test_main_with_no_duplication_reports_zero_changes(tmp_path, capsys):
    (tmp_path / "a.c").write_text("int x;\n")
    main([str(tmp_path), "--min-lines", "3"])
    out = capsys.readouterr().out
    assert "0 file(s) rewritten" in out
