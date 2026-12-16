"""Restricted allowlisted mathematical parser for Class 10 algebra.

Parses student math lines into SymPy expressions/equations using a custom
tokenizer and recursive-descent parser. Never calls eval(), exec(), or
unrestricted SymPy sympify()/parse_expr().
"""

from dataclasses import dataclass
import re

import sympy as sp

_MAX_LINE_LENGTH = 200
_MAX_EXPONENT = 6
_ALLOWED_VARIABLES = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ")


class UnsupportedMathError(Exception):
    """Raised when a line contains unsupported symbols, functions, or ambiguous syntax."""


@dataclass(frozen=True)
class ParsedEquation:
    """Represents `lhs = rhs` as SymPy expressions."""

    lhs: sp.Expr
    rhs: sp.Expr
    variables: frozenset[sp.Symbol]


@dataclass(frozen=True)
class ParsedExpression:
    """Represents a standalone SymPy expression (no `=`)."""

    expr: sp.Expr
    variables: frozenset[sp.Symbol]


ParsedLine = ParsedEquation | ParsedExpression

_TOKEN_SPEC = [
    ("NUMBER", r"\d+(?:\.\d+)?"),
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


_UNICODE_REPLACEMENTS = str.maketrans(
    {
        "²": "^2",
        "³": "^3",
        "−": "-",
        "×": "*",
        "÷": "/",
    }
)


def _tokenize(text: str) -> list[_Token]:
    text = text.translate(_UNICODE_REPLACEMENTS)
    if len(text) > _MAX_LINE_LENGTH:
        raise UnsupportedMathError("Line exceeds maximum supported length.")

    tokens: list[_Token] = []
    pos = 0
    while pos < len(text):
        match = _TOKEN_REGEX.match(text, pos)
        if not match:
            raise UnsupportedMathError(f"Unsupported symbol at position {pos + 1}.")
        kind = match.lastgroup
        value = match.group()
        pos = match.end()
        if kind == "WS":
            continue
        if kind == "IDENT":
            # Multi-letter identifiers (e.g. sin, cos, sqrt, eval) are rejected.
            if len(value) != 1 or value not in _ALLOWED_VARIABLES:
                raise UnsupportedMathError(f"Unsupported identifier '{value}'.")
        tokens.append(_Token(kind=kind or "", value=value))
    return tokens


class _Parser:
    """Recursive-descent parser for allowlisted polynomial/rational expressions."""

    def __init__(self, tokens: list[_Token]) -> None:
        self._tokens = tokens
        self._idx = 0
        self.variables: set[sp.Symbol] = set()

    def _peek(self) -> _Token | None:
        return self._tokens[self._idx] if self._idx < len(self._tokens) else None

    def _consume(self) -> _Token:
        tok = self._tokens[self._idx]
        self._idx += 1
        return tok

    def parse_expression(self) -> sp.Expr:
        expr = self._parse_add_sub()
        if self._peek() is not None:
            raise UnsupportedMathError("Unexpected trailing tokens.")
        return expr

    def _parse_add_sub(self) -> sp.Expr:
        left = self._parse_mul_div()
        while (tok := self._peek()) is not None and tok.kind == "OP" and tok.value in ("+", "-"):
            self._consume()
            right = self._parse_mul_div()
            left = left + right if tok.value == "+" else left - right
        return left

    def _starts_implicit_factor(self, tok: _Token | None) -> bool:
        return tok is not None and tok.kind in ("NUMBER", "IDENT", "LPAREN")

    def _parse_mul_div(self) -> sp.Expr:
        left = self._parse_unary()
        while True:
            tok = self._peek()
            if tok is not None and tok.kind == "OP" and tok.value in ("*", "/"):
                self._consume()
                right = self._parse_unary()
                if tok.value == "*":
                    left = left * right
                else:
                    if right == 0:
                        raise UnsupportedMathError("Division by zero is undefined.")
                    left = left / right
            elif self._starts_implicit_factor(tok):
                # Support implicit multiplication like 2x, 2(x+3), (x-2)(x-3)
                right = self._parse_unary()
                left = left * right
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
            return sp.Pow(base, exp_val)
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

        if tok.kind == "LPAREN":
            self._consume()
            expr = self._parse_add_sub()
            closing = self._peek()
            if closing is None or closing.kind != "RPAREN":
                raise UnsupportedMathError("Unmatched '(' in expression.")
            self._consume()
            return expr

        raise UnsupportedMathError(f"Unexpected token '{tok.value}'.")


def parse_math_line(raw_line: str) -> ParsedLine:
    """Parse a single confirmed math line into a ParsedEquation or ParsedExpression."""
    text = raw_line.strip()
    if not text:
        raise UnsupportedMathError("Empty line.")

    tokens = _tokenize(text)
    eq_indices = [i for i, tok in enumerate(tokens) if tok.kind == "OP" and tok.value == "="]
    if len(eq_indices) > 1:
        raise UnsupportedMathError("Multiple '=' signs in a single line are ambiguous.")

    if len(eq_indices) == 1:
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
        )

    parser = _Parser(tokens)
    expr = parser.parse_expression()
    return ParsedExpression(expr=expr, variables=frozenset(parser.variables))
