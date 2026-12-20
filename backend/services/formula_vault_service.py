"""AI Formula Vault — curated, honestly labeled maths & physics reference (offline-safe via PWA)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.schemas.premium import FormulaItem
from database.models import FormulaFavorite

CURATED_FORMULAS: tuple[dict[str, object], ...] = (
    {
        "id": "quadratic_formula",
        "subject": "maths",
        "topicId": "quadratic",
        "gradeLevel": "Class 10",
        "conceptId": "quadratic_formula",
        "name": "Quadratic Formula",
        "expression": "x = (-b ± √(b² - 4ac)) / (2a)",
        "variables": {"a": "x² coefficient (a ≠ 0)", "b": "x coefficient", "c": "constant term"},
        "units": "dimensionless (inherits units of x)",
        "conditions": "ax² + bx + c = 0 with a ≠ 0",
        "domainNote": "Real roots exist when discriminant Δ = b² - 4ac ≥ 0.",
        "explanation": "Gives exact roots for any quadratic equation, whether factorable over integers or not.",
        "example": "For x² - 5x + 6 = 0, a=1, b=-5, c=6 → Δ=1 → x = 2 or x = 3.",
        "provenance": "sympy_checked",
    },
    {
        "id": "discriminant",
        "subject": "maths",
        "topicId": "quadratic",
        "gradeLevel": "Class 10",
        "conceptId": "quadratic_formula",
        "name": "Quadratic Discriminant",
        "expression": "Δ = b² - 4ac",
        "variables": {"a": "x² coefficient", "b": "x coefficient", "c": "constant term"},
        "units": "dimensionless",
        "conditions": "Standard form ax² + bx + c = 0, a ≠ 0",
        "domainNote": "Δ > 0: 2 distinct real roots; Δ = 0: 1 repeated real root; Δ < 0: no real roots.",
        "explanation": "Determines the nature and count of real roots before solving.",
        "example": "For x² - 4x + 4 = 0, Δ = 16 - 16 = 0 (one repeated root x = 2).",
        "provenance": "sympy_checked",
    },
    {
        "id": "linear_slope_intercept",
        "subject": "maths",
        "topicId": "linear",
        "gradeLevel": "Class 9–10",
        "conceptId": "linear_equations",
        "name": "Linear Slope-Intercept Form",
        "expression": "y = mx + c",
        "variables": {"m": "slope (rise/run)", "c": "y-intercept", "x": "independent variable"},
        "units": "m has units of y / x",
        "conditions": "Non-vertical straight line in the Cartesian plane",
        "domainNote": "Defined for all real x.",
        "explanation": "Describes how y changes linearly with x starting at (0, c).",
        "example": "y = 2x + 3 crosses the y-axis at (0, 3) with slope 2.",
        "provenance": "curated_standard",
    },
    {
        "id": "difference_of_squares",
        "subject": "maths",
        "topicId": "algebra",
        "gradeLevel": "Class 8–10",
        "conceptId": "quadratic_factoring",
        "name": "Difference of Squares",
        "expression": "a² - b² = (a - b)(a + b)",
        "variables": {"a": "first term", "b": "second term"},
        "units": "consistent algebraic units",
        "conditions": "Identity holds for all real and complex numbers",
        "domainNote": "No domain restriction.",
        "explanation": "Quickly factors binomials formed by subtracting two perfect squares.",
        "example": "x² - 9 = (x - 3)(x + 3).",
        "provenance": "sympy_checked",
    },
    {
        "id": "pythagorean_identity",
        "subject": "maths",
        "topicId": "trigonometry",
        "gradeLevel": "Class 10",
        "conceptId": "arithmetic_operations",
        "name": "Pythagorean Trigonometric Identity",
        "expression": "sin²θ + cos²θ = 1",
        "variables": {"θ": "angle (radians or degrees)"},
        "units": "dimensionless",
        "conditions": "Valid for every real angle θ",
        "domainNote": "No domain restriction on θ ∈ ℝ.",
        "explanation": "Follows directly from the unit circle equation x² + y² = 1.",
        "example": "If sin θ = 3/5 (first quadrant), cos θ = √(1 - 9/25) = 4/5.",
        "provenance": "sympy_checked",
    },
    {
        "id": "pythagorean_theorem",
        "subject": "maths",
        "topicId": "foundations",
        "gradeLevel": "Class 8–10",
        "conceptId": "arithmetic_operations",
        "name": "Pythagorean Theorem",
        "expression": "a² + b² = c²",
        "variables": {"a": "leg 1", "b": "leg 2", "c": "hypotenuse"},
        "units": "same length unit for a, b, c",
        "conditions": "Right-angled Euclidean triangle with hypotenuse c",
        "domainNote": "a > 0, b > 0, c > 0.",
        "explanation": "Relates the squares of the two perpendicular legs to the hypotenuse square.",
        "example": "3² + 4² = 9 + 16 = 25 = 5².",
        "provenance": "curated_standard",
    },
    {
        "id": "newtons_second_law",
        "subject": "physics",
        "topicId": "mechanics",
        "gradeLevel": "Class 9–11",
        "conceptId": "arithmetic_operations",
        "name": "Newton's Second Law",
        "expression": "F_net = m · a",
        "variables": {"F_net": "net force (N)", "m": "mass (kg)", "a": "acceleration (m/s²)"},
        "units": "N = kg·m/s²",
        "conditions": "Inertial frame, constant mass m",
        "domainNote": "m > 0; vector relationship along direction of net force.",
        "explanation": "Net force on an object equals its mass multiplied by its acceleration.",
        "example": "A 2 kg mass accelerating at 3 m/s² requires F = 6 N.",
        "provenance": "curated_standard",
    },
    {
        "id": "kinetic_energy",
        "subject": "physics",
        "topicId": "mechanics",
        "gradeLevel": "Class 9–11",
        "conceptId": "arithmetic_operations",
        "name": "Translational Kinetic Energy",
        "expression": "KE = ½ m v²",
        "variables": {"KE": "kinetic energy (J)", "m": "mass (kg)", "v": "speed (m/s)"},
        "units": "J = kg·m²/s²",
        "conditions": "Non-relativistic speeds (v ≪ c)",
        "domainNote": "m > 0, KE ≥ 0.",
        "explanation": "Energy possessed by an object due to its linear motion.",
        "example": "m = 2 kg, v = 4 m/s → KE = ½ · 2 · 16 = 16 J.",
        "provenance": "curated_standard",
    },
    {
        "id": "kinematics_velocity",
        "subject": "physics",
        "topicId": "mechanics",
        "gradeLevel": "Class 9–11",
        "conceptId": "linear_equations",
        "name": "First Equation of Motion",
        "expression": "v = u + a t",
        "variables": {"v": "final velocity (m/s)", "u": "initial velocity (m/s)", "a": "constant acceleration (m/s²)", "t": "time (s)"},
        "units": "m/s",
        "conditions": "Uniform (constant) acceleration along a straight line",
        "domainNote": "t ≥ 0.",
        "explanation": "Predicts final velocity after time t under constant acceleration.",
        "example": "u = 0, a = 2 m/s², t = 5 s → v = 10 m/s.",
        "provenance": "curated_standard",
    },
)


def list_public_formulas(
    *,
    subject: str | None = None,
    topic_id: str | None = None,
    search: str | None = None,
    favorite_ids: set[str] | None = None,
) -> list[FormulaItem]:
    """Return curated formula library (also safe for offline PWA caching — contains NO private data)."""
    favs = favorite_ids or set()
    q = (search or "").strip().lower()
    out: list[FormulaItem] = []
    for raw in CURATED_FORMULAS:
        if subject and raw["subject"] != subject:
            continue
        if topic_id and raw["topicId"] != topic_id:
            continue
        if q:
            hay = f"{raw['name']} {raw['expression']} {raw['topicId']} {raw['explanation']}".lower()
            if q not in hay:
                continue
        out.append(
            FormulaItem(
                id=str(raw["id"]),
                subject=str(raw["subject"]),  # type: ignore[arg-type]
                topicId=str(raw["topicId"]),
                gradeLevel=str(raw["gradeLevel"]),
                conceptId=str(raw["conceptId"]),
                name=str(raw["name"]),
                expression=str(raw["expression"]),
                variables=dict(raw["variables"]),  # type: ignore[arg-type]
                units=str(raw["units"]),
                conditions=str(raw["conditions"]),
                domainNote=str(raw["domainNote"]),
                explanation=str(raw["explanation"]),
                example=str(raw["example"]),
                provenance=str(raw["provenance"]),  # type: ignore[arg-type]
                isFavorite=(str(raw["id"]) in favs),
            )
        )
    return out


def toggle_formula_favorite(db: Session, *, user_id: int, formula_id: str) -> bool:
    valid_ids = {str(f["id"]) for f in CURATED_FORMULAS}
    if formula_id not in valid_ids:
        return False
    existing = db.scalar(
        select(FormulaFavorite).where(
            FormulaFavorite.user_id == user_id,
            FormulaFavorite.formula_id == formula_id,
        )
    )
    if existing is not None:
        db.delete(existing)
        db.commit()
        return False
    db.add(FormulaFavorite(user_id=user_id, formula_id=formula_id))
    db.commit()
    return True


def get_user_favorite_ids(db: Session, *, user_id: int) -> set[str]:
    return set(
        db.scalars(select(FormulaFavorite.formula_id).where(FormulaFavorite.user_id == user_id)).all()
    )
