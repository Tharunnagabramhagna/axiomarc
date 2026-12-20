"""Validated AI Teaching Modes (Feature 06) shared across a single Gemini/Tutor pipeline.

Modes shape explanation style, depth, and scaffolding ONLY.
They never alter SymPy mathematical truth, grant elevated role permissions,
or bypass PS-4 answer locking.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

TeachingModeId = Literal[
    "beginner",
    "socratic",
    "exam_prep",
    "revision",
    "deep_learning",
    "challenge",
    "teacher",
]

VALID_TEACHING_MODES: tuple[TeachingModeId, ...] = (
    "beginner",
    "socratic",
    "exam_prep",
    "revision",
    "deep_learning",
    "challenge",
    "teacher",
)


@dataclass(frozen=True)
class TeachingModeSpec:
    id: TeachingModeId
    label_en: str
    label_hi: str
    description_en: str
    description_hi: str
    prompt_instruction: str
    fallback_prefix_en: str
    fallback_prefix_hi: str


TEACHING_MODE_SPECS: dict[TeachingModeId, TeachingModeSpec] = {
    "beginner": TeachingModeSpec(
        id="beginner",
        label_en="Beginner",
        label_hi="प्रारंभिक",
        description_en="Simple explanations, familiar examples, and gradual progression.",
        description_hi="सरल व्याख्या, परिचित उदाहरण और क्रमिक प्रगति।",
        prompt_instruction=(
            "Use plain, welcoming language suited for a first-time learner. Break ideas "
            "into small numbered steps with everyday analogies. Avoid jargon unless briefly defined."
        ),
        fallback_prefix_en="Step-by-step (Beginner Mode): ",
        fallback_prefix_hi="आसान शब्दों में (प्रारंभिक मोड): ",
    ),
    "socratic": TeachingModeSpec(
        id="socratic",
        label_en="Socratic",
        label_hi="सुकराती",
        description_en="Guiding questions that encourage independent reasoning.",
        description_hi="स्वतंत्र सोच को बढ़ावा देने वाले मार्गदर्शक प्रश्न।",
        prompt_instruction=(
            "Guide the learner primarily with short, targeted questions instead of handing "
            "out complete steps. Help them discover the next transformation on their own."
        ),
        fallback_prefix_en="Think about this (Socratic Mode): ",
        fallback_prefix_hi="इस पर विचार करें (सुकराती मोड): ",
    ),
    "exam_prep": TeachingModeSpec(
        id="exam_prep",
        label_en="Exam Prep",
        label_hi="परीक्षा तैयारी",
        description_en="Exam-oriented explanations, efficient methods, and common pitfalls.",
        description_hi="परीक्षा-केंद्रित व्याख्या, तेज़ विधियाँ और आम गलतियाँ।",
        prompt_instruction=(
            "Focus on clean, exam-ready structure, time-saving legal algebraic shortcuts, "
            "and marking-scheme pitfalls (signs, units, both roots, domain checks)."
        ),
        fallback_prefix_en="Exam focus (Exam Prep Mode): ",
        fallback_prefix_hi="परीक्षा दृष्टि से (परीक्षा तैयारी मोड): ",
    ),
    "revision": TeachingModeSpec(
        id="revision",
        label_en="Revision",
        label_hi="दोहराव",
        description_en="Concise bullet summaries and key formulas.",
        description_hi="संक्षिप्त बिंदुवार सारांश और मुख्य सूत्र।",
        prompt_instruction=(
            "Keep responses crisp and scannable using compact bullet points highlighting "
            "the core rule, formula, and one quick self-check question."
        ),
        fallback_prefix_en="Quick recap (Revision Mode): ",
        fallback_prefix_hi="त्वरित दोहराव (दोहराव मोड): ",
    ),
    "deep_learning": TeachingModeSpec(
        id="deep_learning",
        label_en="Deep Learning",
        label_hi="गहन अध्ययन",
        description_en="Detailed conceptual reasoning and mathematical justification.",
        description_hi="विस्तृत अवधारणात्मक तर्क और गणितीय औचित्य।",
        prompt_instruction=(
            "Explain the underlying why, algebraic equivalence guarantees, edge cases "
            "(zero divisors, discriminant regimes, domain restrictions), and conceptual connections."
        ),
        fallback_prefix_en="Deep insight (Deep Learning Mode): ",
        fallback_prefix_hi="गहन समझ (गहन अध्ययन मोड): ",
    ),
    "challenge": TeachingModeSpec(
        id="challenge",
        label_en="Challenge",
        label_hi="चुनौती",
        description_en="Rigor-focused prompts and higher-depth follow-ups matched to ability.",
        description_hi="क्षमता के अनुरूप उच्च-स्तरीय प्रश्न और गहन चिंतन।",
        prompt_instruction=(
            "Challenge the learner with subtle edge cases, generalization prompts, and "
            "alternative-method comparisons without compromising mathematical accuracy."
        ),
        fallback_prefix_en="Stretch question (Challenge Mode): ",
        fallback_prefix_hi="उच्च स्तरीय चिंतन (चुनौती मोड): ",
    ),
    "teacher": TeachingModeSpec(
        id="teacher",
        label_en="Teacher",
        label_hi="शिक्षक शैली",
        description_en="Pedagogical framing, alternative examples, and common misconceptions. Does not grant teacher permissions.",
        description_hi="शिक्षण दृष्टिकोण, वैकल्पिक उदाहरण और आम भ्रांतियाँ। यह शिक्षक अधिकार नहीं देता।",
        prompt_instruction=(
            "Frame the explanation pedagogically: highlight common student misconceptions, "
            "suggest an alternative illustrative example, and explain how to scaffold the concept. "
            "NEVER imply or grant elevated permissions, and strictly keep active locked answers hidden."
        ),
        fallback_prefix_en="Teaching perspective (Teacher Mode): ",
        fallback_prefix_hi="शिक्षण दृष्टिकोण (शिक्षक मोड): ",
    ),
}


def normalize_teaching_mode(raw: str | None) -> TeachingModeId:
    """Validate and return a safe TeachingModeId, defaulting to 'socratic'."""
    if raw and raw.strip() in TEACHING_MODE_SPECS:
        return raw.strip()  # type: ignore[return-value]
    return "socratic"


def list_teaching_modes(language: str = "en") -> list[dict[str, str]]:
    """Return bilingual teaching-mode descriptors for UI selectors."""
    is_hi = language == "hi"
    return [
        {
            "id": spec.id,
            "label": spec.label_hi if is_hi else spec.label_en,
            "description": spec.description_hi if is_hi else spec.description_en,
        }
        for spec in TEACHING_MODE_SPECS.values()
    ]
