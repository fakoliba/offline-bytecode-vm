# Bytecode Compiler and Virtual Machine — Specification

## Goal

Implement an end-to-end, inspectable language pipeline. The implementation must preserve lexical meaning from source text through bytecode execution and provide enough tooling to diagnose compiler and VM failures.

## Functional scope

1. **Language front end:** tokenize source with line/column spans; parse expressions and statements with a documented grammar; support literals, arithmetic, comparisons, variable declaration/assignment, blocks, `if`, `while`, functions, calls, and returns.
2. **Static resolution:** build lexical scope metadata before emission; reject undefined names, invalid assignment targets, duplicate declarations in the same scope, and invalid return placement with source-located errors.
3. **Bytecode compiler:** emit explicit opcodes for constants, locals, globals, arithmetic, comparisons, branches, calls, returns, and closures. Patch jump offsets safely and retain source spans for each instruction.
4. **Virtual machine:** execute instructions on a value stack with call frames, recursion, instruction limits, and deterministic runtime errors. A bytecode verifier checks instruction operands, jump targets, and consistent stack depth at control-flow joins.
5. **Closures:** represent captured locals as shared cells. Promote a local to a captured cell when nested code closes over it; allow multiple closures to read and mutate that cell after the outer frame returns.
6. **Developer tools:** provide a deterministic disassembler, optional per-instruction trace, and readable compile/runtime error output.
7. **Reference execution:** implement a small AST interpreter for the supported subset as an independent oracle for generated test programs.

## Hard engineering challenge

Preserve correct variable identity across nested lexical scopes and returned closures while separately verifying the VM's stack discipline. Tests must distinguish same-named variables in different scopes, sibling closures sharing one binding, closures surviving frame return, recursive calls, and control-flow paths with different stack effects.

## Milestones

1. Write the grammar, tokens, source-span model, and error types.
2. Build the parser, AST, and lexical resolver; test invalid programs.
3. Compile expressions, variables, and branches; add disassembly and stack verification.
4. Add call frames, recursion, closures, and shared upvalue cells.
5. Add AST reference execution, differential generated tests, tracing, and execution limits.

## Acceptance criteria

- Source spans point to the offending token or expression for syntax and resolution errors.
- Operator precedence and associativity match the grammar.
- Nested branches and loops execute correctly; every emitted jump target is valid.
- The verifier rejects malformed operands, invalid jumps, stack underflow, and inconsistent stack depth at joins.
- Recursive programs and functions with local variables execute within configured limits.
- Two closures from one factory observe and mutate the same captured binding after the factory returns; separate factory calls do not share state.
- Deterministic generated programs produce the same result in the AST interpreter and VM.
- Runtime errors identify the source span and fail cleanly when the instruction or recursion limit is exceeded.

## Constraints and exclusions

Use Python's standard library only and run all tests offline. Use Python-managed memory. A custom garbage collector, object-oriented class system, modules/imports, concurrency, JIT compilation, and compatibility with an existing language are out of scope. Document numeric and truthiness semantics.

## Test approach

Use `unittest` and deterministic generated syntax trees/programs. Include hand-built expected bytecode cases, malformed-bytecode tests, differential interpreter-vs-VM runs, and limit-boundary tests. Generated cases must stay small enough for the reference interpreter to terminate quickly.
