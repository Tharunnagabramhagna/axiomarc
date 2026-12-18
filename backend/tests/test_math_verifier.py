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
    # Single root as work in progress (is_final=False) is valid_so_far, not complete
    wip = verify_steps(
        [
            "x^2 - 5x + 6 = 0",
            "(x - 2)(x - 3) = 0",
            "x = 2",
        ],
        language="en",
    )
    assert wip.status == "correct"
    assert wip.outcome == "valid_so_far"
    assert wip.answer_locked is True

    # Single root submitted as final (is_final=True) is incomplete_solution
    final_single = verify_steps(
        [
            "x^2 - 5x + 6 = 0",
            "(x - 2)(x - 3) = 0",
            "x = 2",
        ],
        language="en",
        is_final=True,
    )
    assert final_single.status == "incomplete"
    assert final_single.outcome == "incomplete_solution"
    assert final_single.answer_locked is True
    assert "3" not in (final_single.hint or "")
    assert "3" not in (final_single.explanation or "")

    # Unfactored transformation that loses a root (dividing by x) is incorrect at line 2
    lost_root = verify_steps(
        [
            "x^2 - 3x = 0",
            "x - 3 = 0",
            "x = 3",
        ],
        language="en",
    )
    assert lost_root.status == "incorrect"
    assert lost_root.outcome == "first_incorrect_line"
    assert lost_root.first_wrong_line == 2
    assert lost_root.category == "EQUIVALENCE_ERROR"
    assert "0" not in (lost_root.explanation or "")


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


def test_notebook_photo_transcript_and_boxed_repeat() -> None:
    res = verify_steps(
        [
            "2x + 3 = 11",
            "2x = 11 - 3",
            "2x = 8",
            "x = 8/2",
            "x = 4",
            "∴ x = 4",
            "x = 4",
        ],
        language="en",
        problem_text="2x + 3 = 11",
    )
    assert res.status == "correct"
    assert res.outcome == "complete_and_correct"
    assert res.first_wrong_line is None
    assert res.answer_locked is True


def test_screenshot_problem_vs_line1_sign_error_caught() -> None:
    res = verify_steps(
        [
            "2x = 11+3",
            "2x = 14",
            "x = 7",
        ],
        language="en",
        problem_text="2x + 3 = 11",
        problem_equations=["2x + 3 = 11"],
    )
    assert res.status == "incorrect"
    assert res.outcome == "first_incorrect_line"
    assert res.first_wrong_line == 1
    assert res.category == "SIGN_ERROR"
    assert res.answer_locked is True


def test_quadratic_factoring_root_sets_and_wrong_factors() -> None:
    # Accept both roots in either order
    ok_or = verify_steps(
        ["x² − 5x + 6 = 0", "(x − 2)(x − 3) = 0", "x = 3 or x = 2"],
        language="en",
        problem_text="x² − 5x + 6 = 0",
    )
    assert ok_or.status == "correct"
    assert ok_or.outcome == "complete_and_correct"

    ok_comma = verify_steps(
        ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", "x = 2, 3"],
        language="en",
    )
    assert ok_comma.status == "correct"
    assert ok_comma.outcome == "complete_and_correct"

    ok_split = verify_steps(
        ["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", "x - 2 = 0", "x = 2", "x - 3 = 0", "x = 3"],
        language="en",
    )
    assert ok_split.status == "correct"
    assert ok_split.outcome == "complete_and_correct"

    # Flag wrong factor (x + 2)(x - 3) = 0 at line 2
    bad_factor = verify_steps(
        ["x² − 5x + 6 = 0", "(x + 2)(x − 3) = 0", "x = -2 or x = 3"],
        language="en",
    )
    assert bad_factor.status == "incorrect"
    assert bad_factor.outcome == "first_incorrect_line"
    assert bad_factor.first_wrong_line == 2
    assert bad_factor.category == "FACTORING_ERROR"

    # Reject {2, 4} as the complete root set
    wrong_set = verify_steps(
        ["x² − 5x + 6 = 0", "(x − 2)(x − 3) = 0", "{2, 4}"],
        language="en",
        is_final=True,
    )
    assert wrong_set.status == "incorrect"
    assert wrong_set.outcome == "first_incorrect_line"
    assert wrong_set.first_wrong_line == 3

    # Intermediate step is valid_so_far, NOT complete_and_correct
    inter = verify_steps(["x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0"], language="en")
    assert inter.status == "correct"
    assert inter.outcome == "valid_so_far"


