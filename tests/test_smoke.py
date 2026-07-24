"""End-to-end smoke test against a small, realistic multi-file C project.

Verifies the whole pipeline together (discovery -> corpus -> detection ->
selection -> extraction -> fixed-point loop) rather than any one module in
isolation, and -- crucially -- verifies the actual correctness claim the
whole design rests on: running the real C preprocessor (`cc -E -P`) over
each file gives byte-identical output before and after extraction. That's
a stronger check than reconstructing text by hand, since it's the same
tool (the preprocessor) the design says makes this safe.
"""

from __future__ import annotations

import shutil
import subprocess
from unittest.mock import patch

import pytest

from code_deduplicator.config import Config
from code_deduplicator.manifest import Manifest
from code_deduplicator.pipeline import run_to_fixed_point

pytestmark = pytest.mark.skipif(shutil.which("cc") is None, reason="requires a C compiler for -E preprocessing")

MAIN_C = (
    "int process(int *data, int len) {\n"
    '    if (data == 0) {\n'
    '        report_error("null pointer");\n'
    "        return -1;\n"
    "    }\n"
    "    return len;\n"
    "}\n"
)

HELPERS_C = (
    "/* Validates input before processing */\n"
    "int validate(int *data, int len) {\n"
    "    if (data == 0) {\n"
    '        report_error("null pointer");\n'
    "        return -1;\n"
    "    }\n"
    "    return 0;\n"
    "}\n"
    "\n"
    "void log_status(int code) {\n"
    "    report_status(code);\n"
    "    flush_output();\n"
    "}\n"
)

MATH_C = (
    "double safe_sqrt(double x) {\n"
    "    if (x < 0) {\n"
    "        return -1.0;\n"
    "    }\n"
    "    return compute_sqrt(x);\n"
    "}\n"
    "\n"
    "void log_status(int code) {\n"
    "    report_status(code);\n"
    "    flush_output();\n"
    "}\n"
)


def _preprocess(path):
    result = subprocess.run(
        ["cc", "-E", "-P", str(path)], capture_output=True, text=True, check=True
    )
    return result.stdout


def _build_project(root):
    (root / "src").mkdir()
    (root / "src" / "lib").mkdir()
    main_c = root / "src" / "main.c"
    helpers_c = root / "src" / "lib" / "helpers.c"
    math_c = root / "src" / "lib" / "math.c"
    main_c.write_text(MAIN_C)
    helpers_c.write_text(HELPERS_C)
    math_c.write_text(MATH_C)
    return main_c, helpers_c, math_c


def test_smoke_extraction_preserves_preprocessor_output(tmp_path):
    main_c, helpers_c, math_c = _build_project(tmp_path)
    files = [main_c, helpers_c, math_c]
    before = {f: _preprocess(f) for f in files}

    config = Config(project_root=tmp_path, min_lines=4)
    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        results = run_to_fixed_point(config)

    # both duplicate groups (the null-check block, and log_status) get found
    total_new_incl = sum(len(r.new_incl_files) for r in results)
    assert total_new_incl == 2

    after = {f: _preprocess(f) for f in files}
    for f in files:
        assert after[f] == before[f], f"{f} preprocessed output changed after extraction"

    # sanity: the files were actually rewritten to use #include, not left as-is
    assert "#include" in main_c.read_text()
    assert "#include" in helpers_c.read_text()
    assert "#include" in math_c.read_text()


