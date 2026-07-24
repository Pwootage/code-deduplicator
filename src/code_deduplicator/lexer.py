"""Lexical pre-pass: split C/C++ source into 'atomic units' safe to match on.

An atomic unit is normally a single physical line, but consecutive physical
lines are merged into one unit whenever splitting them would be unsafe:

- backslash-newline continuations (phase-2 line splicing), and
- physical-line boundaries that fall inside a multi-line block comment or
  raw string literal.

Splitting inside those constructs would let an extracted `.incl` replace
only *part* of a comment/raw-string at one occurrence while replacing real
code at another, silently changing meaning (e.g. an `#include` line landing
inside an untouched `/* ... */` becomes inert comment text instead of a
directive). Restricting matches to whole atomic units rules that out.

The concatenation of all atomic units' `.text` reproduces the original
source exactly, byte for byte.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

NORMAL, LINE_COMMENT, BLOCK_COMMENT, STRING, CHAR, RAW_STRING = range(6)

_RAW_STRING_START = re.compile(r'(?:u8|u|U|L)?R"([^ ()\\\t\v\f\n]{0,16})\(')


@dataclass(frozen=True, slots=True)
class AtomicUnit:
    text: str
    start_line: int  # 1-based, inclusive
    end_line: int  # 1-based, inclusive


def normalize_for_matching(text: str) -> str:
    """Whitespace-insensitive key for duplicate matching (not for extraction).

    Strips leading/trailing whitespace from each physical line within the
    unit while preserving line endings, so indentation differences don't
    stop two otherwise-identical runs from being recognized as duplicates.
    `AtomicUnit.text` itself is left untouched -- extraction always splices
    in the exact original bytes of the occurrence it draws the snippet
    from, so this only widens *what counts as a match*, never what gets
    written to disk.
    """
    lines = text.splitlines(keepends=True)
    out = []
    for line in lines:
        for ending in ("\r\n", "\n", "\r"):
            if line.endswith(ending):
                out.append(line[: -len(ending)].strip() + ending)
                break
        else:
            out.append(line.strip())
    return "".join(out)


def _splice_logical_lines(text: str) -> list[tuple[str, int, int]]:
    """Physical lines -> logical lines, joining backslash-continuations.

    Returns (text, start_line, end_line) tuples; `text` is the verbatim
    concatenation of the constituent physical lines (continuation
    backslash+newline included as-is).
    """
    physical = text.splitlines(keepends=True)
    logical: list[tuple[str, int, int]] = []
    buf = ""
    buf_start = 1
    for line_no, line in enumerate(physical, start=1):
        if not buf:
            buf_start = line_no
        buf += line
        body = line[:-1] if line.endswith("\n") else line
        if body.endswith("\r"):
            body = body[:-1]
        if body.endswith("\\"):
            continue  # continuation: keep buffering
        logical.append((buf, buf_start, line_no))
        buf = ""
    if buf:
        logical.append((buf, buf_start, len(physical)))
    return logical


def _scan(text: str, state: int, delim: str | None) -> tuple[int, str | None]:
    """Scan one logical line's text starting in `state`; return end state."""
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if state == NORMAL:
            if text.startswith("//", i):
                state = LINE_COMMENT
                i += 2
            elif text.startswith("/*", i):
                state = BLOCK_COMMENT
                i += 2
            elif (m := _RAW_STRING_START.match(text, i)) is not None:
                state, delim, i = RAW_STRING, m.group(1), m.end()
            elif c == '"':
                state, i = STRING, i + 1
            elif c == "'":
                state, i = CHAR, i + 1
            else:
                i += 1
        elif state == LINE_COMMENT:
            i += 1  # naturally ends at end of logical line
        elif state == BLOCK_COMMENT:
            if text.startswith("*/", i):
                state, i = NORMAL, i + 2
            else:
                i += 1
        elif state in (STRING, CHAR):
            closer = '"' if state == STRING else "'"
            if c == "\\":
                i += 2
            elif c == closer:
                state, i = NORMAL, i + 1
            else:
                i += 1
        elif state == RAW_STRING:
            closer = f"){delim}\""
            if text.startswith(closer, i):
                state, delim, i = NORMAL, None, i + len(closer)
            else:
                i += 1
    # An unterminated string/char at end-of-line is malformed input; treat
    # it as closed so we don't get stuck, but see build_atomic_units for how
    # LINE_COMMENT/STRING/CHAR are handled as non-persisting states.
    return state, delim


def build_atomic_units(text: str) -> list[AtomicUnit]:
    logical_lines = _splice_logical_lines(text)

    end_states: list[int] = []
    state, delim = NORMAL, None
    for line_text, _start, _end in logical_lines:
        state, delim = _scan(line_text, state, delim)
        end_states.append(state)
        if state in (LINE_COMMENT, STRING, CHAR):
            # None of these legitimately survive past a logical-line
            # boundary (line comments end at the newline; unescaped
            # newlines inside string/char literals are invalid C/C++).
            # Reset to NORMAL for continued scanning, but the boundary
            # itself is still flagged unsafe below via `end_states`.
            state = NORMAL

    units: list[AtomicUnit] = []
    buf_text = ""
    buf_start = None
    for idx, (line_text, start, end) in enumerate(logical_lines):
        if buf_start is None:
            buf_start = start
        buf_text += line_text
        unsafe_boundary = idx < len(logical_lines) - 1 and end_states[idx] in (
            BLOCK_COMMENT,
            RAW_STRING,
            STRING,
            CHAR,
        )
        if not unsafe_boundary:
            units.append(AtomicUnit(text=buf_text, start_line=buf_start, end_line=end))
            buf_text = ""
            buf_start = None
    if buf_text:
        units.append(
            AtomicUnit(text=buf_text, start_line=buf_start, end_line=logical_lines[-1][2])
        )
    return units
