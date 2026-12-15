"""Human-readable listings and round-trippable assembly output."""

from __future__ import annotations

import json

from .code import CodeObject
from .opcodes import JUMPS, Op
from .values import format_number


def const_text(value) -> str:
    if isinstance(value, CodeObject):
        return f"<fn {value.name}>"
    if isinstance(value, bool) or value is None:
        return repr(value)
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, float):
        return repr(value)
    return format_number(value)


def describe(code: CodeObject, ins) -> str:
    op = ins.op
    a = ins.arg
    if op is Op.CONST:
        return f"{a:<5} ({const_text(code.constants[a])})"
    if op in (Op.GET_GLOBAL, Op.SET_GLOBAL, Op.DEFINE_GLOBAL, Op.GET_ATTR):
        return f"{a:<5} ({code.names[a]})"
    if op in (Op.GET_LOCAL, Op.SET_LOCAL):
        hint = code.local_names[a] if a < len(code.local_names) and code.local_names[a] else ""
        return f"{a:<5}" + (f" ({hint})" if hint else "")
    if op in JUMPS:
        return f"-> {a:04d}"
    if op is Op.CLOSURE:
        fn = code.constants[a]
        caps = " ".join(f"{'local' if l else 'upvalue'}:{i}" for l, i in ins.upvalues)
        return f"{a:<5} (<fn {fn.name}>)" + (f" [{caps}]" if caps else "")
    if ins.operands:
        return str(a)
    return ""


def disassemble(code: CodeObject, recursive: bool = True) -> str:
    """Return a listing such as::

        == <script> (arity 0, 0 upvalues, max stack 3) ==
        0000    1 CONST        0     (1)
    """
    out: list[str] = []
    for fn in code.functions() if recursive else [code]:
        out.append(
            f"== {fn.name} (arity {fn.arity}, {fn.upvalue_count} upvalue(s), max stack {fn.max_stack}) =="
        )
        last_line = None
        for ins in fn.instructions():
            line = ins.line
            line_col = "   |" if line == last_line else f"{line if line is not None else '?':>4}"
            last_line = line
            text = describe(fn, ins)
            out.append(f"{ins.offset:04d} {line_col} {ins.op.name:<20} {text}".rstrip())
        out.append("")
    return "\n".join(out)


def _fn_label(fn: CodeObject, labels: dict[int, str]) -> str:
    return labels[id(fn)]


def to_assembly(code: CodeObject) -> str:
    """Render ``code`` in the textual assembly accepted by :mod:`assembler`.

    Function names are made unique so that ``CLOSURE`` references resolve
    even when two nested functions share a source name.
    """
    names: dict[int, str] = {}
    used: set[str] = set()
    for fn in code.functions():
        base = fn.name
        name = base
        n = 2
        while name in used:
            name = f"{base}#{n}"
            n += 1
        used.add(name)
        names[id(fn)] = name
    out: list[str] = ["; Tiny bytecode assembly"]
    for fn in code.functions():
        targets = {ins.arg for ins in fn.instructions() if ins.op in JUMPS}
        labels = {t: f"L{t:04d}" for t in sorted(targets)}
        out.append("")
        out.append(f".func {json.dumps(names[id(fn)])} {fn.arity}")
        if fn.upvalue_descs:
            out.append(".upvalues " + " ".join(f"{l}:{i}" for l, i in fn.upvalue_descs))
        if fn.local_names:
            out.append(".locals " + " ".join(json.dumps(n) for n in fn.local_names))
        last_line = None
        for ins in fn.instructions():
            if ins.offset in labels:
                out.append(f"{labels[ins.offset]}:")
            if ins.line is not None and ins.line != last_line:
                out.append(f"  .line {ins.line}")
                last_line = ins.line
            op = ins.op
            if op is Op.CONST:
                arg = const_text(fn.constants[ins.arg])
            elif op in (Op.GET_GLOBAL, Op.SET_GLOBAL, Op.DEFINE_GLOBAL, Op.GET_ATTR):
                arg = fn.names[ins.arg]
            elif op in JUMPS:
                arg = labels[ins.arg]
            elif op is Op.CLOSURE:
                arg = "@" + json.dumps(names[id(fn.constants[ins.arg])])
            elif ins.operands:
                arg = str(ins.arg)
            else:
                arg = ""
            out.append(f"  {op.name} {arg}".rstrip())
        out.append(".end")
    return "\n".join(out) + "\n"
