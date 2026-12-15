# Bytecode Compiler and Virtual Machine

Tiny is a small scripting language compiled to bytecode and executed by a stack-based virtual machine. It supports control flow, functions, recursion, lists, maps, and closures whose captured variables stay shared after the outer function returns.

The project uses only the Python standard library (3.10+) and works fully offline.

## Quick start

```sh
PYTHONPATH=src python3 -m bytecode_vm run examples/fib.tiny
PYTHONPATH=src python3 -m bytecode_vm disasm examples/closures.tiny
PYTHONPATH=src python3 -m bytecode_vm repl
```

```text
fn make_counter() {
  let n = 0;
  return fn() { n += 1; return n; };
}
let c = make_counter();
c(); c();
print(c());   # 3
```

## Pipeline

```text
source --lexer--> tokens --parser--> AST --compiler--> CodeObject --(optimizer)--> VM
                                                           |   ^
                                           serializer (.tbc)   assembler (.tasm)
                                                           v   |
                                                   verifier checks loaded code
```

| Module | Role |
| --- | --- |
| `lexer.py` | Tokens with line/column, comments, escapes, numeric literals |
| `parser.py`, `ast.py` | Recursive-descent parser and AST nodes |
| `compiler.py` | Scope resolution (globals, stack locals, upvalues) and code generation |
| `opcodes.py`, `code.py` | Opcode table with operand widths and stack effects; code objects and line tables |
| `vm.py`, `values.py` | Interpreter loop, call frames, upvalue capture/closing, value model |
| `builtins.py` | Native functions (lists, maps, strings, math, higher-order helpers) |
| `verifier.py` | Static checks: operand ranges, jump targets, consistent stack depth, max stack |
| `optimizer.py` | Constant folding, branch folding, jump threading, dead-code removal |
| `disassembler.py`, `assembler.py` | Readable listings and a round-trippable text assembly |
| `serializer.py` | Deterministic binary `.tbc` format with CRC-32 |
| `debugger.py` | Instruction tracer, profiler, scriptable breakpoint debugger |
| `cli.py`, `repl.py` | Command line and interactive prompt |

## Command line

```text
run FILE [-O] [--trace] [--max-steps N] [--max-frames N]
compile FILE [-O] [-o OUT.tbc]     asm FILE.tasm [-o OUT.tbc]
disasm FILE [-O]                   to-asm FILE
verify FILE                        tokens FILE      ast FILE
profile FILE                       debug FILE [-b LINE]
repl
```

`FILE` may be Tiny source (`.tiny`), assembly (`.tasm`) or bytecode (`.tbc`). Exit codes: 0 success, 1 program error, 2 usage or missing file.

## Documentation

- [docs/LANGUAGE.md](docs/LANGUAGE.md): syntax, semantics, built-ins and limits
- [docs/BYTECODE.md](docs/BYTECODE.md): instruction set, assembly syntax and `.tbc` format
- [docs/SPECIFICATION.md](docs/SPECIFICATION.md): scope, design constraints and test plan

## Run tests

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Known gaps

- No classes, modules/imports, exceptions that a program can catch, or string interpolation.
- A map literal cannot start a statement (a leading `{` is a block); assign it first.
- Closures in a C-style `for` share one loop variable; `for (x in ...)` creates a fresh one per iteration.
- Memory is managed by Python; there is no custom garbage collector.
- The dispatch loop is a plain `if/elif` chain and is not tuned for speed.

## Project structure

```text
src/bytecode_vm/    Python package
tests/              Automated tests (unittest)
examples/           Sample .tiny programs and a hand-written .tasm file
docs/               Language, bytecode and specification documents
```

The project is licensed under the [MIT License](LICENSE).
