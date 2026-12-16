"""Progressive bilingual (EN/HI) hint ladder and safe SymPy answer resolver."""

import sympy as sp

from backend.schemas.common import Language
from backend.services.math_parser import ParsedEquation, UnsupportedMathError, parse_math_line

HINT_LADDER_LENGTH = 3

# 3-rung progressive hint ladder per misconception category (never reveals final answer).
_PROGRESSIVE_HINTS: dict[str, dict[Language, tuple[str, str, str]]] = {
    "SIGN_ERROR": {
        "en": (
            "Check the sign (+ or -) of each term in this step.",
            "When moving a term across '=', reverse its sign instead of keeping the same sign.",
            "Write the inverse operation on both sides explicitly before simplifying.",
        ),
        "hi": (
            "इस चरण में प्रत्येक पद का चिह्न (+ या -) जांचें।",
            "'=' के दूसरी तरफ पद ले जाते समय उसका चिह्न उलट दें।",
            "सरल करने से पहले दोनों पक्षों पर विपरीत संक्रिया स्पष्ट रूप से लिखें।",
        ),
    },
    "SIGN_MOVE_ADD": {
        "en": (
            "What should you subtract from both sides?",
            "To cancel a '+constant' term on one side, subtract that same constant from both sides.",
            "Apply '- constant' to both the left-hand side and right-hand side, then simplify.",
        ),
        "hi": (
            "दोनों पक्षों से क्या घटाना चाहिए?",
            "एक तरफ के '+अचर' पद को हटाने के लिए दोनों पक्षों से वही अचर घटाएं।",
            "बाएं और दाएं दोनों पक्षों में '- अचर' लिखकर सरल करें।",
        ),
    },
    "SIGN_MOVE_SUB": {
        "en": (
            "What should you add to both sides?",
            "To cancel a '-constant' term on one side, add that same constant to both sides.",
            "Apply '+ constant' to both the left-hand side and right-hand side, then simplify.",
        ),
        "hi": (
            "दोनों पक्षों में क्या जोड़ना चाहिए?",
            "एक तरफ के '-अचर' पद को हटाने के लिए दोनों पक्षों में वही अचर जोड़ें।",
            "बाएं और दाएं दोनों पक्षों में '+ अचर' लिखकर सरल करें।",
        ),
    },
    "OPERATION_ERROR": {
        "en": (
            "Check whether you should divide or multiply both sides.",
            "If the variable is multiplied by a coefficient, divide both sides by that coefficient.",
            "Divide the left-hand side and right-hand side by the exact same non-zero number.",
        ),
        "hi": (
            "जांचें कि दोनों पक्षों को भाग देना है या गुणा करना है।",
            "यदि चर किसी गुणांक से गुणा है, तो दोनों पक्षों को उसी गुणांक से भाग दें।",
            "बाएं और दाएं दोनों पक्षों को एक ही अशून्य संख्या से भाग दें।",
        ),
    },
    "FACTORING_ERROR": {
        "en": (
            "Multiply your factors back out to see if they match the previous line.",
            "Check that the two numbers in your factors add to the middle coefficient and multiply to the constant term.",
            "Expand (x + p)(x + q) = x^2 + (p + q)x + pq and compare each coefficient with your quadratic.",
        ),
        "hi": (
            "अपने गुणनखंडों को गुणा करके देखें कि क्या वे पिछले चरण से मेल खाते हैं।",
            "जांचें कि दोनों संख्याओं का योग मध्य गुणांक के बराबर और गुणनफल अचर पद के बराबर है।",
            "(x + p)(x + q) = x^2 + (p + q)x + pq का विस्तार करके प्रत्येक गुणांक की तुलना करें।",
        ),
    },
    "EQUIVALENCE_ERROR": {
        "en": (
            "Did you leave out another valid factor or root?",
            "When a product of two factors equals zero, set each factor equal to zero separately.",
            "Keep every branch from (factor 1)(factor 2) = 0 so no solution is lost.",
        ),
        "hi": (
            "क्या आपने कोई अन्य मान्य गुणनखंड या मूल छोड़ दिया है?",
            "जब दो गुणनखंडों का गुणनफल शून्य हो, तो प्रत्येक गुणनखंड को अलग-अलग शून्य के बराबर रखें।",
            "(गुणनखंड 1)(गुणनखंड 2) = 0 की सभी शाखाएं बनाए रखें ताकि कोई हल न छूटे।",
        ),
    },
    "ARITHMETIC_ERROR": {
        "en": (
            "Double-check your calculation on both sides.",
            "Recompute the arithmetic operation on the right-hand side step by step.",
            "Verify each addition, subtraction, multiplication, or division before moving to the next line.",
        ),
        "hi": (
            "दोनों पक्षों की गणना दोबारा जांचें।",
            "दाएं पक्ष की अंकगणितीय संक्रिया को चरण-दर-चरण फिर से गिनें।",
            "अगली पंक्ति पर जाने से पहले प्रत्येक जोड़, घटाव, गुणा या भाग की पुष्टि करें।",
        ),
    },
}


def get_progressive_hint(
    category: str | None,
    hint_level: int,
    language: Language,
    *,
    hint_key: str | None = None,
) -> str | None:
    """Return the progressive hint at the given 1-indexed rung for category and language."""
    if category is None:
        return None
    lookup_key = hint_key if hint_key in _PROGRESSIVE_HINTS else category
    ladder = _PROGRESSIVE_HINTS.get(lookup_key) or _PROGRESSIVE_HINTS["ARITHMETIC_ERROR"]
    rungs = ladder[language]
    idx = min(max(hint_level, 1), len(rungs)) - 1
    return rungs[idx]


def solve_confirmed_final_answer(
    equations: list[str],
    lines: list[str],
) -> str | None:
    """Compute final answer from confirmed equation ONLY after unlock eligibility passes."""
    candidates = list(equations) + list(lines)
    for raw in candidates:
        try:
            parsed = parse_math_line(raw)
        except UnsupportedMathError:
            continue
        if isinstance(parsed, ParsedEquation) and len(parsed.variables) == 1:
            var = next(iter(parsed.variables))
            sol = sp.solveset(sp.expand(parsed.lhs - parsed.rhs), var, sp.S.Reals)
            if isinstance(sol, sp.FiniteSet) and len(sol) > 0:
                formatted = ", ".join(str(val) for val in sorted(sol, key=lambda s: float(s)))
                return f"{var} = {formatted}"
    return None
