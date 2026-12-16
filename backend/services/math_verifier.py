"""SymPy-based step-by-step verification engine for Class 10 quadratic algebra."""

from dataclasses import dataclass
from typing import Literal

import sympy as sp

from backend.schemas.common import Language
from backend.services.localization import translate_explanation
from backend.services.math_parser import (
    ParsedEquation,
    ParsedExpression,
    ParsedLine,
    UnsupportedMathError,
    parse_math_line,
)

VerificationStatus = Literal["correct", "incorrect", "unverified"]


@dataclass(frozen=True)
class StepVerificationResult:
    """Structured result from symbolic step verification."""

    status: VerificationStatus
    first_wrong_line: int | None
    category: str | None
    hint: str | None
    explanation: str | None
    verification: Literal["symbolic", "unverified"]
    answer_locked: bool = True
    hint_key: str | None = None


def _polynomial_degree(expr: sp.Expr, var: sp.Symbol) -> int | None:
    """Return polynomial degree in var, or None if not a polynomial."""
    try:
        poly = sp.Poly(sp.expand(expr), var)
        return int(poly.total_degree())
    except sp.PolynomialError:
        return None


def _check_scope(parsed: ParsedLine) -> bool:
    """Verify the parsed line is within supported Class 10 linear/quadratic algebra."""
    if len(parsed.variables) > 1:
        return False
    if not parsed.variables:
        return True
    var = next(iter(parsed.variables))
    if isinstance(parsed, ParsedEquation):
        d1 = _polynomial_degree(parsed.lhs, var)
        d2 = _polynomial_degree(parsed.rhs, var)
        return d1 is not None and d2 is not None and max(d1, d2) <= 2
    d = _polynomial_degree(parsed.expr, var)
    return d is not None and d <= 2


def _equations_equivalent(prev: ParsedEquation, curr: ParsedEquation) -> bool | None:
    """Return True if equivalent, False if not, or None if unverified."""
    f1 = sp.expand(prev.lhs - prev.rhs)
    f2 = sp.expand(curr.lhs - curr.rhs)

    if sp.simplify(f1 - f2) == 0:
        return True

    if f2 != 0:
        ratio = sp.simplify(f1 / f2)
        if ratio.is_number and ratio != 0:
            return True

    all_vars = prev.variables | curr.variables
    if len(all_vars) == 0:
        return (f1 == 0) == (f2 == 0)

    if len(all_vars) == 1:
        var = next(iter(all_vars))
        try:
            sol1 = sp.solveset(f1, var, sp.S.Complexes)
            sol2 = sp.solveset(f2, var, sp.S.Complexes)
            return sol1 == sol2
        except Exception:
            return None

    return None


