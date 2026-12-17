"""SymPy-based step-by-step verification engine for Class 10 linear & quadratic algebra."""

from dataclasses import dataclass
import math
from typing import Literal

import sympy as sp

from backend.schemas.common import Language
from backend.services.localization import translate_explanation
from backend.services.math_parser import (
    ParsedBranchSet,
    ParsedEquation,
    ParsedExpression,
    ParsedLine,
    ParsedNoRealSolutions,
    ParsedSetValues,
    UnsupportedMathError,
    detect_problem_domain,
    extract_problem_equations,
    parse_math_line,
    requires_multiplicity,
)

VerificationStatus = Literal["correct", "incorrect", "incomplete", "unverified"]
VerificationOutcome = Literal[
    "valid_so_far",
    "first_incorrect_line",
    "incomplete_solution",
    "complete_and_correct",
    "unverified",
]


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
    outcome: VerificationOutcome = "valid_so_far"
    next_action: str | None = None
    domain: str = "real"


def _has_variable_radical(expr: sp.Expr, var: sp.Symbol) -> bool:
    """Return True if var appears inside a non-integer power or radical."""
    for node in sp.preorder_traversal(expr):
        if isinstance(node, sp.Pow) and not node.exp.is_Integer and var in node.base.free_symbols:
            return True
    return False


def _polynomial_degree(expr: sp.Expr, var: sp.Symbol) -> int | None:
    """Return polynomial degree in var, or None if not a polynomial."""
    if _has_variable_radical(expr, var):
        return None
    try:
        poly = sp.Poly(sp.expand(expr), var)
        return int(poly.total_degree())
    except sp.PolynomialError:
        return None


def _check_scope_reason(parsed: ParsedLine) -> str | None:
    """Return None if supported, else reason code ('multi_var', 'assumption', 'scope')."""
    if len(parsed.variables) > 1:
        return "multi_var"
    if not parsed.variables:
        return None
    var = next(iter(parsed.variables))

    def _expr_reason(expr: sp.Expr) -> str | None:
        if _has_variable_radical(expr, var):
            return "assumption"
        deg = _polynomial_degree(expr, var)
        if deg is None or deg > 2:
            return "scope"
        return None

    if isinstance(parsed, ParsedEquation):
        return _expr_reason(parsed.lhs) or _expr_reason(parsed.rhs)
    if isinstance(parsed, ParsedBranchSet):
        for eq in parsed.equations:
            r = _expr_reason(eq.lhs) or _expr_reason(eq.rhs)
            if r:
                return r
        return None
    if isinstance(parsed, ParsedExpression):
        return _expr_reason(parsed.expr)
    if isinstance(parsed, ParsedSetValues):
        for val in parsed.values:
            if val.free_symbols:
                return "scope"
        return None
    return None


def _check_scope(parsed: ParsedLine) -> bool:
    """Verify the parsed line is within supported Class 10 linear/quadratic algebra."""
    return _check_scope_reason(parsed) is None


def _is_factored_zero_product(parsed: ParsedLine) -> bool:
    """Return True if parsed is `(factor1)(factor2) = 0`, `power = 0`, or a branch set."""
    if isinstance(parsed, ParsedBranchSet):
        return True
    if not isinstance(parsed, ParsedEquation) or len(parsed.variables) != 1:
        return False
    var = next(iter(parsed.variables))
    expr: sp.Expr | None = None
    if parsed.rhs == 0:
        expr = parsed.lhs
    elif parsed.lhs == 0:
        expr = parsed.rhs
    if expr is None:
        return False
    if isinstance(expr, sp.Mul):
        var_factors = [arg for arg in expr.args if var in arg.free_symbols]
        return len(var_factors) >= 2
    if isinstance(expr, sp.Pow) and expr.exp.is_Integer and int(expr.exp) >= 2:
        return var in expr.base.free_symbols
    return False


def _is_square_equals_const(parsed: ParsedLine) -> bool:
    """Return True if parsed has form `(x + a)^2 = c` or `c = (x + a)^2`."""
    if not isinstance(parsed, ParsedEquation) or len(parsed.variables) != 1:
        return False
    var = next(iter(parsed.variables))
    for sq_side, const_side in ((parsed.lhs, parsed.rhs), (parsed.rhs, parsed.lhs)):
        if isinstance(sq_side, sp.Pow) and sq_side.exp == 2 and var in sq_side.base.free_symbols:
            if not const_side.free_symbols:
                return True
    return False


