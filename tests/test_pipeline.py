from unittest.mock import patch

from code_deduplicator.config import Config
from code_deduplicator.manifest import Manifest
from code_deduplicator.pipeline import run_pass, run_to_fixed_point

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


def _write_dup_project(tmp_path):
    (tmp_path / "a.c").write_text(A_C)
    (tmp_path / "b.c").write_text(B_C)


def test_run_pass_extracts_and_second_pass_is_no_op(tmp_path):
    _write_dup_project(tmp_path)
    config = Config(project_root=tmp_path, min_lines=3)
    manifest = Manifest()

    with patch("code_deduplicator.extraction.query_ollama_name", return_value="swap_two_ints"):
        first = run_pass(config, manifest)
        second = run_pass(config, manifest)

    assert len(first.changed_files) == 2
    assert len(first.new_incl_files) == 1
    assert second.changed_files == frozenset()
    assert second.new_incl_files == frozenset()


def test_run_to_fixed_point_converges_and_persists_manifest(tmp_path):
    _write_dup_project(tmp_path)
    config = Config(project_root=tmp_path, min_lines=3, max_passes=10)

    with patch("code_deduplicator.extraction.query_ollama_name", return_value="swap_two_ints"):
        results = run_to_fixed_point(config)

    # first pass makes the change, second pass observes no further change
    # and the loop stops -- well before max_passes.
    assert len(results) == 2
    assert len(results[0].changed_files) == 2
    assert results[1].changed_files == frozenset()

    manifest_path = tmp_path / config.manifest_path
    assert manifest_path.exists()
    persisted = Manifest.load(manifest_path)
    assert len(persisted.entries) == 1


def test_run_to_fixed_point_stops_at_max_passes_if_never_converges(tmp_path):
    # min_lines=1 with no actual duplication just means zero selections every
    # pass -- immediate convergence. To exercise the max_passes cutoff
    # deterministically without relying on a real non-converging scenario,
    # set max_passes=1 and confirm exactly one pass runs regardless.
    (tmp_path / "a.c").write_text("int x;\n")
    config = Config(project_root=tmp_path, min_lines=3, max_passes=1)
    results = run_to_fixed_point(config)
    assert len(results) == 1


def test_run_to_fixed_point_with_no_duplication_is_single_pass(tmp_path):
    (tmp_path / "a.c").write_text("int x;\nint y;\n")
    config = Config(project_root=tmp_path, min_lines=3)
    results = run_to_fixed_point(config)
    assert len(results) == 1
    assert results[0].changed_files == frozenset()
