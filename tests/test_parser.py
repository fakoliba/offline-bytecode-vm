import unittest

from helpers import *  # noqa: F401,F403
from bytecode_vm import ast as A
from bytecode_vm.errors import ParseError
from bytecode_vm.parser import parse


def expr(src):
    stmt = parse(src + ";").body[0]
    return stmt.expr


class ParserTests(unittest.TestCase):
    def test_precedence(self):
        e = expr("1 + 2 * 3")
        self.assertIsInstance(e, A.Binary)
        self.assertEqual(e.op, "+")
        self.assertEqual(e.right.op, "*")

    def test_left_associative(self):
        e = expr("10 - 3 - 2")
        self.assertEqual(e.left.op, "-")
        self.assertEqual(e.right.value, 2)

    def test_assignment_right_associative(self):
        e = expr("a = b = 1")
        self.assertIsInstance(e.value, A.Assign)

    def test_compound_assignment(self):
        e = expr("x += 2")
        self.assertEqual(e.op, "+")

    def test_invalid_assignment_target(self):
        with self.assertRaises(ParseError):
            parse("1 + 2 = 3;")

    def test_logical_precedence(self):
        e = expr("a or b and c")
        self.assertEqual(e.op, "or")
        self.assertEqual(e.right.op, "and")

    def test_not_binds_looser_than_comparison(self):
        e = expr("not a == b")
        self.assertIsInstance(e, A.Unary)
        self.assertIsInstance(e.operand, A.Binary)

    def test_call_index_attribute_chain(self):
        e = expr("a.b[1](2)")
        self.assertIsInstance(e, A.Call)
        self.assertIsInstance(e.callee, A.Index)
        self.assertIsInstance(e.callee.obj, A.Attribute)

    def test_list_and_map_literals_allow_trailing_comma(self):
        self.assertEqual(len(expr("[1, 2,]").items), 2)
        self.assertEqual(len(expr('x = {"a": 1, "b": 2,}').value.pairs), 2)

    def test_function_declaration(self):
        decl = parse("fn add(a, b) { return a + b; }").body[0]
        self.assertIsInstance(decl, A.FnDecl)
        self.assertEqual(decl.func.params, ["a", "b"])

    def test_duplicate_parameter(self):
        with self.assertRaises(ParseError):
            parse("fn f(a, a) {}")

    def test_break_outside_loop(self):
        with self.assertRaises(ParseError):
            parse("break;")

    def test_break_inside_function_inside_loop_is_rejected(self):
        with self.assertRaises(ParseError):
            parse("while (true) { fn f() { break; } }")

    def test_return_outside_function(self):
        with self.assertRaises(ParseError):
            parse("return 1;")

    def test_for_in(self):
        stmt = parse("for (x in xs) print(x);").body[0]
        self.assertIsInstance(stmt, A.ForIn)
        self.assertEqual(stmt.var, "x")

    def test_c_style_for_with_empty_clauses(self):
        stmt = parse("for (;;) break;").body[0]
        self.assertIsInstance(stmt, A.For)
        self.assertIsNone(stmt.cond)

    def test_if_expression(self):
        e = expr("x = if (a) 1 else 2")
        self.assertIsInstance(e.value, A.Conditional)

    def test_missing_semicolon_reports_line(self):
        with self.assertRaises(ParseError) as cm:
            parse("let a = 1;\nlet b = 2\nlet c = 3;")
        self.assertEqual(cm.exception.line, 3)

    def test_unclosed_brace(self):
        with self.assertRaises(ParseError) as cm:
            parse("fn f() {\n  let x = 1;\n")
        self.assertIn("unclosed", str(cm.exception))

    def test_dump_is_readable(self):
        text = A.dump(parse("let x = 1 + 2;"))
        self.assertIn("Let name='x'", text)
        self.assertIn("Binary op='+'", text)


if __name__ == "__main__":
    unittest.main()
