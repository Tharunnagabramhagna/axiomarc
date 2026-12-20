"""Validated Mathematical Step Animator engine (Feature 35) with answer-lock protection."""

from __future__ import annotations

import sympy as sp

from backend.schemas.learning_dna import (
    MathMotionFrame,
    MathMotionRequest,
    MathMotionResponse,
)
from backend.services.math_parser import (
    ParsedBranchSet,
    ParsedEquation,
    UnsupportedMathError,
    parse_math_line,
)
from backend.services.math_verifier import verify_steps

_ILLUSTRATIVE_LINEAR: tuple[tuple[str, str, str, str], ...] = (
    (
        "3x + 2 = 14",
        "Start equation",
        "Begin with the balanced illustrative equation (different from any active locked problem).",
        "मूल उदाहरण समीकरण से शुरुआत करें।",
    ),
    (
        "3x + 2 - 2 = 14 - 2",
        "Subtract 2 from both sides",
        "Subtracting the same value from both sides preserves equality and isolates the 3x term.",
        "दोनों पक्षों से 2 घटाने से समीकरण संतुलित रहता है और 3x अलग हो जाता है।",
    ),
    (
        "3x = 12",
        "Combine like terms",
        "Simplify both sides: 2 - 2 = 0 on the left and 14 - 2 = 12 on the right.",
        "दोनों पक्षों को सरल करें: बाईं ओर 2 - 2 = 0 और दाईं ओर 14 - 2 = 12।",
    ),
    (
        "x = 12/3",
        "Divide both sides by 3",
        "Divide by the non-zero coefficient 3 to isolate x.",
        "x को अकेला करने के लिए दोनों पक्षों को अशून्य गुणांक 3 से भाग दें।",
    ),
    (
        "x = 4",
        "Simplify result",
        "Verify by substituting back: 3(4) + 2 = 14.",
        "मान रखकर जाँच करें: 3(4) + 2 = 14।",
    ),
)

_ILLUSTRATIVE_QUADRATIC: tuple[tuple[str, str, str, str], ...] = (
    (
        "x² - 4x + 3 = 0",
        "Standard quadratic form",
        "Illustrative quadratic equation in ax² + bx + c = 0 form.",
        "मानक ax² + bx + c = 0 रूप में उदाहरण द्विघात समीकरण।",
    ),
    (
        "(x - 1)(x - 3) = 0",
        "Factorize quadratic",
        "Find two numbers adding to -4 and multiplying to +3: -1 and -3.",
        "दो ऐसी संख्याएँ चुनें जिनका योग -4 और गुणनफल +3 हो: -1 और -3।",
    ),
    (
        "x - 1 = 0 or x - 3 = 0",
        "Apply zero-product rule",
        "If a product equals zero, at least one factor equals zero — keep both branches.",
        "यदि गुणनफल शून्य है, तो कम से कम एक गुणनखंड शून्य होगा — दोनों शाखाएँ रखें।",
    ),
    (
        "x = 1 or x = 3",
        "Solve both branches",
        "Both roots satisfy the original quadratic equation.",
        "दोनों मूल मूल द्विघात समीकरण को संतुष्ट करते हैं।",
    ),
)


