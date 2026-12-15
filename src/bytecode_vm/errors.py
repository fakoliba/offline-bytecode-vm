"""Error types shared by every stage of the toolchain.

Each error carries an optional source line (and column when known) so that
messages can point at the offending code.
"""

from __future__ import annotations


class TinyError(Exception):
    """Base class for all errors raised by the toolchain."""

    stage = "error"

    def __init__(self, message: str, line: int | None = None, column: int | None = None):
        super().__init__(message)
        self.message = message
        self.line = line
        self.column = column

    def location(self) -> str:
        if self.line is None:
            return ""
        if self.column is None:
            return f"line {self.line}"
        return f"line {self.line}, column {self.column}"

    def __str__(self) -> str:
        loc = self.location()
        if loc:
            return f"{self.stage} at {loc}: {self.message}"
        return f"{self.stage}: {self.message}"


class LexError(TinyError):
    stage = "syntax error"


class ParseError(TinyError):
    stage = "syntax error"


class CompileError(TinyError):
    stage = "compile error"


class AssemblyError(TinyError):
    stage = "assembly error"


class FormatError(TinyError):
    """Raised when a serialized bytecode file is malformed."""

    stage = "format error"


class VerifyError(TinyError):
    stage = "verify error"


class VMRuntimeError(TinyError):
    """Raised when a program fails while executing.

    ``trace`` holds a list of ``(function_name, line)`` pairs from the
    innermost frame outwards.
    """

    stage = "runtime error"

    def __init__(self, message: str, line: int | None = None, trace: list[tuple[str, int | None]] | None = None):
        super().__init__(message, line)
        self.trace = trace or []

    def format_trace(self) -> str:
        lines = [str(self)]
        for name, line in self.trace:
            where = f"line {line}" if line is not None else "unknown line"
            lines.append(f"  in {name} ({where})")
        return "\n".join(lines)


class StepLimitExceeded(VMRuntimeError):
    """Raised when execution exceeds the configured instruction budget."""
