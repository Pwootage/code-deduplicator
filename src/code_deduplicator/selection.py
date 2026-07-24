"""Greedy non-overlapping selection of matches to extract in one pass.

`detection.find_repeated_runs` can report overlapping candidates: a longer
match and a shorter one that shares some of the same corpus positions, or
even a single match whose own occurrences overlap each other (e.g. a run
of identical tokens). Extraction needs disjoint corpus ranges, so this
module picks, longest match first, whichever occurrences don't collide
with a range already claimed by a longer (or earlier-tied) match. A match
left with fewer than 2 usable occurrences after that filtering is dropped
-- a single leftover occurrence isn't a duplicate.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass

from code_deduplicator.detection import Match


@dataclass(frozen=True, slots=True)
class Selection:
    length: int
    occurrences: tuple[int, ...]  # disjoint, ascending, len >= 2


class _ClaimedRanges:
    """Sorted set of disjoint [start, end) integer ranges with overlap queries."""

    def __init__(self) -> None:
        self._starts: list[int] = []
        self._ends: list[int] = []

    def overlaps(self, start: int, end: int) -> bool:
        idx = bisect.bisect_right(self._starts, start)
        if idx > 0 and self._ends[idx - 1] > start:
            return True
        if idx < len(self._starts) and self._starts[idx] < end:
            return True
        return False

    def add(self, start: int, end: int) -> None:
        idx = bisect.bisect_right(self._starts, start)
        self._starts.insert(idx, start)
        self._ends.insert(idx, end)


def select_non_overlapping(matches: list[Match]) -> list[Selection]:
    # Longest matches first; among ties, more occurrences (bigger win) first;
    # remaining ties broken by first occurrence for deterministic output.
    ordered = sorted(
        matches,
        key=lambda m: (-m.length, -len(m.occurrences), m.occurrences),
    )

    claimed = _ClaimedRanges()
    selections: list[Selection] = []
    for match in ordered:
        # Occurrences of a single match can overlap each other too (e.g. a
        # run of identical tokens), so self-overlap is filtered with a
        # scratch set first -- but that scratch set is only merged into the
        # shared `claimed` ranges once the match is confirmed to survive
        # (>= 2 picks). Committing to `claimed` speculatively, before that
        # check, would let a dropped candidate (fewer than 2 non-overlapping
        # occurrences) permanently "claim" the range it scanned, blocking
        # shorter/later matches from that position even though nothing was
        # actually extracted there this pass.
        tentative = _ClaimedRanges()
        picked: list[int] = []
        for occ in match.occurrences:
            start, end = occ, occ + match.length
            if not claimed.overlaps(start, end) and not tentative.overlaps(start, end):
                tentative.add(start, end)
                picked.append(occ)
        if len(picked) >= 2:
            for occ in picked:
                claimed.add(occ, occ + match.length)
            selections.append(Selection(length=match.length, occurrences=tuple(picked)))
    return selections
