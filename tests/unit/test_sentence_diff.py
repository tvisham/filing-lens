"""Sentence-level diffs of changed risk factors and the computed "At a glance" figures."""

from __future__ import annotations

from filinglens.risk.glance import category_counts, longest
from filinglens.risk.sentence_diff import (
    WordSpan,
    diff_sentences,
    edit_score,
    mask_figures,
    split_sentences,
    word_diff,
)
from filinglens.risk.store import StoredFactor

BASE = (
    "We depend on a few suppliers. As of December 31, 2025, we had $1.2 billion of purchase "
    "commitments. A disruption could hurt our results."
)


def test_split_sentences_keeps_abbreviations_and_decimals_together() -> None:
    text = (
        "Costs rose 3.5% in 2025. Margins fell.  “Tariffs” may rise. e.g. steel prices vary. "
        "In addition, the U.S. Inflation Reduction Act offers credits."
    )
    assert split_sentences(text) == [
        "Costs rose 3.5% in 2025.",
        "Margins fell.",
        "“Tariffs” may rise. e.g. steel prices vary.",
        "In addition, the U.S. Inflation Reduction Act offers credits.",
    ]


def test_bullets_are_sentence_boundaries() -> None:
    bullet = chr(0x2022)
    text = f"Risks include: {bullet} supplier delays {bullet} tariffs. Both could hurt us."
    assert split_sentences(text) == ["Risks include:", "supplier delays", "tariffs.", "Both could hurt us."]


def test_mask_figures_hides_amounts_dates_and_percentages() -> None:
    assert mask_figures("As of December 31, 2025, $1.2 billion (4%)") == "As of December #, #, # billion (#)"


def test_identical_sentences() -> None:
    d = diff_sentences(BASE, "  ".join(split_sentences(BASE)))
    assert d.kind == "identical" and (d.added, d.removed, d.edited, d.unchanged) == (0, 0, 0, 3)
    assert d.changed_chars == 0


def test_a_yearly_refresh_of_figures_only() -> None:
    new = BASE.replace("2025", "2026").replace("$1.2 billion", "$1.4 billion")
    d = diff_sentences(BASE, new)
    assert d.kind == "figures_only" and (d.added, d.removed, d.edited, d.unchanged) == (0, 0, 1, 2)
    assert [(s.op, s.edited) for s in d.segments] == [
        ("same", False),
        ("removed", True),
        ("added", True),
        ("same", False),
    ]


def test_rewording_an_existing_sentence_is_an_edit_with_word_changes() -> None:
    d = diff_sentences(BASE, BASE.replace("could hurt our results", "could harm our results"))
    assert d.kind == "edits_only" and d.edited == 1
    new_half = d.segments[-1]
    assert new_half.edited and new_half.words == [
        WordSpan("same", "A disruption could"),
        WordSpan("removed", "hurt"),
        WordSpan("added", "harm"),
        WordSpan("same", "our results."),
    ]
    assert d.segments[-2].words is None  # the word diff sits on the new half only


def test_a_clause_inserted_into_a_long_sentence_is_still_an_edit() -> None:
    old = "Changes in trade policy, tariffs or sanctions could raise costs and reduce demand for products."
    new = (
        "Changes in trade policy, tariffs or sanctions, including export controls on advanced chips and "
        "retaliatory measures by other governments, could raise costs and reduce demand for products."
    )
    score = edit_score(old, new)
    assert score is not None and score >= 0.8  # most of the shorter sentence survives
    assert diff_sentences(old, new).kind == "edits_only"


def test_unrelated_sentences_are_not_edits() -> None:
    assert (
        edit_score("Our suppliers are concentrated in Asia.", "We may not pay dividends in the future.")
        is None
    )
    assert word_diff("a b c", "a x c") == [
        WordSpan("same", "a"),
        WordSpan("removed", "b"),
        WordSpan("added", "x"),
        WordSpan("same", "c"),
    ]


def test_an_added_sentence_is_substantive() -> None:
    new = BASE + " New export controls on chips could also limit our sales in China."
    d = diff_sentences(BASE, new)
    assert d.kind == "substantive" and (d.added, d.removed, d.edited) == (1, 0, 0)
    assert d.segments[-1].op == "added" and d.segments[-1].text.startswith("New export controls")
    assert d.changed_chars == len(d.segments[-1].text)


def test_an_edit_next_to_a_rewrite_is_still_an_edit() -> None:
    old = "Alpha risk is high for us. Our suppliers are concentrated in one region of the world."
    new = (
        "Something entirely different now applies here. "
        "Our suppliers are concentrated in one region of the globe."
    )
    d = diff_sentences(old, new)
    assert (d.added, d.removed, d.edited) == (1, 1, 1) and d.kind == "substantive"
    assert [(s.op, s.edited) for s in d.segments] == [
        ("removed", False),
        ("added", False),
        ("removed", True),
        ("added", True),
    ]


def _factor(
    fid: int, ordinal: int, words: int, categories: list[str], status: str = "classified"
) -> StoredFactor:
    return StoredFactor(
        id=fid,
        section_id=1,
        cik="0000000001",
        fiscal_year=2025,
        ordinal=ordinal,
        heading=f"Risk {fid}",
        section_heading=None,
        text=" ".join(["word"] * words),
        chunk_ids=[],
        status=status,
        categories=categories,
    )


def test_category_counts_rank_by_count_then_name_and_skip_unclassified() -> None:
    factors = [
        _factor(1, 0, 10, ["macro", "regulatory"]),
        _factor(2, 1, 10, ["regulatory"]),
        _factor(3, 2, 10, ["cyber", "cyber"]),  # counted once per factor
        _factor(4, 3, 10, ["competition"]),
        _factor(5, 4, 10, ["liquidity"], status="unclassified"),
    ]
    assert category_counts(factors) == [("regulatory", 2), ("competition", 1), ("cyber", 1)]


def test_longest_disclosures_break_ties_by_filing_order() -> None:
    factors = [_factor(10, 2, 50, []), _factor(11, 0, 80, []), _factor(12, 1, 50, []), _factor(13, 3, 5, [])]
    assert [(f.factor_id, f.words) for f in longest(factors, n=3)] == [(11, 80), (12, 50), (10, 50)]