def test_smoke_indentation_only_differences_still_dedup(tmp_path):
    # Matching is whitespace-insensitive per line (see
    # lexer.normalize_for_matching), so these two occurrences of the same
    # null-check block -- one nested one level deeper than the other --
    # must still be recognized as duplicates and extracted together.
    (tmp_path / "src").mkdir()
    a_c = tmp_path / "src" / "a.c"
    b_c = tmp_path / "src" / "b.c"
    a_c.write_text(
        "int check(int *data, int len) {\n"
        "    if (data == 0) {\n"
        '        report_error("null pointer");\n'
        "        return -1;\n"
        "    }\n"
        "    return len;\n"
        "}\n"
    )
    b_c.write_text(
        "int check_nested(int *data, int len, int flag) {\n"
        "    if (flag) {\n"
        "        if (data == 0) {\n"
        '            report_error("null pointer");\n'
        "            return -1;\n"
        "        }\n"
        "    }\n"
        "    return len;\n"
        "}\n"
    )
    before = {f: _preprocess(f) for f in (a_c, b_c)}

    config = Config(project_root=tmp_path, min_lines=3)
    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        results = run_to_fixed_point(config)

    assert sum(len(r.new_incl_files) for r in results) == 1
    assert "#include" in a_c.read_text()
    assert "#include" in b_c.read_text()

    # Preprocessed output is unchanged modulo per-line leading/trailing
    # whitespace -- the design no longer guarantees byte-identical output
    # when the extracted occurrences had different indentation, only that
    # the token content of each line is preserved.
    after = {f: _preprocess(f) for f in (a_c, b_c)}
    for f in (a_c, b_c):
        before_norm = [line.strip() for line in before[f].splitlines()]
        after_norm = [line.strip() for line in after[f].splitlines()]
        assert after_norm == before_norm, f"{f} preprocessed content changed after extraction"


def test_smoke_second_run_is_fully_idempotent(tmp_path):
    _build_project(tmp_path)
    config = Config(project_root=tmp_path, min_lines=4)

    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        first_results = run_to_fixed_point(config)
        second_results = run_to_fixed_point(config)

    assert sum(len(r.changed_files) for r in first_results) > 0
    assert sum(len(r.changed_files) for r in second_results) == 0


def test_smoke_hand_edit_survives_a_full_rerun(tmp_path):
    # Hand-edit detection only ever triggers when the tool re-encounters an
    # already-extracted hash later -- which requires >=2 *fresh* occurrences
    # of that exact duplicate text to show up again in some pass (e.g. new
    # files copy-pasting the same block after the first extraction already
    # replaced the original occurrences with #include lines). Simulate that.
    main_c, helpers_c, math_c = _build_project(tmp_path)
    config = Config(project_root=tmp_path, min_lines=4)

    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        run_to_fixed_point(config)

    incl_dir = tmp_path / "incl"
    incl_files = sorted(incl_dir.glob("*.incl"))
    assert len(incl_files) == 2
    null_check_incl = next(f for f in incl_files if "report_error" in f.read_text())
    null_check_incl.write_text("HAND EDITED, DO NOT OVERWRITE\n")

    null_check_block = (
        "    if (data == 0) {\n"
        '        report_error("null pointer");\n'
        "        return -1;\n"
        "    }\n"
    )
    extra1 = tmp_path / "src" / "lib" / "extra1.c"
    extra2 = tmp_path / "src" / "lib" / "extra2.c"
    # trailing lines deliberately differ between extra1/extra2 so the
    # detected match stops exactly at the null-check block (4 lines) and
    # reuses the same hash as the original -- if both files continued
    # identically, detection would find a longer, differently-hashed match.
    extra1_text = f"int extra1(int *data) {{\n{null_check_block}    return 7;\n}}\n"
    extra2_text = f"int extra2(int *data) {{\n{null_check_block}    return 99;\n}}\n"
    extra1.write_text(extra1_text)
    extra2.write_text(extra2_text)

    main_before = main_c.read_text()
    helpers_before = helpers_c.read_text()

    with patch("code_deduplicator.extraction.query_ollama_name", return_value=None):
        results = run_to_fixed_point(config)

    assert any(null_check_incl.name in r.skipped_hand_edited for r in results)
    assert null_check_incl.read_text() == "HAND EDITED, DO NOT OVERWRITE\n"
    # already-extracted files referencing it are untouched...
    assert main_c.read_text() == main_before
    assert helpers_c.read_text() == helpers_before
    # ...and the new files are left with the raw duplicate text, NOT
    # extracted into the tampered file (that would splice the wrong text).
    assert extra1.read_text() == extra1_text
    assert extra2.read_text() == extra2_text
