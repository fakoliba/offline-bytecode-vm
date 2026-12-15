import io
import unittest

from helpers import run
from bytecode_vm.compiler import compile_source
from bytecode_vm.errors import CompileError, ParseError, StepLimitExceeded, VMRuntimeError
from bytecode_vm.vm import VM


class RuntimeErrorTests(unittest.TestCase):
    def assertRuntime(self, src, message, line=None):
        with self.assertRaises(VMRuntimeError) as cm:
            run(src)
        self.assertIn(message, str(cm.exception))
        if line is not None:
            self.assertEqual(cm.exception.line, line)
        return cm.exception

    def test_undefined_variable_reports_line(self):
        self.assertRuntime("let a = 1;\nprint(a);\nprint(b);", "undefined variable 'b'", 3)

    def test_assignment_to_undefined_global(self):
        self.assertRuntime("nope = 1;", "assignment to undefined variable 'nope'", 1)

    def test_type_errors(self):
        self.assertRuntime('print(1 + "a");', "unsupported operands for +: number and string")
        self.assertRuntime("print(-true);", "cannot negate a bool value")
        self.assertRuntime('print(1 < "2");', "cannot compare number and string")
        self.assertRuntime("print(true + 1);", "unsupported operands")

    def test_division_by_zero(self):
        self.assertRuntime("let z = 0;\nprint(1 / z);", "division by zero", 2)
        self.assertRuntime("print(1 % 0);", "division by zero")

    def test_wrong_arity(self):
        self.assertRuntime("fn f(a) {} f(1, 2);", "f expects 1 argument(s), got 2")
        self.assertRuntime("len();", "len expects 1 argument(s), got 0")

    def test_call_non_function(self):
        self.assertRuntime("let x = 3; x();", "cannot call a number value")

    def test_index_errors(self):
        self.assertRuntime("[1, 2][5];", "index 5 out of range for length 2")
        self.assertRuntime('[1]["a"];', "index must be an integer")
        self.assertRuntime('let m = {"a": 1}; m["b"];', "key 'b' not found")
        self.assertRuntime("5[0];", "cannot index a number value")
        self.assertRuntime('let s = "x"; s[0] = "y";', "strings are immutable")
        self.assertRuntime("let m = {}; m[[1]] = 2;", "list cannot be used as a map key")

    def test_attribute_errors(self):
        self.assertRuntime("let m = {}; print(m.missing);", "map has no key 'missing'")
        self.assertRuntime("print((5).length);", "number has no attribute 'length'")

    def test_iterate_non_iterable(self):
        self.assertRuntime("for (x in 5) print(x);", "cannot iterate over a number value")

    def test_trace_lists_frames_innermost_first(self):
        src = "fn inner() {\n  return 1 / 0;\n}\nfn outer() {\n  return inner();\n}\nouter();"
        err = self.assertRuntime(src, "division by zero", 2)
        self.assertEqual(err.trace, [("inner", 2), ("outer", 5), ("<script>", 7)])
        self.assertIn("in outer (line 5)", err.format_trace())

    def test_stack_overflow(self):
        self.assertRuntime("fn f(n) { return f(n + 1); } f(0);", "stack overflow")

    def test_custom_frame_limit(self):
        src = "fn depth(n) { if (n == 0) return 0; return 1 + depth(n - 1); } print(depth(50));"
        with self.assertRaises(VMRuntimeError):
            run(src, max_frames=20)
        self.assertEqual(run(src, max_frames=100), "50\n")

    def test_step_limit(self):
        with self.assertRaises(StepLimitExceeded):
            run("while (true) {}", max_steps=1000)

    def test_native_error_carries_line(self):
        self.assertRuntime("let xs = [];\npop(xs);", "pop: pop from an empty list", 2)

    def test_error_builtin_and_assert(self):
        self.assertRuntime('error("boom");', "boom")
        self.assertRuntime('assert(1 == 2, "math broke");', "math broke")

    def test_vm_reusable_after_error(self):
        vm = VM(out=io.StringIO())
        with self.assertRaises(VMRuntimeError):
            vm.run(compile_source("1 / 0;"))
        vm.run(compile_source("print(1);"))
        self.assertEqual(vm.out.getvalue(), "1\n")


class CompileErrorTests(unittest.TestCase):
    def test_redeclare_in_same_scope(self):
        with self.assertRaises(CompileError) as cm:
            compile_source("{ let a = 1;\n let a = 2; }")
        self.assertEqual(cm.exception.line, 2)

    def test_global_redeclare_is_allowed(self):
        self.assertEqual(run("let a = 1; let a = 2; print(a);"), "2\n")

    def test_read_local_in_own_initializer(self):
        with self.assertRaises(CompileError):
            compile_source("{ let a = a; }")

    def test_syntax_error_line(self):
        with self.assertRaises(ParseError) as cm:
            compile_source("let x = 1;\n\nlet = 2;")
        self.assertEqual(cm.exception.line, 3)
        self.assertTrue(str(cm.exception).startswith("syntax error at line 3"))

    def test_too_many_locals(self):
        body = " ".join(f"let v{i} = {i};" for i in range(300))
        with self.assertRaises(CompileError):
            compile_source("fn f() { " + body + " }")


if __name__ == "__main__":
    unittest.main()
