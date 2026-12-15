import unittest

from helpers import run, run_both
from bytecode_vm.errors import VMRuntimeError


class BuiltinTests(unittest.TestCase):
    def test_conversions(self):
        run_both(self, 'print(str(12) + "!", num("3.5") + 1, int("42"), int(3.9), bool(nil), type([]), type(len));',
                 "12! 4.5 42 3 false list function\n")

    def test_repr(self):
        run_both(self, 'print(repr("a\\"b"), repr(1));', '"a\\"b" 1\n')

    def test_math(self):
        run_both(self, "print(abs(-3), min(3, 1, 2), max([4, 9]), floor(2.7), ceil(2.1), round(2.5), round(3.14159, 2), sqrt(16), sqrt(2) > 1.41);",
                 "3 1 9 2 3 2 3.14 4 true\n")

    def test_range(self):
        run_both(self, "print(range(3), range(1, 4), range(10, 0, -3));", "[0, 1, 2] [1, 2, 3] [10, 7, 4, 1]\n")

    def test_range_errors(self):
        with self.assertRaises(VMRuntimeError):
            run("range(1, 2, 0);")
        with self.assertRaises(VMRuntimeError):
            run("range(10000000);")

    def test_list_helpers(self):
        src = """
        let xs = [3, 1, 2];
        push(xs, 5); insert(xs, 0, 9);
        print(copy(xs), pop(xs), remove_at(xs, 0), xs);
        print(slice([1, 2, 3, 4], 1, 3), slice("hello", 1), reverse([1, 2]), reverse("ab"));
        print(index_of([1, 2, 3], 2), index_of([1], 7), contains([1, 2], 2), contains({"a": 1}, "a"));
        print(join([1, "a", nil], "-"), sum([1, 2, 3.5]));
        """
        run_both(self, src, "[9, 3, 1, 2, 5] 5 9 [3, 1, 2]\n[2, 3] ello [2, 1] ba\n1 -1 true true\n1-a-nil 6.5\n")

    def test_higher_order(self):
        src = """
        let xs = range(1, 6);
        print(map(fn(x) { return x * x; }, xs));
        print(filter(fn(x) { return x % 2 == 1; }, xs));
        print(reduce(fn(a, b) { return a + b; }, xs), reduce(fn(a, b) { return a * b; }, xs, 10));
        """
        run_both(self, src, "[1, 4, 9, 16, 25]\n[1, 3, 5]\n15 1200\n")

    def test_sort_is_stable_and_supports_key(self):
        src = """
        print(sort([3, 1, 2]), sort(["b", "a"]));
        let people = [["al", 30], ["bo", 25], ["cy", 30], ["di", 25]];
        print(map(fn(p) { return p[0]; }, sort(people, fn(p) { return p[1]; })));
        """
        run_both(self, src, '[1, 2, 3] ["a", "b"]\n["bo", "di", "al", "cy"]\n')

    def test_sort_does_not_mutate(self):
        run_both(self, "let xs = [2, 1]; let ys = sort(xs); print(xs, ys);", "[2, 1] [1, 2]\n")

    def test_sort_mixed_types_fails(self):
        with self.assertRaises(VMRuntimeError):
            run('sort([1, "a"]);')

    def test_callback_errors_propagate(self):
        with self.assertRaises(VMRuntimeError) as cm:
            run("map(fn(x) {\n  return x / 0;\n}, [1]);")
        self.assertIn("division by zero", str(cm.exception))
        self.assertEqual(cm.exception.line, 2)

    def test_map_helpers(self):
        src = """
        let m = {"a": 1, "b": 2};
        print(keys(m), values(m), has(m, "a"), get(m, "z", 0), get(m, "a"));
        print(delete(m, "a"), delete(m, "a"), m);
        """
        run_both(self, src, '["a", "b"] [1, 2] true 0 1\ntrue false {"b": 2}\n')

    def test_string_helpers(self):
        src = """
        print(split("a,b,,c", ","), split("a b  c"), split("ab", ""));
        print(upper("hi"), lower("HI"), trim("  x "), replace("aaa", "a", "b"));
        print(starts_with("hello", "he"), ends_with("hello", "lo"), chr(65), ord("A"));
        print(format("{} + {} = {}", 1, 2, 3), format("{{literal}}"));
        """
        run_both(self, src, '["a", "b", "", "c"] ["a", "b", "c"] ["a", "b"]\nHI hi x bbb\ntrue true A 65\n1 + 2 = 3 {literal}\n')

    def test_format_arg_shortage(self):
        with self.assertRaises(VMRuntimeError):
            run('format("{} {}", 1);')

    def test_copy_is_shallow(self):
        run_both(self, "let a = [[1]]; let b = copy(a); push(b, 2); push(b[0], 9); print(a, b);", "[[1, 9]] [[1, 9], 2]\n")

    def test_clock_is_deterministic(self):
        src = "let t = clock(); print(t > 0);"
        self.assertEqual(run(src, max_steps=10_000), "true\n")
        self.assertEqual(run(src, max_steps=10_000), run(src, max_steps=10_000))

    def test_variadic_upper_limits(self):
        with self.assertRaises(VMRuntimeError) as cm:
            run("round(1, 2, 3);")
        self.assertIn("at most 2", str(cm.exception))

    def test_builtins_can_be_shadowed(self):
        run_both(self, "fn len(x) { return 99; } print(len([1]));", "99\n")


if __name__ == "__main__":
    unittest.main()
