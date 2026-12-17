"""Deterministic math normalizer and restricted allowlisted parser for Class 10 algebra.

Normalizes mathematical notation without altering meaning, keeps original display text
and 1-indexed line numbers mapped back to the input, and parses student math lines into
SymPy expressions/equations using a custom tokenizer and recursive-descent parser.
Never calls eval(), exec(), or unrestricted SymPy sympify()/parse_expr().
"""

from dataclasses import dataclass
import re

import sympy as sp

_MAX_LINE_LENGTH = 240
_MAX_EXPONENT = 6
_MAX_PAREN_DEPTH = 12
_MAX_NUMBER_DIGITS = 24
_MAX_NUMERIC_BITS = 128
_MAX_AST_NODES = 150
_MAX_COMPLEXITY_DEGREE = 12
_ALLOWED_VARIABLES = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")


class UnsupportedMathError(Exception):
    """Raised when a line contains unsupported symbols, functions, or ambiguous syntax."""


@dataclass(frozen=True)
class NormalizedLine:
    """Result of deterministic notation normalization preserving original mapping."""

    original_text: str
    normalized_text: str
    line_number: int
    is_conclusion: bool = False


@dataclass(frozen=True)
class ParsedEquation:
    """Represents `lhs = rhs` as SymPy expressions."""

    lhs: sp.Expr
    rhs: sp.Expr
    variables: frozenset[sp.Symbol]
    is_conclusion: bool = False
    original_text: str = ""
    normalized_text: str = ""
    line_number: int = 1


@dataclass(frozen=True)
class ParsedExpression:
    """Represents a standalone SymPy expression (no `=`)."""

    expr: sp.Expr
    variables: frozenset[sp.Symbol]
    is_conclusion: bool = False
    original_text: str = ""
    normalized_text: str = ""
    line_number: int = 1


@dataclass(frozen=True)
class ParsedBranchSet:
    """Represents a disjunction of equations on one line (from ±, `or`, `,`, or set notation)."""

    equations: tuple[ParsedEquation, ...]
    variables: frozenset[sp.Symbol]
    is_conclusion: bool = False
    is_root_set_form: bool = False
    has_plus_minus: bool = False
    original_text: str = ""
    normalized_text: str = ""
    line_number: int = 1


@dataclass(frozen=True)
class ParsedNoRealSolutions:
    """Represents an explicit conclusion that no real solutions exist."""

    variables: frozenset[sp.Symbol] = frozenset()
    is_conclusion: bool = True
    original_text: str = ""
    normalized_text: str = ""
    line_number: int = 1


@dataclass(frozen=True)
class ParsedSetValues:
    """Represents bare solution set values like `{2, 4}` awaiting problem-variable binding."""

    values: tuple[sp.Expr, ...]
    variables: frozenset[sp.Symbol] = frozenset()
    is_conclusion: bool = True
    original_text: str = ""
    normalized_text: str = ""
    line_number: int = 1


ParsedLine = (
    ParsedEquation
    | ParsedExpression
    | ParsedBranchSet
    | ParsedNoRealSolutions
    | ParsedSetValues
)

_SUPERSCRIPTS = {
    "⁰": "0",
    "¹": "1",
    "²": "2",
    "³": "3",
    "⁴": "4",
    "⁵": "5",
    "⁶": "6",
    "⁷": "7",
    "⁸": "8",
    "⁹": "9",
}
_SUPERSCRIPT_RUN_RE = re.compile(r"[⁰¹²³⁴⁵⁶⁷⁸⁹]+")

_UNICODE_REPLACEMENTS = str.maketrans(
    {
        "−": "-",
        "–": "-",
        "—": "-",
        "－": "-",
        "＋": "+",
        "＝": "=",
        "×": "*",
        "·": "*",
        "⋅": "*",
        "÷": "/",
        "（": "(",
        "）": ")",
    }
)

