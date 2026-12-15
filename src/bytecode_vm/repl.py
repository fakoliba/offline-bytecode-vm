"""Interactive read-eval-print loop.

Globals persist between entries. A line that is a bare expression has its
value printed. Unfinished input (open brackets or braces) continues on the
next line.
"""

from __future__ import annotations

import sys
from typing import Callable, TextIO

from .compiler import Compiler
from .errors import ParseError, TinyError
from .lexer import T, tokenize
from .parser import Parser
from .values import to_repr
from .vm import VM

PROMPT = "tiny> "
CONTINUE = "....> "


def needs_more(text: str) -> bool:
    """True when brackets are unbalanced, so the entry is incomplete."""
    try:
        toks = tokenize(text)
    except TinyError as e:
        return "unterminated" in e.message and "string" not in e.message
    depth = 0
    for t in toks:
        if t.kind in (T.LPAREN, T.LBRACE, T.LBRACKET):
            depth += 1
        elif t.kind in (T.RPAREN, T.RBRACE, T.RBRACKET):
            depth -= 1
    return depth > 0


def evaluate(vm: VM, text: str, out: TextIO) -> None:
    """Compile and run one entry against ``vm``'s persistent globals."""
    source = text
    parser = Parser(tokenize(source))
    try:
        program = parser.program()
    except ParseError:
        # Retry as a bare expression (missing trailing ';').
        program = Parser(tokenize(source.rstrip().rstrip(";") + ";")).program()
    from . import ast as A

    if len(program.body) == 1 and isinstance(program.body[0], A.ExprStmt):
        expr = program.body[0].expr
        if not isinstance(expr, A.Assign):
            program.body[0] = A.Let(expr.line, "_", expr)
            code = Compiler().compile_program(program)
            vm.run(code)
            value = vm.globals.get("_")
            if value is not None:
                out.write(to_repr(value) + "\n")
            return
    vm.run(Compiler().compile_program(program))


def run_repl(read: Callable[[str], str] = input, out: TextIO | None = None) -> int:
    out = out if out is not None else sys.stdout
    vm = VM(out=out)
    buffer = ""
    while True:
        try:
            line = read(CONTINUE if buffer else PROMPT)
        except (EOFError, KeyboardInterrupt):
            out.write("\n")
            return 0
        if not buffer and line.strip() in (":quit", ":q", "exit"):
            return 0
        buffer = buffer + line + "\n"
        if needs_more(buffer):
            continue
        text, buffer = buffer, ""
        if not text.strip():
            continue
        try:
            evaluate(vm, text, out)
        except TinyError as e:
            out.write(str(e) + "\n")
