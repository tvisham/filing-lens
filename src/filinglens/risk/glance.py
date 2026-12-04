"""The computed half of a company's "At a glance" box (deterministic, no model).

- Category counts: how many of the latest 10-K's classified risk factors carry each category
  (a factor can carry more than one). Ties are broken alphabetically.
- "Longest disclosures": the factors the company spends the most words on, ties broken by
  their order in the filing. Length shows emphasis, not severity: the free classifier assigns
  no severity, and filers do not have to list risks in order of importance.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from filinglens.risk.store import StoredFactor

TOP_CATEGORIES = 3
LONGEST = 5


@dataclass(frozen=True)
class LongFactor:
    factor_id: int
    heading: str | None
    words: int


def word_count(text: str) -> int:
    return len(text.split())


def category_counts(factors: Sequence[StoredFactor], n: int = TOP_CATEGORIES) -> list[tuple[str, int]]:
    counts = Counter(c for f in factors if f.status == "classified" for c in dict.fromkeys(f.categories))
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]


def longest(factors: Sequence[StoredFactor], n: int = LONGEST) -> list[LongFactor]:
    ranked = sorted(factors, key=lambda f: (-word_count(f.text), f.ordinal))
    return [LongFactor(f.id, f.heading, word_count(f.text)) for f in ranked[:n]]