_CONCLUSION_PREFIX_RE = re.compile(
    r"^\s*(?:∴|therefore\b|hence\b|thus\b|ans(?:wer)?\b)\s*[:,.\-]?\s*",
    re.IGNORECASE,
)
_CONNECTOR_PREFIX_RE = re.compile(
    r"^\s*(?:=>|⇒|→|so\b)\s*[:,.\-]?\s*",
    re.IGNORECASE,
)

_NO_REAL_SOLUTIONS_RE = re.compile(
    r"^(?:no\s+real\s+(?:roots?|solutions?)|empty\s*set|∅|\{\s*\})$",
    re.IGNORECASE,
)

_IN_SET_RE = re.compile(
    r"^(?P<var>[A-Za-z])\s*(?:∈|in)\s*\{(?P<body>[^}]*)\}$",
    re.IGNORECASE,
)
_BARE_SET_RE = re.compile(r"^\{(?P<body>[^}]*)\}$")

_PROBLEM_LEADING_RE = re.compile(
    r"^\s*(?:"
    r"solve(?:\s+for\s+[A-Za-z])?|"
    r"find(?:\s+the)?(?:\s+real|\s+complex)?\s+(?:roots?|solutions?|values?)(?:\s+of)?|"
    r"factor(?:ise|ize)?|"
    r"complete\s+the\s+square(?:\s+for)?|"
    r"determine(?:\s+the)?\s+(?:roots?|solutions?)(?:\s+of)?|"
    r"equation"
    r")\s*[:,.\-]?\s*",
    re.IGNORECASE,
)
_PROBLEM_TRAILING_RE = re.compile(
    r"\s*(?:"
    r"for\s+[A-Za-z]|"
    r"by\s+factoring|by\s+completing\s+the\s+square|using\s+(?:the\s+)?quadratic\s+formula|"
    r"over\s+(?:the\s+)?(?:real|complex)\s+numbers|"
    r"with\s+multiplicity"
    r")\s*[.?]?\s*$",
    re.IGNORECASE,
)

_TOKEN_SPEC = [
    ("NUMBER", r"\d+(?:\.\d+)?"),
    ("SQRT", r"√|\bsqrt\b"),
    ("PM", r"±|∓"),
    ("IDENT", r"[A-Za-z]+"),
    ("POW", r"\*\*|\^"),
    ("OP", r"[+\-*/=]"),
    ("LPAREN", r"\("),
    ("RPAREN", r"\)"),
    ("WS", r"\s+"),
]
_TOKEN_REGEX = re.compile("|".join(f"(?P<{name}>{pat})" for name, pat in _TOKEN_SPEC))


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str


def _replace_superscripts(text: str) -> str:
    return _SUPERSCRIPT_RUN_RE.sub(
        lambda m: "^" + "".join(_SUPERSCRIPTS[ch] for ch in m.group(0)),
        text,
    )


def normalize_math_line(raw_line: str, line_number: int = 1) -> NormalizedLine:
    """Deterministically normalize mathematical typography while preserving meaning."""
    text = raw_line.strip()
    is_conclusion = False

    # Unwrap decorative box brackets if the entire line is wrapped in `[...]`.
    if len(text) >= 2 and text.startswith("[") and text.endswith("]"):
        inner = text[1:-1].strip()
        if inner and "[" not in inner and "]" not in inner:
            text = inner
            is_conclusion = True

    while True:
        m_concl = _CONCLUSION_PREFIX_RE.match(text)
        if m_concl:
            is_conclusion = True
            text = text[m_concl.end() :].strip()
            continue
        m_conn = _CONNECTOR_PREFIX_RE.match(text)
        if m_conn:
            text = text[m_conn.end() :].strip()
            continue
        break

    # Strip trailing period/semicolon punctuation if it's sentence-ending, not decimal.
    if text.endswith((".", ";")):
        text = text[:-1].strip()

    text = _replace_superscripts(text.translate(_UNICODE_REPLACEMENTS))
    text = re.sub(r"\s+", " ", text).strip()

    return NormalizedLine(
        original_text=raw_line,
        normalized_text=text,
        line_number=line_number,
        is_conclusion=is_conclusion,
    )


