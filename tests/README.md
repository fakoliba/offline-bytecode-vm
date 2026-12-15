# Test Plan

Run from the repository root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

| File | Covers |
| --- | --- |
| `test_lexer.py` | tokens, escapes, comments, positions |
| `test_parser.py` | precedence, statements, syntax errors |
| `test_language.py` | arithmetic, logic, scope, control flow, functions, closures, collections (each with and without the optimizer) |
| `test_errors.py` | runtime and compile errors, line numbers, call traces, limits |
| `test_builtins.py` | native functions |
| `test_bytecode_tools.py` | opcode table, disassembler, assembler, serializer, verifier |
| `test_optimizer.py` | each optimization pass and its safety rules |
| `test_debugger_cli.py` | tracer, profiler, debugger, CLI commands, REPL |
| `test_differential.py` | seeded random programs against a Python reference |

Tests are deterministic, use only temporary local files and need no network access.