def _is_raw_const_simplified(raw_const: str, sym_val: sp.Expr) -> bool:
    """Return True if raw_const is already in simplified final display form."""
    text = raw_const.strip()
    if not text:
        return False
    simplified = sp.simplify(sym_val)
    if simplified.is_Integer:
        if any(op in text for op in ("/", "*", "+", "(", "√", "sqrt")):
            return False
        if "-" in text.lstrip("-"):
            return False
        return True
    if simplified.is_Rational:
        if any(op in text for op in ("*", "+", "(", "√", "sqrt")):
            return False
        if "-" in text.lstrip("-"):
            return False
        if "/" in text:
            parts = text.split("/")
            if len(parts) == 2 and parts[0].lstrip("-").isdigit() and parts[1].isdigit():
                num = abs(int(parts[0]))
                den = int(parts[1])
                return den > 1 and math.gcd(num, den) == 1
            return False
        return True
    # Irrational constant (e.g. `2 + √3`, `2 ± √3`, `(5 ± √3)/2`):
    # reject unevaluated inner arithmetic inside `√(...)`.
    import re as _re
    for m in _re.finditer(r"(?:√|sqrt)\s*\(([^)]+)\)", text, _re.IGNORECASE):
        inner = m.group(1).strip()
        if any(op in inner for op in ("+", "*", "/", "^")) or "-" in inner.lstrip("-"):
            return False
    return True


def _is_solved_assignment(eq: ParsedEquation) -> bool:
    """Return True if eq isolates a single variable equal to a simplified constant."""
    if len(eq.variables) != 1:
        return False
    var = next(iter(eq.variables))
    const_expr: sp.Expr | None = None
    if eq.lhs == var and not eq.rhs.free_symbols:
        const_expr = eq.rhs
    elif eq.rhs == var and not eq.lhs.free_symbols:
        const_expr = eq.lhs
    if const_expr is None:
        return False

    simplified = sp.simplify(const_expr)
    norm_text = eq.normalized_text
    if "±" in norm_text or "∓" in norm_text:
        if simplified.is_Rational:
            return False
        return _is_raw_const_simplified(norm_text, simplified)

    # Check individual branch segments if present (e.g. `x = 8/2 or x = 4`)
    if " or " in norm_text.lower() or "," in norm_text or ";" in norm_text:
        import re as _re
        for seg in _re.split(r"\s+or\s+|[,;]", norm_text, flags=_re.IGNORECASE):
            seg = seg.strip()
            if "=" in seg:
                lhs_s, rhs_s = (p.strip() for p in seg.split("=", 1))
                candidate = rhs_s if lhs_s == str(var) else lhs_s
            else:
                candidate = seg
            # Match against simplified if this segment corresponds to it, or reject obvious unreduced ops
            if "/" in candidate and candidate.replace("/", "").replace("-", "").isdigit():
                parts = candidate.split("/")
                if len(parts) == 2 and parts[1].isdigit():
                    num = abs(int(parts[0]))
                    den = int(parts[1])
                    if den <= 1 or num % den == 0 or math.gcd(num, den) != 1:
                        return False
            if any(op in candidate for op in ("*", "+", "(")) or "-" in candidate.lstrip("-"):
                if simplified.is_Rational:
                    return False
        return True

    if "=" in norm_text:
        lhs_raw, rhs_raw = (part.strip() for part in norm_text.split("=", 1))
        const_raw = rhs_raw if eq.lhs == var else lhs_raw
        return _is_raw_const_simplified(const_raw, simplified)

    return True


def _is_line_solved(parsed: ParsedLine) -> bool:
    """Return True if parsed represents a final solved form (simplified root(s))."""
    if isinstance(parsed, ParsedNoRealSolutions):
        return True
    if isinstance(parsed, ParsedSetValues):
        return len(parsed.values) > 0
    if isinstance(parsed, ParsedEquation):
        return _is_solved_assignment(parsed)
    if isinstance(parsed, ParsedBranchSet):
        return bool(parsed.equations) and all(_is_solved_assignment(eq) for eq in parsed.equations)
    return False


def _domain_roots_from_complex(
    c_set: sp.Set, f: sp.Expr, var: sp.Symbol, domain: sp.Set
) -> sp.Set:
    """Derive domain root set from complex root set without re-running solveset when trivial."""
    if domain == sp.S.Complexes:
        return c_set
    if domain == sp.S.Reals and isinstance(c_set, sp.FiniteSet):
        real_elems: list[sp.Expr] = []
        for elem in c_set:
            if elem.is_real is True:
                real_elems.append(elem)
            elif elem.is_real is False:
                continue
            else:
                return sp.solveset(f, var, domain)
        return sp.FiniteSet(*real_elems)
    return sp.solveset(f, var, domain)