def _tokenize(text: str) -> list[_Token]:
    if len(text) > _MAX_LINE_LENGTH:
        raise UnsupportedMathError("Line exceeds maximum supported length.")

    tokens: list[_Token] = []
    pos = 0
    while pos < len(text):
        match = _TOKEN_REGEX.match(text, pos)
        if not match:
            raise UnsupportedMathError(f"Unsupported symbol at position {pos + 1}.")
        kind = match.lastgroup or ""
        value = match.group()
        pos = match.end()
        if kind == "WS":
            continue
        if kind == "NUMBER":
            if len(value.replace(".", "")) > _MAX_NUMBER_DIGITS:
                raise UnsupportedMathError("Number literal exceeds supported precision.")
        if kind == "IDENT":
            # Multi-letter identifiers (e.g. sin, cos, eval) are rejected.
            if len(value) != 1 or value not in _ALLOWED_VARIABLES:
                raise UnsupportedMathError(f"Unsupported identifier '{value}'.")
        tokens.append(_Token(kind=kind, value=value))
    return tokens


def _guard_numeric(expr: sp.Expr) -> sp.Expr:
    """Reject oversized exact integers or rationals before expensive arithmetic."""
    if isinstance(expr, sp.Integer):
        if abs(int(expr)).bit_length() > _MAX_NUMERIC_BITS:
            raise UnsupportedMathError("Numeric magnitude exceeds supported range.")
    elif isinstance(expr, sp.Rational):
        if (
            abs(int(expr.p)).bit_length() > _MAX_NUMERIC_BITS
            or abs(int(expr.q)).bit_length() > _MAX_NUMERIC_BITS
        ):
            raise UnsupportedMathError("Rational magnitude exceeds supported range.")
    return expr


def _check_expr_complexity(expr: sp.Expr) -> None:
    """Reject overly deep or high-degree ASTs before SymPy calls sp.expand()."""
    nodes = 0

    def _degree_bound(node: sp.Basic) -> int:
        nonlocal nodes
        nodes += 1
        if nodes > _MAX_AST_NODES:
            raise UnsupportedMathError("Expression exceeds supported complexity.")
        if node.is_Symbol:
            return 1
        if not node.free_symbols:
            return 0
        if isinstance(node, sp.Add):
            return max((_degree_bound(arg) for arg in node.args), default=0)
        if isinstance(node, sp.Mul):
            total = 0
            for arg in node.args:
                total += _degree_bound(arg)
                if total > _MAX_COMPLEXITY_DEGREE:
                    raise UnsupportedMathError("Expression degree exceeds supported range.")
            return total
        if isinstance(node, sp.Pow):
            base_deg = _degree_bound(node.base)
            if node.exp.is_Integer:
                exp_int = abs(int(node.exp))
                bound = base_deg * exp_int
                if bound > _MAX_COMPLEXITY_DEGREE:
                    raise UnsupportedMathError("Exponentiated expression exceeds supported degree.")
                return bound
            return max(base_deg, 1)
        return max((_degree_bound(arg) for arg in node.args), default=0)

    _degree_bound(expr)


