"""Bytecode optimizer.

The optimizer lifts a code object into a list of symbolic instructions
whose jump operands refer to instruction objects rather than byte
offsets, applies a set of local passes until nothing changes, and then
re-encodes the result (recomputing jump offsets, the line table and the
maximum stack depth).

Passes:

``fold_constants``
    ``CONST a; CONST b; <binop>`` with numeric (or string ``+``) operands
    becomes one ``CONST``; ``CONST n; NEG`` likewise. Divisions by zero and
    results that would raise are left alone so the error still happens at
    run time.
``fold_not_jumps``
    ``NOT; JUMP_IF_FALSE L`` becomes ``JUMP_IF_TRUE L`` and vice versa.
``fold_constant_branches``
    A known-truthy/falsey push followed by a conditional jump becomes an
    unconditional jump or disappears.
``thread_jumps``
    A jump to an unconditional ``JUMP`` is redirected to its final target.
``remove_jump_to_next``
    ``JUMP``/``LOOP`` to the immediately following instruction is removed.
``remove_push_pop``
    A side-effect-free push immediately followed by ``POP`` is removed.
``remove_unreachable``
    Instructions that no path from the entry reaches are dropped.

A pass never rewrites an instruction sequence when a jump lands in the
middle of it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .code import CodeObject
from .opcodes import CONDITIONAL_JUMPS, JUMPS, Op

PURE_PUSH = {Op.CONST, Op.NIL, Op.TRUE, Op.FALSE, Op.GET_LOCAL, Op.DUP, Op.GET_UPVALUE}
FOLDABLE = {Op.ADD, Op.SUB, Op.MUL, Op.DIV, Op.FLOORDIV, Op.MOD, Op.EQ, Op.NE, Op.LT, Op.LE, Op.GT, Op.GE}


@dataclass(eq=False)
class SymIns:
    op: Op
    arg: int = 0
    line: int | None = None
    target: "SymIns | None" = None
    upvalues: tuple = ()
    value: object = None  # constant value for CONST (resolved)


@dataclass
class Stats:
    passes: dict[str, int] = field(default_factory=dict)
    bytes_before: int = 0
    bytes_after: int = 0

    def bump(self, name: str, n: int = 1) -> None:
        if n:
            self.passes[name] = self.passes.get(name, 0) + n

    def merge(self, other: "Stats") -> None:
        for k, v in other.passes.items():
            self.bump(k, v)
        self.bytes_before += other.bytes_before
        self.bytes_after += other.bytes_after


def lift(code: CodeObject) -> list[SymIns]:
    by_offset: dict[int, SymIns] = {}
    order: list[SymIns] = []
    raw = list(code.instructions())
    for ins in raw:
        s = SymIns(ins.op, ins.arg, ins.line, upvalues=ins.upvalues)
        if ins.op is Op.CONST:
            s.value = code.constants[ins.arg]
        by_offset[ins.offset] = s
        order.append(s)
    for ins, s in zip(raw, order):
        if ins.op in JUMPS:
            s.target = by_offset[ins.arg]
    return order


def lower(code: CodeObject, instrs: list[SymIns]) -> CodeObject:
    out = CodeObject(code.name, code.arity)
    out.upvalue_count = code.upvalue_count
    out.upvalue_descs = list(code.upvalue_descs)
    out.local_count = code.local_count
    out.local_names = list(code.local_names)
    out.names = list(code.names)
    # keep non-CONST constants (functions) at their indexes so CLOSURE args stay valid
    out.constants = list(code.constants)
    offsets: dict[int, int] = {}
    patches: list[tuple[int, SymIns]] = []
    for s in instrs:
        offsets[id(s)] = len(out.code)
        if s.op is Op.CONST:
            idx = out.add_constant(s.value)
            out.emit(Op.CONST, idx, line=s.line)
        elif s.op in JUMPS:
            at = out.emit(s.op, 0, line=s.line)
            patches.append((at + 1, s.target))  # type: ignore[arg-type]
        elif s.op is Op.CLOSURE:
            out.emit(Op.CLOSURE, s.arg, line=s.line)
            for l, i in s.upvalues:
                out.emit_byte(l)
                out.emit_byte(i)
        elif s.op in (Op.GET_LOCAL, Op.SET_LOCAL, Op.GET_UPVALUE, Op.SET_UPVALUE, Op.CALL, Op.PRINT, Op.GET_GLOBAL,
                      Op.SET_GLOBAL, Op.DEFINE_GLOBAL, Op.GET_ATTR, Op.BUILD_LIST, Op.BUILD_MAP):
            out.emit(s.op, s.arg, line=s.line)
        else:
            out.emit(s.op, line=s.line)
    for at, target in patches:
        out.patch_u16(at, offsets[id(target)])
    _prune_constants(out)
    from .verifier import compute_max_stack

    out.max_stack = compute_max_stack(out)
    return out


def _prune_constants(code: CodeObject) -> None:
    """Drop constants no instruction references and renumber the rest."""
    used: list[int] = []
    decoded = list(code.instructions())
    for ins in decoded:
        if ins.op in (Op.CONST, Op.CLOSURE) and ins.arg not in used:
            used.append(ins.arg)
    used.sort()
    if len(used) == len(code.constants):
        return
    remap = {old: new for new, old in enumerate(used)}
    code.constants = [code.constants[i] for i in used]
    for ins in decoded:
        if ins.op in (Op.CONST, Op.CLOSURE):
            code.patch_u16(ins.offset + 1, remap[ins.arg])


def _targets(instrs: list[SymIns]) -> set[int]:
    return {id(s.target) for s in instrs if s.target is not None}


def _retarget(instrs: list[SymIns], old: SymIns, new: SymIns) -> None:
    for s in instrs:
        if s.target is old:
            s.target = new


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _fold(op: Op, a, b):
    """Return (ok, value) for folding ``a op b`` at compile time."""
    from .values import equal

    if op is Op.ADD:
        if isinstance(a, str) and isinstance(b, str):
            return (len(a) + len(b) <= 4096), a + b
        if _is_num(a) and _is_num(b):
            return True, a + b
        return False, None
    if not (_is_num(a) and _is_num(b)):
        if op in (Op.EQ, Op.NE) and type(a) is type(b):
            r = equal(a, b)
            return True, r if op is Op.EQ else not r
        return False, None
    if op is Op.SUB:
        return True, a - b
    if op is Op.MUL:
        r = a * b
        return (not isinstance(r, int) or abs(r) < 2**63), r
    if op in (Op.DIV, Op.FLOORDIV, Op.MOD):
        if b == 0:
            return False, None
        if op is Op.DIV:
            r = a / b
            return True, (int(r) if isinstance(a, int) and isinstance(b, int) and a % b == 0 else r)
        return True, (a // b if op is Op.FLOORDIV else a % b)
    if op is Op.EQ:
        return True, a == b
    if op is Op.NE:
        return True, a != b
    if op is Op.LT:
        return True, a < b
    if op is Op.LE:
        return True, a <= b
    if op is Op.GT:
        return True, a > b
    if op is Op.GE:
        return True, a >= b
    return False, None


def _push_for(value, like: SymIns) -> SymIns:
    if value is True:
        return SymIns(Op.TRUE, line=like.line)
    if value is False:
        return SymIns(Op.FALSE, line=like.line)
    return SymIns(Op.CONST, line=like.line, value=value)


def _const_value(s: SymIns):
    """Return (known, value) for a constant push."""
    if s.op is Op.CONST:
        return True, s.value
    if s.op is Op.TRUE:
        return True, True
    if s.op is Op.FALSE:
        return True, False
    if s.op is Op.NIL:
        return True, None
    return False, None


# ------------------------------------------------------------------ passes


def fold_constants(instrs: list[SymIns]) -> int:
    changed = 0
    i = 0
    while i < len(instrs):
        targets = _targets(instrs)
        if i + 2 < len(instrs) and instrs[i + 2].op in FOLDABLE:
            a, b, op = instrs[i], instrs[i + 1], instrs[i + 2]
            ka, va = _const_value(a)
            kb, vb = _const_value(b)
            if ka and kb and id(b) not in targets and id(op) not in targets:
                ok, value = _fold(op.op, va, vb)
                if ok:
                    new = _push_for(value, op)
                    _retarget(instrs, a, new)
                    instrs[i : i + 3] = [new]
                    changed += 1
                    i = max(i - 2, 0)
                    continue
        if i + 1 < len(instrs) and instrs[i].op is Op.CONST and instrs[i + 1].op is Op.NEG:
            a, neg = instrs[i], instrs[i + 1]
            if _is_num(a.value) and id(neg) not in targets:
                new = SymIns(Op.CONST, line=a.line, value=-a.value)
                _retarget(instrs, a, new)
                instrs[i : i + 2] = [new]
                changed += 1
                i = max(i - 2, 0)
                continue
        i += 1
    return changed


def fold_not_jumps(instrs: list[SymIns]) -> int:
    changed = 0
    swap = {Op.JUMP_IF_FALSE: Op.JUMP_IF_TRUE, Op.JUMP_IF_TRUE: Op.JUMP_IF_FALSE}
    i = 0
    while i + 1 < len(instrs):
        a, b = instrs[i], instrs[i + 1]
        if a.op is Op.NOT and b.op in swap and id(b) not in _targets(instrs):
            b.op = swap[b.op]
            _retarget(instrs, a, b)
            del instrs[i]
            changed += 1
            continue
        i += 1
    return changed


def fold_constant_branches(instrs: list[SymIns]) -> int:
    from .values import truthy

    changed = 0
    i = 0
    while i + 1 < len(instrs):
        a, j = instrs[i], instrs[i + 1]
        known, value = _const_value(a)
        if known and j.op in (Op.JUMP_IF_FALSE, Op.JUMP_IF_TRUE) and id(j) not in _targets(instrs):
            jumps = truthy(value) == (j.op is Op.JUMP_IF_TRUE)
            if jumps:
                new = SymIns(Op.JUMP, line=j.line, target=j.target)
                _retarget(instrs, a, new)
                instrs[i : i + 2] = [new]
            else:
                nxt = instrs[i + 2] if i + 2 < len(instrs) else None
                if nxt is None:
                    i += 1
                    continue
                _retarget(instrs, a, nxt)
                del instrs[i : i + 2]
            changed += 1
            continue
        i += 1
    return changed


def thread_jumps(instrs: list[SymIns]) -> int:
    changed = 0
    for s in instrs:
        if s.op not in JUMPS or s.op is Op.FOR_ITER:
            continue
        seen = {id(s)}
        t = s.target
        while t is not None and t.op is Op.JUMP and id(t) not in seen:
            seen.add(id(t))
            t = t.target
        if t is not s.target and t is not None:
            s.target = t
            changed += 1
    return changed


def remove_jump_to_next(instrs: list[SymIns]) -> int:
    changed = 0
    i = 0
    while i + 1 < len(instrs):
        s = instrs[i]
        if s.op in (Op.JUMP, Op.LOOP) and s.target is instrs[i + 1]:
            _retarget(instrs, s, instrs[i + 1])
            del instrs[i]
            changed += 1
            continue
        i += 1
    return changed


def remove_push_pop(instrs: list[SymIns]) -> int:
    changed = 0
    i = 0
    while i + 1 < len(instrs):
        a, b = instrs[i], instrs[i + 1]
        if a.op in PURE_PUSH and b.op is Op.POP and id(b) not in _targets(instrs) and i + 2 < len(instrs):
            _retarget(instrs, a, instrs[i + 2])
            del instrs[i : i + 2]
            changed += 1
            continue
        i += 1
    return changed


def remove_unreachable(instrs: list[SymIns]) -> int:
    if not instrs:
        return 0
    index = {id(s): n for n, s in enumerate(instrs)}
    reach: set[int] = set()
    work = [0]
    while work:
        n = work.pop()
        if n in reach or n >= len(instrs):
            continue
        reach.add(n)
        s = instrs[n]
        if s.target is not None:
            work.append(index[id(s.target)])
        if s.op not in (Op.JUMP, Op.LOOP, Op.RETURN, Op.HALT):
            work.append(n + 1)
    removed = len(instrs) - len(reach)
    if removed:
        instrs[:] = [s for n, s in enumerate(instrs) if n in reach]
    return removed


PASSES = [
    ("fold_constants", fold_constants),
    ("fold_not_jumps", fold_not_jumps),
    ("fold_constant_branches", fold_constant_branches),
    ("thread_jumps", thread_jumps),
    ("remove_jump_to_next", remove_jump_to_next),
    ("remove_push_pop", remove_push_pop),
    ("remove_unreachable", remove_unreachable),
]


def optimize_function(code: CodeObject, stats: Stats | None = None, max_rounds: int = 20) -> CodeObject:
    stats = stats if stats is not None else Stats()
    instrs = lift(code)
    for _ in range(max_rounds):
        total = 0
        for name, fn in PASSES:
            n = fn(instrs)
            stats.bump(name, n)
            total += n
        if total == 0:
            break
    out = lower(code, instrs)
    stats.bytes_before += len(code.code)
    stats.bytes_after += len(out.code)
    return out


def optimize(code: CodeObject, stats: Stats | None = None) -> CodeObject:
    """Optimize ``code`` and all nested functions; returns a new code object."""
    stats = stats if stats is not None else Stats()
    nested = CodeObject(code.name, code.arity)
    # Optimize children first so the parent refers to the new objects.
    new_consts = [optimize(c, stats) if isinstance(c, CodeObject) else c for c in code.constants]
    shallow = CodeObject(
        code.name, code.arity, bytearray(code.code), new_consts, list(code.names), list(code.lines),
        code.upvalue_count, list(code.upvalue_descs), code.local_count, code.max_stack, list(code.local_names),
    )
    del nested
    return optimize_function(shallow, stats)