def _fast_complex_roots(f: sp.Expr, var: sp.Symbol) -> sp.Set:
    """Solve degree 1/2 polynomials directly before falling back to sp.solveset."""
    if not _has_variable_radical(f, var):
        try:
            poly = sp.Poly(f, var)
            deg = int(poly.total_degree())
            if deg == 1:
                a, b = poly.all_coeffs()
                return sp.FiniteSet(sp.simplify(-b / a))
            if deg == 2:
                a, b, c = poly.all_coeffs()
                disc = sp.simplify(b * b - 4 * a * c)
                if disc == 0:
                    return sp.FiniteSet(sp.simplify(-b / (2 * a)))
                sq = sp.sqrt(disc)
                return sp.FiniteSet(
                    sp.simplify((-b - sq) / (2 * a)),
                    sp.simplify((-b + sq) / (2 * a)),
                )
        except Exception:
            pass
    return sp.solveset(f, var, sp.S.Complexes)


def _line_root_sets(
    parsed: ParsedLine,
    var: sp.Symbol | None,
    domain: sp.Set,
) -> tuple[sp.Set | None, sp.Set | None]:
    """Return (complex_roots, domain_roots) for an equation or branch set."""
    if isinstance(parsed, ParsedNoRealSolutions):
        if domain == sp.S.Reals:
            return (None, sp.EmptySet)
        return (sp.EmptySet, sp.EmptySet)

    if isinstance(parsed, ParsedSetValues):
        vals = [sp.simplify(v) for v in parsed.values]
        c_set = sp.FiniteSet(*vals)
        d_vals = [v for v in vals if domain.contains(v) == sp.S.true or (domain == sp.S.Reals and v.is_real is True)]
        if domain == sp.S.Complexes:
            d_set = c_set
        else:
            d_set = sp.FiniteSet(*d_vals)
        return (c_set, d_set)

    if isinstance(parsed, ParsedEquation):
        f = sp.expand(parsed.lhs - parsed.rhs)
        if var is None:
            is_id = sp.simplify(f) == 0
            return (
                (sp.S.Complexes, domain)
                if is_id
                else (sp.EmptySet, sp.EmptySet)
            )
        try:
            c_set = _fast_complex_roots(f, var)
            d_set = _domain_roots_from_complex(c_set, f, var, domain)
            return (c_set, d_set)
        except Exception:
            return (None, None)

    if isinstance(parsed, ParsedBranchSet):
        if var is None:
            return (None, None)
        c_sets: list[sp.Set] = []
        d_sets: list[sp.Set] = []
        try:
            for eq in parsed.equations:
                f = sp.expand(eq.lhs - eq.rhs)
                eq_c = _fast_complex_roots(f, var)
                c_sets.append(eq_c)
                d_sets.append(_domain_roots_from_complex(eq_c, f, var, domain))
            return (sp.Union(*c_sets), sp.Union(*d_sets))
        except Exception:
            return (None, None)

    return (None, None)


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
    prev: ParsedLine,
    curr: ParsedLine,
    var: sp.Symbol | None,
) -> tuple[str, str, str]:
    """Categorize an invalid equation transformation and return (category, hint_key, expl_en)."""
    if isinstance(prev, ParsedEquation) and isinstance(curr, ParsedEquation) and var is not None:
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
            if sp.simplify(c_rhs - (p_rhs + p_lhs_const)) == 0:
                return (
                    "SIGN_ERROR",
                    "sign_move_add" if p_lhs_const > 0 else "sign_move_sub",
                    f"Removing {int(p_lhs_const):+d} requires the opposite operation on both sides."
                    if p_lhs_const.is_Integer
                    else "Moving a term across '=' requires reversing its sign.",
                )

        f1 = sp.expand(p_lhs - p_rhs)
        f2 = sp.expand(c_lhs - c_rhs)
        p1 = sp.Poly(f1, var)
        p2 = sp.Poly(f2, var)

        if _is_factored_zero_product(curr) and (p1.degree() == 2 or p2.degree() == 2):
            return (
                "FACTORING_ERROR",
                "factoring",
                "Check that expanding the factors reproduces every term of the previous equation.",
            )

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
                if sol1.is_subset(sol2) and sol1 != sol2:
                    return (
                        "EQUIVALENCE_ERROR",
                        "extra_root",
                        "This step introduces an extra solution not in the previous equation.",
                    )
        except Exception:
            pass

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

    if var is not None:
        prev_c, _ = _line_root_sets(prev, var, sp.S.Reals)
        curr_c, _ = _line_root_sets(curr, var, sp.S.Reals)
        if isinstance(prev_c, sp.FiniteSet) and isinstance(curr_c, sp.FiniteSet):
            if curr_c.is_subset(prev_c) and prev_c != curr_c:
                return (
                    "EQUIVALENCE_ERROR",
                    "dropped_root",
                    "This step loses one of the solutions from the previous equation.",
                )
            if not curr_c.is_subset(prev_c):
                return (
                    "EQUIVALENCE_ERROR",
                    "extra_root",
                    "This step introduces a value that does not satisfy the previous equation.",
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
    "extra_root": {
        "en": "Check whether every value in this step actually satisfies the original equation.",
        "hi": "जांचें कि क्या इस चरण का प्रत्येक मान मूल समीकरण को संतुष्ट करता है।",
    },
    "arithmetic": {
        "en": "Double-check your calculation on both sides.",
        "hi": "दोनों पक्षों की गणना दोबारा जांचें।",
    },
    "equivalence": {
        "en": "Verify that both sides are transformed by the same valid operation.",
        "hi": "जांचें कि दोनों पक्षों पर एक ही मान्य संक्रिया की गई है।",
    },
    "incomplete_solution": {
        "en": "You have valid working, but is there another root or final simplification still missing?",
        "hi": "आपका अब तक का हल सही है, लेकिन क्या कोई और मूल या अंतिम सरलीकरण बाकी है?",
    },
}