class _Parser:
    """Recursive-descent parser for allowlisted polynomial/radical expressions."""

    def __init__(self, tokens: list[_Token]) -> None:
        self._tokens = tokens
        self._idx = 0
        self._depth = 0
        self.variables: set[sp.Symbol] = set()

    def _peek(self, offset: int = 0) -> _Token | None:
        pos = self._idx + offset
        return self._tokens[pos] if 0 <= pos < len(self._tokens) else None

    def _consume(self) -> _Token:
        tok = self._tokens[self._idx]
        self._idx += 1
        return tok

    def parse_expression(self) -> sp.Expr:
        expr = self._parse_add_sub()
        if self._peek() is not None:
            raise UnsupportedMathError("Unexpected trailing tokens.")
        _check_expr_complexity(expr)
        return expr

    def _parse_add_sub(self) -> sp.Expr:
        left = self._parse_mul_div()
        while (tok := self._peek()) is not None and tok.kind == "OP" and tok.value in ("+", "-"):
            self._consume()
            right = self._parse_mul_div()
            left = _guard_numeric(left + right if tok.value == "+" else left - right)
        return left

    def _starts_implicit_factor(self, tok: _Token | None) -> bool:
        return tok is not None and tok.kind in ("NUMBER", "IDENT", "LPAREN", "SQRT")

    def _parse_mul_div(self) -> sp.Expr:
        left = self._parse_unary()
        while True:
            tok = self._peek()
            if tok is not None and tok.kind == "OP" and tok.value in ("*", "/"):
                self._consume()
                right = self._parse_unary()
                if tok.value == "*":
                    left = _guard_numeric(left * right)
                else:
                    if right == 0:
                        raise UnsupportedMathError("Division by zero is undefined.")
                    left = _guard_numeric(left / right)
            elif self._starts_implicit_factor(tok):
                # Support implicit multiplication like 2x, 2(x+3), (x-2)(x-3), 2√3
                right = self._parse_unary()
                left = _guard_numeric(left * right)
            else:
                break
        return left

    def _parse_unary(self) -> sp.Expr:
        tok = self._peek()
        if tok is not None and tok.kind == "OP" and tok.value in ("+", "-"):
            self._consume()
            operand = self._parse_unary()
            return operand if tok.value == "+" else -operand
        return self._parse_power()

    def _parse_power(self) -> sp.Expr:
        base = self._parse_primary()
        tok = self._peek()
        if tok is not None and tok.kind == "POW":
            self._consume()
            exp_expr = self._parse_unary()
            if not exp_expr.is_Integer:
                raise UnsupportedMathError("Only integer exponents are supported.")
            exp_val = int(exp_expr)
            if exp_val < 0 or exp_val > _MAX_EXPONENT:
                raise UnsupportedMathError("Exponent out of supported range.")
            if isinstance(base, sp.Integer) and exp_val > 1:
                if abs(int(base)).bit_length() * exp_val > _MAX_NUMERIC_BITS:
                    raise UnsupportedMathError("Numeric exponentiation exceeds supported range.")
            elif isinstance(base, sp.Rational) and exp_val > 1:
                if (
                    abs(int(base.p)).bit_length() * exp_val > _MAX_NUMERIC_BITS
                    or abs(int(base.q)).bit_length() * exp_val > _MAX_NUMERIC_BITS
                ):
                    raise UnsupportedMathError("Rational exponentiation exceeds supported range.")
            return _guard_numeric(sp.Pow(base, exp_val))
        return base

    def _parse_primary(self) -> sp.Expr:
        tok = self._peek()
        if tok is None:
            raise UnsupportedMathError("Unexpected end of expression.")

        if tok.kind == "NUMBER":
            self._consume()
            return sp.Rational(tok.value) if "." in tok.value else sp.Integer(int(tok.value))

        if tok.kind == "IDENT":
            self._consume()
            sym = sp.Symbol(tok.value)
            self.variables.add(sym)
            return sym

        if tok.kind == "SQRT":
            self._consume()
            nxt = self._peek()
            if nxt is not None and nxt.kind == "LPAREN":
                if self._depth >= _MAX_PAREN_DEPTH:
                    raise UnsupportedMathError("Parenthesis nesting exceeds supported depth.")
                self._depth += 1
                self._consume()
                try:
                    inner = self._parse_add_sub()
                    closing = self._peek()
                    if closing is None or closing.kind != "RPAREN":
                        raise UnsupportedMathError("Unmatched '(' in square root.")
                    self._consume()
                finally:
                    self._depth -= 1
                return sp.sqrt(inner)
            if nxt is not None and nxt.kind == "OP" and nxt.value == "-":
                after = self._peek(1)
                if after is not None and after.kind in ("NUMBER", "IDENT"):
                    self._consume()
                    inner = self._parse_primary()
                    return sp.sqrt(-inner)
            inner = self._parse_primary()
            return sp.sqrt(inner)

        if tok.kind == "LPAREN":
            if self._depth >= _MAX_PAREN_DEPTH:
                raise UnsupportedMathError("Parenthesis nesting exceeds supported depth.")
            self._depth += 1
            self._consume()
            try:
                expr = self._parse_add_sub()
                closing = self._peek()
                if closing is None or closing.kind != "RPAREN":
                    raise UnsupportedMathError("Unmatched '(' in expression.")
                self._consume()
            finally:
                self._depth -= 1
            return expr

        raise UnsupportedMathError(f"Unexpected token '{tok.value}'.")


