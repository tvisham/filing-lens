"""Sentence-level diff of two versions of a risk factor (deterministic, no model).

Both texts are split into sentences (bullets count as boundaries; "U.S." and similar
abbreviations do not) and aligned with `difflib`. Inside each changed stretch, every old
sentence is paired, in order, with its most similar new sentence when, counted in words,
either the two are at least EDIT_RATIO alike or at least CONTAINED of the shorter one survives
in the longer (a clause inserted into a long sentence). Such a pair is an *edit*, and carries a
word-level diff. Old sentences left unpaired were removed, new ones left unpaired were added.

Each changed pair of risk factors then gets a `kind`, so a reader can tell a real rewrite
from a yearly refresh:

- `identical`: the sentences are the same (only whitespace or the heading differed);
- `figures_only`: every change is an edit that disappears once numbers are masked
  ("as of December 31, 2025" -> "as of December 31, 2026", "$1.2 billion" -> "$1.4 billion");
- `edits_only`: every change is an edit of a sentence that was already there;
- `substantive`: at least one sentence was added or removed outright.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Literal

BULLET = chr(0x2022)
OPENING_QUOTES = chr(0x201C) + chr(0x2018)  # curly double and single
# A sentence ends at . ! or ? followed by whitespace and a capital letter, a quote or a bracket.
SENTENCE_END = re.compile(r"(?<=[.!?])[\s]+(?=[A-Z\"'(" + OPENING_QUOTES + "])")
# Any number, with its currency sign, inner separators and a trailing percent sign.
FIGURE = re.compile(r"[$€£]?[0-9]+(?:[.,][0-9]+)*%?")
# A piece ending in one of these is not a sentence end ("the U.S. Inflation Reduction Act").
ABBREVIATIONS = frozenset(
    [
        "U.S.",
        "U.K.",
        "E.U.",
        "U.N.",
        "Inc.",
        "Corp.",
        "Co.",
        "Ltd.",
        "L.P.",
        "N.A.",
        "S.A.",
        "No.",
        "Nos.",
        "St.",
        "Mr.",
        "Ms.",
        "Mrs.",
        "Dr.",
        "Jr.",
        "vs.",
        "approx.",
        "Jan.",
        "Feb.",
        "Mar.",
        "Apr.",
        "Aug.",
        "Sept.",
        "Sep.",
        "Oct.",
        "Nov.",
        "Dec.",
    ]
)
EDIT_RATIO = 0.6
CONTAINED = 0.8
MIN_CONTAINED_WORDS = 6  # a short fragment inside a long sentence is not an edit of it

Op = Literal["same", "removed", "added"]
ChangeKind = Literal["identical", "figures_only", "edits_only", "substantive"]


@dataclass(frozen=True)
class WordSpan:
    op: Op
    text: str


@dataclass(frozen=True)
class Segment:
    op: Op
    text: str
    edited: bool = False  # one half of an edit: the removed sentence is followed by its new version
    words: list[WordSpan] | None = None  # on the new half of an edit: old -> new, word by word


@dataclass(frozen=True)
class SentenceDiff:
    segments: list[Segment]
    kind: ChangeKind
    added: int  # new sentences with no close old counterpart
    removed: int  # old sentences with no close new counterpart
    edited: int  # old sentences replaced by a close variant
    unchanged: int
    changed_chars: int  # characters in every added, removed and edited sentence (both versions)


def split_sentences(text: str) -> list[str]:
    sentences: list[str] = []
    for item in " ".join(text.split()).split(BULLET):
        merge = False
        for piece in (p.strip() for p in SENTENCE_END.split(item)):
            if not piece:
                continue
            if merge:
                sentences[-1] = f"{sentences[-1]} {piece}"
            else:
                sentences.append(piece)
            merge = sentences[-1].rsplit(" ", 1)[-1] in ABBREVIATIONS
    return sentences


def mask_figures(sentence: str) -> str:
    return FIGURE.sub("#", sentence)


def edit_score(a: str, b: str) -> float | None:
    """How alike two sentences are, in words; None when they are not an edit of each other."""
    wa, wb = a.split(), b.split()
    m = SequenceMatcher(None, wa, wb, autojunk=False)
    if m.quick_ratio() < EDIT_RATIO and min(len(wa), len(wb)) < MIN_CONTAINED_WORDS:
        return None
    matched = sum(block.size for block in m.get_matching_blocks())
    ratio = 2 * matched / (len(wa) + len(wb)) if wa or wb else 1.0
    shorter = min(len(wa), len(wb))
    contained = matched / shorter if shorter >= MIN_CONTAINED_WORDS else 0.0
    if ratio >= EDIT_RATIO or contained >= CONTAINED:
        return max(ratio, contained)
    return None


def word_diff(old: str, new: str) -> list[WordSpan]:
    wa, wb = old.split(), new.split()
    spans: list[WordSpan] = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, wa, wb, autojunk=False).get_opcodes():
        if op == "equal":
            spans.append(WordSpan("same", " ".join(wa[i1:i2])))
            continue
        if i2 > i1:
            spans.append(WordSpan("removed", " ".join(wa[i1:i2])))
        if j2 > j1:
            spans.append(WordSpan("added", " ".join(wb[j1:j2])))
    return spans


def _pairs(removed: list[str], added: list[str]) -> list[tuple[int, int]]:
    """Order-preserving: each old sentence takes its most similar new sentence after the last pair."""
    pairs: list[tuple[int, int]] = []
    start = 0
    for i, old in enumerate(removed):
        best: tuple[float, int] | None = None
        for j in range(start, len(added)):
            score = edit_score(old, added[j])
            if score is not None and (best is None or score > best[0]):
                best = (score, j)
        if best is not None:
            pairs.append((i, best[1]))
            start = best[1] + 1
    return pairs


def diff_sentences(old: str, new: str) -> SentenceDiff:
    a, b = split_sentences(old), split_sentences(new)
    segments: list[Segment] = []
    edits: list[tuple[str, str]] = []
    for op, i1, i2, j1, j2 in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            segments += [Segment("same", s) for s in a[i1:i2]]
            continue
        removed, added = a[i1:i2], b[j1:j2]
        i = j = 0
        for pi, pj in [*_pairs(removed, added), (len(removed), len(added))]:
            segments += [Segment("removed", s) for s in removed[i:pi]]
            segments += [Segment("added", s) for s in added[j:pj]]
            if pi < len(removed):
                segments += [
                    Segment("removed", removed[pi], True),
                    Segment("added", added[pj], True, word_diff(removed[pi], added[pj])),
                ]
                edits.append((removed[pi], added[pj]))
            i, j = pi + 1, pj + 1
    added_n = sum(s.op == "added" and not s.edited for s in segments)
    removed_n = sum(s.op == "removed" and not s.edited for s in segments)
    unchanged = sum(s.op == "same" for s in segments)
    kind: ChangeKind
    if added_n or removed_n:
        kind = "substantive"
    elif not edits:
        kind = "identical"
    elif all(mask_figures(x) == mask_figures(y) for x, y in edits):
        kind = "figures_only"
    else:
        kind = "edits_only"
    return SentenceDiff(
        segments=segments,
        kind=kind,
        added=added_n,
        removed=removed_n,
        edited=len(edits),
        unchanged=unchanged,
        changed_chars=sum(len(s.text) for s in segments if s.op != "same"),
    )
