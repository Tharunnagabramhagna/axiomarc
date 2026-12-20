"""Versioned Knowledge Atlas taxonomy (Feature 08), concept mapping, and deterministic mastery engine."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re
from typing import Literal

TAXONOMY_VERSION = "v1.0"

DifficultyLevel = Literal["foundational", "standard", "challenge"]
MasteryState = Literal[
    "not_assessed",
    "learning",
    "developing",
    "proficient",
    "strong_evidence",
]


@dataclass(frozen=True)
class ConceptNode:
    id: str
    topic_id: str
    title_en: str
    title_hi: str
    summary_en: str
    summary_hi: str
    prerequisites: tuple[str, ...]
    verifier_supported: bool
    difficulty: DifficultyLevel
    common_mistakes: tuple[str, ...]
    sample_prompt: str
    sample_expected_steps: tuple[str, ...]


CONCEPT_NODES: tuple[ConceptNode, ...] = (
    ConceptNode(
        id="arithmetic_operations",
        topic_id="foundations",
        title_en="Basic arithmetic & simplification",
        title_hi="मूल अंकगणित और सरलीकरण",
        summary_en="Evaluating integer, decimal, and fractional sums, differences, products, and quotients accurately.",
        summary_hi="पूर्णांक, दशमलव और भिन्नों का सही जोड़, घटाव, गुणा और भाग करना।",
        prerequisites=(),
        verifier_supported=True,
        difficulty="foundational",
        common_mistakes=("ARITHMETIC_ERROR",),
        sample_prompt="x = 18/3 + 2",
        sample_expected_steps=("x = 6 + 2", "x = 8"),
    ),
    ConceptNode(
        id="signed_numbers",
        topic_id="foundations",
        title_en="Signed numbers & transposition",
        title_hi="चिह्नित संख्याएँ और पक्षांतरण",
        summary_en="Tracking positive and negative signs accurately when moving terms across '='.",
        summary_hi="'=' के दूसरी तरफ पद ले जाते समय धनात्मक और ऋणात्मक चिह्नों का सही ध्यान रखना।",
        prerequisites=("arithmetic_operations",),
        verifier_supported=True,
        difficulty="foundational",
        common_mistakes=("SIGN_ERROR",),
        sample_prompt="x + 7 = 3",
        sample_expected_steps=("x = 3 - 7", "x = -4"),
    ),
    ConceptNode(
        id="fractions_and_ratios",
        topic_id="foundations",
        title_en="Fractions & exact division",
        title_hi="भिन्न और सटीक भाग",
        summary_en="Working with rational coefficients, fractions, and non-zero division.",
        summary_hi="परिमेय गुणांकों, भिन्नों और अशून्य भाग के साथ सही गणना करना।",
        prerequisites=("arithmetic_operations",),
        verifier_supported=True,
        difficulty="standard",
        common_mistakes=("OPERATION_ERROR", "ARITHMETIC_ERROR"),
        sample_prompt="3x = 9/2",
        sample_expected_steps=("x = 9/6", "x = 3/2"),
    ),
    ConceptNode(
        id="algebraic_expressions",
        topic_id="algebra",
        title_en="Algebraic expressions & equivalence",
        title_hi="बीजगणितीय व्यंजक और समतुल्यता",
        summary_en="Combining like terms, applying distributive expansion, and preserving equivalent equations.",
        summary_hi="समान पदों को जोड़ना, वितरण नियम लगाना और समतुल्य समीकरण बनाए रखना।",
        prerequisites=("signed_numbers",),
        verifier_supported=True,
        difficulty="standard",
        common_mistakes=("ALGEBRAIC_TRANSFORMATION", "EQUIVALENCE_ERROR"),
        sample_prompt="2(x + 3) = 14",
        sample_expected_steps=("2x + 6 = 14", "2x = 8", "x = 4"),
    ),
    ConceptNode(
        id="linear_equations",
        topic_id="linear",
        title_en="One-variable linear equations",
        title_hi="एक चर वाले रैखिक समीकरण",
        summary_en="Isolating the variable using balanced inverse operations on both sides.",
        summary_hi="दोनों पक्षों पर संतुलित विपरीत संक्रियाओं से चर का मान निकालना।",
        prerequisites=("signed_numbers", "algebraic_expressions"),
        verifier_supported=True,
        difficulty="foundational",
        common_mistakes=("SIGN_ERROR", "OPERATION_ERROR", "ARITHMETIC_ERROR"),
        sample_prompt="2x + 3 = 11",
        sample_expected_steps=("2x = 11 - 3", "2x = 8", "x = 4"),
    ),
    ConceptNode(
        id="linear_coefficient_division",
        topic_id="linear",
        title_en="Isolating with multi-step coefficients",
        title_hi="बहु-चरणीय गुणांक पृथक्करण",
        summary_en="Solving linear equations with variables on both sides or fractional/negative coefficients.",
        summary_hi="दोनों पक्षों में चर या ऋणात्मक/भिन्न गुणांकों वाले रैखिक समीकरण हल करना।",
        prerequisites=("linear_equations", "fractions_and_ratios"),
        verifier_supported=True,
        difficulty="standard",
        common_mistakes=("SIGN_ERROR", "OPERATION_ERROR"),
        sample_prompt="5x - 4 = 2x + 11",
        sample_expected_steps=("3x = 15", "x = 5"),
    ),
    ConceptNode(
        id="quadratic_standard_form",
        topic_id="quadratic",
        title_en="Quadratic standard form",
        title_hi="द्विघात समीकरण का मानक रूप",
        summary_en="Rearranging degree-2 equations into ax² + bx + c = 0 before choosing a solution path.",
        summary_hi="हल चुनने से पहले समीकरण को ax² + bx + c = 0 रूप में व्यवस्थित करना।",
        prerequisites=("linear_equations",),
        verifier_supported=True,
        difficulty="standard",
        common_mistakes=("SIGN_ERROR", "ALGEBRAIC_TRANSFORMATION"),
        sample_prompt="x^2 = 5x - 6",
        sample_expected_steps=("x^2 - 5x + 6 = 0", "(x - 2)(x - 3) = 0", "x = 2 or x = 3"),
    ),
    ConceptNode(
        id="quadratic_factoring",
        topic_id="quadratic",
        title_en="Factoring & zero-product rule",
        title_hi="गुणनखंड और शून्य-गुणनफल नियम",
        summary_en="Factoring quadratics and keeping every branch from (x - p)(x - q) = 0.",
        summary_hi="द्विघात के गुणनखंड बनाकर सभी मूल शाखाओं को सुरक्षित रखना।",
        prerequisites=("quadratic_standard_form",),
        verifier_supported=True,
        difficulty="standard",
        common_mistakes=("FACTORING_ERROR", "EQUIVALENCE_ERROR", "INCOMPLETE_SOLUTION"),
        sample_prompt="x^2 - 5x + 6 = 0",
        sample_expected_steps=("(x - 2)(x - 3) = 0", "x = 2 or x = 3"),
    ),
    ConceptNode(
        id="completing_the_square",
        topic_id="quadratic",
        title_en="Completing the square",
        title_hi="पूर्ण वर्ग विधि",
        summary_en="Rewriting x² + bx + c = 0 as (x + p)² = q and taking both ± square roots.",
        summary_hi="x² + bx + c = 0 को (x + p)² = q रूप में लिखकर दोनों ± वर्गमूल लेना।",
        prerequisites=("quadratic_standard_form", "fractions_and_ratios"),
        verifier_supported=True,
        difficulty="challenge",
        common_mistakes=("SIGN_ERROR", "EQUIVALENCE_ERROR", "INCOMPLETE_SOLUTION"),
        sample_prompt="x^2 + 6x + 5 = 0",
        sample_expected_steps=("(x + 3)^2 = 4", "x + 3 = ±2", "x = -1 or x = -5"),
    ),
    ConceptNode(
        id="quadratic_formula",
        topic_id="quadratic",
        title_en="Quadratic formula & discriminant",
        title_hi="द्विघात सूत्र और विविक्तकर",
        summary_en="Applying x = (-b ± √(b² - 4ac)) / (2a) accurately and retaining both ± branches.",
        summary_hi="x = (-b ± √(b² - 4ac)) / (2a) का सही उपयोग और दोनों ± शाखाएँ बनाए रखना।",
        prerequisites=("quadratic_standard_form", "completing_the_square"),
        verifier_supported=True,
        difficulty="challenge",
        common_mistakes=("SIGN_ERROR", "OPERATION_ERROR", "INCOMPLETE_SOLUTION"),
        sample_prompt="x^2 - 4x + 4 = 0",
        sample_expected_steps=("(x - 2)^2 = 0", "x = 2"),
    ),
    ConceptNode(
        id="domain_and_roots",
        topic_id="quadratic",
        title_en="Root sets, repeated & no-real roots",
        title_hi="मूल समुच्चय, समान और अवास्तविक मूल",
        summary_en="Recognizing distinct root sets, repeated roots, no-real-root cases, and avoiding lost or extra roots.",
        summary_hi="भिन्न मूल, समान मूल, अवास्तविक मूल और छूटे/अतिरिक्त मूलों से बचाव।",
        prerequisites=("quadratic_factoring", "quadratic_formula"),
        verifier_supported=True,
        difficulty="challenge",
        common_mistakes=("EQUIVALENCE_ERROR", "INCOMPLETE_SOLUTION"),
        sample_prompt="x^2 + 1 = 0",
        sample_expected_steps=("x^2 = -1", "no real solutions"),
    ),
)

CONCEPT_MAP: dict[str, ConceptNode] = {c.id: c for c in CONCEPT_NODES}

TOPIC_LABELS: dict[str, dict[str, str]] = {
    "foundations": {"en": "Foundations", "hi": "मूलभूत आधार"},
    "algebra": {"en": "Algebraic Expressions", "hi": "बीजगणितीय व्यंजक"},
    "linear": {"en": "Linear Equations", "hi": "रैखिक समीकरण"},
    "quadratic": {"en": "Quadratic Equations", "hi": "द्विघात समीकरण"},
}


def problem_signature(problem_text: str) -> str:
    """Return stable SHA-256 prefix for normalized problem deduplication."""
    cleaned = re.sub(r"\s+", "", (problem_text or "").lower())
    cleaned = cleaned.replace("²", "^2").replace("³", "^3").replace("−", "-")
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()[:24]


def classify_problem_to_concept(
    problem_text: str,
    *,
    lines: list[str] | None = None,
    mistake_category: str | None = None,
) -> tuple[str, str, DifficultyLevel]:
    """Map problem text and working deterministically to (topic_id, concept_id, difficulty)."""
    joined = f"{problem_text} {' '.join(lines or [])}".lower()
    joined_norm = joined.replace("²", "^2").replace("**2", "^2")

    is_quadratic = bool(re.search(r"[a-z]\s*\^\s*2|quadratic|discriminant|विविक्तकर", joined_norm))
    if is_quadratic:
        if "±" in joined_norm or "sqrt" in joined_norm or "√" in joined_norm or "formula" in joined_norm:
            return "quadratic", "quadratic_formula", "challenge"
        if "no real" in joined_norm or "discriminant" in joined_norm:
            return "quadratic", "domain_and_roots", "challenge"
        if re.search(r"\([a-z]\s*[+\-−]\s*\d+\)\s*\^\s*2\s*=", joined_norm):
            return "quadratic", "completing_the_square", "challenge"
        if re.search(r"\)\s*\(", joined_norm):
            return "quadratic", "quadratic_factoring", "standard"
        if not re.search(r"=\s*0\b", (problem_text or "").strip()):
            return "quadratic", "quadratic_standard_form", "standard"
        return "quadratic", "quadratic_factoring", "standard"

    if mistake_category == "SIGN_ERROR":
        return "linear", "signed_numbers", "foundational"
    if mistake_category == "ARITHMETIC_ERROR":
        return "foundations", "arithmetic_operations", "foundational"

    if "=" in (problem_text or ""):
        lhs_rhs = (problem_text or "").split("=", 1)
        if len(lhs_rhs) == 2 and "(" in (problem_text or ""):
            return "algebra", "algebraic_expressions", "standard"
        if len(lhs_rhs) == 2 and re.search(r"[a-z]", lhs_rhs[0], re.I) and re.search(r"[a-z]", lhs_rhs[1], re.I):
            return "linear", "linear_coefficient_division", "standard"
        if "/" in (problem_text or ""):
            return "foundations", "fractions_and_ratios", "standard"
        return "linear", "linear_equations", "foundational"

    if "/" in joined_norm:
        return "foundations", "fractions_and_ratios", "standard"
    return "foundations", "arithmetic_operations", "foundational"


def compute_mastery_state(
    *,
    evidence_count: int,
    distinct_problems: int,
    correct_count: int,
    hint_assisted_count: int,
    recent_streak: int,
    recurring_mistakes: int,
    last_difficulty: str,
) -> tuple[MasteryState, float | None]:
    """Compute documented, deterministic mastery state and optional [0.0, 1.0] score.

    Returns mastery_score=None whenever verified evidence is insufficient (< 2 verified events)
    to prevent fabricated cold-start scores.
    """
    if evidence_count <= 0:
        return "not_assessed", None
    if evidence_count < 2:
        return "learning", None

    accuracy_ratio = max(0.0, min(1.0, correct_count / evidence_count))
    diversity_factor = min(1.0, max(0, distinct_problems) / 3.0)
    independence_factor = max(
        0.55, 1.0 - 0.35 * (max(0, hint_assisted_count) / evidence_count)
    )
    diff_mult = {
        "foundational": 0.90,
        "standard": 1.00,
        "challenge": 1.06,
    }.get(last_difficulty, 1.00)
    streak_bonus = min(0.08, max(0, recent_streak) * 0.02)
    mistake_penalty = min(0.18, max(0, recurring_mistakes) * 0.04)

    raw = (
        (0.65 * accuracy_ratio + 0.25 * diversity_factor + 0.10 * independence_factor)
        * diff_mult
        + streak_bonus
        - mistake_penalty
    )
    score = round(max(0.0, min(1.0, raw)), 3)

    # Cap score & label when fewer than 3 distinct problems exist so 2 quick solves never look like broad mastery.
    if distinct_problems < 3:
        score = min(score, 0.78)
        if score < 0.45:
            return "learning", score
        return "developing", score

    if score < 0.45:
        return "learning", score
    if score < 0.70:
        return "developing", score
    if (
        score >= 0.88
        and distinct_problems >= 4
        and evidence_count >= 5
        and (hint_assisted_count / evidence_count) <= 0.4
        and recurring_mistakes == 0
    ):
        return "strong_evidence", score
    return "proficient", score
