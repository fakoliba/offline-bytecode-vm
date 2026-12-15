import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from bytecode_vm.compiler import compile_source  # noqa: E402
from bytecode_vm.vm import VM  # noqa: E402


def run(source: str, optimize: bool = False, **vm_options) -> str:
    """Run a program and return everything it printed."""
    out = io.StringIO()
    code = compile_source(source, optimize=optimize)
    VM(out=out, **vm_options).run(code)
    return out.getvalue()


def run_both(testcase, source: str, expected: str) -> None:
    """Assert the program prints ``expected`` with and without the optimizer."""
    testcase.assertEqual(run(source), expected)
    testcase.assertEqual(run(source, optimize=True), expected)
