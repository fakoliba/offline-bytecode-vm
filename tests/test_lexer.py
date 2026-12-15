import unittest

from helpers import *  # noqa: F401,F403
from bytecode_vm.errors import LexError
from bytecode_vm.lexer import T, tokenize


def kinds(src):
    return [t.kind for t in tokenize(src)][:-1]


class LexerTests(unittest.TestCase):
    def test_numbers(self):
        toks = tokenize("1 2.5 1_000 3e2 4.5e-1")
        self.assertEqual([t.value for t in toks[:-1]], [1, 2.5, 1000, 300.0, 0.45])
        self.assertIsInstance(toks[0].value, int)

    def test_member_access_after_integer_is_not_float(self):
        self.assertEqual(kinds("1.x"), [T.NUMBER, T.DOT, T.IDENT])

    def test_malformed_numbers(self):
        for src in ["1_", "1__0", "12abc"]:
            with self.subTest(src=src), self.assertRaises(LexError):
                tokenize(src)

    def test_strings_and_escapes(self):
        toks = tokenize(r'"a\nb" "q\"" "\u0041"')
        self.assertEqual([t.value for t in toks[:-1]], ["a\nb", 'q"', "A"])
        self.assertEqual(toks[0].text, r'"a\nb"')

    def test_unterminated_string_reports_start(self):
        with self.assertRaises(LexError) as cm:
            tokenize('let x = 1;\nlet s = "abc')
        self.assertEqual(cm.exception.line, 2)
        self.assertEqual(cm.exception.column, 9)

    def test_unknown_escape(self):
        with self.assertRaises(LexError):
            tokenize(r'"\q"')

    def test_keywords_and_identifiers(self):
        self.assertEqual(kinds("let letter fn fnord"), [T.LET, T.IDENT, T.FN, T.IDENT])

    def test_longest_operator_wins(self):
        self.assertEqual(kinds("== = <= < // / += !="), [T.EQ, T.ASSIGN, T.LE, T.LT, T.SLASHSLASH, T.SLASH, T.PLUS_ASSIGN, T.NE])

    def test_comments(self):
        self.assertEqual(kinds("1 # line\n/* block\n */ 2"), [T.NUMBER, T.NUMBER])

    def test_unterminated_block_comment(self):
        with self.assertRaises(LexError):
            tokenize("/* never ends")

    def test_line_and_column_tracking(self):
        toks = tokenize("a\n  b")
        self.assertEqual((toks[1].line, toks[1].column), (2, 3))

    def test_unexpected_character(self):
        with self.assertRaises(LexError) as cm:
            tokenize("let x = 1 @ 2;")
        self.assertIn("'@'", str(cm.exception))
        self.assertEqual(cm.exception.column, 11)


if __name__ == "__main__":
    unittest.main()
