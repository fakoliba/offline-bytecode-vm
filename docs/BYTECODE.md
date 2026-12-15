# Bytecode reference

## Frames and slots

The VM has one value stack. A call frame stores the running closure, its instruction pointer and `base`, the stack index of slot 0. Slot 0 holds the called function, parameters occupy slots 1..arity, and later locals follow. Operands of `GET_LOCAL`/`SET_LOCAL` are slot numbers relative to `base`.

## Instructions

Operands are `u8` or big-endian `u16`. Jump operands are absolute byte offsets in the same function.

| Opcode | Operand | Stack effect | Meaning |
| --- | --- | --- | --- |
| `NOP` | | 0 | |
| `CONST` | u16 const | +1 | push constant |
| `NIL` `TRUE` `FALSE` | | +1 | push literal |
| `POP` | | -1 | |
| `DUP` / `DUP2` | | +1 / +2 | duplicate top one / two values |
| `SWAP` | | 0 | |
| `GET_LOCAL` / `SET_LOCAL` | u8 slot | +1 / 0 | `SET_` leaves the value on the stack |
| `GET_GLOBAL` / `SET_GLOBAL` | u16 name | +1 / 0 | `SET_` fails if undefined |
| `DEFINE_GLOBAL` | u16 name | -1 | |
| `GET_UPVALUE` / `SET_UPVALUE` | u8 index | +1 / 0 | |
| `CLOSE_UPVALUE` | | -1 | close upvalue for the top slot, then pop |
| `ADD SUB MUL DIV FLOORDIV MOD` | | -1 | |
| `EQ NE LT LE GT GE` | | -1 | |
| `NEG` `NOT` | | 0 | |
| `JUMP` / `LOOP` | u16 target | 0 | unconditional |
| `JUMP_IF_FALSE` / `JUMP_IF_TRUE` | u16 target | -1 | always pops the condition |
| `JUMP_IF_FALSE_KEEP` / `JUMP_IF_TRUE_KEEP` | u16 target | -1 / 0 when jumping | used by `and`/`or` |
| `CALL` | u8 argc | -argc | callee and args replaced by result |
| `RETURN` | | | return top of stack, close the frame's upvalues |
| `CLOSURE` | u16 const + pairs | +1 | see below |
| `BUILD_LIST` | u16 n | 1-n | |
| `BUILD_MAP` | u16 n pairs | 1-2n | |
| `INDEX_GET` | | -1 | `obj idx -> value` |
| `INDEX_SET` | | -2 | `obj idx value -> value` |
| `GET_ATTR` | u16 name | 0 | map key or `.length` |
| `GET_ITER` | | 0 | replace iterable with iterator |
| `FOR_ITER` | u16 target | +1 / 0 when exhausted | iterator stays on the stack |
| `PRINT` | u8 n | -n | |
| `HALT` | | 0 | stop |

`CLOSURE k` is followed by one `(is_local, index)` byte pair per upvalue of function constant `k`. `is_local = 1` captures the current frame's slot `index`; `0` reuses the current closure's upvalue `index`.

## Assembly syntax

See the module docstring of `assembler.py`. `to-asm` prints assembly for any program, and `asm` reads it back; the round trip produces the same text.

## `.tbc` file format

Described field by field in `serializer.py`. Key properties: magic `TBC\x01`, a version number, a CRC-32 over the whole file, deterministic output, and verification of every function on load unless the caller opts out.

## Verifier rules

Every function must decode cleanly, jump only to instruction boundaries, keep operand indexes in range, keep the same stack depth on every path into an instruction, never pop below slot 0 and never run past its last instruction. The verifier also computes `max_stack`.
