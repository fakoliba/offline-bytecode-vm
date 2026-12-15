import unittest

from helpers import run
from bytecode_vm.compiler import compile_source
from bytecode_vm.opcodes import Op
from bytecode_vm.optimizer import Stats, optimize
from bytecode_vm.verifier import verify


def ops(code):
    return [ins.op for ins in code.instructions()]


class OptimizerTests(unittest.TestCase):
    def opt(self, src):
        stats = Stats()
        code = optimize(compile_source(src), stats)
        verify(code)
        return code, stats

    def test_constant_folding(self):
        code, stats = self.opt("print(2 * 3 + 4);")
        self.assertEqual(ops(code), [Op.CONST, Op.PRINT, Op.NIL, Op.RETURN])
        self.assertEqual(code.constants, [10])
        self.assertGreaterEqual(stats.passes["fold_constants"], 2)

    def test_string_folding(self):
        code, _ = self.opt('print("a" + "b");')
        self.assertIn("ab", code.constants)

    def test_negative_constants(self):
        code, _ = self.opt("print(-5 + 1);")
        self.assertEqual(code.constants, [-4])

    def test_division_by_zero_not_folded(self):
        code, _ = self.opt("print(1 / 0);")
        self.assertIn(Op.DIV, ops(code))

    def test_comparison_folding_removes_dead_branch(self):
        code, _ = self.opt('if (1 > 2) print("never"); else print("always");')
        self.assertNotIn("never", code.constants)
        self.assertNotIn(Op.JUMP_IF_FALSE, ops(code))
        self.assertEqual(run('if (1 > 2) print("never"); else print("always");', optimize=True), "always\n")

    def test_while_false_removed(self):
        code, _ = self.opt('while (false) { print("x"); } print("y");')
        self.assertEqual(code.constants, ["y"])

    def test_not_jump_folded(self):
        code, stats = self.opt("let a = 1; if (not a) print(1);")
        self.assertNotIn(Op.NOT, ops(code))
        self.assertIn(Op.JUMP_IF_TRUE, ops(code))
        self.assertEqual(stats.passes.get("fold_not_jumps"), 1)

    def test_unreachable_after_return(self):
        code, _ = self.opt("fn f() { return 1; } print(f());")
        inner = code.constants[[type(c).__name__ for c in code.constants].index("CodeObject")]
        self.assertEqual(ops(inner), [Op.CONST, Op.RETURN])

    def test_jump_threading(self):
        src = "let a = 1; let b = 2; if (a) { if (b) print(1); else print(2); } else print(3);"
        _, stats = self.opt(src)
        self.assertGreaterEqual(stats.passes.get("thread_jumps", 0), 1)
        self.assertEqual(run(src, optimize=True), "1\n")

    def test_never_folds_across_jump_target(self):
        # The "or" jump lands on the instruction after the second operand,
        # so the CONST/ADD pair must not be merged with the left side.
        src = "let x = nil; print((x or 2) + 3);"
        self.assertEqual(run(src, optimize=True), "5\n")

    def test_smaller_or_equal(self):
        src = open(__file__.replace("test_optimizer.py", "../examples/sieve.tiny")).read()
        stats = Stats()
        optimize(compile_source(src), stats)
        self.assertLessEqual(stats.bytes_after, stats.bytes_before)

    def test_does_not_mutate_input(self):
        code = compile_source("print(1 + 2);")
        before = bytes(code.code)
        optimize(code)
        self.assertEqual(bytes(code.code), before)

    def test_idempotent(self):
        once = optimize(compile_source(open(__file__.replace("test_optimizer.py", "../examples/fib.tiny")).read()))
        twice = optimize(once)
        self.assertEqual(bytes(once.code), bytes(twice.code))


if __name__ == "__main__":
    unittest.main()