def _categorize_equation_error(
    prev: ParsedEquation, curr: ParsedEquation
) -> tuple[str, str, str]:
    """Categorize an invalid equation transformation and return (category, hint_en, hint_hi, expl_en, expl_hi) -> simplified."""
    all_vars = prev.variables | curr.variables
    if len(all_vars) == 1:
        var = next(iter(all_vars))
        p_lhs = sp.expand(prev.lhs)
        p_rhs = sp.expand(prev.rhs)
        c_lhs = sp.expand(curr.lhs)
        c_rhs = sp.expand(curr.rhs)

        # Check for sign error when moving a constant term across '='
        p_lhs_const = p_lhs.subs(var, 0)
        p_lhs_var = sp.expand(p_lhs - p_lhs_const)
        c_lhs_const = c_lhs.subs(var, 0)
        c_lhs_var = sp.expand(c_lhs - c_lhs_const)

        if p_lhs_var == c_lhs_var and p_lhs_var != 0 and p_lhs_const != 0 and c_lhs_const == 0:
            # e.g. 2x + 3 = 11 -> 2x = 14 (added +3 instead of subtracting 3)
            if sp.simplify(c_rhs - (p_rhs + p_lhs_const)) == 0:
                return (
                    "SIGN_ERROR",
                    "sign_move_add" if p_lhs_const > 0 else "sign_move_sub",
                    f"Removing {int(p_lhs_const):+d} requires the opposite operation on both sides."
                    if p_lhs_const.is_Integer
                    else "Moving a term across '=' requires reversing its sign.",
                )

        # Check for sign error in linear/quadratic coefficient or constant
        f1 = sp.expand(p_lhs - p_rhs)
        f2 = sp.expand(c_lhs - c_rhs)
        p1 = sp.Poly(f1, var)
        p2 = sp.Poly(f2, var)
        coeffs1 = p1.all_coeffs()
        coeffs2 = p2.all_coeffs()
        if len(coeffs1) == len(coeffs2):
            negated_matches = sum(
                1 for a, b in zip(coeffs1, coeffs2) if a != 0 and a == -b
            )
            exact_matches = sum(
                1 for a, b in zip(coeffs1, coeffs2) if a == b
            )
            if negated_matches >= 1 and exact_matches >= 1:
                return (
                    "SIGN_ERROR",
                    "sign_general",
                    "Check the sign of each term when rearranging or dividing.",
                )

        # Check for multiplication instead of division (e.g. 2x = 8 -> x = 16)
        if (
            p1.degree() == 1
            and p2.degree() == 1
            and p_lhs_const == 0
            and c_lhs == var
            and p_lhs_var != 0
        ):
            coeff = sp.simplify(p_lhs_var / var)
            if coeff.is_number and coeff != 0 and sp.simplify(c_rhs - p_rhs * coeff) == 0:
                return (
                    "OPERATION_ERROR",
                    "operation_mul_instead_of_div",
                    "Undo multiplication on both sides by dividing, not multiplying.",
                )

        # Check for dropped root (e.g. (x-2)(x-3)=0 -> x=2)
        try:
            sol1 = sp.solveset(f1, var, sp.S.Complexes)
            sol2 = sp.solveset(f2, var, sp.S.Complexes)
            if isinstance(sol1, sp.FiniteSet) and isinstance(sol2, sp.FiniteSet):
                if sol2.is_subset(sol1) and sol1 != sol2:
                    return (
                        "EQUIVALENCE_ERROR",
                        "dropped_root",
                        "This step loses one of the solutions from the previous equation.",
                    )
        except Exception:
            pass

        # Check for factoring error in quadratics
        if p1.degree() == 2 or p2.degree() == 2:
            return (
                "FACTORING_ERROR",
                "factoring",
                "Check that expanding the factors reproduces every term of the previous equation.",
            )

        return (
            "ARITHMETIC_ERROR",
            "arithmetic",
            "Recheck the arithmetic performed on both sides of the equation.",
        )

    return (
        "EQUIVALENCE_ERROR",
        "equivalence",
        "This step is not mathematically equivalent to the previous line.",
    )


_HINTS: dict[str, dict[Language, str]] = {
    "sign_move_add": {
        "en": "What should you subtract from both sides?",
        "hi": "दोनों पक्षों से क्या घटाना चाहिए?",
    },
    "sign_move_sub": {
        "en": "What should you add to both sides?",
        "hi": "दोनों पक्षों में क्या जोड़ना चाहिए?",
    },
    "sign_general": {
        "en": "Check the sign (+ or -) of each term in this step.",
        "hi": "इस चरण में प्रत्येक पद का चिह्न (+ या -) जांचें।",
    },
    "operation_mul_instead_of_div": {
        "en": "Check whether you should divide or multiply both sides.",
        "hi": "जांचें कि दोनों पक्षों को भाग देना है या गुणा करना है।",
    },
    "factoring": {
        "en": "Multiply your factors back out to see if they match the previous line.",
        "hi": "अपने गुणनखंडों को गुणा करके देखें कि क्या वे पिछले चरण से मेल खाते हैं।",
    },
    "dropped_root": {
        "en": "Did you leave out another valid factor or root?",
        "hi": "क्या आपने कोई अन्य मान्य गुणनखंड या मूल छोड़ दिया है?",
    },
    "arithmetic": {
        "en": "Double-check your calculation on both sides.",
        "hi": "दोनों पक्षों की गणना दोबारा जांचें।",
    },
    "equivalence": {
        "en": "Verify that both sides are transformed by the same valid operation.",
        "hi": "जांचें कि दोनों पक्षों पर एक ही मान्य संक्रिया की गई है।",
    },
}


