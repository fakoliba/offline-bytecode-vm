import unittest

from helpers import run, run_both


class ArithmeticTests(unittest.TestCase):
    def test_precedence(self):
        run_both(self, "print(1 + 2 * 3, (1 + 2) * 3, 10 - 4 - 3, -2 * 3);", "7 9 3 -6\n")

    def test_division(self):
        run_both(self, "print(7 / 2, 6 / 3, 7 // 2, -7 // 2, 7 % 3, -7 % 3);", "3.5 2 3 -4 1 2\n")

    def test_floats_print_cleanly(self):
        run_both(self, "print(0.1 + 0.2, 2.0, 1e20, 1.5);", "0.30000000000000004 2 1e+20 1.5\n")

    def test_big_integers(self):
        run_both(self, "print(pow(2, 100));", "1267650600228229401496703205376\n")

    def test_string_concat_and_repeat(self):
        run_both(self, 'print("ab" + "cd", "-" * 3);', "abcd ---\n")

    def test_comparisons(self):
        run_both(self, 'print(1 < 2, 2 <= 2, 3 > 4, "a" < "b", 1 == 1.0, 1 != 2);', "true true false true true true\n")

    def test_equality_across_types(self):
        run_both(self, 'print(1 == "1", nil == false, true == 1, [1, 2] == [1, 2], {"a": 1} == {"a": 1});', "false false false true true\n")


class LogicTests(unittest.TestCase):
    def test_truthiness(self):
        run_both(self, 'print(not nil, not false, not 0, not "", not []);', "true true false false false\n")

    def test_short_circuit_values(self):
        run_both(self, 'print(nil or "x", 0 or "x", false and 1, 1 and 2);', "x 0 false 2\n")

    def test_short_circuit_skips_evaluation(self):
        src = """
        let calls = 0;
        fn bump() { calls += 1; return true; }
        false and bump();
        true or bump();
        true and bump();
        print(calls);
        """
        run_both(self, src, "1\n")

    def test_if_expression(self):
        run_both(self, 'let x = 5; print(if (x > 3) "big" else "small");', "big\n")


class VariableTests(unittest.TestCase):
    def test_globals_and_assignment_value(self):
        run_both(self, "let a = 1; let b = a = 5; print(a, b);", "5 5\n")

    def test_block_scope_shadowing(self):
        src = "let x = 1; { let x = 2; print(x); { let x = 3; print(x); } print(x); } print(x);"
        run_both(self, src, "2\n3\n2\n1\n")

    def test_uninitialized_let_is_nil(self):
        run_both(self, "let x; print(x);", "nil\n")

    def test_compound_assignment(self):
        run_both(self, "let x = 10; x += 5; x -= 3; x *= 2; x /= 4; print(x);", "6\n")

    def test_compound_assignment_on_index_evaluates_target_once(self):
        src = """
        let n = 0;
        let xs = [10, 20];
        fn idx() { n += 1; return 1; }
        xs[idx()] += 5;
        print(xs, n);
        """
        run_both(self, src, "[10, 25] 1\n")


class ControlFlowTests(unittest.TestCase):
    def test_nested_if_else(self):
        src = """
        fn grade(n) {
          if (n >= 90) return "A";
          else if (n >= 80) return "B";
          else { if (n >= 70) return "C"; return "F"; }
        }
        print(grade(95), grade(85), grade(75), grade(10));
        """
        run_both(self, src, "A B C F\n")

    def test_while_loop(self):
        run_both(self, "let i = 0; let s = 0; while (i < 5) { s += i; i += 1; } print(s);", "10\n")

    def test_nested_loops_with_break_and_continue(self):
        src = """
        let out = [];
        for (let i = 0; i < 4; i += 1) {
          if (i == 1) continue;
          let j = 0;
          while (true) {
            j += 1;
            if (j > i) break;
            if (j == 2) continue;
            push(out, i * 10 + j);
          }
        }
        print(out);
        """
        run_both(self, src, "[21, 31, 33]\n")

    def test_continue_in_for_runs_step(self):
        run_both(self, "let s = 0; for (let i = 0; i < 6; i += 1) { if (i % 2 == 0) continue; s += i; } print(s);", "9\n")

    def test_for_in_over_list_string_and_map(self):
        src = 'for (x in [1, 2]) print(x); for (c in "ab") print(c); for (k in {"k": 1}) print(k);'
        run_both(self, src, "1\n2\na\nb\nk\n")

    def test_for_in_break_inside_function(self):
        src = """
        fn first_even(xs) { for (x in xs) { if (x % 2 == 0) return x; } return nil; }
        print(first_even([1, 3, 4, 6]), first_even([1]));
        """
        run_both(self, src, "4 nil\n")

    def test_locals_inside_loop_body_are_popped(self):
        src = """
        fn f() {
          let total = 0;
          for (let i = 0; i < 100; i += 1) { let a = i; let b = a * 2; if (b > 10) continue; total += b; }
          return total;
        }
        print(f());
        """
        run_both(self, src, "30\n")

    def test_while_false_never_runs(self):
        run_both(self, 'while (false) print("no"); print("done");', "done\n")


