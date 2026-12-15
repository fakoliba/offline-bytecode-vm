"""Opcode table.

Instructions are variable length: one opcode byte followed by zero or more
operands. Operand widths are listed per opcode below; ``u16`` operands are
big-endian. Jump operands are absolute byte offsets inside the same code
object.

The ``effect`` column is the net change in operand-stack depth, used by the
verifier. ``None`` means the effect depends on an operand and is computed by
:func:`stack_effect`.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Op(IntEnum):
    NOP = 0
    CONST = 1
    NIL = 2
    TRUE = 3
    FALSE = 4
    POP = 5
    DUP = 6
    SWAP = 7
    DUP2 = 8

    GET_LOCAL = 10
    SET_LOCAL = 11
    GET_GLOBAL = 12
    SET_GLOBAL = 13
    DEFINE_GLOBAL = 14
    GET_UPVALUE = 15
    SET_UPVALUE = 16
    CLOSE_UPVALUE = 17

    ADD = 20
    SUB = 21
    MUL = 22
    DIV = 23
    FLOORDIV = 24
    MOD = 25
    NEG = 26
    NOT = 27
    EQ = 28
    NE = 29
    LT = 30
    LE = 31
    GT = 32
    GE = 33

    JUMP = 40
    JUMP_IF_FALSE = 41      # pops condition
    JUMP_IF_TRUE = 42       # pops condition
    JUMP_IF_FALSE_KEEP = 43 # leaves condition on stack when jumping, pops otherwise
    JUMP_IF_TRUE_KEEP = 44
    LOOP = 45               # backward jump; same encoding as JUMP

    CALL = 50
    RETURN = 51
    CLOSURE = 52

    BUILD_LIST = 60
    BUILD_MAP = 61
    INDEX_GET = 62
    INDEX_SET = 63
    GET_ATTR = 64

    GET_ITER = 70
    FOR_ITER = 71           # peeks iterator: pushes next item, or jumps when exhausted

    PRINT = 80
    HALT = 81


@dataclass(frozen=True)
class OpInfo:
    op: Op
    operands: tuple[str, ...]  # each "u8" or "u16"
    effect: int | None

    @property
    def size(self) -> int:
        return 1 + sum(1 if w == "u8" else 2 for w in self.operands)


_TABLE: dict[Op, tuple[tuple[str, ...], int | None]] = {
    Op.NOP: ((), 0),
    Op.CONST: (("u16",), 1),
    Op.NIL: ((), 1),
    Op.TRUE: ((), 1),
    Op.FALSE: ((), 1),
    Op.POP: ((), -1),
    Op.DUP: ((), 1),
    Op.SWAP: ((), 0),
    Op.DUP2: ((), 2),
    Op.GET_LOCAL: (("u8",), 1),
    Op.SET_LOCAL: (("u8",), 0),
    Op.GET_GLOBAL: (("u16",), 1),
    Op.SET_GLOBAL: (("u16",), 0),
    Op.DEFINE_GLOBAL: (("u16",), -1),
    Op.GET_UPVALUE: (("u8",), 1),
    Op.SET_UPVALUE: (("u8",), 0),
    Op.CLOSE_UPVALUE: ((), -1),
    Op.ADD: ((), -1),
    Op.SUB: ((), -1),
    Op.MUL: ((), -1),
    Op.DIV: ((), -1),
    Op.FLOORDIV: ((), -1),
    Op.MOD: ((), -1),
    Op.NEG: ((), 0),
    Op.NOT: ((), 0),
    Op.EQ: ((), -1),
    Op.NE: ((), -1),
    Op.LT: ((), -1),
    Op.LE: ((), -1),
    Op.GT: ((), -1),
    Op.GE: ((), -1),
    Op.JUMP: (("u16",), 0),
    Op.JUMP_IF_FALSE: (("u16",), -1),
    Op.JUMP_IF_TRUE: (("u16",), -1),
    Op.JUMP_IF_FALSE_KEEP: (("u16",), -1),  # fall-through effect; branch effect is 0
    Op.JUMP_IF_TRUE_KEEP: (("u16",), -1),
    Op.LOOP: (("u16",), 0),
    Op.CALL: (("u8",), None),
    Op.RETURN: ((), -1),
    Op.CLOSURE: (("u16",), 1),  # followed by upvalue descriptors, see code.py
    Op.BUILD_LIST: (("u16",), None),
    Op.BUILD_MAP: (("u16",), None),
    Op.INDEX_GET: ((), -1),
    Op.INDEX_SET: ((), -2),
    Op.GET_ATTR: (("u16",), 0),
    Op.GET_ITER: ((), 0),
    Op.FOR_ITER: (("u16",), 1),  # fall-through effect; exit branch effect is 0
    Op.PRINT: (("u8",), None),
    Op.HALT: ((), 0),
}

INFO: dict[Op, OpInfo] = {op: OpInfo(op, ops, eff) for op, (ops, eff) in _TABLE.items()}

JUMPS = {Op.JUMP, Op.JUMP_IF_FALSE, Op.JUMP_IF_TRUE, Op.JUMP_IF_FALSE_KEEP, Op.JUMP_IF_TRUE_KEEP, Op.LOOP, Op.FOR_ITER}
CONDITIONAL_JUMPS = JUMPS - {Op.JUMP, Op.LOOP}
TERMINATORS = {Op.RETURN, Op.HALT, Op.JUMP, Op.LOOP}

BINARY_OPS = {
    "+": Op.ADD,
    "-": Op.SUB,
    "*": Op.MUL,
    "/": Op.DIV,
    "//": Op.FLOORDIV,
    "%": Op.MOD,
    "==": Op.EQ,
    "!=": Op.NE,
    "<": Op.LT,
    "<=": Op.LE,
    ">": Op.GT,
    ">=": Op.GE,
}


def stack_effect(op: Op, operand: int = 0) -> int:
    info = INFO[op]
    if info.effect is not None:
        return info.effect
    if op is Op.CALL:
        return -operand  # pops callee + args, pushes result
    if op is Op.BUILD_LIST:
        return 1 - operand
    if op is Op.BUILD_MAP:
        return 1 - 2 * operand
    if op is Op.PRINT:
        return -operand
    raise ValueError(f"no stack effect for {op.name}")


def by_name(name: str) -> Op:
    try:
        return Op[name.upper()]
    except KeyError:
        raise KeyError(f"unknown opcode {name!r}") from None
