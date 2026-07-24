import random

from code_deduplicator.detection import find_repeated_runs


def _brute_force_repeated_runs(tokens: list[int], min_length: int) -> set[tuple[int, tuple[int, ...]]]:
    """Reference implementation: independent of suffix arrays, O(n^2) content
    grouping. A group (positions sharing an identical length-L window) is
    reported only if it doesn't survive un-shrunk as a group at length L+1
    -- i.e. only the deepest/maximal length is reported for a given exact
    set of occurrences, matching what find_repeated_runs promises.
    """
    n = len(tokens)
    groups_by_length: dict[int, set[frozenset[int]]] = {}
    for length in range(min_length, n + 1):
        buckets: dict[tuple[int, ...], list[int]] = {}
        for i in range(n - length + 1):
            key = tuple(tokens[i : i + length])
            buckets.setdefault(key, []).append(i)
        groups_by_length[length] = {frozenset(v) for v in buckets.values() if len(v) >= 2}

    results: set[tuple[int, tuple[int, ...]]] = set()
    for length in range(min_length, n + 1):
        next_groups = groups_by_length.get(length + 1, set())
        for group in groups_by_length[length]:
            if group not in next_groups:
                results.add((length, tuple(sorted(group))))
    return results


def _actual(tokens: list[int], min_length: int) -> set[tuple[int, tuple[int, ...]]]:
    return {(m.length, m.occurrences) for m in find_repeated_runs(tokens, min_length)}


def test_empty_and_singleton_have_no_matches():
    assert find_repeated_runs([], 1) == []
    assert find_repeated_runs([5], 1) == []


def test_no_repeats_when_all_tokens_unique():
    assert find_repeated_runs([1, 2, 3, 4], 1) == []


def test_simple_repeated_run():
    tokens = [1, 2, 3, 9, 1, 2, 3]
    # "1,2,3" repeats at (0, 4); "2,3" separately repeats at (1, 5) since
    # tokens[1:3] == tokens[5:7] == (2, 3) -- both are genuine, distinct
    # matches (different occurrence positions), not one being a sub-part
    # of the other.
    assert _actual(tokens, 2) == {(3, (0, 4)), (2, (1, 5))}


def test_three_way_repeat():
    tokens = [1, 2, 1, 2, 1, 2]
    assert _actual(tokens, 2) == _brute_force_repeated_runs(tokens, 2)


def test_nested_groups_report_both_lengths():
    # positions 0 and 5 share a length-4 run "1,2,3,4"; position 10 only
    # joins them for the first 2 tokens "1,2" before diverging -- both the
    # length-2 (all three occurrences) and length-4 (just the first two)
    # groups should be reported separately.
    tokens = [1, 2, 3, 4, 99, 1, 2, 3, 4, 98, 1, 2, 97]
    expected = _brute_force_repeated_runs(tokens, 2)
    assert (4, (0, 5)) in expected
    assert (2, (0, 5, 10)) in expected
    assert _actual(tokens, 2) == expected


def test_min_length_filters_short_matches():
    tokens = [1, 2, 3, 9, 1, 2, 3]
    assert _actual(tokens, 4) == set()


def test_matches_have_pairwise_identical_content():
    tokens = [1, 2, 3, 9, 1, 2, 3, 5, 2, 3, 1]
    for m in find_repeated_runs(tokens, 2):
        windows = {tuple(tokens[o : o + m.length]) for o in m.occurrences}
        assert len(windows) == 1
        assert len(m.occurrences) >= 2
        assert len(set(m.occurrences)) == len(m.occurrences)


def test_matches_brute_force_on_random_inputs():
    rng = random.Random(1234)
    for _ in range(300):
        n = rng.randint(0, 20)
        alphabet = rng.randint(1, 4)
        tokens = [rng.randrange(alphabet) for _ in range(n)]
        min_length = rng.randint(1, 4)
        assert _actual(tokens, min_length) == _brute_force_repeated_runs(tokens, min_length), (
            tokens,
            min_length,
        )
