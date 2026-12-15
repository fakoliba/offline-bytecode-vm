# Tiny language reference

## Lexical structure

- Comments: `# to end of line` and `/* block */` (not nested).
- Numbers: `42`, `1_000`, `3.25`, `1e6`. Integers are arbitrary precision; a literal with `.` or an exponent is a float.
- Strings: double quotes with escapes `\n \t \r \\ \" \0 \uXXXX`. Strings cannot span lines.
- Keywords: `let fn return if else while for break continue true false nil and or not print`.

## Values

`nil`, booleans, numbers, strings, lists `[1, 2]`, maps `{"k": v}` and functions. Only `nil` and `false` are falsey. Map keys must be nil, booleans, numbers or strings; `1` and `1.0` are the same key, `1` and `true` are different keys.

Equality (`==`) compares numbers by value, lists and maps structurally, and functions by identity. Values of different types are never equal.

## Statements

```text
let name = expr;          # declare (value defaults to nil)
fn name(a, b) { ... }     # function declaration
if (cond) stmt else stmt
while (cond) stmt
for (init; cond; step) stmt
for (name in expr) stmt   # lists, strings (characters), maps (keys)
break;  continue;  return expr;
print(a, b, ...);         # space-separated, newline at end
{ ... }                   # block with its own scope
expr;
```

## Expressions (lowest to highest precedence)

| Level | Operators |
| --- | --- |
| assignment | `=  +=  -=  *=  /=` (right associative, value of the assignment) |
| or | `or` (short circuit, yields an operand) |
| and | `and` |
| not | `not` |
| equality | `==  !=` |
| comparison | `<  <=  >  >=` (numbers with numbers, strings with strings) |
| term | `+  -` (`+` also joins strings and lists) |
| factor | `*  /  //  %` (`*` repeats a string or list by an integer) |
| unary | `-` |
| call | `f(x)`, `xs[i]`, `m.key` |

Also: `fn (a) { ... }` anonymous functions and `if (c) a else b` as an expression.

`/` returns an integer when both operands are integers and the division is exact, otherwise a float. `//` and `%` follow Python's floor semantics.

## Scope

- `let` at the top level outside any block defines a global; globals may be redeclared.
- Everything else is block scoped. Redeclaring a name in the same block is a compile error; inner blocks may shadow.
- Assigning to a global that was never declared is a runtime error.
- Functions capture variables by reference. Captured variables outlive their scope and are shared by every closure that captured them.

## Built-in functions

| Group | Functions |
| --- | --- |
| core | `len type str repr num int bool copy assert(cond, msg?) error(msg)` |
| math | `abs min max floor ceil round(x, digits?) sqrt pow clock` |
| lists | `range push pop insert remove_at slice reverse index_of contains sort(xs, key?) map filter reduce(f, xs, init?) join(xs, sep?) sum` |
| maps | `keys values has get(m, k, default?) delete` |
| strings | `split(s, sep?) upper lower trim replace starts_with ends_with chr ord format` |

`clock()` returns the number of instructions executed so far when a step limit is set, which keeps programs deterministic. `format("{} and {}", a, b)` substitutes in order; `{{`/`}}` produce literal braces. `sort` is stable and returns a new list.

`m.key` reads a map entry and `m.key = v` writes one. Lists and strings also have `.length`.

## Limits

| Limit | Value |
| --- | --- |
| Locals per function (including parameters) | 256 |
| Captured variables per function | 256 |
| Parameters / call arguments | 255 |
| Constants or names per function | 65,536 |
| Code size per function | 64 KiB (16-bit jump targets) |
| Call depth | 1,000 frames by default (`max_frames`) |
| `range` length | 1,000,000 |

Errors report the source line. Runtime errors also carry a call trace, innermost frame first.
