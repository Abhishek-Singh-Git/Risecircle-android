"""Unit tests for circle name normalization and DTO bounds."""

from __future__ import annotations

import secrets

import pytest
from pydantic import ValidationError

from app.domains.circles.security import normalize_circle_name
from app.domains.circles.wire import CircleCreateRequest, JoinRequestCreateRequest


def test_circle_name_nfkc_casefold_normalization() -> None:
    display, norm_a = normalize_circle_name("  Cafe\u0301  Circle  ")
    _, norm_b = normalize_circle_name("café  circle")
    assert display == "Cafe\u0301  Circle"
    assert norm_a == norm_b

    with pytest.raises(ValueError, match="3-48"):
        normalize_circle_name("ab")
    with pytest.raises(ValueError, match="3-48"):
        normalize_circle_name("x" * 49)


def test_circle_dto_bounds() -> None:
    valid_secret = secrets.token_urlsafe(16)
    short_secret = secrets.token_urlsafe(3)
    req = CircleCreateRequest(
        name="Morning Crew",
        capacity=5,
        password=valid_secret,
    )
    assert req.capacity == 5

    with pytest.raises(ValidationError):
        CircleCreateRequest(name="Morning Crew", capacity=1, password=valid_secret)
    with pytest.raises(ValidationError):
        CircleCreateRequest(name="Morning Crew", capacity=21, password=valid_secret)
    with pytest.raises(ValidationError):
        CircleCreateRequest(name="Morning Crew", capacity=5, password=short_secret)
    with pytest.raises(ValidationError):
        JoinRequestCreateRequest(name="Morning Crew", password=short_secret)