def _describe_transition(prev_raw: str, curr_raw: str, language: str) -> tuple[str, str]:
    """Identify supported algebraic transition type safely via SymPy AST inspection."""
    is_hi = language == "hi"
    try:
        p_prev = parse_math_line(prev_raw, line_number=1)
        p_curr = parse_math_line(curr_raw, line_number=2)
    except UnsupportedMathError:
        return (
            ("असमर्थित चरण", "यह चरण समर्थित पार्सर सीमा से बाहर है।")
            if is_hi
            else ("Unverified syntax", "Outside the supported transformation parser.")
        )

    if isinstance(p_curr, ParsedBranchSet):
        return (
            ("दोनों शाखाएँ हल करें", "समीकरण की सभी मान्य शाखाओं को बनाए रखते हुए हल किया गया।")
            if is_hi
            else ("Branch split / roots", "Preserves all valid branches of the equation.")
        )

    if isinstance(p_prev, ParsedEquation) and isinstance(p_curr, ParsedEquation):
        if "(" in curr_raw and ")" in curr_raw and "(" not in prev_raw and "0" in curr_raw:
            return (
                ("गुणनखंड विधि", "समीकरण को समतुल्य गुणनखंड रूप में लिखा गया।")
                if is_hi
                else ("Factorization", "Rewrites the expression into equivalent factors.")
            )
        if "(" in prev_raw and "(" not in curr_raw:
            return (
                ("कोष्ठक विस्तार", "वितरण नियम लगाकर व्यंजक को सरल किया गया।")
                if is_hi
                else ("Expansion", "Distributes factors and removes parentheses safely.")
            )
        try:
            diff_l = sp.simplify(p_curr.lhs - p_prev.lhs)
            diff_r = sp.simplify(p_curr.rhs - p_prev.rhs)
            if diff_l == diff_r and diff_l != 0:
                if diff_l.is_number and float(diff_l) < 0:
                    val = abs(diff_l)
                    return (
                        (f"दोनों पक्षों से {val} घटाएँ", f"समतुल्यता बनाए रखने के लिए दोनों पक्षों से {val} घटाया गया।")
                        if is_hi
                        else (f"Subtract {val} from both sides", f"Subtracting {val} from both sides preserves equality.")
                    )
                if diff_l.is_number and float(diff_l) > 0:
                    val = diff_l
                    return (
                        (f"दोनों पक्षों में {val} जोड़ें", f"समतुल्यता बनाए रखने के लिए दोनों पक्षों में {val} जोड़ा गया।")
                        if is_hi
                        else (f"Add {val} to both sides", f"Adding {val} to both sides preserves equality.")
                    )
            if p_prev.lhs != 0 and p_prev.rhs != 0:
                rat_l = sp.simplify(p_curr.lhs / p_prev.lhs)
                rat_r = sp.simplify(p_curr.rhs / p_prev.rhs)
                if rat_l == rat_r and rat_l.is_number and rat_l != 1 and rat_l != 0:
                    if rat_l.is_Rational and rat_l.p == 1:
                        denom = rat_l.q
                        return (
                            (f"दोनों पक्षों को {denom} से भाग दें", f"अशून्य संख्या {denom} से भाग देने से समीकरण समतुल्य रहता है।")
                            if is_hi
                            else (f"Divide both sides by {denom}", f"Dividing by the non-zero constant {denom} preserves equality.")
                        )
                    return (
                        (f"दोनों पक्षों को {rat_l} से गुणा करें", f"अशून्य संख्या {rat_l} से गुणा करने से समीकरण समतुल्य रहता है।")
                        if is_hi
                        else (f"Multiply both sides by {rat_l}", f"Multiplying both sides by non-zero {rat_l} preserves equality.")
                    )
        except Exception:
            pass

    return (
        ("समतुल्य सरलीकरण", "समान पदों को जोड़कर या सरल करके समतुल्य समीकरण लिखा गया।")
        if is_hi
        else ("Combine like terms / simplify", "Equivalent algebraic simplification preserving the solution set.")
    )


