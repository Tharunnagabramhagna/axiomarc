"""Safe, SymPy-validated interactive Graph Studio engine (Feature 33) with answer-lock protection."""

from __future__ import annotations

import ast
import math
import re
from typing import Callable

from fastapi import status
import sympy as sp

from backend.core.errors import AppError
from backend.schemas.learning_dna import (
    GraphCurve,
    GraphEvaluateRequest,
    GraphEvaluateResponse,
    GraphPoint,
)

_X = sp.Symbol("x", real=True)
_MAX_NODES = 80
_MAX_DEGREE = 6
_MAX_ABS_Y = 1e4
_DEFAULT_COLORS = ("#4f46e5", "#0ea5e9", "#10b981", "#f59e0b")

_ALLOWED_FUNCS: dict[str, Callable[[sp.Expr], sp.Expr]] = {
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
}
_NUMERIC_FUNCS: dict[str, Callable[[float], float]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
}
_ALLOWED_CONSTS: dict[str, sp.Expr] = {"pi": sp.pi, "e": sp.E}
_NUMERIC_CONSTS: dict[str, float] = {"pi": math.pi, "e": math.e}


def _normalize_graph_expr(raw: str) -> str:
    cleaned = raw.strip()
    cleaned = re.sub(r"^\s*[yY]\s*=\s*", "", cleaned)
    cleaned = re.sub(r"^\s*f\s*\(\s*x\s*\)\s*=\s*", "", cleaned)
    cleaned = cleaned.replace("²", "^2").replace("³", "^3")
    cleaned = cleaned.replace("−", "-").replace("×", "*").replace("÷", "/")
    cleaned = cleaned.replace("π", "pi")
    # Insert implicit multiplication carefully (e.g., 2x -> 2*x, 3(x+1) -> 3*(x+1), xsin -> x*sin)
    cleaned = re.sub(r"(\d)\s*([a-zA-Z(])", r"\1*\2", cleaned)
    cleaned = re.sub(r"(\))\s*(\d|[a-zA-Z(])", r"\1*\2", cleaned)
    cleaned = re.sub(r"\b(x)\s*(\()", r"\1*\2", cleaned)
    cleaned = cleaned.replace("^", "**")
    if not cleaned or len(cleaned) > 120:
        raise AppError(
            code="GRAPH_INVALID_EXPRESSION",
            message="Enter a valid mathematical expression in x (up to 120 characters).",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if "=" in cleaned:
        raise AppError(
            code="GRAPH_INVALID_EXPRESSION",
            message="Enter an explicit function like '2x + 3', 'x^2 - 4', or 'sin(x)' rather than an equation.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    return cleaned


def _parse_safe_ast(expr_str: str) -> tuple[sp.Expr, ast.AST, str]:
    """Parse strictly allowlisted arithmetic, polynomial, and basic trig AST — NEVER uses eval()/sympify()."""
    try:
        tree = ast.parse(expr_str, mode="eval")
    except SyntaxError as exc:
        raise AppError(
            code="GRAPH_INVALID_EXPRESSION",
            message="Could not parse the graph expression. Check parentheses and operators.",
            status_code=status.HTTP_400_BAD_REQUEST,
        ) from exc

    node_count = sum(1 for _ in ast.walk(tree))
    if node_count > _MAX_NODES:
        raise AppError(
            code="GRAPH_INVALID_EXPRESSION",
            message="Expression is too complex to plot safely.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    has_trig = False

    def _to_sympy(node: ast.AST) -> sp.Expr:
        nonlocal has_trig
        if isinstance(node, ast.Expression):
            return _to_sympy(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            val = float(node.value)
            if not math.isfinite(val) or abs(val) > 1e6:
                raise AppError(
                    code="GRAPH_INVALID_EXPRESSION",
                    message="Numeric constants must be finite and within [-1e6, 1e6].",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            return sp.Rational(str(node.value)) if isinstance(node.value, int) else sp.Float(val)
        if isinstance(node, ast.Name):
            if node.id == "x":
                return _X
            if node.id in _ALLOWED_CONSTS:
                return _ALLOWED_CONSTS[node.id]
            raise AppError(
                code="GRAPH_INVALID_EXPRESSION",
                message=f"Unsupported symbol '{node.id}'. Use variable x and constants pi/e.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if isinstance(node, ast.UnaryOp):
            operand = _to_sympy(node.operand)
            if isinstance(node.op, ast.UAdd):
                return operand
            if isinstance(node.op, ast.USub):
                return -operand
            raise AppError(
                code="GRAPH_INVALID_EXPRESSION",
                message="Unsupported unary operator.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if isinstance(node, ast.BinOp):
            left = _to_sympy(node.left)
            right = _to_sympy(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                if right == 0:
                    raise AppError(
                        code="GRAPH_INVALID_EXPRESSION",
                        message="Division by zero is undefined.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )
                return left / right
            if isinstance(node.op, ast.Pow):
                if not right.is_Integer or abs(int(right)) > _MAX_DEGREE:
                    raise AppError(
                        code="GRAPH_INVALID_EXPRESSION",
                        message=f"Exponents must be integers between -{_MAX_DEGREE} and {_MAX_DEGREE}.",
                        status_code=status.HTTP_400_BAD_REQUEST,
                    )
                return left ** int(right)
            raise AppError(
                code="GRAPH_INVALID_EXPRESSION",
                message="Unsupported operator in graph expression.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCS or len(node.args) != 1 or node.keywords:
                raise AppError(
                    code="GRAPH_INVALID_EXPRESSION",
                    message="Only sin(x), cos(x), and tan(x) are supported in Graph Studio.",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            has_trig = True
            return _ALLOWED_FUNCS[node.func.id](_to_sympy(node.args[0]))
        raise AppError(
            code="GRAPH_INVALID_EXPRESSION",
            message="Unsupported syntax in graph expression.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    sym_expr = _to_sympy(tree)
    category = "trig" if has_trig else "polynomial"
    if not has_trig:
        try:
            poly = sp.Poly(sp.expand(sym_expr), _X)
            deg = poly.total_degree()
            if deg > _MAX_DEGREE:
                raise AppError(
                    code="GRAPH_INVALID_EXPRESSION",
                    message=f"Polynomial degree exceeds safe limit ({_MAX_DEGREE}).",
                    status_code=status.HTTP_400_BAD_REQUEST,
                )
            if deg == 1:
                category = "linear"
            elif deg == 2:
                category = "quadratic"
            elif deg == 0:
                category = "constant"
        except sp.PolynomialError:
            category = "rational"
    return sym_expr, tree, category


def _eval_ast_numeric(node: ast.AST, x_val: float) -> float | None:
    try:
        if isinstance(node, ast.Expression):
            return _eval_ast_numeric(node.body, x_val)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id == "x":
                return x_val
            return _NUMERIC_CONSTS.get(node.id)
        if isinstance(node, ast.UnaryOp):
            v = _eval_ast_numeric(node.operand, x_val)
            if v is None:
                return None
            return v if isinstance(node.op, ast.UAdd) else -v
        if isinstance(node, ast.BinOp):
            l_val = _eval_ast_numeric(node.left, x_val)
            r_val = _eval_ast_numeric(node.right, x_val)
            if l_val is None or r_val is None:
                return None
            if isinstance(node.op, ast.Add):
                res = l_val + r_val
            elif isinstance(node.op, ast.Sub):
                res = l_val - r_val
            elif isinstance(node.op, ast.Mult):
                res = l_val * r_val
            elif isinstance(node.op, ast.Div):
                if abs(r_val) < 1e-12:
                    return None
                res = l_val / r_val
            elif isinstance(node.op, ast.Pow):
                if abs(l_val) < 1e-12 and r_val < 0:
                    return None
                res = l_val ** r_val
            else:
                return None
            return res if math.isfinite(res) and abs(res) <= _MAX_ABS_Y else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            arg = _eval_ast_numeric(node.args[0], x_val)
            if arg is None:
                return None
            fn = _NUMERIC_FUNCS[node.func.id]
            if node.func.id == "tan" and abs(math.cos(arg)) < 1e-3:
                return None
            res = fn(arg)
            return res if math.isfinite(res) and abs(res) <= _MAX_ABS_Y else None
    except (OverflowError, ZeroDivisionError, ValueError):
        return None
    return None


def _matches_locked_problem(expr: sp.Expr, locked_problems: list[str]) -> bool:
    """Return True if graphed expression algebraically equals (up to nonzero scalar) a locked problem."""
    if not locked_problems:
        return False
    for raw_prob in locked_problems:
        cleaned = (raw_prob or "").strip()
        if not cleaned:
            continue
        cleaned = cleaned.replace("²", "^2").replace("³", "^3").replace("−", "-")
        cleaned = re.sub(r"^(?:solve|find\s+x\s+for)\s+", "", cleaned, flags=re.I)
        if "=" in cleaned:
            lhs_s, rhs_s = cleaned.split("=", 1)
            try:
                lhs_expr, _, _ = _parse_safe_ast(_normalize_graph_expr(lhs_s))
                rhs_expr, _, _ = _parse_safe_ast(_normalize_graph_expr(rhs_s))
                prob_diff = sp.simplify(lhs_expr - rhs_expr)
            except Exception:
                continue
        else:
            try:
                prob_diff, _, _ = _parse_safe_ast(_normalize_graph_expr(cleaned))
            except Exception:
                continue

        if prob_diff == 0:
            continue
        try:
            ratio = sp.simplify(expr / prob_diff)
            if ratio.is_number and ratio != 0:
                return True
        except Exception:
            pass
        try:
            if sp.simplify(expr - prob_diff) == 0 or sp.simplify(expr + prob_diff) == 0:
                return True
        except Exception:
            pass
    return False


def evaluate_graph_request(
    payload: GraphEvaluateRequest,
    *,
    locked_problems: list[str] | None = None,
    is_answer_locked: bool = False,
) -> GraphEvaluateResponse:
    """Validate, enforce PS-4 answer-lock protection, sample curves, and find safe intersections."""
    if payload.xMax <= payload.xMin:
        raise AppError(
            code="GRAPH_INVALID_DOMAIN",
            message="xMax must be greater than xMin.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    parsed_items: list[tuple[sp.Expr, ast.AST, str, str, str]] = []
    for idx, item in enumerate(payload.expressions):
        norm = _normalize_graph_expr(item.expression)
        sym_expr, tree, category = _parse_safe_ast(norm)
        label = (item.label or item.expression).strip()[:40]
        color = item.color or _DEFAULT_COLORS[idx % len(_DEFAULT_COLORS)]
        parsed_items.append((sym_expr, tree, category, label, color))

    # PS-4 Answer-Lock Guard: never plot or expose roots/intersections for active locked problems!
    if is_answer_locked and locked_problems:
        for sym_expr, _, _, _, _ in parsed_items:
            if _matches_locked_problem(sym_expr, locked_problems):
                msg = (
                    "यह ग्राफ़ आपकी सक्रिय लॉक समस्या का उत्तर प्रकट कर सकता है। नीचे एक सुरक्षित उदाहरण ग्राफ़ दिखाया गया है।"
                    if payload.language == "hi"
                    else "Graphing the active locked problem is paused to prevent revealing its roots. Solve or unlock the problem first, or explore an unrelated conceptual example like y = x² - 1."
                )
                return GraphEvaluateResponse(
                    status="blocked_answer_lock",
                    answerLocked=True,
                    isIllustrative=False,
                    xMin=payload.xMin,
                    xMax=payload.xMax,
                    yMin=-10.0,
                    yMax=10.0,
                    curves=[],
                    intersections=[],
                    roots=[],
                    message=msg,
                    accessibleDescription=msg,
                )

    curves: list[GraphCurve] = []
    all_y: list[float] = []
    step = (payload.xMax - payload.xMin) / (payload.samples - 1)

    for idx, (sym_expr, tree, category, label, color) in enumerate(parsed_items):
        segments: list[list[GraphPoint]] = []
        current_seg: list[GraphPoint] = []
        undefined_count = 0
        prev_y: float | None = None

        for i in range(payload.samples):
            x_val = payload.xMin + i * step
            y_val = _eval_ast_numeric(tree, x_val)
            if y_val is None:
                undefined_count += 1
                if len(current_seg) >= 2:
                    segments.append(current_seg)
                current_seg = []
                prev_y = None
                continue
            # Split across vertical asymptotes (e.g. tan(x))
            if prev_y is not None and category == "trig" and abs(y_val - prev_y) > 15.0:
                if len(current_seg) >= 2:
                    segments.append(current_seg)
                current_seg = []
            current_seg.append(GraphPoint(x=round(x_val, 4), y=round(y_val, 4)))
            all_y.append(y_val)
            prev_y = y_val

        if len(current_seg) >= 2:
            segments.append(current_seg)
        curves.append(
            GraphCurve(
                label=label,
                expression=payload.expressions[idx].expression.strip(),
                color=color,
                category=category,
                segments=segments,
                undefinedCount=undefined_count,
            )
        )

    # Compute sensible clamped Y viewport
    if all_y:
        y_sorted = sorted(all_y)
        lo = y_sorted[max(0, int(len(y_sorted) * 0.02))]
        hi = y_sorted[min(len(y_sorted) - 1, int(len(y_sorted) * 0.98))]
        lo = max(-50.0, min(-2.0, lo))
        hi = min(50.0, max(2.0, hi))
        pad = max(1.0, (hi - lo) * 0.15)
        y_min = round(lo - pad, 2)
        y_max = round(hi + pad, 2)
    else:
        y_min, y_max = -10.0, 10.0

    # Only compute exact SymPy roots/intersections when NOT inside an active locked problem context
    roots: list[GraphPoint] = []
    intersections: list[GraphPoint] = []
    if not is_answer_locked:
        try:
            first_expr = parsed_items[0][0]
            if parsed_items[0][2] in ("linear", "quadratic", "polynomial"):
                sol = sp.solveset(first_expr, _X, domain=sp.S.Reals)
                if isinstance(sol, sp.FiniteSet):
                    for r in sol:
                        rv = float(r.evalf())
                        if math.isfinite(rv) and payload.xMin <= rv <= payload.xMax:
                            roots.append(GraphPoint(x=round(rv, 4), y=0.0))
        except Exception:
            pass

        if len(parsed_items) >= 2 and all(p[2] in ("linear", "quadratic", "polynomial") for p in parsed_items[:2]):
            try:
                diff = parsed_items[0][0] - parsed_items[1][0]
                sol = sp.solveset(diff, _X, domain=sp.S.Reals)
                if isinstance(sol, sp.FiniteSet):
                    for r in sol:
                        rv = float(r.evalf())
                        if math.isfinite(rv) and payload.xMin <= rv <= payload.xMax:
                            yv = float(parsed_items[0][0].subs(_X, rv).evalf())
                            if math.isfinite(yv) and abs(yv) <= _MAX_ABS_Y:
                                intersections.append(GraphPoint(x=round(rv, 4), y=round(yv, 4)))
            except Exception:
                pass

    desc_parts = [f"{c.label} ({c.category})" for c in curves]
    desc = (
        f"Graph plotting {', '.join(desc_parts)} over x in [{payload.xMin}, {payload.xMax}], "
        f"y in [{y_min}, {y_max}]."
    )
    if is_answer_locked:
        desc += " Root and intersection readouts are hidden while a problem is answer-locked."

    return GraphEvaluateResponse(
        status="ok",
        answerLocked=is_answer_locked,
        isIllustrative=bool(is_answer_locked),
        xMin=payload.xMin,
        xMax=payload.xMax,
        yMin=y_min,
        yMax=y_max,
        curves=curves,
        intersections=intersections,
        roots=roots,
        accessibleDescription=desc,
    )
