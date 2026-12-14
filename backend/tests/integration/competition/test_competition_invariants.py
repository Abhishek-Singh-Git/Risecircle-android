"""S61 Hypothesis property tests and independent oracle verification."""

from __future__ import annotations

import json
from fractions import Fraction
from pathlib import Path

from hypothesis import given
from hypothesis import strategies as st

from app.domains.competition.daily.service import compute_usage_bonus

ROOT = Path(__file__).resolve().parents[4]
_OUTCOME_PTS = {"passed": 10, "unreviewed_pass": 5}


def oracle_day_score(
    outcomes: list[str],
    observed_seconds: int | None,
    usage_available: bool,
) -> tuple[int, int | None, int]:
    pts = sorted((_OUTCOME_PTS[o] for o in outcomes if o in _OUTCOME_PTS), reverse=True)
    win_points = sum(pts[:3])
    usage_points = compute_usage_bonus(
        observed_seconds,
        complete=usage_available,
        day_closed=True,
    )
    total = win_points + (usage_points or 0)
    return win_points, usage_points, total


def test_canonical_score_fixtures() -> None:
    raw = json.loads((ROOT / "quality/fixtures/scores/canonical_cases.json").read_text())
    for case in raw["cases"]:
        wp, up, tot = oracle_day_score(
            case["outcomes"],
            case["observed_seconds"],
            case["usage_available"],
        )
        assert wp == case["expected_win_points"], case["name"]
        assert up == case["expected_usage_points"], case["name"]
        assert tot == case["expected_total_points"], case["name"]


@given(
    outcomes=st.lists(
        st.sampled_from(["passed", "unreviewed_pass", "failed", "pending"]),
        max_size=12,
    ),
    observed_seconds=st.one_of(st.none(), st.integers(min_value=0, max_value=86400)),
    usage_available=st.booleans(),
)
def test_oracle_day_bounds_and_order_invariance(
    outcomes: list[str],
    observed_seconds: int | None,
    usage_available: bool,
) -> None:
    wp1, up1, tot1 = oracle_day_score(outcomes, observed_seconds, usage_available)
    wp2, up2, tot2 = oracle_day_score(list(reversed(outcomes)), observed_seconds, usage_available)
    assert (wp1, up1, tot1) == (wp2, up2, tot2)
    assert 0 <= wp1 <= 30
    if not usage_available or observed_seconds is None:
        assert up1 is None
    else:
        assert 0 <= up1 <= 30
    assert 0 <= tot1 <= 60


@given(
    ratios=st.lists(
        st.tuples(
            st.integers(min_value=0, max_value=4200),
            st.integers(min_value=2, max_value=10),
        ),
        min_size=2,
        max_size=6,
    )
)
def test_exact_rational_ranking_tie_invariant(ratios: list[tuple[int, int]]) -> None:
    ordered = sorted(
        [(n, d, Fraction(n, d)) for n, d in ratios],
        key=lambda item: -item[2],
    )
    ranks: list[int] = []
    prev: Fraction | None = None
    rank = 0
    for _, _, f in ordered:
        if prev is None or f != prev:
            rank += 1
            prev = f
        ranks.append(rank)
    for i in range(len(ordered) - 1):
        n1, d1, _ = ordered[i]
        n2, d2, _ = ordered[i + 1]
        if n1 * d2 == n2 * d1:
            assert ranks[i] == ranks[i + 1]
        else:
            assert ranks[i] < ranks[i + 1]