def build_math_motion(
    payload: MathMotionRequest,
    *,
    is_answer_locked: bool = True,
) -> MathMotionResponse:
    """Build a strictly verified step-by-step animation sequence.

    Before answer reveal, Math Motion ONLY animates the user's submitted working
    (stopping at the first error) or an unrelated illustrative preset. It NEVER
    generates remaining solution steps for a locked problem.
    """
    is_hi = payload.language == "hi"
    clean_problem = payload.problemText.strip()
    clean_steps = [s.strip() for s in payload.steps if s.strip()]

    # Illustrative preset mode (safe even while another problem is locked)
    if payload.useIllustrativePreset or (not clean_steps and is_answer_locked):
        is_quad = any(tok in clean_problem.lower() for tok in ("²", "^2", "**2", "quadratic"))
        preset = _ILLUSTRATIVE_QUADRATIC if is_quad else _ILLUSTRATIVE_LINEAR
        frames = [
            MathMotionFrame(
                stepNumber=idx,
                expression=expr,
                operationLabel=op_lbl,
                explanation=exp_hi if is_hi else exp_en,
                status="anchor" if idx == 1 else "verified",
            )
            for idx, (expr, op_lbl, exp_en, exp_hi) in enumerate(preset, start=1)
        ]
        return MathMotionResponse(
            problemText=preset[0][0],
            answerLocked=is_answer_locked,
            isIllustrative=True,
            verificationState="sympy_verified",
            frames=frames,
            notice=(
                "यह एक सुरक्षित उदाहरण एनीमेशन है (आपकी सक्रिय लॉक समस्या का हल नहीं)।"
                if is_hi
                else "Illustrative example animation (separate from any active locked problem)."
            ),
        )

    # Validate the user's submitted working line-by-line via SymPy
    if not clean_steps:
        return MathMotionResponse(
            problemText=clean_problem,
            answerLocked=is_answer_locked,
            isIllustrative=False,
            verificationState="needs_clarification",
            frames=[
                MathMotionFrame(
                    stepNumber=1,
                    expression=clean_problem,
                    operationLabel="शुरुआती समीकरण" if is_hi else "Starting equation",
                    explanation=(
                        "एनीमेशन देखने के लिए अपने चरण लिखें या उदाहरण प्रीसेट चुनें।"
                        if is_hi
                        else "Enter your working steps above to animate & verify them, or load a safe illustrative example."
                    ),
                    status="anchor",
                )
            ],
            notice=(
                "उत्तर लॉक होने के कारण शेष हल अपने आप नहीं दिखाया जाएगा।"
                if (is_hi and is_answer_locked)
                else (
                    "Complete solution generation is locked until you solve or unlock the problem."
                    if is_answer_locked
                    else None
                )
            ),
        )

    ver = verify_steps(
        clean_steps,
        language="hi" if is_hi else "en",
        problem_text=clean_problem,
        problem_equations=[clean_problem] if "=" in clean_problem else [],
        is_final=False,
    )

    frames: list[MathMotionFrame] = [
        MathMotionFrame(
            stepNumber=0,
            expression=clean_problem,
            operationLabel="शुरुआती समीकरण" if is_hi else "Starting equation",
            explanation=(
                "दिया गया मूल समीकरण जिससे सभी चरणों की समतुल्यता जाँची जाती है।"
                if is_hi
                else "Original equation used as the equivalence anchor for every step."
            ),
            status="anchor",
        )
    ]

    prev_expr = clean_problem
    for idx, step_text in enumerate(clean_steps, start=1):
        if ver.status == "unverified":
            frames.append(
                MathMotionFrame(
                    stepNumber=idx,
                    expression=step_text,
                    operationLabel="असत्यापित" if is_hi else "Unverified",
                    explanation=ver.explanation or (
                        "यह चरण सत्यापित नहीं किया जा सका।" if is_hi else "Could not be symbolically verified."
                    ),
                    status="unverified",
                )
            )
        elif ver.status == "incorrect" and ver.first_wrong_line is not None:
            if idx < ver.first_wrong_line:
                op_lbl, op_exp = _describe_transition(prev_expr, step_text, payload.language)
                frames.append(
                    MathMotionFrame(
                        stepNumber=idx,
                        expression=step_text,
                        operationLabel=op_lbl,
                        explanation=op_exp,
                        status="verified",
                    )
                )
            elif idx == ver.first_wrong_line:
                frames.append(
                    MathMotionFrame(
                        stepNumber=idx,
                        expression=step_text,
                        operationLabel="गलत रूपांतरण" if is_hi else "Invalid transformation",
                        explanation=ver.explanation or (
                            "यह चरण पिछले समीकरण के समतुल्य नहीं है।" if is_hi else "This step is not equivalent to the previous line."
                        ),
                        status="incorrect",
                        highlightHint=ver.hint,
                    )
                )
            else:
                frames.append(
                    MathMotionFrame(
                        stepNumber=idx,
                        expression=step_text,
                        operationLabel="रोका गया" if is_hi else "Depends on earlier error",
                        explanation=(
                            f"पंक्ति {ver.first_wrong_line} ठीक होने तक इस चरण को मान्य नहीं माना जा सकता।"
                            if is_hi
                            else f"Cannot verify until line {ver.first_wrong_line} is corrected."
                        ),
                        status="stopped_locked",
                    )
                )
        else:
            op_lbl, op_exp = _describe_transition(prev_expr, step_text, payload.language)
            frames.append(
                MathMotionFrame(
                    stepNumber=idx,
                    expression=step_text,
                    operationLabel=op_lbl,
                    explanation=op_exp,
                    status="verified",
                )
            )
        prev_expr = step_text

    state = (
        "incorrect_step"
        if ver.status == "incorrect"
        else ("verification_unavailable" if ver.status == "unverified" else "sympy_verified")
    )
    notice = None
    if ver.status == "incorrect":
        notice = (
            "गलत चरण को वैध रूप से एनीमेट नहीं किया गया है; पहले उस पंक्ति को सुधारें।"
            if is_hi
            else "Invalid steps are flagged clearly and never animated as valid mathematical operations."
        )
    elif is_answer_locked and ver.outcome != "complete_and_correct":
        notice = (
            "अंतिम उत्तर लॉक है — केवल आपके दर्ज किए गए चरण दिखाए गए हैं।"
            if is_hi
            else "Answer is locked — only your submitted working steps are animated here."
        )

    return MathMotionResponse(
        problemText=clean_problem,
        answerLocked=is_answer_locked,
        isIllustrative=False,
        verificationState=state,  # type: ignore[arg-type]
        frames=frames,
        notice=notice,
    )
