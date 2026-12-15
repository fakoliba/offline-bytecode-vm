"""Tokenizer for the Tiny language."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from .errors import LexError


class T(Enum):
    # literals and names
    NUMBER = auto()
    STRING = auto()
    IDENT = auto()
    # keywords
    LET = auto()
    FN = auto()
    RETURN = auto()
    IF = auto()
    ELSE = auto()
    WHILE = auto()
    FOR = auto()
    BREAK = auto()
    CONTINUE = auto()
    TRUE = auto()
    FALSE = auto()
    NIL = auto()
    AND = auto()
    OR = auto()
    NOT = auto()
    PRINT = auto()
    # punctuation
    LPAREN = auto()
    RPAREN = auto()
    LBRACE = auto()
    RBRACE = auto()
    LBRACKET = auto()
    RBRACKET = auto()
    COMMA = auto()
    SEMI = auto()
    COLON = auto()
    DOT = auto()
    # operators
    PLUS = auto()
    MINUS = auto()
    STAR = auto()
    SLASH = auto()
    SLASHSLASH = auto()
    PERCENT = auto()
    ASSIGN = auto()
    PLUS_ASSIGN = auto()
    MINUS_ASSIGN = auto()
    STAR_ASSIGN = auto()
    SLASH_ASSIGN = auto()
    EQ = auto()
    NE = auto()
    LT = auto()
    LE = auto()
    GT = auto()
    GE = auto()
    EOF = auto()


KEYWORDS = {
    "let": T.LET,
    "fn": T.FN,
    "return": T.RETURN,
    "if": T.IF,
    "else": T.ELSE,
    "while": T.WHILE,
    "for": T.FOR,
    "break": T.BREAK,
    "continue": T.CONTINUE,
    "true": T.TRUE,
    "false": T.FALSE,
    "nil": T.NIL,
    "and": T.AND,
    "or": T.OR,
    "not": T.NOT,
    "print": T.PRINT,
}

# Longest operators first so that "==" wins over "=".
OPERATORS = [
    ("//", T.SLASHSLASH),
    ("==", T.EQ),
    ("!=", T.NE),
    ("<=", T.LE),
    (">=", T.GE),
    ("+=", T.PLUS_ASSIGN),
    ("-=", T.MINUS_ASSIGN),
    ("*=", T.STAR_ASSIGN),
    ("/=", T.SLASH_ASSIGN),
    ("(", T.LPAREN),
    (")", T.RPAREN),
    ("{", T.LBRACE),
    ("}", T.RBRACE),
    ("[", T.LBRACKET),
    ("]", T.RBRACKET),
    (",", T.COMMA),
    (";", T.SEMI),
    (":", T.COLON),
    (".", T.DOT),
    ("+", T.PLUS),
    ("-", T.MINUS),
    ("*", T.STAR),
    ("/", T.SLASH),
    ("%", T.PERCENT),
    ("=", T.ASSIGN),
    ("<", T.LT),
    (">", T.GT),
]

ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "\\": "\\", '"': '"', "0": "\0"}


@dataclass(frozen=True)
class Token:
    kind: T
    text: str
    value: object
    line: int
    column: int

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return f"Token({self.kind.name}, {self.text!r}, {self.line}:{self.column})"


class Lexer:
    def __init__(self, source: str):
        self.src = source
        self.pos = 0
        self.line = 1
        self.col = 1

    def error(self, msg: str) -> LexError:
        return LexError(msg, self.line, self.col)

    def peek(self, offset: int = 0) -> str:
        i = self.pos + offset
        return self.src[i] if i < len(self.src) else ""

    def advance(self) -> str:
        ch = self.src[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def skip_trivia(self) -> None:
        while self.pos < len(self.src):
            ch = self.peek()
            if ch in " \t\r\n":
                self.advance()
            elif ch == "#":
                while self.pos < len(self.src) and self.peek() != "\n":
                    self.advance()
            elif ch == "/" and self.peek(1) == "*":
                start_line, start_col = self.line, self.col
                self.advance()
                self.advance()
                while True:
                    if self.pos >= len(self.src):
                        raise LexError("unterminated block comment", start_line, start_col)
                    if self.peek() == "*" and self.peek(1) == "/":
                        self.advance()
                        self.advance()
                        break
                    self.advance()
            else:
                break

    def tokens(self) -> list[Token]:
        out: list[Token] = []
        while True:
            self.skip_trivia()
            if self.pos >= len(self.src):
                out.append(Token(T.EOF, "", None, self.line, self.col))
                return out
            out.append(self.next_token())

    def next_token(self) -> Token:
        line, col = self.line, self.col
        ch = self.peek()
        if ch.isdigit():
            return self.number(line, col)
        if ch.isalpha() or ch == "_":
            start = self.pos
            while self.peek().isalnum() or self.peek() == "_":
                self.advance()
            text = self.src[start:self.pos]
            kind = KEYWORDS.get(text, T.IDENT)
            return Token(kind, text, text if kind is T.IDENT else None, line, col)
        if ch == '"':
            return self.string(line, col)
        for text, kind in OPERATORS:
            if self.src.startswith(text, self.pos):
                for _ in text:
                    self.advance()
                return Token(kind, text, None, line, col)
        raise self.error(f"unexpected character {ch!r}")

    def number(self, line: int, col: int) -> Token:
        start = self.pos
        while self.peek().isdigit() or self.peek() == "_":
            self.advance()
        is_float = False
        if self.peek() == "." and self.peek(1).isdigit():
            is_float = True
            self.advance()
            while self.peek().isdigit() or self.peek() == "_":
                self.advance()
        if self.peek() in ("e", "E") and (self.peek(1).isdigit() or (self.peek(1) in "+-" and self.peek(2).isdigit())):
            is_float = True
            self.advance()
            if self.peek() in "+-":
                self.advance()
            while self.peek().isdigit():
                self.advance()
        text = self.src[start:self.pos]
        if text.endswith("_") or "__" in text:
            raise LexError(f"malformed number {text!r}", line, col)
        if self.peek().isalpha() or self.peek() == "_":
            raise LexError(f"malformed number {text + self.peek()!r}", line, col)
        clean = text.replace("_", "")
        value: object = float(clean) if is_float else int(clean)
        return Token(T.NUMBER, text, value, line, col)

    def string(self, line: int, col: int) -> Token:
        start = self.pos
        self.advance()  # opening quote
        parts: list[str] = []
        while True:
            if self.pos >= len(self.src):
                raise LexError("unterminated string", line, col)
            ch = self.advance()
            if ch == '"':
                break
            if ch == "\n":
                raise LexError("unterminated string", line, col)
            if ch == "\\":
                if self.pos >= len(self.src):
                    raise LexError("unterminated string", line, col)
                esc = self.advance()
                if esc == "u":
                    digits = "".join(self.advance() for _ in range(4) if self.pos < len(self.src))
                    try:
                        parts.append(chr(int(digits, 16)))
                    except ValueError:
                        raise LexError(f"bad unicode escape \\u{digits}", self.line, self.col) from None
                    continue
                if esc not in ESCAPES:
                    raise LexError(f"unknown escape \\{esc}", self.line, self.col - 2)
                parts.append(ESCAPES[esc])
            else:
                parts.append(ch)
        value = "".join(parts)
        return Token(T.STRING, self.src[start:self.pos], value, line, col)


def tokenize(source: str) -> list[Token]:
    return Lexer(source).tokens()