def _parse_single_equation(
    text: str,
    *,
    is_conclusion: bool,
    original_text: str,
    normalized_text: str,
    line_number: int,
) -> ParsedEquation:
    tokens = _tokenize(text)
    eq_indices = [i for i, tok in enumerate(tokens) if tok.kind == "OP" and tok.value == "="]
    if len(eq_indices) > 1:
        raise UnsupportedMathError("Multiple '=' signs in a single line are ambiguous.")
    if len(eq_indices) == 0:
        raise UnsupportedMathError("Expected '=' in equation.")

    eq_idx = eq_indices[0]
    lhs_tokens = tokens[:eq_idx]
    rhs_tokens = tokens[eq_idx + 1 :]
    if not lhs_tokens or not rhs_tokens:
        raise UnsupportedMathError("Incomplete equation around '='.")
    lhs_parser = _Parser(lhs_tokens)
    rhs_parser = _Parser(rhs_tokens)
    lhs = lhs_parser.parse_expression()
    rhs = rhs_parser.parse_expression()
    return ParsedEquation(
        lhs=lhs,
        rhs=rhs,
        variables=frozenset(lhs_parser.variables | rhs_parser.variables),
        is_conclusion=is_conclusion,
        original_text=original_text,
        normalized_text=normalized_text,
        line_number=line_number,
    )


def _expand_plus_minus(text: str) -> list[str]:
    pm_count = text.count("±") + text.count("∓")
    if pm_count == 0:
        return [text]
    if pm_count > 2:
        raise UnsupportedMathError("Too many '±' symbols in a single line.")
    plus_branch = text.replace("±", "+").replace("∓", "-")
    minus_branch = text.replace("±", "-").replace("∓", "+")
    return [plus_branch, minus_branch]


def _split_top_level_branches(text: str) -> list[str]:
    """Split on top-level `or`, `and`, `;`, or `,` outside parentheses and braces."""
    segments: list[str] = []
    depth_paren = 0
    depth_brace = 0
    start = 0
    i = 0
    lower = text.lower()
    while i < len(text):
        ch = text[i]
        if ch == "(":
            depth_paren += 1
        elif ch == ")":
            depth_paren = max(0, depth_paren - 1)
        elif ch == "{":
            depth_brace += 1
        elif ch == "}":
            depth_brace = max(0, depth_brace - 1)
        elif depth_paren == 0 and depth_brace == 0:
            if ch in (",", ";"):
                part = text[start:i].strip()
                if not part:
                    raise UnsupportedMathError("Empty branch before separator.")
                segments.append(part)
                start = i + 1
            elif lower[i : i + 2] == "or" and (i == 0 or not text[i - 1].isalnum()) and (
                i + 2 == len(text) or not text[i + 2].isalnum()
            ):
                part = text[start:i].strip()
                if not part:
                    raise UnsupportedMathError("Empty branch before 'or'.")
                segments.append(part)
                i += 2
                start = i
                continue
            elif lower[i : i + 3] == "and" and (i == 0 or not text[i - 1].isalnum()) and (
                i + 3 == len(text) or not text[i + 3].isalnum()
            ):
                part = text[start:i].strip()
                if not part:
                    raise UnsupportedMathError("Empty branch before 'and'.")
                segments.append(part)
                i += 3
                start = i
                continue
        i += 1
    tail = text[start:].strip()
    if not tail:
        if segments:
            raise UnsupportedMathError("Trailing separator with empty branch.")
        return []
    segments.append(tail)
    return segments


