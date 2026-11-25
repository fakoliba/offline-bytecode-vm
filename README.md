# Bytecode Compiler and Virtual Machine

A small expression language compiled to bytecode and executed by a stack-based virtual machine, with control flow, functions, recursion, and shared closure captures.

This repository is a standalone Python project. It uses the Python standard library and is designed to work offline.

## Project goals

- Lex and parse a deliberately small source language.
- Compile arithmetic, variables, comparisons, conditionals, loops, and function calls into bytecode.
- Execute bytecode with stack frames and source-location-aware errors.
- Support closures whose captured variables remain shared after the outer function returns.

## Design boundaries

- Represent opcodes explicitly and keep bytecode inspection readable for debugging.
- Keep compiler, VM, value model, and closure/upvalue logic in separate modules.
- Use Python-managed memory; the project does not implement a custom garbage collector.
- Keep the grammar small and document supported syntax and runtime limits.

## Verification plan

The test suite will use deterministic inputs and local temporary files only. It will not require internet access, external services, or third-party packages. Key checks include:

- Arithmetic and precedence produce expected results.
- Nested conditionals and loops follow compiled jump targets correctly.
- Recursive functions return expected values.
- Two closures returned by one factory mutate the same captured variable.
- Syntax and runtime failures report the source line.

## Run tests

From the repository root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Project structure

```text
src/bytecode_vm/    Python package
tests/               Automated tests
docs/                Detailed specification and design notes
```

The project is licensed under the [MIT License](LICENSE).
