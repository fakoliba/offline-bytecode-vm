import io
import os
import tempfile
import unittest

from helpers import run
from bytecode_vm.cli import main
from bytecode_vm.compiler import compile_source
from bytecode_vm.debugger import Debugger, DebuggerQuit, Profiler, Tracer
from bytecode_vm.opcodes import Op
from bytecode_vm.repl import needs_more, run_repl
from bytecode_vm.vm import VM

EXAMPLES = os.path.join(os.path.dirname(__file__), "..", "examples")


def cli(*argv):
    out, err = io.StringIO(), io.StringIO()
    code = main(list(argv), out=out, err=err)
    return code, out.getvalue(), err.getvalue()


class TracerProfilerTests(unittest.TestCase):
    def test_tracer_writes_each_instruction(self):
        trace = io.StringIO()
        vm = VM(out=io.StringIO())
        vm.trace_hook = Tracer(trace)
        vm.run(compile_source("print(1 + 2);"))
        lines = trace.getvalue().splitlines()
        self.assertEqual(len(lines), 6)  # CONST CONST ADD PRINT NIL RETURN
        self.assertIn("ADD", lines[2])
        self.assertIn("[<fn <script>>, 1, 2]", lines[2])

    def test_tracer_limit(self):
        trace = io.StringIO()
        vm = VM(out=io.StringIO())
        vm.trace_hook = Tracer(trace, limit=3)
        vm.run(compile_source("let i = 0; while (i < 10) i += 1;"))
        self.assertEqual(len(trace.getvalue().splitlines()), 3)

    def test_profiler_counts(self):
        vm = VM(out=io.StringIO())
        prof = Profiler()
        vm.trace_hook = prof
        vm.run(compile_source("fn f(x) { return x; }\nfor (i in range(4)) f(i);"))
        p = prof.profile
        self.assertEqual(p.calls["f"], 4)
        self.assertEqual(p.ops[Op.CALL], 5)  # range + 4 calls of f
        self.assertEqual(p.total, sum(p.ops.values()))
        self.assertIn("calls per function", p.report())


class DebuggerTests(unittest.TestCase):
    def run_debug(self, src, commands, breakpoints=()):
        out = io.StringIO()
        it = iter(commands)
        vm = VM(out=out)
        dbg = Debugger(lambda: next(it), out, set(breakpoints))
        vm.trace_hook = dbg
        try:
            vm.run(compile_source(src))
        except DebuggerQuit:
            out.write("<quit>\n")
        return out.getvalue(), dbg

    def test_breakpoint_and_locals(self):
        src = "fn f(a) {\n  let b = a * 2;\n  return b;\n}\nprint(f(21));"
        text, dbg = self.run_debug(src, ["locals", "c"], breakpoints={3})
        self.assertIn("paused at f line 3", text)
        self.assertIn("a=21, b=42", text)
        self.assertTrue(text.endswith("42\n"))
        self.assertEqual(dbg.pauses, 1)

    def test_breakpoint_in_loop_hits_each_iteration(self):
        src = "let s = 0;\nfor (i in range(3)) {\n  s += i;\n}\nprint(s);"
        _, dbg = self.run_debug(src, ["c"] * 10, breakpoints={3})
        self.assertEqual(dbg.pauses, 3)

    def test_step_and_quit(self):
        text, dbg = self.run_debug("print(1);\nprint(2);", ["s", "s", "q"], breakpoints={1})
        self.assertEqual(dbg.pauses, 3)
        self.assertIn("<quit>", text)
        self.assertIn("(PRINT)\n1\npaused at <script> line 2", text)  # first print ran
        self.assertFalse(text.split("line 2")[1].count("\n2\n"))     # second never did

    def test_next_moves_by_line(self):
        text, _ = self.run_debug("let a = 1;\nlet b = 2;\nlet c = 3;", ["n", "globals", "c"], breakpoints={1})
        self.assertIn("paused at <script> line 2", text)
        self.assertIn("a=1", text)

    def test_where_and_stack(self):
        src = "fn g() {\n  return 1;\n}\nfn h() { return g(); }\nh();"
        text, _ = self.run_debug(src, ["where", "stack", "c"], breakpoints={2})
        self.assertIn("  g line 2", text)
        self.assertIn("  h line", text)
        self.assertIn("[<fn g>]", text)