def parse_math_line(raw_line: str, line_number: int = 1) -> ParsedLine:
    """Normalize and parse a single confirmed math line into a structured AST node."""
    norm = normalize_math_line(raw_line, line_number=line_number)
    text = norm.normalized_text
    if not text:
        raise UnsupportedMathError("Empty line.")

    if _NO_REAL_SOLUTIONS_RE.match(text):
        return ParsedNoRealSolutions(
            is_conclusion=True,
            original_text=norm.original_text,
            normalized_text=text,
            line_number=line_number,
        )

    m_in_set = _IN_SET_RE.match(text)
    if m_in_set:
        var_name = m_in_set.group("var")
        body = m_in_set.group("body").strip()
        if not body:
            return ParsedNoRealSolutions(
                variables=frozenset({sp.Symbol(var_name)}),
                is_conclusion=True,
                original_text=norm.original_text,
                normalized_text=text,
                line_number=line_number,
            )
        items = [part.strip() for part in body.split(",")]
        if any(not item for item in items):
            raise UnsupportedMathError("Invalid root set syntax.")
        eqs: list[ParsedEquation] = []
        all_vars: set[sp.Symbol] = set()
        for item in items:
            for expanded in _expand_plus_minus(f"{var_name} = {item}"):
                eq = _parse_single_equation(
                    expanded,
                    is_conclusion=True,
                    original_text=norm.original_text,
                    normalized_text=text,
                    line_number=line_number,
                )
                eqs.append(eq)
                all_vars.update(eq.variables)
        return ParsedBranchSet(
            equations=tuple(eqs),
            variables=frozenset(all_vars),
            is_conclusion=True,
            is_root_set_form=True,
            has_plus_minus=("±" in text or "∓" in text),
            original_text=norm.original_text,
            normalized_text=text,
            line_number=line_number,
        )

    m_bare_set = _BARE_SET_RE.match(text)
    if m_bare_set:
        body = m_bare_set.group("body").strip()
        if not body:
            return ParsedNoRealSolutions(
                is_conclusion=True,
                original_text=norm.original_text,
                normalized_text=text,
                line_number=line_number,
            )
        items = [part.strip() for part in body.split(",")]
        if any(not item for item in items):
            raise UnsupportedMathError("Invalid set literal.")
        vals: list[sp.Expr] = []
        all_vars = set()
        for item in items:
            for expanded in _expand_plus_minus(item):
                parser = _Parser(_tokenize(expanded))
                vals.append(parser.parse_expression())
                all_vars.update(parser.variables)
        return ParsedSetValues(
            values=tuple(vals),
            variables=frozenset(all_vars),
            is_conclusion=True,
            original_text=norm.original_text,
            normalized_text=text,
            line_number=line_number,
        )

    segments = _split_top_level_branches(text)
    if len(segments) > 1:
        if "=" not in segments[0]:
            raise UnsupportedMathError("Expected '=' in first solution branch.")
        first_lhs = segments[0].split("=", 1)[0].strip()
        eqs = []
        all_vars = set()
        has_pm = False
        for seg in segments:
            candidate = seg if "=" in seg else f"{first_lhs} = {seg}"
            if "±" in candidate or "∓" in candidate:
                has_pm = True
            for expanded in _expand_plus_minus(candidate):
                eq = _parse_single_equation(
                    expanded,
                    is_conclusion=norm.is_conclusion,
                    original_text=norm.original_text,
                    normalized_text=text,
                    line_number=line_number,
                )
                eqs.append(eq)
                all_vars.update(eq.variables)
        return ParsedBranchSet(
            equations=tuple(eqs),
            variables=frozenset(all_vars),
            is_conclusion=norm.is_conclusion,
            is_root_set_form=True,
            has_plus_minus=has_pm,
            original_text=norm.original_text,
            normalized_text=text,
            line_number=line_number,
        )

    if "±" in text or "∓" in text:
        if "=" not in text:
            raise UnsupportedMathError("± is only supported within an equation.")
        eqs = []
        all_vars = set()
        for expanded in _expand_plus_minus(text):
            eq = _parse_single_equation(
                expanded,
                is_conclusion=norm.is_conclusion,
                original_text=norm.original_text,
                normalized_text=text,
                line_number=line_number,
            )
            eqs.append(eq)
            all_vars.update(eq.variables)
        return ParsedBranchSet(
            equations=tuple(eqs),
            variables=frozenset(all_vars),
            is_conclusion=norm.is_conclusion,
            is_root_set_form=False,
            has_plus_minus=True,
            original_text=norm.original_text,
            normalized_text=text,
            line_number=line_number,
        )

    if "=" in text:
        return _parse_single_equation(
            text,
            is_conclusion=norm.is_conclusion,
            original_text=norm.original_text,
            normalized_text=text,
            line_number=line_number,
        )

    tokens = _tokenize(text)
    parser = _Parser(tokens)
    expr = parser.parse_expression()
    return ParsedExpression(
        expr=expr,
        variables=frozenset(parser.variables),
        is_conclusion=norm.is_conclusion,
        original_text=norm.original_text,
        normalized_text=text,
        line_number=line_number,
    )


