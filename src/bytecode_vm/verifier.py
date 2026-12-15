"""Static bytecode verifier.

The verifier walks every reachable instruction of a code object and checks
that:

* each opcode is known and its operands fit inside the code;
* jump targets land on instruction boundaries;
* constant, name, local and upvalue indexes are in range;
* the operand-stack depth at every instruction is the same on every path
  that reaches it, never drops below the frame's locals, and execution
  cannot fall off the end of the code.

The same data-flow pass computes ``max_stack`` for the compiler.
Compiled code always passes; the verifier exists to reject hand-written
assembly and corrupted bytecode files before the VM runs them.
"""

from __future__ import annotations

from .code import CodeObject
from .errors import VerifyError
from .opcodes import INFO, JUMPS, Op, stack_effect


def _boundaries(code: CodeObject) -> dict[int, object]:
    out = {}
    offset = 0
    n = len(code.code)
    while offset < n:
        byte = code.code[offset]
        try:
            op = Op(byte)
        except ValueError:
            raise VerifyError(f"{code.name}: unknown opcode {byte} at offset {offset}") from None
        size = INFO[op].size
        if op is Op.CLOSURE:
            if offset + 3 > n:
                raise VerifyError(f"{code.name}: truncated instruction at offset {offset}")
            idx = code.read_u16(offset + 1)
            if idx >= len(code.constants) or not isinstance(code.constants[idx], CodeObject):
                raise VerifyError(f"{code.name}: CLOSURE operand {idx} is not a function constant (offset {offset})")
            size += 2 * code.constants[idx].upvalue_count
        if offset + size > n:
            raise VerifyError(f"{code.name}: truncated instruction at offset {offset}")
        out[offset] = code.decode(offset)
        offset += size
    return out


def _branch_effect(op: Op, fall: int) -> int:
    if op in (Op.JUMP_IF_FALSE_KEEP, Op.JUMP_IF_TRUE_KEEP):
        return 0
    if op is Op.FOR_ITER:
        return 0
    return fall


def analyze(code: CodeObject, check: bool = True) -> int:
    """Return the maximum stack depth (above the frame base) of ``code``.

    Depth counts every value in the frame including slot 0 and locals.
    """
    instrs = _boundaries(code)
    if not instrs:
        raise VerifyError(f"{code.name}: empty code object")
    base = 1 + code.arity
    depth_at: dict[int, int] = {0: base}
    work = [0]
    max_depth = base
    while work:
        off = work.pop()
        depth = depth_at[off]
        ins = instrs[off]
        op = ins.op
        if check:
            _check_operands(code, ins, depth)
        eff = stack_effect(op, ins.arg)
        if op is Op.CALL and depth - ins.arg - 1 < 1:
            raise VerifyError(f"{code.name}: stack underflow at offset {off}")
        after = depth + eff
        needed_pop = {Op.POP: 1, Op.ADD: 2, Op.INDEX_SET: 3, Op.DUP2: 2, Op.SWAP: 2}.get(op, 0)
        if check and depth - needed_pop < 1:
            raise VerifyError(f"{code.name}: stack underflow at offset {off} ({op.name})")
        if after < 1 and op not in (Op.RETURN,):
            raise VerifyError(f"{code.name}: stack underflow at offset {off} ({op.name})")
        if op in (Op.DUP, Op.DUP2, Op.CONST, Op.NIL, Op.TRUE, Op.FALSE, Op.GET_LOCAL, Op.GET_GLOBAL, Op.GET_UPVALUE, Op.CLOSURE, Op.BUILD_LIST, Op.BUILD_MAP, Op.FOR_ITER):
            max_depth = max(max_depth, after)
        successors: list[tuple[int, int]] = []
        if op in JUMPS:
            target = ins.arg
            if target not in instrs:
                raise VerifyError(f"{code.name}: jump at offset {off} targets {target}, not an instruction boundary")
            successors.append((target, depth + _branch_effect(op, eff)))
        if op not in (Op.RETURN, Op.HALT, Op.JUMP, Op.LOOP):
            nxt = off + ins.size
            if nxt >= len(code.code):
                raise VerifyError(f"{code.name}: execution can run past the end of the code at offset {off}")
            successors.append((nxt, after))
        for target, d in successors:
            if target in depth_at:
                if depth_at[target] != d:
                    raise VerifyError(
                        f"{code.name}: inconsistent stack depth at offset {target} ({depth_at[target]} vs {d})"
                    )
            else:
                depth_at[target] = d
                max_depth = max(max_depth, d)
                work.append(target)
    return max_depth


def _check_operands(code: CodeObject, ins, depth: int) -> None:
    op = ins.op
    a = ins.arg
    where = f"{code.name}: {op.name} at offset {ins.offset}"
    if op is Op.CONST and a >= len(code.constants):
        raise VerifyError(f"{where}: constant index {a} out of range")
    if op in (Op.GET_GLOBAL, Op.SET_GLOBAL, Op.DEFINE_GLOBAL, Op.GET_ATTR) and a >= len(code.names):
        raise VerifyError(f"{where}: name index {a} out of range")
    if op in (Op.GET_LOCAL, Op.SET_LOCAL) and a >= depth - (0 if op is Op.GET_LOCAL else 1):
        raise VerifyError(f"{where}: local slot {a} beyond stack depth {depth}")
    if op in (Op.GET_UPVALUE, Op.SET_UPVALUE) and a >= code.upvalue_count:
        raise VerifyError(f"{where}: upvalue index {a} out of range ({code.upvalue_count})")
    if op is Op.CLOSURE:
        for is_local, index in ins.upvalues:
            if is_local not in (0, 1):
                raise VerifyError(f"{where}: bad upvalue descriptor flag {is_local}")
            if is_local == 1 and index >= depth:
                raise VerifyError(f"{where}: captures local slot {index} beyond stack depth {depth}")
            if is_local == 0 and index >= code.upvalue_count:
                raise VerifyError(f"{where}: captures upvalue {index} out of range")


def compute_max_stack(code: CodeObject) -> int:
    return analyze(code, check=False)


def verify(code: CodeObject) -> None:
    """Verify ``code`` and every nested function. Raises :class:`VerifyError`."""
    for fn in code.functions():
        if fn.upvalue_count != len(fn.upvalue_descs) and fn.upvalue_descs:
            raise VerifyError(f"{fn.name}: upvalue count mismatch")
        fn.max_stack = max(fn.max_stack, analyze(fn, check=True))
