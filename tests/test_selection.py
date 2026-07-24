from code_deduplicator.detection import Match
from code_deduplicator.selection import select_non_overlapping


def _as_set(selections):
    return {(s.length, s.occurrences) for s in selections}


def test_non_overlapping_matches_both_selected():
    matches = [Match(length=3, occurrences=(0, 10)), Match(length=2, occurrences=(20, 30))]
    assert _as_set(select_non_overlapping(matches)) == {(3, (0, 10)), (2, (20, 30))}


def test_longer_match_wins_over_conflicting_shorter_match():
    # length-5 match at (0, 20) fully covers the length-2 match's range
    # (0, 20) too -- longer wins, shorter is dropped entirely (would have
    # 0 usable occurrences left).
    longer = Match(length=5, occurrences=(0, 20))
    shorter = Match(length=2, occurrences=(0, 20))
    result = select_non_overlapping([longer, shorter])
    assert _as_set(result) == {(5, (0, 20))}


def test_shorter_match_survives_with_remaining_non_conflicting_occurrence():
    # shorter match has 3 occurrences; only one (at 0) conflicts with the
    # longer match, leaving 2 usable -- still >= 2, so it survives.
    longer = Match(length=5, occurrences=(0, 100))
    shorter = Match(length=2, occurrences=(0, 50, 60))
    result = select_non_overlapping([longer, shorter])
    assert _as_set(result) == {(5, (0, 100)), (2, (50, 60))}


def test_shorter_match_dropped_if_only_one_occurrence_survives():
    longer = Match(length=5, occurrences=(0, 100))
    shorter = Match(length=2, occurrences=(0, 50))
    result = select_non_overlapping([longer, shorter])
    assert _as_set(result) == {(5, (0, 100))}


def test_self_overlapping_occurrences_within_one_match():
    # tokens like [1,1,1,1]: length-2 match candidate occurrences (0,1,2)
    # overlap each other pairwise. Greedy left-to-right keeps 0 and 2
    # (disjoint), skips 1 (overlaps 0's claimed range [0,2)).
    match = Match(length=2, occurrences=(0, 1, 2))
    result = select_non_overlapping([match])
    assert _as_set(result) == {(2, (0, 2))}


def test_self_overlapping_leaves_fewer_than_two_drops_match():
    # occurrences 0 and 1 overlap (length 3 covers [0,3) and [1,4));
    # only occurrence 0 survives -> dropped (need >= 2).
    match = Match(length=3, occurrences=(0, 1))
    assert select_non_overlapping([match]) == []


def test_empty_input():
    assert select_non_overlapping([]) == []


def test_deterministic_tie_break_by_first_occurrence():
    a = Match(length=3, occurrences=(50, 60))
    b = Match(length=3, occurrences=(0, 10))
    # both length 3, both 2 occurrences, non-overlapping with each other:
    # both should be selected regardless of input order.
    assert _as_set(select_non_overlapping([a, b])) == {(3, (50, 60)), (3, (0, 10))}
    assert _as_set(select_non_overlapping([b, a])) == {(3, (50, 60)), (3, (0, 10))}
