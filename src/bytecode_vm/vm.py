"""Stack-based virtual machine.

The VM keeps one shared value stack. Each call frame records the closure it
runs, its instruction pointer, and ``base``: the stack index of slot 0.
Locals are addressed as ``stack[base + slot]``.

Open upvalues are tracked in ``open_upvalues`` keyed by absolute stack
index so that two closures capturing the same variable share one
:class:`~bytecode_vm.values.Upvalue`.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Callable, TextIO

from .code import CodeObject
from .errors import StepLimitExceeded, VMRuntimeError
from .opcodes import Op
from .values import (
    Closure,
    Iterator,
    NativeFunction,
    TinyList,
    TinyMap,
    Upvalue,
    equal,
    map_key,
    to_str,
    truthy,
    type_name,
    unmap_key,
)

DEFAULT_MAX_FRAMES = 1000


@dataclass
class Frame:
    closure: Closure
    ip: int
    base: int

    @property
    def code(self) -> CodeObject:
        return self.closure.code


class VM:
    def __init__(
        self,
        out: TextIO | None = None,
        max_frames: int = DEFAULT_MAX_FRAMES,
        max_steps: int | None = None,
        install_builtins: bool = True,
    ):
        self.out = out if out is not None else sys.stdout
        self.max_frames = max_frames
        self.max_steps = max_steps
        self.steps = 0
        self.stack: list = []
        self.frames: list[Frame] = []
        self.globals: dict[str, object] = {}
        self.open_upvalues: dict[int, Upvalue] = {}
        self.trace_hook: Callable[["VM", Frame, object], None] | None = None
        self.op_counts: dict[Op, int] = {}
        self.count_ops = False
        if install_builtins:
            from .builtins import install

            install(self)

    # ------------------------------------------------------------- public
    def define_native(self, name: str, arity: int | None, fn: Callable, min_arity: int = 0, wants_vm: bool = False) -> None:
        self.globals[name] = NativeFunction(name, arity, fn, min_arity, wants_vm)

    def run(self, code: CodeObject):
        """Execute a top-level code object and return its result."""
        self.stack.clear()
        self.frames.clear()
        self.open_upvalues.clear()
        closure = Closure(code, [])
        self.stack.append(closure)
        self.frames.append(Frame(closure, 0, 0))
        return self._execute(0)

    def call(self, fn, *args):
        """Call a Tiny function from Python (used by natives such as ``map``)."""
        depth = len(self.frames)
        self.stack.append(fn)
        self.stack.extend(args)
        if self._call_value(fn, len(args), None):
            return self._execute(depth)
        return self.stack.pop()

    # ------------------------------------------------------------ errors
    def error(self, message: str) -> VMRuntimeError:
        trace = []
        for fr in reversed(self.frames):
            trace.append((fr.code.name, fr.code.line_at(max(fr.ip - 1, 0))))
        line = trace[0][1] if trace else None
        return VMRuntimeError(message, line, trace)

    # ------------------------------------------------------------- calls
    def _call_value(self, callee, argc: int, frame: Frame | None) -> bool:
        """Set up a call. Returns True when a new bytecode frame was pushed."""
        if isinstance(callee, Closure):
            if argc != callee.code.arity:
                raise self.error(f"{callee.name} expects {callee.code.arity} argument(s), got {argc}")
            if len(self.frames) >= self.max_frames:
                raise self.error("stack overflow (too many nested calls)")
            self.frames.append(Frame(callee, 0, len(self.stack) - argc - 1))
            return True
        if isinstance(callee, NativeFunction):
            if callee.arity is not None and argc != callee.arity:
                raise self.error(f"{callee.name} expects {callee.arity} argument(s), got {argc}")
            if callee.arity is None and argc < callee.min_arity:
                raise self.error(f"{callee.name} expects at least {callee.min_arity} argument(s), got {argc}")
            args = self.stack[len(self.stack) - argc :] if argc else []
            try:
                if callee.wants_vm:
                    result = callee.fn(self, *args)
                else:
                    result = callee.fn(*args)
            except VMRuntimeError:
                raise
            except (TypeError, ValueError, IndexError, KeyError, ZeroDivisionError, OverflowError) as e:
                raise self.error(f"{callee.name}: {e}") from None
            del self.stack[len(self.stack) - argc - 1 :]
            self.stack.append(result)
            return False
        raise self.error(f"cannot call a {type_name(callee)} value")

    def _capture(self, index: int) -> Upvalue:
        up = self.open_upvalues.get(index)
        if up is None:
            up = Upvalue(self.stack, index)
            self.open_upvalues[index] = up
        return up

    def _close_upvalues(self, from_index: int) -> None:
        if not self.open_upvalues:
            return
        for idx in [i for i in self.open_upvalues if i >= from_index]:
            self.open_upvalues.pop(idx).close()

    # -------------------------------------------------------- arithmetic
    def _num_check(self, a, b, op: str) -> None:
        if isinstance(a, bool) or isinstance(b, bool) or not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            raise self.error(f"unsupported operands for {op}: {type_name(a)} and {type_name(b)}")

    def _add(self, a, b):
        if isinstance(a, str) and isinstance(b, str):
            return a + b
        if isinstance(a, TinyList) and isinstance(b, TinyList):
            return TinyList(a.items + b.items)
        self._num_check(a, b, "+")
        return a + b

    def _arith(self, op: Op, a, b):
        if op is Op.MUL:
            if isinstance(a, str) and isinstance(b, int) and not isinstance(b, bool):
                return a * max(b, 0)
            if isinstance(a, TinyList) and isinstance(b, int) and not isinstance(b, bool):
                return TinyList(a.items * max(b, 0))
        sym = {Op.SUB: "-", Op.MUL: "*", Op.DIV: "/", Op.FLOORDIV: "//", Op.MOD: "%"}[op]
        self._num_check(a, b, sym)
        if op is Op.SUB:
            return a - b
        if op is Op.MUL:
            return a * b
        if b == 0:
            raise self.error("division by zero")
        if op is Op.DIV:
            r = a / b
            return int(r) if isinstance(a, int) and isinstance(b, int) and a % b == 0 else r
        if op is Op.FLOORDIV:
            return a // b
        return a % b

    def _compare(self, op: Op, a, b) -> bool:
        ok = (isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool) and not isinstance(b, bool)) or (
            isinstance(a, str) and isinstance(b, str)
        )
        if not ok:
            sym = {Op.LT: "<", Op.LE: "<=", Op.GT: ">", Op.GE: ">="}[op]
            raise self.error(f"cannot compare {type_name(a)} and {type_name(b)} with {sym}")
        if op is Op.LT:
            return a < b
        if op is Op.LE:
            return a <= b
        if op is Op.GT:
            return a > b
        return a >= b

    # ---------------------------------------------------------- indexing
    def _norm_index(self, seq_len: int, idx) -> int:
        if isinstance(idx, bool) or not isinstance(idx, int):
            if isinstance(idx, float) and idx.is_integer():
                idx = int(idx)
            else:
                raise self.error(f"index must be an integer, got {type_name(idx)}")
        if idx < 0:
            idx += seq_len
        if not 0 <= idx < seq_len:
            raise self.error(f"index {idx} out of range for length {seq_len}")
        return idx

    def index_get(self, obj, idx):
        if isinstance(obj, TinyList):
            return obj.items[self._norm_index(len(obj.items), idx)]
        if isinstance(obj, str):
            return obj[self._norm_index(len(obj), idx)]
        if isinstance(obj, TinyMap):
            try:
                key = map_key(idx)
            except TypeError as e:
                raise self.error(str(e)) from None
            if key not in obj.entries:
                raise self.error(f"key {to_str(idx)!r} not found in map")
            return obj.entries[key]
        raise self.error(f"cannot index a {type_name(obj)} value")

    def index_set(self, obj, idx, value) -> None:
        if isinstance(obj, TinyList):
            obj.items[self._norm_index(len(obj.items), idx)] = value
            return
        if isinstance(obj, TinyMap):
            try:
                obj.entries[map_key(idx)] = value
            except TypeError as e:
                raise self.error(str(e)) from None
            return
        if isinstance(obj, str):
            raise self.error("strings are immutable")
        raise self.error(f"cannot assign into a {type_name(obj)} value")

    def get_attr(self, obj, name: str):
        if isinstance(obj, TinyMap):
            key = map_key(name)
            if key in obj.entries:
                return obj.entries[key]
            raise self.error(f"map has no key {name!r}")
        if name == "length" and isinstance(obj, (TinyList, str)):
            return len(obj) if isinstance(obj, TinyList) else len(obj)
        raise self.error(f"{type_name(obj)} has no attribute {name!r}")

    def make_iter(self, obj) -> Iterator:
        if isinstance(obj, TinyList):
            return Iterator(list(obj.items))
        if isinstance(obj, str):
            return Iterator(list(obj))
        if isinstance(obj, TinyMap):
            return Iterator([unmap_key(k) for k in obj.entries])
        raise self.error(f"cannot iterate over a {type_name(obj)} value")

    # ------------------------------------------------------------- loop
    def _execute(self, stop_depth: int):
        """Run until the frame count drops to ``stop_depth``."""
        stack = self.stack
        frame = self.frames[-1]
        code = frame.code
        bc = code.code
        consts = code.constants
        names = code.names
        ip = frame.ip
        base = frame.base
        try:
            while True:
                if self.max_steps is not None:
                    self.steps += 1
                    if self.steps > self.max_steps:
                        frame.ip = ip + 1
                        raise StepLimitExceeded(f"step limit of {self.max_steps} instructions exceeded", code.line_at(ip))
                if self.trace_hook is not None:
                    frame.ip = ip
                    self.trace_hook(self, frame, code.decode(ip))
                op = bc[ip]
                if self.count_ops:
                    o = Op(op)
                    self.op_counts[o] = self.op_counts.get(o, 0) + 1
                ip += 1
                frame.ip = ip

                if op == Op.CONST:
                    stack.append(consts[(bc[ip] << 8) | bc[ip + 1]])
                    ip += 2
                elif op == Op.GET_LOCAL:
                    stack.append(stack[base + bc[ip]])
                    ip += 1
                elif op == Op.SET_LOCAL:
                    stack[base + bc[ip]] = stack[-1]
                    ip += 1
                elif op == Op.POP:
                    stack.pop()
                elif op == Op.ADD:
                    b = stack.pop()
                    a = stack[-1]
                    if type(a) is int and type(b) is int:
                        stack[-1] = a + b
                    else:
                        stack[-1] = self._add(a, b)
                elif op in (Op.SUB, Op.MUL, Op.DIV, Op.FLOORDIV, Op.MOD):
                    b = stack.pop()
                    stack[-1] = self._arith(Op(op), stack[-1], b)
                elif op in (Op.LT, Op.LE, Op.GT, Op.GE):
                    b = stack.pop()
                    stack[-1] = self._compare(Op(op), stack[-1], b)
                elif op == Op.EQ:
                    b = stack.pop()
                    stack[-1] = equal(stack[-1], b)
                elif op == Op.NE:
                    b = stack.pop()
                    stack[-1] = not equal(stack[-1], b)
                elif op == Op.JUMP or op == Op.LOOP:
                    ip = (bc[ip] << 8) | bc[ip + 1]
                elif op == Op.JUMP_IF_FALSE:
                    if truthy(stack.pop()):
                        ip += 2
                    else:
                        ip = (bc[ip] << 8) | bc[ip + 1]
                elif op == Op.JUMP_IF_TRUE:
                    if truthy(stack.pop()):
                        ip = (bc[ip] << 8) | bc[ip + 1]
                    else:
                        ip += 2
                elif op == Op.JUMP_IF_FALSE_KEEP:
                    if truthy(stack[-1]):
                        stack.pop()
                        ip += 2
                    else:
                        ip = (bc[ip] << 8) | bc[ip + 1]
                elif op == Op.JUMP_IF_TRUE_KEEP:
                    if truthy(stack[-1]):
                        ip = (bc[ip] << 8) | bc[ip + 1]
                    else:
                        stack.pop()
                        ip += 2
                elif op == Op.GET_GLOBAL:
                    name = names[(bc[ip] << 8) | bc[ip + 1]]
                    ip += 2
                    try:
                        stack.append(self.globals[name])
                    except KeyError:
                        raise self.error(f"undefined variable {name!r}") from None
                elif op == Op.SET_GLOBAL:
                    name = names[(bc[ip] << 8) | bc[ip + 1]]
                    ip += 2
                    if name not in self.globals:
                        raise self.error(f"assignment to undefined variable {name!r}")
                    self.globals[name] = stack[-1]
                elif op == Op.DEFINE_GLOBAL:
                    name = names[(bc[ip] << 8) | bc[ip + 1]]
                    ip += 2
                    self.globals[name] = stack.pop()
                elif op == Op.GET_UPVALUE:
                    stack.append(frame.closure.upvalues[bc[ip]].get())
                    ip += 1
                elif op == Op.SET_UPVALUE:
                    frame.closure.upvalues[bc[ip]].set(stack[-1])
                    ip += 1
                elif op == Op.CLOSE_UPVALUE:
                    self._close_upvalues(len(stack) - 1)
                    stack.pop()
                elif op == Op.CALL:
                    argc = bc[ip]
                    ip += 1
                    frame.ip = ip
                    callee = stack[-1 - argc]
                    if self._call_value(callee, argc, frame):
                        frame = self.frames[-1]
                        code = frame.code
                        bc, consts, names = code.code, code.constants, code.names
                        ip, base = 0, frame.base
                elif op == Op.RETURN:
                    result = stack.pop()
                    self._close_upvalues(base)
                    self.frames.pop()
                    del stack[base:]
                    if len(self.frames) <= stop_depth:
                        return result
                    stack.append(result)
                    frame = self.frames[-1]
                    code = frame.code
                    bc, consts, names = code.code, code.constants, code.names
                    ip, base = frame.ip, frame.base
                elif op == Op.CLOSURE:
                    fn = consts[(bc[ip] << 8) | bc[ip + 1]]
                    ip += 2
                    ups = []
                    for _ in range(fn.upvalue_count):
                        is_local, index = bc[ip], bc[ip + 1]
                        ip += 2
                        if is_local:
                            ups.append(self._capture(base + index))
                        else:
                            ups.append(frame.closure.upvalues[index])
                    stack.append(Closure(fn, ups))
                elif op == Op.NIL:
                    stack.append(None)
                elif op == Op.TRUE:
                    stack.append(True)
                elif op == Op.FALSE:
                    stack.append(False)
                elif op == Op.DUP:
                    stack.append(stack[-1])
                elif op == Op.DUP2:
                    stack.extend(stack[-2:])
                elif op == Op.SWAP:
                    stack[-1], stack[-2] = stack[-2], stack[-1]
                elif op == Op.NEG:
                    v = stack[-1]
                    if isinstance(v, bool) or not isinstance(v, (int, float)):
                        raise self.error(f"cannot negate a {type_name(v)} value")
                    stack[-1] = -v
                elif op == Op.NOT:
                    stack[-1] = not truthy(stack[-1])
                elif op == Op.BUILD_LIST:
                    n = (bc[ip] << 8) | bc[ip + 1]
                    ip += 2
                    items = stack[len(stack) - n :] if n else []
                    del stack[len(stack) - n :]
                    stack.append(TinyList(items))
                elif op == Op.BUILD_MAP:
                    n = (bc[ip] << 8) | bc[ip + 1]
                    ip += 2
                    flat = stack[len(stack) - 2 * n :] if n else []
                    del stack[len(stack) - 2 * n :]
                    m = TinyMap()
                    for i in range(0, len(flat), 2):
                        try:
                            m.entries[map_key(flat[i])] = flat[i + 1]
                        except TypeError as e:
                            raise self.error(str(e)) from None
                    stack.append(m)
                elif op == Op.INDEX_GET:
                    idx = stack.pop()
                    stack[-1] = self.index_get(stack[-1], idx)
                elif op == Op.INDEX_SET:
                    value = stack.pop()
                    idx = stack.pop()
                    obj = stack[-1]
                    self.index_set(obj, idx, value)
                    stack[-1] = value
                elif op == Op.GET_ATTR:
                    name = names[(bc[ip] << 8) | bc[ip + 1]]
                    ip += 2
                    stack[-1] = self.get_attr(stack[-1], name)
                elif op == Op.GET_ITER:
                    stack[-1] = self.make_iter(stack[-1])
                elif op == Op.FOR_ITER:
                    it = stack[-1]
                    if it.pos < len(it.items):
                        stack.append(it.items[it.pos])
                        it.pos += 1
                        ip += 2
                    else:
                        ip = (bc[ip] << 8) | bc[ip + 1]
                elif op == Op.PRINT:
                    n = bc[ip]
                    ip += 1
                    args = stack[len(stack) - n :] if n else []
                    del stack[len(stack) - n :]
                    self.out.write(" ".join(to_str(a) for a in args) + "\n")
                elif op == Op.NOP:
                    pass
                elif op == Op.HALT:
                    return stack[-1] if len(stack) > base + code.local_count else None
                else:
                    raise self.error(f"unknown opcode {op}")
        except RecursionError:
            raise self.error("stack overflow (host recursion limit)") from None


def run_source(source: str, out: TextIO | None = None, optimize: bool = False, **vm_options):
    """Compile and run ``source``; returns ``(result, vm)``."""
    from .compiler import compile_source

    code = compile_source(source, optimize=optimize)
    vm = VM(out=out, **vm_options)
    return vm.run(code), vm