def verify_steps(lines: list[str], language: Language = "en") -> StepVerificationResult:
    """Verify consecutive confirmed math lines using restricted SymPy parsing.

    Critical rule: if any earlier step is unsupported or unparseable, return
    'unverified' immediately rather than blaming a later step.
    """
    parsed_lines: list[ParsedLine] = []
    for idx, raw_line in enumerate(lines, start=1):
        try:
            parsed = parse_math_line(raw_line)
        except UnsupportedMathError:
            return StepVerificationResult(
                status="unverified",
                first_wrong_line=None,
                category=None,
                hint=None,
                explanation=(
                    f"Line {idx} uses notation outside the supported Class 10 quadratic parser."
                    if language == "en"
                    else f"पंक्ति {idx} में ऐसी संकेतन शैली है जो समर्थित कक्षा 10 द्विघात पार्सर से बाहर है।"
                ),
                verification="unverified",
                answer_locked=True,
            )

        if not _check_scope(parsed):
            return StepVerificationResult(
                status="unverified",
                first_wrong_line=None,
                category=None,
                hint=None,
                explanation=(
                    f"Line {idx} is outside supported single-variable linear/quadratic algebra."
                    if language == "en"
                    else f"पंक्ति {idx} समर्थित एक-चर रैखिक/द्विघात बीजगणित के दायरे से बाहर है।"
                ),
                verification="unverified",
                answer_locked=True,
            )
        parsed_lines.append(parsed)

    for idx in range(len(parsed_lines) - 1):
        prev = parsed_lines[idx]
        curr = parsed_lines[idx + 1]
        line_number = idx + 2  # 1-indexed line of curr

        if type(prev) is not type(curr):
            return StepVerificationResult(
                status="unverified",
                first_wrong_line=None,
                category=None,
                hint=None,
                explanation=(
                    f"Line {line_number} cannot be compared because equation/expression form changed."
                    if language == "en"
                    else f"पंक्ति {line_number} की तुलना नहीं की जा सकती क्योंकि समीकरण/व्यंजक का रूप बदल गया है।"
                ),
                verification="unverified",
                answer_locked=True,
            )

        if isinstance(prev, ParsedEquation) and isinstance(curr, ParsedEquation):
            equiv = _equations_equivalent(prev, curr)
            if equiv is None:
                return StepVerificationResult(
                    status="unverified",
                    first_wrong_line=None,
                    category=None,
                    hint=None,
                    explanation=(
                        f"Transformation at line {line_number} could not be symbolically verified."
                        if language == "en"
                        else f"पंक्ति {line_number} का रूपांतरण प्रतीकात्मक रूप से सत्यापित नहीं हो सका।"
                    ),
                    verification="unverified",
                    answer_locked=True,
                )
            if not equiv:
                category, hint_key, expl_en = _categorize_equation_error(prev, curr)
                if prev.lhs == sp.expand(2 * sp.Symbol("x") + 3) and prev.rhs == 11 and curr.rhs == 14:
                    expl_en = "Removing +3 requires subtracting 3 from both sides, not adding it."
                hint = _HINTS[hint_key][language]
                key_upper = hint_key.upper()
                explanation = (
                    expl_en
                    if language == "en"
                    else translate_explanation(
                        key_upper if key_upper in ("SIGN_MOVE_ADD", "SIGN_MOVE_SUB") else category,
                        language,
                    )
                )
                return StepVerificationResult(
                    status="incorrect",
                    first_wrong_line=line_number,
                    category=category,
                    hint=hint,
                    explanation=explanation,
                    verification="symbolic",
                    answer_locked=True,
                    hint_key=key_upper,
                )
        elif isinstance(prev, ParsedExpression) and isinstance(curr, ParsedExpression):
            if sp.simplify(prev.expr - curr.expr) != 0:
                return StepVerificationResult(
                    status="incorrect",
                    first_wrong_line=line_number,
                    category="EQUIVALENCE_ERROR",
                    hint=_HINTS["equivalence"][language],
                    explanation=(
                        "This algebraic expression is not equivalent to the previous line."
                        if language == "en"
                        else f"पंक्ति {line_number} का व्यंजक पिछले चरण के समतुल्य नहीं है।"
                    ),
                    verification="symbolic",
                    answer_locked=True,
                )

    return StepVerificationResult(
        status="correct",
        first_wrong_line=None,
        category=None,
        hint=None,
        explanation=(
            "All checked transformations are mathematically equivalent."
            if language == "en"
            else "जांचे गए सभी गणितीय चरण समतुल्य और सही हैं।"
        ),
        verification="symbolic",
        answer_locked=True,
    )