class FunctionTests(unittest.TestCase):
    def test_recursion(self):
        src = "fn fact(n) { if (n <= 1) return 1; return n * fact(n - 1); } print(fact(20));"
        run_both(self, src, "2432902008176640000\n")

    def test_mutual_recursion_through_globals(self):
        src = """
        fn is_even(n) { if (n == 0) return true; return is_odd(n - 1); }
        fn is_odd(n) { if (n == 0) return false; return is_even(n - 1); }
        print(is_even(10), is_odd(7));
        """
        run_both(self, src, "true true\n")

    def test_local_recursive_function(self):
        src = "fn outer() { fn count(n) { if (n == 0) return 0; return 1 + count(n - 1); } return count(5); } print(outer());"
        run_both(self, src, "5\n")

    def test_implicit_nil_return(self):
        run_both(self, "fn f() {} print(f());", "nil\n")

    def test_functions_are_values(self):
        src = "fn twice(f, x) { return f(f(x)); } print(twice(fn(n) { return n * 3; }, 2));"
        run_both(self, src, "18\n")

    def test_function_printing(self):
        run_both(self, "fn f() {} print(f, len);", "<fn f> <native fn len>\n")


class ClosureTests(unittest.TestCase):
    def test_counter_survives_return(self):
        src = """
        fn make() { let n = 0; return fn() { n += 1; return n; }; }
        let c = make();
        c(); c();
        print(c());
        """
        run_both(self, src, "3\n")

    def test_two_closures_share_captured_variable(self):
        src = """
        fn make() {
          let n = 0;
          fn inc() { n += 1; return n; }
          fn get() { return n; }
          return [inc, get];
        }
        let pair = make();
        pair[0](); pair[0]();
        print(pair[1]());
        let other = make();
        print(other[1](), pair[1]());
        """
        run_both(self, src, "2\n0 2\n")

    def test_closure_sees_later_assignment_before_return(self):
        src = """
        fn f() { let x = 1; let g = fn() { return x; }; x = 2; return g; }
        print(f()());
        """
        run_both(self, src, "2\n")

    def test_nested_capture_through_two_levels(self):
        src = """
        fn a() { let x = "outer"; fn b() { fn c() { return x; } return c; } return b(); }
        print(a()());
        """
        run_both(self, src, "outer\n")

    def test_block_local_capture_closed_at_block_end(self):
        src = """
        let fs = [];
        { let x = 1; push(fs, fn() { return x; }); x = 5; }
        { let y = 2; push(fs, fn() { return y; }); }
        print(fs[0](), fs[1]());
        """
        run_both(self, src, "5 2\n")

    def test_for_in_creates_fresh_variable_per_iteration(self):
        src = "let fs = []; for (i in [1, 2, 3]) push(fs, fn() { return i; }); print(map(fn(f) { return f(); }, fs));"
        run_both(self, src, "[1, 2, 3]\n")

    def test_c_style_for_shares_one_variable(self):
        src = "let fs = []; for (let i = 0; i < 3; i += 1) push(fs, fn() { return i; }); print(fs[0]());"
        run_both(self, src, "3\n")

    def test_capture_closed_on_continue_and_break(self):
        src = """
        let fs = [];
        for (i in range(5)) {
          let v = i * 2;
          push(fs, fn() { return v; });
          if (i == 1) continue;
          if (i == 3) break;
        }
        print(map(fn(f) { return f(); }, fs));
        """
        run_both(self, src, "[0, 2, 4, 6]\n")

    def test_parameter_capture(self):
        src = "fn adder(n) { return fn(x) { return x + n; }; } let add5 = adder(5); print(add5(1), adder(10)(1));"
        run_both(self, src, "6 11\n")


class CollectionTests(unittest.TestCase):
    def test_list_indexing_and_negative_index(self):
        run_both(self, "let xs = [1, 2, 3]; print(xs[0], xs[-1], xs.length);", "1 3 3\n")

    def test_list_mutation_is_shared(self):
        run_both(self, "let a = [1]; let b = a; push(b, 2); print(a);", "[1, 2]\n")

    def test_map_operations(self):
        src = 'let m = {"a": 1}; m.b = 2; m["c"] = 3; print(m.a + m["b"] + m.c, len(m), has(m, "z"));'
        run_both(self, src, "6 3 false\n")

    def test_map_keys_keep_types_distinct(self):
        run_both(self, 'let m = {1: "int", true: "bool", "1": "str"}; print(m[1], m[true], m["1"], m[1.0]);', "int bool str int\n")

    def test_nested_printing(self):
        run_both(self, 'print([1, "a", nil, [true]], {"k": [1]});', '[1, "a", nil, [true]] {"k": [1]}\n')

    def test_recursive_list_prints_safely(self):
        run_both(self, "let a = [1]; push(a, a); print(a);", "[1, [...]]\n")

    def test_list_concat_and_repeat(self):
        run_both(self, "print([1] + [2], [0] * 3);", "[1, 2] [0, 0, 0]\n")

    def test_string_indexing(self):
        run_both(self, 'let s = "hey"; print(s[0], s[-1], s.length);', "h y 3\n")


if __name__ == "__main__":
    unittest.main()