def test_quadratic_formula_completing_square_repeated_and_no_real_roots() -> None:
    # Quadratic formula with ±
    qf = verify_steps(
        [
            "x^2 - 5x + 6 = 0",
            "x = (5 ± √((-5)^2 - 4(1)(6))) / (2(1))",
            "x = (5 ± √1) / 2",
            "x = 3 or x = 2",
        ],
        language="en",
    )
    assert qf.status == "correct"
    assert qf.outcome == "complete_and_correct"

    # Irrational roots via quadratic formula
    qf_irr = verify_steps(
        [
            "x^2 - 4x + 1 = 0",
            "x = (4 ± √(16 - 4)) / 2",
            "x = 2 ± √3",
        ],
        language="en",
    )
    assert qf_irr.status == "correct"
    assert qf_irr.outcome == "complete_and_correct"

    # Completing the square
    cts = verify_steps(
        [
            "x^2 - 6x + 5 = 0",
            "x^2 - 6x = -5",
            "x^2 - 6x + 9 = -5 + 9",
            "(x - 3)^2 = 4",
            "x - 3 = ±2",
            "x = 3 ± 2",
            "x = 5 or x = 1",
        ],
        language="en",
    )
    assert cts.status == "correct"
    assert cts.outcome == "complete_and_correct"

    # Missing ± when taking square root drops a branch
    cts_missing_pm = verify_steps(
        [
            "x^2 - 6x + 5 = 0",
            "(x - 3)^2 = 4",
            "x - 3 = 2",
            "x = 5",
        ],
        language="en",
    )
    assert cts_missing_pm.status == "incorrect"
    assert cts_missing_pm.first_wrong_line == 3
    assert cts_missing_pm.category == "EQUIVALENCE_ERROR"

    # Repeated root (one distinct solution by default)
    rep = verify_steps(
        ["x^2 - 4x + 4 = 0", "(x - 2)^2 = 0", "x - 2 = 0", "x = 2"],
        language="en",
    )
    assert rep.status == "correct"
    assert rep.outcome == "complete_and_correct"

    # No real roots (default real domain)
    no_real = verify_steps(
        ["x^2 + 4 = 0", "x^2 = -4", "no real roots"],
        language="en",
    )
    assert no_real.status == "correct"
    assert no_real.outcome == "complete_and_correct"
    assert no_real.domain == "real"

    # Extra root introduced by squaring
    extra_root = verify_steps(
        ["x - 2 = 3", "(x - 2)^2 = 9", "x = 5 or x = -1"],
        language="en",
    )
    assert extra_root.status == "incorrect"
    assert extra_root.first_wrong_line == 2
    assert extra_root.category == "EQUIVALENCE_ERROR"


def test_assumption_needed_marks_unverified_with_next_action() -> None:
    res = verify_steps(["√(x + 1) = 3", "x + 1 = 9"], language="en")
    assert res.status == "unverified"
    assert res.outcome == "unverified"
    assert res.next_action is not None
    assert "domain" in res.next_action.lower() or "assumption" in (res.explanation or "").lower()


