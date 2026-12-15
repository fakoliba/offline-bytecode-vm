"""Tiny: a small language compiled to bytecode and run on a stack VM.

Typical use::

    from bytecode_vm import compile_source, VM
    code = compile_source('print(1 + 2);')
    VM().run(code)
"""

from .compiler import compile_source
from .errors import (
    AssemblyError,
    CompileError,
    FormatError,
    LexError,
    ParseError,
    StepLimitExceeded,
    TinyError,
    VerifyError,
    VMRuntimeError,
)
from .vm import VM, run_source

__version__ = "0.1.0"

__all__ = [
    "VM",
    "compile_source",
    "run_source",
    "TinyError",
    "LexError",
    "ParseError",
    "CompileError",
    "AssemblyError",
    "FormatError",
    "VerifyError",
    "VMRuntimeError",
    "StepLimitExceeded",
    "__version__",
]
