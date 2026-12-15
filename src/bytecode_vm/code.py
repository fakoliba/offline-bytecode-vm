"""Code objects: the unit of compiled bytecode.

A :class:`CodeObject` holds the instruction bytes for one function (the
top-level script is a function named ``<script>``), its constant pool, a
name pool for globals and attributes, and a line table mapping byte offsets
to source lines.

``CLOSURE`` instructions are followed by ``upvalue_count`` pairs of bytes
``(is_local, index)`` taken from the referenced function constant.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from .opcodes import INFO, Op


@dataclass
class Instruction:
    offset: int
    op: Op
    operands: tuple[int, ...]
    size: int
    line: int | None
    upvalues: tuple[tuple[int, int], ...] = ()

    @property
    def arg(self) -> int:
        return self.operands[0] if self.operands else 0


@dataclass
class CodeObject:
    name: str = "<script>"
    arity: int = 0
    code: bytearray = field(default_factory=bytearray)
    constants: list = field(default_factory=list)
    names: list[str] = field(default_factory=list)
    lines: list[tuple[int, int]] = field(default_factory=list)  # (start offset, line)
    upvalue_count: int = 0
    upvalue_descs: list[tuple[int, int]] = field(default_factory=list)  # (is_local, index)
    local_count: int = 0
    max_stack: int = 0
    local_names: list[str] = field(default_factory=list)

    # ------------------------------------------------------------ building
    def emit(self, op: Op, *operands: int, line: int | None = None) -> int:
        info = INFO[op]
        if len(operands) != len(info.operands):
            raise ValueError(f"{op.name} takes {len(info.operands)} operand(s), got {len(operands)}")
        start = len(self.code)
        if line is not None:
            self.mark_line(start, line)
        self.code.append(int(op))
        for width, value in zip(info.operands, operands):
            self.write_operand(width, value)
        return start

    def write_operand(self, width: str, value: int) -> None:
        if width == "u8":
            if not 0 <= value <= 0xFF:
                raise OverflowError(f"operand {value} does not fit in u8")
            self.code.append(value)
        else:
            if not 0 <= value <= 0xFFFF:
                raise OverflowError(f"operand {value} does not fit in u16")
            self.code += struct.pack(">H", value)

    def emit_byte(self, value: int) -> None:
        if not 0 <= value <= 0xFF:
            raise OverflowError(f"byte {value} out of range")
        self.code.append(value)

    def mark_line(self, offset: int, line: int) -> None:
        if self.lines and self.lines[-1][1] == line:
            return
        if self.lines and self.lines[-1][0] == offset:
            self.lines[-1] = (offset, line)
        else:
            self.lines.append((offset, line))

    def patch_u16(self, at: int, value: int) -> None:
        if not 0 <= value <= 0xFFFF:
            raise OverflowError(f"jump target {value} does not fit in u16")
        self.code[at : at + 2] = struct.pack(">H", value)

    def add_constant(self, value) -> int:
        for i, existing in enumerate(self.constants):
            if type(existing) is type(value) and not isinstance(value, CodeObject) and existing == value:
                return i
        self.constants.append(value)
        if len(self.constants) > 0x10000:
            raise OverflowError("too many constants in one function")
        return len(self.constants) - 1

    def add_name(self, name: str) -> int:
        try:
            return self.names.index(name)
        except ValueError:
            self.names.append(name)
            return len(self.names) - 1

    # ------------------------------------------------------------- reading
    def line_at(self, offset: int) -> int | None:
        found = None
        for start, line in self.lines:
            if start > offset:
                break
            found = line
        return found

    def read_u16(self, at: int) -> int:
        return (self.code[at] << 8) | self.code[at + 1]

    def decode(self, offset: int) -> Instruction:
        op = Op(self.code[offset])
        info = INFO[op]
        pos = offset + 1
        operands = []
        for width in info.operands:
            if width == "u8":
                operands.append(self.code[pos])
                pos += 1
            else:
                operands.append(self.read_u16(pos))
                pos += 2
        ups: tuple[tuple[int, int], ...] = ()
        if op is Op.CLOSURE:
            fn = self.constants[operands[0]]
            pairs = []
            for _ in range(fn.upvalue_count):
                pairs.append((self.code[pos], self.code[pos + 1]))
                pos += 2
            ups = tuple(pairs)
        return Instruction(offset, op, tuple(operands), pos - offset, self.line_at(offset), ups)

    def instructions(self):
        offset = 0
        while offset < len(self.code):
            ins = self.decode(offset)
            yield ins
            offset += ins.size

    def functions(self):
        """Yield this code object and every nested function, depth first."""
        yield self
        for c in self.constants:
            if isinstance(c, CodeObject):
                yield from c.functions()

    def __repr__(self) -> str:
        return f"<code {self.name} arity={self.arity} {len(self.code)} bytes>"
