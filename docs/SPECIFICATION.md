# Bytecode Compiler and Virtual Machine — Specification

## Purpose

A small expression language compiled to bytecode and executed by a stack-based virtual machine, with control flow, functions, recursion, and shared closure captures.

## Functional scope

- Lex and parse a deliberately small source language.
- Compile arithmetic, variables, comparisons, conditionals, loops, and function calls into bytecode.
- Execute bytecode with stack frames and source-location-aware errors.
- Support closures whose captured variables remain shared after the outer function returns.

## Design constraints

- Represent opcodes explicitly and keep bytecode inspection readable for debugging.
- Keep compiler, VM, value model, and closure/upvalue logic in separate modules.
- Use Python-managed memory; the project does not implement a custom garbage collector.
- Keep the grammar small and document supported syntax and runtime limits.

## Test plan

- Arithmetic and precedence produce expected results.
- Nested conditionals and loops follow compiled jump targets correctly.
- Recursive functions return expected values.
- Two closures returned by one factory mutate the same captured variable.
- Syntax and runtime failures report the source line.

## Offline requirements

All core behavior and tests must run locally with Python's standard library. Test data is generated or embedded in the test suite. No network access is required.
