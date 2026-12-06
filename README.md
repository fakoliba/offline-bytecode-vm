# Bytecode Compiler and Virtual Machine

Build a small Python-standard-library language implementation with a scanner, parser, lexical resolver, bytecode compiler, disassembler, and stack virtual machine. The goal is to make compiler decisions visible and to test runtime behavior against a simpler reference interpreter.

The project runs fully offline and does not depend on third-party packages.

## Project goals

- Support literals, arithmetic and comparison, variables, lexical blocks, conditionals, loops, functions, recursion, and returns.
- Compile source locations into readable instructions and useful syntax/runtime diagnostics.
- Execute local variables and nested functions with stack frames and mutable shared closure captures.
- Add a bytecode verifier, disassembler, optional instruction trace, and configurable execution limits.
- Compare the VM with a small AST interpreter over deterministic generated programs.

## Hard engineering challenge

Implement closure capture and lifetime correctly. A nested function must capture the correct lexical binding, sibling closures must share the same mutable captured cell, and a captured local must remain valid after its defining frame returns. Resolve lexical scopes before code generation and verify stack effects across jumps and calls.

## Verification

Use standard-library unit tests offline. Cover precedence, nested scopes, recursion, loops and patched jumps, closure aliasing and lifetime, malformed bytecode, runtime limits, and source-span diagnostics. Run generated small programs through both the AST interpreter and VM and compare results.

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

See [the specification](docs/SPECIFICATION.md) for milestones, acceptance criteria, and exclusions. Licensed under the [MIT License](LICENSE).
