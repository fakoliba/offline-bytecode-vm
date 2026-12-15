"""Assembler for the textual bytecode format.

Example::

    ; comments start with ';'
    .func "<script>" 0
      .line 1
      CONST 2
      CONST 3
      ADD
      PRINT 1
      CLOSURE @"square"
      DEFINE_GLOBAL square
      NIL
      RETURN
    .end

    .func "square" 1
      GET_LOCAL 1
      GET_LOCAL 1
      MUL
      RETURN
    .end

Directives:

``.func NAME ARITY``
    Start a function. The first function is the entry point.
``.upvalues L:I ...``
    Upvalue descriptors: ``1:n`` captures enclosing local slot ``n``,
    ``0:n`` re-captures enclosing upvalue ``n``.
``.locals NAME ...``
    Optional slot names used by the disassembler.
``.line N``
    Source line attached to the following instructions.
``label:``
    Marks a jump target.

Operands: ``CONST`` takes a number, a JSON string, ``true``/``false``/``nil``
are not constants (use the dedicated opcodes). Global and attribute
instructions take a bare name. Jumps take a label. ``CLOSURE`` takes
``@NAME`` of another function. Everything else takes an integer.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from .code import CodeObject
from .errors import AssemblyError
from .opcodes import INFO, JUMPS, Op

NAME_OPS = {Op.GET_GLOBAL, Op.SET_GLOBAL, Op.DEFINE_GLOBAL, Op.GET_ATTR}
LABEL_RE = re.compile(r"^([A-Za-z_][\w.$]*):$")


@dataclass
class _Item:
    op: Op
    arg: object
    line: int | None
    src_line: int


@dataclass
class _Func:
    name: str
    arity: int
    decl_line: int
    upvalues: list[tuple[int, int]] = field(default_factory=list)
    local_names: list[str] = field(default_factory=list)
    items: list = field(default_factory=list)  # _Item or label str


def _split_name(text: str, lineno: int) -> tuple[str, str]:
    text = text.strip()
    if text.startswith('"'):
        decoder = json.JSONDecoder()
        try:
            value, end = decoder.raw_decode(text)
        except json.JSONDecodeError as e:
            raise AssemblyError(f"bad quoted name: {e.msg}", lineno) from None
        return value, text[end:].strip()
    parts = text.split(None, 1)
    if not parts:
        raise AssemblyError("missing name", lineno)
    return parts[0], parts[1] if len(parts) > 1 else ""


def _strip_comment(line: str) -> str:
    out = []
    in_str = False
    escape = False
    for ch in line:
        if in_str:
            out.append(ch)
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
            out.append(ch)
        elif ch == ";":
            break
        else:
            out.append(ch)
    return "".join(out).strip()


def parse_assembly(text: str) -> list[_Func]:
    funcs: list[_Func] = []
    cur: _Func | None = None
    line_no: int | None = None
    for lineno, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw)
        if not line:
            continue
        if line.startswith(".func"):
            if cur is not None:
                raise AssemblyError("nested .func (missing .end)", lineno)
            name, rest = _split_name(line[5:], lineno)
            try:
                arity = int(rest)
            except ValueError:
                raise AssemblyError(f"bad arity {rest!r}", lineno) from None
            if not 0 <= arity <= 255:
                raise AssemblyError("arity must be 0..255", lineno)
            if any(f.name == name for f in funcs):
                raise AssemblyError(f"duplicate function {name!r}", lineno)
            cur = _Func(name, arity, lineno)
            line_no = None
            continue
        if cur is None:
            raise AssemblyError("instruction outside of .func", lineno)
        if line == ".end":
            funcs.append(cur)
            cur = None
            continue
        if line.startswith(".upvalues"):
            for tok in line.split()[1:]:
                try:
                    l, i = tok.split(":")
                    cur.upvalues.append((int(l), int(i)))
                except ValueError:
                    raise AssemblyError(f"bad upvalue descriptor {tok!r}", lineno) from None
            continue
        if line.startswith(".locals"):
            rest = line[7:].strip()
            while rest:
                n, rest = _split_name(rest, lineno)
                cur.local_names.append(n)
            continue
        if line.startswith(".line"):
            try:
                line_no = int(line[5:])
            except ValueError:
                raise AssemblyError("bad .line directive", lineno) from None
            continue
        m = LABEL_RE.match(line)
        if m:
            label = m.group(1)
            if label in [x for x in cur.items if isinstance(x, str)]:
                raise AssemblyError(f"duplicate label {label!r}", lineno)
            cur.items.append(label)
            continue
        parts = line.split(None, 1)
        try:
            op = Op[parts[0].upper()]
        except KeyError:
            raise AssemblyError(f"unknown opcode {parts[0]!r}", lineno) from None
        arg_text = parts[1].strip() if len(parts) > 1 else ""
        cur.items.append(_Item(op, _parse_operand(op, arg_text, lineno), line_no, lineno))
    if cur is not None:
        raise AssemblyError(f"function {cur.name!r} missing .end", cur.decl_line)
    if not funcs:
        raise AssemblyError("no functions defined")
    return funcs


def _parse_operand(op: Op, text: str, lineno: int):
    needs = bool(INFO[op].operands)
    if not needs:
        if text:
            raise AssemblyError(f"{op.name} takes no operand", lineno)
        return None
    if not text:
        raise AssemblyError(f"{op.name} needs an operand", lineno)
    if op is Op.CONST:
        if text.startswith('"'):
            try:
                return ("const", json.loads(text))
            except json.JSONDecodeError as e:
                raise AssemblyError(f"bad string constant: {e.msg}", lineno) from None
        try:
            return ("const", int(text))
        except ValueError:
            pass
        try:
            return ("const", float(text))
        except ValueError:
            raise AssemblyError(f"bad constant {text!r}", lineno) from None
    if op in NAME_OPS:
        if not re.fullmatch(r"[A-Za-z_]\w*", text):
            raise AssemblyError(f"bad name {text!r}", lineno)
        return ("name", text)
    if op in JUMPS:
        return ("label", text)
    if op is Op.CLOSURE:
        if not text.startswith("@"):
            raise AssemblyError("CLOSURE operand must be @function", lineno)
        name, rest = _split_name(text[1:], lineno)
        if rest:
            raise AssemblyError("unexpected text after CLOSURE operand", lineno)
        return ("func", name)
    try:
        return ("int", int(text))
    except ValueError:
        raise AssemblyError(f"{op.name} needs an integer operand, got {text!r}", lineno) from None


def assemble(text: str, verify: bool = True) -> CodeObject:
    funcs = parse_assembly(text)
    by_name = {f.name: f for f in funcs}
    built: dict[str, CodeObject] = {}
    building: set[str] = set()

    def build(f: _Func) -> CodeObject:
        if f.name in built:
            return built[f.name]
        if f.name in building:
            raise AssemblyError(f"function {f.name!r} references itself through CLOSURE", f.decl_line)
        building.add(f.name)
        code = CodeObject(f.name, f.arity)
        code.upvalue_descs = list(f.upvalues)
        code.upvalue_count = len(f.upvalues)
        code.local_names = list(f.local_names)
        labels: dict[str, int] = {}
        patches: list[tuple[int, str, int]] = []
        for item in f.items:
            if isinstance(item, str):
                labels[item] = len(code.code)
                continue
            op, arg, line = item.op, item.arg, item.line
            try:
                if arg is None:
                    code.emit(op, line=line)
                elif arg[0] == "const":
                    code.emit(op, code.add_constant(arg[1]), line=line)
                elif arg[0] == "name":
                    code.emit(op, code.add_name(arg[1]), line=line)
                elif arg[0] == "label":
                    at = code.emit(op, 0, line=line)
                    patches.append((at + 1, arg[1], item.src_line))
                elif arg[0] == "func":
                    target = by_name.get(arg[1])
                    if target is None:
                        raise AssemblyError(f"unknown function {arg[1]!r}", item.src_line)
                    child = build(target)
                    idx = len(code.constants)
                    code.constants.append(child)
                    code.emit(op, idx, line=line)
                    for is_local, index in child.upvalue_descs:
                        code.emit_byte(is_local)
                        code.emit_byte(index)
                else:
                    code.emit(op, arg[1], line=line)
            except OverflowError as e:
                raise AssemblyError(str(e), item.src_line) from None
        for at, label, src_line in patches:
            if label not in labels:
                raise AssemblyError(f"undefined label {label!r}", src_line)
            code.patch_u16(at, labels[label])
        building.discard(f.name)
        built[f.name] = code
        return code

    entry = build(funcs[0])
    if verify:
        from .verifier import verify as run_verify

        run_verify(entry)
    else:
        from .verifier import compute_max_stack

        for fn in entry.functions():
            try:
                fn.max_stack = compute_max_stack(fn)
            except Exception:
                fn.max_stack = 0
    return entry
