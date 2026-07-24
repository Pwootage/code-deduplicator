from code_deduplicator.naming import (
    choose_filename,
    dedupe_filename,
    fallback_name,
    sanitize_name,
)


def test_sanitize_name_simple():
    assert sanitize_name("swap_two_ints") == "swap_two_ints"


def test_sanitize_name_strips_punctuation_and_case():
    assert sanitize_name("Swap-Two Ints!") == "swap_two_ints"


def test_sanitize_name_pulls_words_out_of_a_full_sentence():
    raw = "Sure! Here's a name: `swap_two_ints` -- hope that helps."
    # first 5 alnum-runs, no filtering by "meaning" -- "here's" splits on the
    # apostrophe into "here" + "s", and the underscored snippet name splits
    # on underscores into separate words too.
    assert sanitize_name(raw) == "sure_here_s_a_name"


def test_sanitize_name_limits_to_max_words():
    raw = "one two three four five six seven"
    assert sanitize_name(raw, max_words=3) == "one_two_three"


def test_sanitize_name_none_or_empty_returns_none():
    assert sanitize_name(None) is None
    assert sanitize_name("") is None
    assert sanitize_name("!!! --- ...") is None


def test_sanitize_name_truncates_to_max_len():
    raw = "a" * 100
    result = sanitize_name(raw, max_len=10)
    assert len(result) <= 10


def test_fallback_name_uses_hash_prefix():
    h = "abcdef0123456789" + "0" * 48
    assert fallback_name(h) == "dup_abcdef012345"


def test_dedupe_filename_no_conflict():
    assert dedupe_filename("swap_ints", set()) == "swap_ints.incl"


def test_dedupe_filename_appends_suffix_on_conflict():
    used = {"swap_ints.incl"}
    assert dedupe_filename("swap_ints", used) == "swap_ints_2.incl"


def test_dedupe_filename_finds_next_free_suffix():
    used = {"swap_ints.incl", "swap_ints_2.incl", "swap_ints_3.incl"}
    assert dedupe_filename("swap_ints", used) == "swap_ints_4.incl"


def test_choose_filename_uses_sanitized_model_name():
    result = choose_filename("deadbeef" * 8, "swap_two_ints", set())
    assert result == "swap_two_ints.incl"


def test_choose_filename_falls_back_on_garbage_model_output():
    h = "deadbeef" * 8
    result = choose_filename(h, "###???", set())
    assert result == f"dup_{h[:12]}.incl"


def test_choose_filename_falls_back_on_none():
    h = "deadbeef" * 8
    result = choose_filename(h, None, set())
    assert result == f"dup_{h[:12]}.incl"


def test_choose_filename_avoids_collision():
    h = "deadbeef" * 8
    used = {"swap_ints.incl"}
    result = choose_filename(h, "swap ints", used)
    assert result == "swap_ints_2.incl"
