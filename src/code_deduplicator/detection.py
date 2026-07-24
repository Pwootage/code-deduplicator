"""Suffix-array based repeated-substring detection over a corpus token array.

Finds every maximal repeated run of tokens (>=2 occurrences, length >=
some minimum) using a suffix array + LCP array, which is the standard
efficient approach (avoids the O(n^2) all-pairs comparison a naive
implementation would need).
"""

from __future__ import annotations

from dataclasses import dataclass


def _build_suffix_array(tokens: list[int]) -> list[int]:
    """Prefix-doubling (Manber-Myers) suffix array construction, O(n log^2 n)."""
    n = len(tokens)
    if n == 0:
        return []

    # Compress to dense 0-based ranks so -1 can unambiguously stand for
    # "past the end of the array" (smaller than every real rank) below.
    sorted_unique = sorted(set(tokens))
    to_rank = {value: i for i, value in enumerate(sorted_unique)}
    rank = [to_rank[t] for t in tokens]

    sa = list(range(n))
    k = 1
    round_num = 0
    while True:
        round_num += 1
        if n >= 50_000:
            print(f"  building suffix array: round {round_num} (block size {k})...", flush=True)
        cur_rank, cur_k = rank, k

        def key(i: int, _rank=cur_rank, _k=cur_k) -> tuple[int, int]:
            return (_rank[i], _rank[i + _k] if i + _k < n else -1)

        sa.sort(key=key)
        new_rank = [0] * n
        new_rank[sa[0]] = 0
        for idx in range(1, n):
            prev, cur = sa[idx - 1], sa[idx]
            new_rank[cur] = new_rank[prev] + (1 if key(cur) > key(prev) else 0)
        rank = new_rank
        if rank[sa[-1]] == n - 1:
            break
        k *= 2
    return sa


def _build_lcp_array(tokens: list[int], sa: list[int]) -> list[int]:
    """Kasai's algorithm. lcp[i] = common-prefix length of SA[i-1] and SA[i]."""
    n = len(tokens)
    rank = [0] * n
    for i, s in enumerate(sa):
        rank[s] = i
    lcp = [0] * n
    h = 0
    for i in range(n):
        if rank[i] > 0:
            j = sa[rank[i] - 1]
            while i + h < n and j + h < n and tokens[i + h] == tokens[j + h]:
                h += 1
            lcp[rank[i]] = h
            if h > 0:
                h -= 1
        else:
            h = 0
    return lcp


@dataclass(frozen=True, slots=True)
class Match:
    length: int
    occurrences: tuple[int, ...]  # corpus-index starting positions, ascending


def find_repeated_runs(tokens: list[int], min_length: int) -> list[Match]:
    """Find every maximal group of >=2 occurrences of a repeated token run.

    A group is "maximal" in the suffix-tree sense: the deepest common-prefix
    length shared by exactly that set of occurrences. Groups can nest (a
    subset of one group's occurrences may share an even longer common
    prefix) -- both the shorter and longer groups are reported here; picking
    non-overlapping runs longest-first is a separate concern (selection).

    File-boundary sentinels (unique negative token values, see corpus.py)
    can never be part of a >=2-occurrence match: a shared prefix reaching a
    sentinel position would require that same unique value to reappear
    elsewhere, which is impossible by construction. So matches never span
    file boundaries -- no extra filtering needed here.
    """
    n = len(tokens)
    if n < 2:
        return []
    sa = _build_suffix_array(tokens)
    lcp = _build_lcp_array(tokens, sa)

    matches: list[Match] = []
    # Monotonic stack over the LCP array decomposes it into the internal
    # nodes of the implicit suffix tree: each pop below emits one maximal
    # group of suffix-array positions sharing a common prefix of length
    # `top_h`, namely sa[top_start:i].
    stack: list[tuple[int, int]] = [(0, 0)]
    for i in range(1, n):
        h = lcp[i]
        start = i - 1
        while stack and stack[-1][0] > h:
            top_h, top_start = stack.pop()
            if top_h >= min_length:
                matches.append(Match(length=top_h, occurrences=tuple(sorted(sa[top_start:i]))))
            start = top_start
        if not stack or stack[-1][0] < h:
            stack.append((h, start))
    while stack:
        top_h, top_start = stack.pop()
        if top_h >= min_length:
            matches.append(Match(length=top_h, occurrences=tuple(sorted(sa[top_start:n]))))
    return matches
