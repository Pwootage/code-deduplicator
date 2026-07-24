from code_deduplicator.lexer import build_atomic_units, normalize_for_matching


def _reconstruct(units) -> str:
    return "".join(u.text for u in units)


def test_reconstructs_exactly_simple():
    src = "int a = 1;\nint b = 2;\nreturn a + b;\n"
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    assert len(units) == 3


def test_plain_lines_are_separate_units():
    src = "foo();\nbar();\nbaz();\n"
    units = build_atomic_units(src)
    assert [u.text for u in units] == ["foo();\n", "bar();\n", "baz();\n"]


def test_backslash_continuation_merges_into_one_unit():
    src = "#define FOO(x) \\\n    do_thing(x); \\\n    do_other(x)\nint after;\n"
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    assert len(units) == 2
    assert units[0].text == "#define FOO(x) \\\n    do_thing(x); \\\n    do_other(x)\n"
    assert units[1].text == "int after;\n"


def test_block_comment_spanning_lines_merges():
    src = "before();\n/* start\nmiddle\nend */\nafter();\n"
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    assert [u.text for u in units] == [
        "before();\n",
        "/* start\nmiddle\nend */\n",
        "after();\n",
    ]


def test_single_line_comment_no_merge():
    src = "foo(); // a comment\nbar();\n"
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    assert len(units) == 2


def test_raw_string_spanning_lines_merges():
    src = 'auto s = R"delim(\nline one\nline two\n)delim";\nafter();\n'
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    assert len(units) == 2
    assert units[0].text.startswith('auto s = R"delim(')
    assert units[1].text == "after();\n"


def test_escaped_quote_does_not_confuse_string_state():
    src = 'char *s = "a\\"b";\nnext();\n'
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    assert len(units) == 2


def test_comment_that_looks_like_code_does_not_falsely_close_early():
    # a `*/`-looking sequence must not appear before the real close for this
    # test to be meaningful; check the block comment correctly swallows a
    # line that itself contains `/*`-looking text.
    src = "before();\n/* contains /* nested-looking */\nafter();\n"
    units = build_atomic_units(src)
    assert _reconstruct(units) == src
    # the comment closes at the first `*/`, so 'after();' is NOT merged in
    assert units[-1].text == "after();\n"


def test_unterminated_block_comment_at_eof_does_not_crash():
    src = "before();\n/* never closed\nstill open\n"
    units = build_atomic_units(src)
    assert _reconstruct(units) == src


def test_empty_file():
    assert build_atomic_units("") == []


def test_normalize_for_matching_strips_leading_and_trailing_whitespace():
    assert normalize_for_matching("    foo();  \n") == "foo();\n"
    assert normalize_for_matching("foo();\n") == "foo();\n"


def test_normalize_for_matching_strips_each_line_of_a_multiline_unit():
    text = "  #define FOO(x) \\\n    do_thing(x);   \n"
    assert normalize_for_matching(text) == "#define FOO(x) \\\ndo_thing(x);\n"


def test_normalize_for_matching_handles_no_trailing_newline():
    assert normalize_for_matching("   foo();   ") == "foo();"


def test_normalize_for_matching_preserves_internal_whitespace():
    assert normalize_for_matching("  foo( a,  b );  \n") == "foo( a,  b );\n"
