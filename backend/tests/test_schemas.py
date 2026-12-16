"""Tests for Pydantic schemas and the agreed shared API contract."""

import pytest
from pydantic import ValidationError

from backend.schemas.attempts import AttemptCheckRequest, AttemptCheckResponse
from backend.schemas.common import ErrorResponse
from backend.schemas.insights import ClassInsightsResponse, MisconceptionCount
from backend.schemas.tutor import TutorExtractResponse, UncertainSpan


def test_shared_example_request_and_response_schemas() -> None:
    req = AttemptCheckRequest(lines=["2x+3=11", "2x=14"], language="en")
    assert req.lines == ["2x+3=11", "2x=14"]
    assert req.language == "en"

    resp = AttemptCheckResponse(
        status="incorrect",
        firstWrongLine=2,
        category="SIGN_ERROR",
        hint="What should you subtract from both sides?",
        answerLocked=True,
    )
    dumped = resp.model_dump()
    assert dumped["status"] == "incorrect"
    assert dumped["firstWrongLine"] == 2
    assert dumped["category"] == "SIGN_ERROR"
    assert dumped["hint"] == "What should you subtract from both sides?"
    assert dumped["answerLocked"] is True


def test_check_request_rejects_blank_lines() -> None:
    with pytest.raises(ValidationError):
        AttemptCheckRequest(lines=["2x+3=11", "   "], language="en")


def test_check_request_rejects_unsupported_language() -> None:
    with pytest.raises(ValidationError):
        AttemptCheckRequest(lines=["2x+3=11"], language="fr")  # type: ignore[arg-type]


def test_tutor_and_insights_schemas() -> None:
    extract = TutorExtractResponse(
        problemText="Solve 2x + 3 = 11",
        lines=["2x+3=11", "2x=14"],
        uncertainSpans=[UncertainSpan(line=2, text="14", reason="blurry digit")],
        readable=True,
    )
    assert extract.uncertainSpans[0].line == 2

    insights = ClassInsightsResponse(
        classId="cls-1",
        counts=[MisconceptionCount(category="SIGN_ERROR", studentCount=4)],
    )
    assert insights.excludesPrivatePractice is True

    err = ErrorResponse.model_validate(
        {
            "error": {
                "code": "VALIDATION_ERROR",
                "message": "Invalid input.",
                "details": [],
            }
        }
    )
    assert err.error.code == "VALIDATION_ERROR"