def test_property_based_linear_and_quadratic_equivalences() -> None:
    import random

    rng = random.Random(20261217)
    # 15 random linear problems: a*x + b = c -> a*x = c - b -> x = (c - b)/a
    for _ in range(15):
        a = rng.choice([-5, -3, -2, 2, 3, 4, 5])
        x_sol = rng.randint(-8, 8)
        b = rng.randint(-12, 12)
        if b == 0:
            b = 3
        c = a * x_sol + b
        steps_ok = [
            f"{a}x + ({b}) = {c}",
            f"{a}x = {c - b}",
            f"x = {x_sol}",
        ]
        res_ok = verify_steps(steps_ok, language="en", is_final=True)
        assert res_ok.status == "correct" and res_ok.outcome == "complete_and_correct"

        # Perturb line 2 into wrong arithmetic/sign -> must flag exact line 2
        steps_bad = [
            f"{a}x + ({b}) = {c}",
            f"{a}x = {c + b}",
            f"x = {x_sol}",
        ]
        res_bad = verify_steps(steps_bad, language="en")
        assert res_bad.status == "incorrect" and res_bad.first_wrong_line == 2

    # 15 random quadratics: (x - r1)(x - r2) = 0 expanded vs factored vs root set
    for _ in range(15):
        r1 = rng.randint(-7, 7)
        r2 = rng.randint(-7, 7)
        if r1 == r2:
            r2 = r1 + 2
        s = -(r1 + r2)
        p = r1 * r2
        expanded = f"x^2 + ({s})x + ({p}) = 0"
        factored = f"(x - ({r1}))(x - ({r2})) = 0"
        roots = f"x = {r2} or x = {r1}"
        q_ok = verify_steps([expanded, factored, roots], language="en", is_final=True)
        assert q_ok.status == "correct" and q_ok.outcome == "complete_and_correct"

        # Drop one root as final -> incomplete
        q_inc = verify_steps([expanded, factored, f"x = {r1}"], language="en", is_final=True)
        assert q_inc.status == "incomplete" and q_inc.outcome == "incomplete_solution"

        # Wrong factor -> flag exact line 2
        q_bad = verify_steps([expanded, f"(x - ({r1 + 1}))(x - ({r2})) = 0"], language="en")
        assert q_bad.status == "incorrect" and q_bad.first_wrong_line == 2


def test_fast_complex_roots_differential_equivalence() -> None:
    import sympy as sp
    from backend.services.math_verifier import _fast_complex_roots

    x = sp.Symbol("x")
    expressions: list[sp.Expr] = [
        x - 4,
        2 * x + 3 - 11,
        x**2 - 5 * x + 6,
        (x - 3) ** 2,
        4 * x**2 - 12 * x + 9,
        x**2 + 1,
        x**2 - 2,
        x**2 - sp.Rational(1, 4),
        sp.Rational(1, 3) * x**2 + sp.Rational(2, 5) * x - sp.Rational(1, 7),
        0 * x**2 + 2 * x - 6,
        0 * x**2 + 0 * x + 5,
        sp.Integer(0),
        sp.sqrt(2) * x**2 - sp.sqrt(8) * x + sp.sqrt(2),
        (x - sp.sqrt(3)) * (x + sp.sqrt(5)),
        1 / x - 2,
        x**2 - 1 / (x - 1),
        sp.sqrt(x) - 3,
        sp.sqrt(x + 1) + x - 5,
        (x**2 - 1) / (x - 1),
    ]
    coeffs = [sp.Integer(k) for k in (-3, -1, 0, 1, 2)] + [sp.Rational(1, 2), sp.sqrt(2)]
    for a in coeffs:
        for b in coeffs[:5]:
            for c in coeffs[:5]:
                expressions.append(sp.expand(a * x**2 + b * x + c))

    for expr in expressions:
        fast = _fast_complex_roots(expr, x)
        slow = sp.solveset(expr, x, sp.S.Complexes)
        if fast == slow:
            continue
        assert isinstance(fast, sp.FiniteSet) and isinstance(slow, sp.FiniteSet)
        assert len(fast) == len(slow)
        for r1 in fast:
            assert any(sp.simplify(r1 - r2) == 0 for r2 in slow)
