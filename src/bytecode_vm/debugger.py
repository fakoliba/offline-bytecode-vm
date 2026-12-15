"""Execution tracing, profiling and a scriptable breakpoint debugger.

All three attach to the VM through ``vm.trace_hook``, which is called
before each instruction with ``(vm, frame, instruction)``.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, TextIO

from .code import CodeObject
from .disassembler import describe
from .values import to_repr


def _stack_text(vm, frame, limit: int = 8) -> str:
    items = vm.stack[frame.base :]
    shown = items[-limit:]
    text = ", ".join(to_repr(v) for v in shown)
    if len(items) > limit:
        text = "..., " + text
    return f"[{text}]"


class Tracer:
    """Write one line per executed instruction.

    Example line::

        fib       0012  L3  GET_LOCAL      1     (n)    [<fn fib>, 5]
    """

    def __init__(self, out: TextIO, show_stack: bool = True, limit: int | None = None):
        self.out = out
        self.show_stack = show_stack
        self.limit = limit
        self.count = 0

    def __call__(self, vm, frame, ins) -> None:
        self.count += 1
        if self.limit is not None and self.count > self.limit:
            return
        depth = "  " * (len(vm.frames) - 1)
        line = f"L{ins.line}" if ins.line is not None else "L?"
        text = f"{depth}{frame.code.name:<10} {ins.offset:04d} {line:<5} {ins.op.name:<18} {describe(frame.code, ins)}"
        if self.show_stack:
            text = f"{text:<70} {_stack_text(vm, frame)}"
        self.out.write(text.rstrip() + "\n")


@dataclass
class Profile:
    ops: Counter = field(default_factory=Counter)
    lines: Counter = field(default_factory=Counter)        # (function, line) -> count
    calls: Counter = field(default_factory=Counter)        # function -> calls
    total: int = 0

    def report(self, top: int = 10) -> str:
        out = [f"instructions executed: {self.total}", "", "top opcodes:"]
        for op, n in self.ops.most_common(top):
            out.append(f"  {op.name:<20} {n:>10}  {100 * n / max(self.total, 1):5.1f}%")
        out.append("")
        out.append("calls per function:")
        for name, n in sorted(self.calls.items(), key=lambda kv: (-kv[1], kv[0])):
            out.append(f"  {name:<20} {n:>10}")
        out.append("")
        out.append("hottest lines:")
        for (name, line), n in self.lines.most_common(top):
            out.append(f"  {name}:{line:<14} {n:>10}")
        return "\n".join(out)


class Profiler:
    def __init__(self) -> None:
        self.profile = Profile()

    def __call__(self, vm, frame, ins) -> None:
        p = self.profile
        p.total += 1
        p.ops[ins.op] += 1
        p.lines[(frame.code.name, ins.line)] += 1
        if ins.offset == 0:
            p.calls[frame.code.name] += 1


class DebuggerQuit(Exception):
    pass


class Debugger:
    """Breakpoint debugger driven by a command source.

    ``commands`` is a callable returning the next command string each time
    execution pauses (for example ``input`` or an iterator's ``__next__``).

    Commands: ``c``/``continue``, ``s``/``step`` (next instruction),
    ``n``/``next`` (next source line), ``b N`` (add breakpoint at line N),
    ``d N`` (delete breakpoint), ``stack``, ``locals``, ``globals``,
    ``where``, ``q``/``quit``.
    """

    def __init__(self, commands: Callable[[], str], out: TextIO, breakpoints: set[int] | None = None):
        self.commands = commands
        self.out = out
        self.breakpoints: set[int] = set(breakpoints or ())
        self.mode = "run"  # run | step | next
        self.last_line: tuple[int, int | None] | None = None
        self.next_from: tuple[int, int | None] | None = None
        self.pauses = 0

    def __call__(self, vm, frame, ins) -> None:
        key = (len(vm.frames), ins.line)
        new_line = key != self.last_line
        self.last_line = key
        should_pause = False
        if self.mode == "step":
            should_pause = True
        elif self.mode == "next":
            should_pause = new_line and ins.line != (self.next_from[1] if self.next_from else None) and len(vm.frames) <= self.next_from[0]  # type: ignore[index]
        if not should_pause and new_line and ins.line in self.breakpoints:
            should_pause = True
        if should_pause:
            self.pause(vm, frame, ins)

    def pause(self, vm, frame, ins) -> None:
        self.pauses += 1
        self.out.write(f"paused at {frame.code.name} line {ins.line} ({ins.op.name})\n")
        while True:
            try:
                raw = self.commands()
            except (EOFError, StopIteration):
                raw = "c"
            cmd = raw.strip().split()
            if not cmd:
                continue
            name, args = cmd[0], cmd[1:]
            if name in ("c", "continue"):
                self.mode = "run"
                return
            if name in ("s", "step"):
                self.mode = "step"
                return
            if name in ("n", "next"):
                self.mode = "next"
                self.next_from = (len(vm.frames), ins.line)
                return
            if name in ("q", "quit"):
                raise DebuggerQuit()
            if name == "b" and args:
                self.breakpoints.add(int(args[0]))
                self.out.write(f"breakpoint at line {args[0]}\n")
            elif name == "d" and args:
                self.breakpoints.discard(int(args[0]))
            elif name == "stack":
                self.out.write(_stack_text(vm, frame, limit=32) + "\n")
            elif name == "locals":
                self.out.write(self.locals_text(vm, frame) + "\n")
            elif name == "globals":
                from .values import NativeFunction

                user = {k: v for k, v in vm.globals.items() if not isinstance(v, NativeFunction)}
                self.out.write(", ".join(f"{k}={to_repr(v)}" for k, v in sorted(user.items())) + "\n")
            elif name == "where":
                for fr in reversed(vm.frames):
                    self.out.write(f"  {fr.code.name} line {fr.code.line_at(fr.ip)}\n")
            else:
                self.out.write(f"unknown command {raw!r}\n")

    @staticmethod
    def locals_text(vm, frame) -> str:
        code: CodeObject = frame.code
        parts = []
        for i, name in enumerate(code.local_names):
            if i == 0 or not name:
                continue
            idx = frame.base + i
            if idx < len(vm.stack):
                parts.append(f"{name}={to_repr(vm.stack[idx])}")
        return ", ".join(parts)