def _strip_problem_prose(raw: str) -> str:
    text = raw.strip()
    while True:
        m = _PROBLEM_LEADING_RE.match(text)
        if not m:
            break
        text = text[m.end() :].strip()
    text = _PROBLEM_TRAILING_RE.sub("", text).strip()
    if text.endswith("."):
        text = text[:-1].strip()
    return text


def extract_problem_equations(
    problem_text: str,
    equations: list[str] | None = None,
) -> list[ParsedLine]:
    """Extract starting equations from confirmed problem metadata.

    Raises UnsupportedMathError if an equation containing '=' is present but outside
    supported parser notation; returns [] if problem_text is purely descriptive prose.
    """
    candidates: list[str] = []
    for eq in equations or []:
        if eq and eq.strip():
            candidates.append(eq.strip())
    if problem_text and problem_text.strip():
        candidates.append(problem_text.strip())

    parsed_results: list[ParsedLine] = []
    saw_equation_attempt = False
    last_error: UnsupportedMathError | None = None

    for raw in candidates:
        cleaned = _strip_problem_prose(raw)
        if "=" not in cleaned:
            continue
        saw_equation_attempt = True
        try:
            parsed = parse_math_line(cleaned, line_number=0)
            if isinstance(parsed, (ParsedEquation, ParsedBranchSet)):
                parsed_results.append(parsed)
                break
        except UnsupportedMathError as exc:
            last_error = exc

    if not parsed_results and saw_equation_attempt and last_error is not None:
        raise last_error
    return parsed_results


def detect_problem_domain(problem_text: str) -> str:
    """Detect stated domain from problem text, defaulting to 'real'."""
    lower = (problem_text or "").lower()
    if (
        "complex" in lower
        or "imaginary" in lower
        or "over c" in lower
        or "in c" in lower
        or "∈ c" in lower
    ):
        return "complex"
    return "real"


def requires_multiplicity(problem_text: str) -> bool:
    """Return True if the problem explicitly asks for root multiplicity."""
    return "multiplicity" in (problem_text or "").lower()