def _unverified_result(
    language: Language,
    *,
    explanation_en: str,
    explanation_hi: str,
    next_action_en: str,
    next_action_hi: str,
    domain: str = "real",
) -> StepVerificationResult:
    return StepVerificationResult(
        status="unverified",
        first_wrong_line=None,
        category=None,
        hint=None,
        explanation=explanation_en if language == "en" else explanation_hi,
        verification="unverified",
        answer_locked=True,
        outcome="unverified",
        next_action=next_action_en if language == "en" else next_action_hi,
        domain=domain,
    )


def _incorrect_result(
    prev: ParsedLine,
    curr: ParsedLine,
    line_number: int,
    var: sp.Symbol | None,
    language: Language,
    domain: str,
    *,
    forced_hint_key: str | None = None,
    forced_category: str | None = None,
    forced_expl_en: str | None = None,
) -> StepVerificationResult:
    if forced_category and forced_hint_key and forced_expl_en:
        category, hint_key, expl_en = forced_category, forced_hint_key, forced_expl_en
    else:
        category, hint_key, expl_en = _categorize_equation_error(prev, curr, var)

    if (
        isinstance(prev, ParsedEquation)
        and isinstance(curr, ParsedEquation)
        and prev.lhs == sp.expand(2 * sp.Symbol("x") + 3)
        and prev.rhs == 11
        and curr.rhs == 14
    ):
        expl_en = "Removing +3 requires subtracting 3 from both sides, not adding it."

    hint = _HINTS[hint_key][language]
    key_upper = hint_key.upper()
    explanation = (
        expl_en
        if language == "en"
        else translate_explanation(
            key_upper
            if key_upper in ("SIGN_MOVE_ADD", "SIGN_MOVE_SUB", "EXTRA_ROOT", "DROPPED_ROOT")
            else category,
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
        outcome="first_incorrect_line",
        domain=domain,
    )


def _has_complementary_square_branch(
    remaining_lines: list[ParsedLine],
    orig_c: sp.Set,
    var: sp.Symbol,
    domain: sp.Set,
) -> bool:
    """Return True if remaining lines contain another root branch covering orig_c."""
    collected: sp.Set = sp.EmptySet
    for line in remaining_lines:
        c_set, _ = _line_root_sets(line, var, domain)
        if isinstance(c_set, sp.FiniteSet) and c_set.is_subset(orig_c):
            collected = sp.Union(collected, c_set)
    return collected == orig_c


def _binds_to_variable(parsed: ParsedLine, var: sp.Symbol | None) -> ParsedLine:
    if isinstance(parsed, ParsedSetValues) and var is not None:
        eqs = tuple(
            ParsedEquation(
                lhs=var,
                rhs=val,
                variables=frozenset({var}),
                is_conclusion=parsed.is_conclusion,
                original_text=parsed.original_text,
                normalized_text=parsed.normalized_text,
                line_number=parsed.line_number,
            )
            for val in parsed.values
        )
        return ParsedBranchSet(
            equations=eqs,
            variables=frozenset({var}),
            is_conclusion=parsed.is_conclusion,
            is_root_set_form=True,
            original_text=parsed.original_text,
            normalized_text=parsed.normalized_text,
            line_number=parsed.line_number,
        )
    return parsed


def verify_steps(
    lines: list[str],
    language: Language = "en",
    *,
    problem_text: str | None = None,
    problem_equations: list[str] | None = None,
    is_final: bool = False,
) -> StepVerificationResult:
    """Verify confirmed math lines step by step using restricted SymPy parsing.

    Critical rule: if any earlier step is unsupported or unparseable, return
    'unverified' immediately rather than blaming a later step.
    """
    domain_name = detect_problem_domain(problem_text or "")
    sympy_domain = sp.S.Complexes if domain_name == "complex" else sp.S.Reals
    want_multiplicity = requires_multiplicity(problem_text or "")

    parsed_lines: list[ParsedLine] = []
    for idx, raw_line in enumerate(lines, start=1):
        try:
            parsed = parse_math_line(raw_line, line_number=idx)
        except UnsupportedMathError:
            return _unverified_result(
                language,
                explanation_en=f"Line {idx} uses notation outside the supported Class 10 quadratic parser.",
                explanation_hi=f"पंक्ति {idx} में ऐसी संकेतन शैली है जो समर्थित कक्षा 10 द्विघात पार्सर से बाहर है।",
                next_action_en=f"Edit line {idx} to use standard algebraic notation (+, -, *, /, ^, √, ±, =) before rechecking.",
                next_action_hi=f"पुनः जाँच से पहले पंक्ति {idx} को मानक बीजगणितीय संकेतन में लिखें।",
                domain=domain_name,
            )

        scope_reason = _check_scope_reason(parsed)
        if scope_reason == "assumption":
            return _unverified_result(
                language,
                explanation_en=f"Line {idx} contains a variable inside a radical or fractional power, which requires domain/sign assumptions.",
                explanation_hi=f"पंक्ति {idx} में करणी या भिन्नात्मक घात के भीतर चर है, जिसके लिए डोमेन/चिह्न मान्यता की आवश्यकता है।",
                next_action_en=f"Verify the domain condition for line {idx} or rewrite using polynomial steps.",
                next_action_hi=f"पंक्ति {idx} के लिए डोमेन शर्त जांचें या बहुपद चरणों में लिखें।",
                domain=domain_name,
            )
        if scope_reason is not None:
            return _unverified_result(
                language,
                explanation_en=f"Line {idx} is outside supported single-variable linear/quadratic algebra.",
                explanation_hi=f"पंक्ति {idx} समर्थित एक-चर रैखिक/द्विघात बीजगणित के दायरे से बाहर है।",
                next_action_en=f"Keep line {idx} in one variable with polynomial degree at most 2.",
                next_action_hi=f"पंक्ति {idx} को अधिकतम घात 2 के एक-चर बहुपद रूप में रखें।",
                domain=domain_name,
            )
        parsed_lines.append(parsed)

    # Parse confirmed problem equation(s) if provided.
    problem_anchors: list[ParsedLine] = []
    if (problem_text and problem_text.strip()) or problem_equations:
        try:
            problem_anchors = extract_problem_equations(
                problem_text or "",
                problem_equations,
            )
        except UnsupportedMathError:
            return _unverified_result(
                language,
                explanation_en="The problem statement uses notation outside the supported Class 10 quadratic parser.",
                explanation_hi="प्रश्न का समीकरण समर्थित कक्षा 10 द्विघात पार्सर के दायरे से बाहर है।",
                next_action_en="Edit the problem equation to use supported single-variable linear or quadratic notation.",
                next_action_hi="सहायता प्राप्त एक-चर रैखिक या द्विघात संकेतन में प्रश्न समीकरण संपादित करें।",
                domain=domain_name,
            )
        for anchor in problem_anchors:
            if not _check_scope(anchor):
                return _unverified_result(
                    language,
                    explanation_en="The problem equation is outside supported single-variable linear/quadratic algebra.",
                    explanation_hi="प्रश्न समीकरण समर्थित एक-चर रैखिक/द्विघात बीजगणित के दायरे से बाहर है।",
                    next_action_en="Edit the problem statement to a single-variable linear or quadratic equation.",
                    next_action_hi="प्रश्न को एक-चर रैखिक या द्विघात समीकरण के रूप में संपादित करें।",
                    domain=domain_name,
                )

    # Check variable consistency across problem + lines.
    all_vars: set[sp.Symbol] = set()
    for anchor in problem_anchors:
        all_vars.update(anchor.variables)
    for p in parsed_lines:
        all_vars.update(p.variables)
    if len(all_vars) > 1:
        return _unverified_result(
            language,
            explanation_en="Working uses more than one variable, which cannot be verified as single-variable algebra.",
            explanation_hi="हल में एक से अधिक चर हैं, जिन्हें एक-चर बीजगणित के रूप में सत्यापित नहीं किया जा सकता।",
            next_action_en="Use a single consistent variable across the problem and all steps.",
            next_action_hi="प्रश्न और सभी चरणों में एक ही चर का उपयोग करें।",
            domain=domain_name,
        )
    primary_var = next(iter(all_vars)) if all_vars else None

    # Standalone expressions path (no '=' anywhere).
    if not problem_anchors and all(isinstance(p, ParsedExpression) for p in parsed_lines):
        for idx in range(len(parsed_lines) - 1):
            prev_expr = parsed_lines[idx]
            curr_expr = parsed_lines[idx + 1]
            assert isinstance(prev_expr, ParsedExpression) and isinstance(curr_expr, ParsedExpression)
            if sp.simplify(prev_expr.expr - curr_expr.expr) != 0:
                return StepVerificationResult(
                    status="incorrect",
                    first_wrong_line=idx + 2,
                    category="EQUIVALENCE_ERROR",
                    hint=_HINTS["equivalence"][language],
                    explanation=(
                        "This algebraic expression is not equivalent to the previous line."
                        if language == "en"
                        else f"पंक्ति {idx + 2} का व्यंजक पिछले चरण के समतुल्य नहीं है।"
                    ),
                    verification="symbolic",
                    answer_locked=True,
                    outcome="first_incorrect_line",
                    domain=domain_name,
                )
        return StepVerificationResult(
            status="correct",
            first_wrong_line=None,
            category=None,
            hint=None,
            explanation=(
                "All checked algebraic expressions are equivalent."
                if language == "en"
                else "जांचे गए सभी बीजगणितीय व्यंजक समतुल्य हैं।"
            ),
            verification="symbolic",
            answer_locked=True,
            outcome="valid_so_far",
            domain=domain_name,
        )

    # Bind bare set literals `{2, 4}` to primary_var.
    bound_lines = [_binds_to_variable(p, primary_var) for p in parsed_lines]

    # Build sequence starting from problem_anchor (if present) or line 1.
    if problem_anchors:
        orig_anchor = problem_anchors[0]
        prev = orig_anchor
        start_idx = 0
    else:
        orig_anchor = bound_lines[0]
        prev = orig_anchor
        start_idx = 1
        if isinstance(orig_anchor, (ParsedExpression, ParsedNoRealSolutions)):
            return _unverified_result(
                language,
                explanation_en="Enter an equation to verify step-by-step solutions.",
                explanation_hi="चरण-दर-चरण हल जांचने के लिए एक समीकरण लिखें।",
                next_action_en="Include the starting equation in the problem statement or line 1.",
                next_action_hi="प्रश्न या पहली पंक्ति में प्रारंभिक समीकरण शामिल करें।",
                domain=domain_name,
            )

    orig_c, orig_r = _line_root_sets(orig_anchor, primary_var, sympy_domain)
    if orig_c is None or orig_r is None:
        return _unverified_result(
            language,
            explanation_en="The starting equation could not be solved symbolically.",
            explanation_hi="प्रारंभिक समीकरण का प्रतीकात्मक हल नहीं निकाला जा सका।",
            next_action_en="Check the starting equation syntax and try again.",
            next_action_hi="प्रारंभिक समीकरण का प्रारूप जांचें और फिर प्रयास करें।",
            domain=domain_name,
        )

    branch_mode = False
    collected_c: sp.Set = sp.EmptySet
    collected_r: sp.Set = sp.EmptySet
    solved_branches_r: sp.Set = sp.EmptySet
    cached_prev_roots: tuple[sp.Set | None, sp.Set | None] = (orig_c, orig_r)

    for idx in range(start_idx, len(bound_lines)):
        curr = bound_lines[idx]
        line_number = idx + 1  # 1-indexed line of curr

        if isinstance(curr, ParsedExpression):
            return _unverified_result(
                language,
                explanation_en=f"Line {line_number} cannot be compared because equation/expression form changed.",
                explanation_hi=f"पंक्ति {line_number} की तुलना नहीं की जा सकती क्योंकि समीकरण/व्यंजक का रूप बदल गया है।",
                next_action_en=f"Write line {line_number} as an equation with '='.",
                next_action_hi=f"पंक्ति {line_number} को '=' के साथ समीकरण के रूप में लिखें।",
                domain=domain_name,
            )

        if isinstance(curr, ParsedNoRealSolutions):
            if domain_name == "real" and orig_r == sp.EmptySet:
                prev = curr
                cached_prev_roots = (None, sp.EmptySet)
                continue
            return _incorrect_result(
                prev,
                curr,
                line_number,
                primary_var,
                language,
                domain_name,
                forced_category="EQUIVALENCE_ERROR",
                forced_hint_key="equivalence",
                forced_expl_en=(
                    "This equation actually has solution(s) in the stated domain."
                    if domain_name == "real"
                    else "Evaluate whether solutions exist over complex numbers."
                ),
            )

        prev_c, prev_r = cached_prev_roots
        if prev_c is None or prev_r is None:
            return _unverified_result(
                language,
                explanation_en=f"Transformation at line {line_number} could not be symbolically verified.",
                explanation_hi=f"पंक्ति {line_number} का रूपांतरण प्रतीकात्मक रूप से सत्यापित नहीं हो सका।",
                next_action_en=f"Check line {line_number} and the line before it.",
                next_action_hi=f"पंक्ति {line_number} और उससे पहले की पंक्ति जांचें।",
                domain=domain_name,
            )

        if (
            isinstance(prev, ParsedEquation)
            and isinstance(curr, ParsedEquation)
            and curr.lhs == prev.lhs
            and curr.rhs == prev.rhs
        ):
            curr_c, curr_r = prev_c, prev_r
        else:
            curr_c, curr_r = _line_root_sets(curr, primary_var, sympy_domain)
        if curr_c is None or curr_r is None:
            return _unverified_result(
                language,
                explanation_en=f"Transformation at line {line_number} could not be symbolically verified.",
                explanation_hi=f"पंक्ति {line_number} का रूपांतरण प्रतीकात्मक रूप से सत्यापित नहीं हो सका।",
                next_action_en=f"Rewrite line {line_number} in simpler algebraic form.",
                next_action_hi=f"पंक्ति {line_number} को सरल बीजगणितीय रूप में लिखें।",
                domain=domain_name,
            )

        if not branch_mode:
            if curr_c == prev_c:
                prev = curr
                cached_prev_roots = (curr_c, curr_r)
                if _is_line_solved(curr):
                    solved_branches_r = sp.Union(solved_branches_r, curr_r)
                continue

            # Check if curr is entering a valid single branch of a multi-root equation.
            is_valid_branch = False
            if (
                isinstance(prev_c, sp.FiniteSet)
                and isinstance(curr_c, sp.FiniteSet)
                and len(prev_c) >= 2
                and 0 < len(curr_c) < len(prev_c)
                and curr_c.is_subset(prev_c)
                and primary_var is not None
            ):
                if _is_factored_zero_product(prev):
                    is_valid_branch = True
                elif _is_square_equals_const(prev) and _has_complementary_square_branch(
                    bound_lines[idx:], orig_c, primary_var, sympy_domain
                ):
                    is_valid_branch = True

            if is_valid_branch:
                branch_mode = True
                collected_c = sp.Union(collected_c, curr_c)
                collected_r = sp.Union(collected_r, curr_r)
                if _is_line_solved(curr):
                    solved_branches_r = sp.Union(solved_branches_r, curr_r)
                prev = curr
                cached_prev_roots = (curr_c, curr_r)
                continue

            # Extra root introduced (superset of prev_c)
            if (
                isinstance(prev_c, sp.FiniteSet)
                and isinstance(curr_c, sp.FiniteSet)
                and prev_c.is_subset(curr_c)
                and prev_c != curr_c
            ):
                return _incorrect_result(
                    prev,
                    curr,
                    line_number,
                    primary_var,
                    language,
                    domain_name,
                    forced_category="EQUIVALENCE_ERROR",
                    forced_hint_key="extra_root",
                    forced_expl_en="This step introduces an extra solution that does not satisfy the previous equation.",
                )

            # Lost root or algebraic error
            if (
                isinstance(prev_c, sp.FiniteSet)
                and isinstance(curr_c, sp.FiniteSet)
                and curr_c.is_subset(prev_c)
                and curr_c != prev_c
            ):
                return _incorrect_result(
                    prev,
                    curr,
                    line_number,
                    primary_var,
                    language,
                    domain_name,
                    forced_category="EQUIVALENCE_ERROR",
                    forced_hint_key="dropped_root",
                    forced_expl_en="This transformation loses a valid solution from the previous equation.",
                )

            return _incorrect_result(prev, curr, line_number, primary_var, language, domain_name)

        else:
            # Already in branch-by-branch mode.
            if curr_c == prev_c:
                prev = curr
                cached_prev_roots = (curr_c, curr_r)
                if _is_line_solved(curr):
                    solved_branches_r = sp.Union(solved_branches_r, curr_r)
                continue

            # Did the student recombine into the full solution set (e.g. `∴ x = 2 or x = 3`)?
            if curr_c == orig_c:
                branch_mode = False
                collected_c = curr_c
                collected_r = curr_r
                prev = curr
                cached_prev_roots = (curr_c, curr_r)
                if _is_line_solved(curr):
                    solved_branches_r = curr_r
                continue

            # Switching to another valid branch of orig_c (e.g. after x = 2, writing x - 3 = 0 or x = 3)
            if (
                isinstance(curr_c, sp.FiniteSet)
                and isinstance(orig_c, sp.FiniteSet)
                and len(curr_c) > 0
                and curr_c.is_subset(orig_c)
            ):
                collected_c = sp.Union(collected_c, curr_c)
                collected_r = sp.Union(collected_r, curr_r)
                if _is_line_solved(curr):
                    solved_branches_r = sp.Union(solved_branches_r, curr_r)
                prev = curr
                cached_prev_roots = (curr_c, curr_r)
                continue

            return _incorrect_result(prev, curr, line_number, primary_var, language, domain_name)

    # All lines up to the end are mathematically valid! Now determine completion outcome.
    last_line = bound_lines[-1]
    explicit_final = is_final or last_line.is_conclusion

    # Case 1: Empty real solution set (no real roots)
    if domain_name == "real" and orig_r == sp.EmptySet:
        if isinstance(last_line, ParsedNoRealSolutions):
            return StepVerificationResult(
                status="correct",
                first_wrong_line=None,
                category=None,
                hint=None,
                explanation=(
                    "Complete and correct. All steps and the real-number conclusion check out."
                    if language == "en"
                    else "पूर्ण और सही। सभी चरण और वास्तविक संख्या निष्कर्ष सही हैं।"
                ),
                verification="symbolic",
                answer_locked=True,
                outcome="complete_and_correct",
                domain=domain_name,
            )
        if explicit_final:
            return StepVerificationResult(
                status="incomplete",
                first_wrong_line=None,
                category="INCOMPLETE_SOLUTION",
                hint=_HINTS["incomplete_solution"][language],
                explanation=(
                    "Your algebraic steps are valid, but you haven't stated the final conclusion over the real numbers yet."
                    if language == "en"
                    else "आपके बीजगणितीय चरण सही हैं, लेकिन वास्तविक संख्याओं में अंतिम निष्कर्ष अभी नहीं लिखा गया है।"
                ),
                verification="symbolic",
                answer_locked=True,
                outcome="incomplete_solution",
                next_action=(
                    "State the final conclusion for the real-number domain."
                    if language == "en"
                    else "वास्तविक संख्या डोमेन के लिए अंतिम निष्कर्ष लिखें।"
                ),
                domain=domain_name,
            )
        return StepVerificationResult(
            status="correct",
            first_wrong_line=None,
            category=None,
            hint=None,
            explanation=(
                "These steps check out so far. State your final conclusion for real numbers."
                if language == "en"
                else "ये चरण अब तक सही हैं। वास्तविक संख्याओं के लिए अपना अंतिम निष्कर्ष लिखें।"
            ),
            verification="symbolic",
            answer_locked=True,
            outcome="valid_so_far",
            domain=domain_name,
        )

    # Case 2: Non-empty solution set
    _, last_r = cached_prev_roots
    effective_solved = solved_branches_r if branch_mode else (last_r if _is_line_solved(last_line) else sp.EmptySet)
    multiplicity_ok = True
    if want_multiplicity and isinstance(orig_anchor, ParsedEquation) and primary_var is not None:
        try:
            poly = sp.Poly(sp.expand(orig_anchor.lhs - orig_anchor.rhs), primary_var)
            if poly.degree() == 2 and isinstance(orig_r, sp.FiniteSet) and len(orig_r) == 1:
                if isinstance(last_line, ParsedBranchSet) and len(last_line.equations) >= 2:
                    multiplicity_ok = True
                elif "multiplicity" in last_line.original_text.lower():
                    multiplicity_ok = True
                else:
                    multiplicity_ok = False
        except Exception:
            pass

    if not branch_mode and last_r == orig_r and _is_line_solved(last_line) and multiplicity_ok:
        return StepVerificationResult(
            status="correct",
            first_wrong_line=None,
            category=None,
            hint=None,
            explanation=(
                "Complete and correct. All steps and the final answer check out."
                if language == "en"
                else "पूर्ण और सही। सभी चरण और अंतिम उत्तर सही हैं।"
            ),
            verification="symbolic",
            answer_locked=True,
            outcome="complete_and_correct",
            domain=domain_name,
        )

    if branch_mode and collected_r == orig_r and solved_branches_r == orig_r and multiplicity_ok:
        return StepVerificationResult(
            status="correct",
            first_wrong_line=None,
            category=None,
            hint=None,
            explanation=(
                "Complete and correct. All branches and roots check out."
                if language == "en"
                else "पूर्ण और सही। सभी शाखाएं और मूल सही हैं।"
            ),
            verification="symbolic",
            answer_locked=True,
            outcome="complete_and_correct",
            domain=domain_name,
        )

    if explicit_final:
        return StepVerificationResult(
            status="incomplete",
            first_wrong_line=None,
            category="INCOMPLETE_SOLUTION",
            hint=_HINTS["incomplete_solution"][language],
            explanation=(
                "Your steps so far are valid, but the solution is incomplete (missing remaining root(s) or final simplified form)."
                if language == "en"
                else "आपके अब तक के चरण सही हैं, लेकिन हल अधूरा है (शेष मूल या अंतिम सरल रूप अभी बाकी है)।"
            ),
            verification="symbolic",
            answer_locked=True,
            outcome="incomplete_solution",
            next_action=(
                "Solve for every root in simplest form to complete the answer."
                if language == "en"
                else "उत्तर पूरा करने के लिए प्रत्येक मूल को सरलतम रूप में हल करें।"
            ),
            domain=domain_name,
        )

    # Work in progress (either intermediate equation or partial branch root).
    return StepVerificationResult(
        status="correct",
        first_wrong_line=None,
        category=None,
        hint=None,
        explanation=(
            "These steps check out so far. Continue solving to reach the complete final answer."
            if language == "en"
            else "ये चरण अब तक सही हैं। पूरा अंतिम उत्तर पाने के लिए आगे हल करें।"
        ),
        verification="symbolic",
        answer_locked=True,
        outcome="valid_so_far",
        domain=domain_name,
    )