class CliTests(unittest.TestCase):
    def test_run_example(self):
        code, out, _ = cli("run", os.path.join(EXAMPLES, "sieve.tiny"))
        self.assertEqual(code, 0)
        self.assertIn("25 primes below 100", out)

    def test_run_all_examples_with_and_without_optimizer(self):
        for name in sorted(os.listdir(EXAMPLES)):
            path = os.path.join(EXAMPLES, name)
            with self.subTest(name=name):
                plain = cli("run", path)
                optimized = cli("run", "-O", path)
                self.assertEqual(plain[0], 0, plain[2])
                self.assertEqual(plain[1], optimized[1])

    def test_compile_then_run_tbc(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "p.tiny")
            with open(src, "w") as f:
                f.write("print(\"from file\");")
            tbc = os.path.join(d, "p.tbc")
            self.assertEqual(cli("compile", src, "-o", tbc)[0], 0)
            code, out, _ = cli("run", tbc)
            self.assertEqual((code, out), (0, "from file\n"))
            self.assertIn("ok: 1 function(s) verified", cli("verify", tbc)[1])

    def test_asm_command(self):
        with tempfile.TemporaryDirectory() as d:
            tbc = os.path.join(d, "sq.tbc")
            self.assertEqual(cli("asm", os.path.join(EXAMPLES, "square.tasm"), "-o", tbc)[0], 0)
            self.assertEqual(cli("run", tbc)[1], "49\n")

    def test_disasm_tokens_ast_to_asm(self):
        path = os.path.join(EXAMPLES, "fib.tiny")
        self.assertIn("== fib (arity 1", cli("disasm", path)[1])
        self.assertIn("IDENT\tfib", cli("tokens", path)[1])
        self.assertIn("FnDecl", cli("ast", path)[1])
        self.assertIn('.func "fib" 1', cli("to-asm", path)[1])

    def test_runtime_error_exit_code_and_trace(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "bad.tiny")
            with open(src, "w") as f:
                f.write("fn f() {\n  return nope;\n}\nf();\n")
            code, _, err = cli("run", src)
            self.assertEqual(code, 1)
            self.assertIn("runtime error at line 2: undefined variable 'nope'", err)
            self.assertIn("in <script> (line 4)", err)

    def test_syntax_error_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "bad.tiny")
            with open(src, "w") as f:
                f.write("let = ;")
            code, _, err = cli("run", src)
            self.assertEqual(code, 1)
            self.assertIn("syntax error at line 1", err)

    def test_missing_file_and_usage(self):
        self.assertEqual(cli("run", "/nonexistent/x.tiny")[0], 2)
        self.assertEqual(cli()[0], 2)

    def test_max_steps_flag(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "loop.tiny")
            with open(src, "w") as f:
                f.write("while (true) {}")
            code, _, err = cli("run", "--max-steps", "500", src)
            self.assertEqual(code, 1)
            self.assertIn("step limit", err)

    def test_trace_and_profile_go_to_stderr(self):
        path = os.path.join(EXAMPLES, "square.tasm")
        code, out, err = cli("run", "--trace", path)
        self.assertEqual(out, "49\n")
        self.assertIn("MUL", err)
        code, out, err = cli("profile", path)
        self.assertIn("instructions executed:", err)


class ReplTests(unittest.TestCase):
    def repl(self, lines):
        it = iter(lines)

        def read(prompt):
            try:
                return next(it)
            except StopIteration:
                raise EOFError

        out = io.StringIO()
        run_repl(read, out)
        return out.getvalue()

    def test_expressions_echo_and_globals_persist(self):
        out = self.repl(["let x = 4;", "x * 2", '"s"', "print(x);"])
        self.assertEqual(out, '8\n"s"\n4\n\n')

    def test_multiline_entry(self):
        out = self.repl(["fn f(a) {", "  return a + 1;", "}", "f(1)"])
        self.assertEqual(out, "2\n\n")

    def test_errors_do_not_end_session(self):
        out = self.repl(["1 / 0", "let y = 1;", "y"])
        self.assertIn("division by zero", out)
        self.assertTrue(out.endswith("1\n\n"))

    def test_needs_more(self):
        self.assertTrue(needs_more("fn f() {"))
        self.assertTrue(needs_more("[1,"))
        self.assertFalse(needs_more("print(1);"))

    def test_quit(self):
        self.assertEqual(self.repl([":quit", "print(1);"]), "")


if __name__ == "__main__":
    unittest.main()
