"""Seeded random programs checked against a Python reference evaluator.

Each case generates an arithmetic/logic expression tree, renders it as Tiny
source, and compares the VM result (plain and optimized) with Python's
evaluation of the same tree using Tiny semantics.
"""

import random
import unittest

from helpers import run
from bytecode_vm.errors import VMRuntimeError
from bytecode_vm.values import to_str, truthy

SEEDS = range(60)


class Div0(Exception):
    pass


def gen(rng, depth):
    if depth == 0 or rng.random() < 0.25:
        choice = rng.random()
        if choice < 0.7:
            return ("num", rng.randint(-9, 9))
        if choice < 0.85:
            return ("var", rng.choice("abc"))
        return ("bool", rng.random() < 0.5)
    kind = rng.choice(["+", "-", "*", "//", "%", "<", "==", "and", "or", "neg", "if"])
    if kind == "neg":
        return ("neg", gen(rng, depth - 1))
    if kind == "if":
        return ("if", gen(rng, depth - 1), gen(rng, depth - 1), gen(rng, depth - 1))
    return ("bin", kind, gen(rng, depth - 1), gen(rng, depth - 1))


def render(e):
    tag = e[0]
    if tag == "num":
        return f"({e[1]})"
    if tag == "var":
        return e[1]
    if tag == "bool":
        return "true" if e[1] else "false"
    if tag == "neg":
        return f"(-{render(e[1])})"
    if tag == "if":
        return f"(if ({render(e[1])}) {render(e[2])} else {render(e[3])})"
    return f"({render(e[2])} {e[1]} {render(e[3])})"


class TypeErr(Exception):
    pass


def is_num(v):
    return isinstance(v, int) and not isinstance(v, bool)


def evaluate(e, env):
    tag = e[0]
    if tag == "num":
        return e[1]
    if tag == "var":
        return env[e[1]]
    if tag == "bool":
        return e[1]
    if tag == "neg":
        v = evaluate(e[1], env)
        if not is_num(v):
            raise TypeErr
        return -v
    if tag == "if":
        return evaluate(e[2], env) if truthy(evaluate(e[1], env)) else evaluate(e[3], env)
    op, l = e[1], evaluate(e[2], env)
    if op == "and":
        return evaluate(e[3], env) if truthy(l) else l
    if op == "or":
        return l if truthy(l) else evaluate(e[3], env)
    r = evaluate(e[3], env)
    if op == "==":
        return type(l) is type(r) and l == r
    if not (is_num(l) and is_num(r)):
        raise TypeErr
    if op == "+":
        return l + r
    if op == "-":
        return l - r
    if op == "*":
        return l * r
    if op == "<":
        return l < r
    if r == 0:
        raise Div0
    return l // r if op == "//" else l % r


class DifferentialTests(unittest.TestCase):
    def test_random_expressions(self):
        checked = errors = 0
        for seed in SEEDS:
            rng = random.Random(seed)
            env = {k: rng.randint(-5, 5) for k in "abc"}
            for n in range(10):
                tree = gen(rng, 4)
                src = "".join(f"let {k} = {v};\n" for k, v in env.items()) + f"print({render(tree)});\n"
                try:
                    expected = to_str(evaluate(tree, env)) + "\n"
                except (Div0, TypeErr):
                    expected = None
                for optimize in (False, True):
                    with self.subTest(seed=seed, n=n, optimize=optimize, src=src):
                        if expected is None:
                            with self.assertRaises(VMRuntimeError):
                                run(src, optimize=optimize)
                        else:
                            self.assertEqual(run(src, optimize=optimize), expected)
                if expected is None:
                    errors += 1
                else:
                    checked += 1
        # make sure the generator exercises both outcomes
        self.assertGreater(checked, 200)
        self.assertGreater(errors, 20)

    def test_random_loop_programs(self):
        for seed in range(30):
            rng = random.Random(1000 + seed)
            n = rng.randint(1, 30)
            step = rng.randint(1, 4)
            mod = rng.randint(2, 7)
            skip = rng.randint(0, mod - 1)
            stop = rng.randint(5, 40)
            src = f"""
            let total = 0;
            for (let i = 0; i < {n}; i += {step}) {{
              if (i % {mod} == {skip}) continue;
              if (total > {stop}) break;
              total += i;
            }}
            print(total);
            """
            total = 0
            for i in range(0, n, step):
                if i % mod == skip:
                    continue
                if total > stop:
                    break
                total += i
            with self.subTest(seed=seed):
                self.assertEqual(run(src), f"{total}\n")
                self.assertEqual(run(src, optimize=True), f"{total}\n")


if __name__ == "__main__":
    unittest.main()
