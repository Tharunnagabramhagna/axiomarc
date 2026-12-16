"""Unit tests for the restricted math parser and SymPy step verification engine."""

import pytest

from backend.services.math_parser import UnsupportedMathError, parse_math_line
from backend.services.math_verifier import verify_steps


def test_correct_linear_example() -> None:
    res = verify_steps(["2x + 3 = 11", "2x = 8"], language="en")
    assert res.status == "correct"
    assert res.first_wrong_line is None
    assert res.verification == "symbolic"
    assert res.answer_locked is True


def test_incorrect_shared_example_sign_error() -> None:
    res = verify_steps(["2x + 3 = 11", "2x = 14"], language="en")
    assert res.status == "incorrect"
    assert res.first_wrong_line == 2
    assert res.category == "SIGN_ERROR"
    assert res.hint == "What should you subtract from both sides?"
    assert res.answer_locked is True
    assert res.verification == "symbolic"
    assert res.explanation is not None


def test_corrected_single_line() -> None:
    res = verify_steps(["2x = 8"], language="en")
    assert res.status == "correct"
    assert res.first_wrong_line is None
    assert res.verification == "symbolic"


def test_division_and_multiplication_transformations() -> None:
    valid_div = verify_steps(["2x = 8", "x = 4"], language="en")
    assert valid_div.status == "correct"

    valid_mul = verify_steps(["x / 3 = 5", "x = 15"], language="en")
    assert valid_mul.status == "correct"

    wrong_mul = verify_steps(["2x = 8", "x = 16"], language="en")
    assert wrong_mul.status == "incorrect"
    assert wrong_mul.first_wrong_line == 2
    assert wrong_mul.category == "OPERATION_ERROR"


def test_negative_signs_and_quadratic_sign_flip() -> None:
    valid_neg = verify_steps(["-3x + 6 = 0", "-3x = -6", "x = 2"], language="en")
    assert valid_neg.status == "correct"

    wrong_sign = verify_steps(["x^2 - 5x + 6 = 0", "x^2 + 5x + 6 = 0"], language="en")
    assert wrong_sign.status == "incorrect"
    assert wrong_sign.first_wrong_line == 2
    assert wrong_sign.category == "SIGN_ERROR"


def test_equivalent_quadratic_expressions_and_equations() -> None:
    factored_eq = verify_steps(
        ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0"],
        language="en",
    )
    assert factored_eq.status == "correct"

    expanded_sq = verify_steps(
        ["(x + 1)^2 = 9", "x^2 + 2x - 8 = 0"],
        language="en",
    )
    assert expanded_sq.status == "correct"

    standalone_expr = verify_steps(["x^2 - 5x + 6", "(x - 2)(x - 3)"], language="en")
    assert standalone_expr.status == "correct"

    bad_factor = verify_steps(
        ["x^2 - 5x + 6 = 0", "(x - 1)(x - 6) = 0"],
        language="en",
    )
    assert bad_factor.status == "incorrect"
    assert bad_factor.first_wrong_line == 2
    assert bad_factor.category == "FACTORING_ERROR"


def test_multiple_consecutive_transformations_identifies_first_wrong_line() -> None:
    res = verify_steps(
        [
            "x^2 - 5x + 6 = 0",
            "(x - 2)(x - 3) = 0",
            "x = 2",  # dropped root x = 3
        ],
        language="en",
    )
    assert res.status == "incorrect"
    assert res.first_wrong_line == 3
    assert res.category == "EQUIVALENCE_ERROR"


def test_unsupported_operations_and_injection_rejected() -> None:
    for bad in ("sin(x) = 0", "2^x = 8", "__import__('os').system('ls') = 0", "x^10 = 1"):
        with pytest.raises(UnsupportedMathError):
            parse_math_line(bad)

    res = verify_steps(["sin(x) = 0", "x = 0"], language="en")
    assert res.status == "unverified"
    assert res.first_wrong_line is None
    assert res.verification == "unverified"


def test_ambiguous_notation_returns_unverified() -> None:
    for ambiguous_lines in (
        ["2x = 8 = 4", "x = 4"],
        ["2x + = 11", "2x = 8"],
        ["2x + 3 = 11", "2x - 8"],  # equation followed by non-equation expression
    ):
        res = verify_steps(ambiguous_lines, language="en")
        assert res.status == "unverified"
        assert res.first_wrong_line is None
        assert res.verification == "unverified"


def test_critical_rule_unsupported_earlier_step_never_blames_later_step() -> None:
    res = verify_steps(
        [
            "sin(x) = 0",  # unsupported earlier step
            "2x + 3 = 11",
            "2x = 14",  # would otherwise be SIGN_ERROR at line 3
        ],
        language="en",
    )
    assert res.status == "unverified"
    assert res.first_wrong_line is None
    assert res.verification == "unverified"
