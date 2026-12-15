"""Binary bytecode file format (``.tbc``).

Layout (all integers big-endian)::

    magic     4 bytes  b"TBC\\x01"
    version   u16      FORMAT_VERSION
    flags     u16      reserved, must be 0
    function  (see below), the entry point
    crc32     u32      CRC-32 of every preceding byte

    function:
      name          str
      arity         u8
      upvalue_count u8
      local_count   u16
      max_stack     u16
      upvalues      upvalue_count * (u8 is_local, u8 index)
      code          u32 length + bytes
      constants     u16 count + tagged values
      names         u16 count + str
      lines         u32 count + (u32 offset, u32 line)
      local_names   u16 count + str

    str: u32 byte length + UTF-8 bytes
    tagged value: u8 tag then payload
      0 small int  (i64)
      1 big int    (str of decimal digits)
      2 float      (f64)
      3 string     (str)
      4 function   (function)

The format is deterministic: serializing the same code object twice gives
identical bytes.
"""

from __future__ import annotations

import io
import struct
import zlib

from .code import CodeObject
from .errors import FormatError

MAGIC = b"TBC\x01"
FORMAT_VERSION = 1
MAX_DEPTH = 64

TAG_INT, TAG_BIGINT, TAG_FLOAT, TAG_STR, TAG_FUNC = range(5)


class _Writer:
    def __init__(self) -> None:
        self.buf = io.BytesIO()

    def u8(self, v: int) -> None:
        self.buf.write(struct.pack(">B", v))

    def u16(self, v: int) -> None:
        self.buf.write(struct.pack(">H", v))

    def u32(self, v: int) -> None:
        self.buf.write(struct.pack(">I", v))

    def i64(self, v: int) -> None:
        self.buf.write(struct.pack(">q", v))

    def f64(self, v: float) -> None:
        self.buf.write(struct.pack(">d", v))

    def str(self, s: str) -> None:
        data = s.encode("utf-8")
        self.u32(len(data))
        self.buf.write(data)

    def func(self, code: CodeObject) -> None:
        self.str(code.name)
        self.u8(code.arity)
        self.u8(code.upvalue_count)
        self.u16(code.local_count)
        self.u16(code.max_stack)
        descs = code.upvalue_descs or [(0, 0)] * 0
        if len(descs) != code.upvalue_count:
            raise FormatError(f"{code.name}: upvalue descriptors do not match upvalue count")
        for l, i in descs:
            self.u8(l)
            self.u8(i)
        self.u32(len(code.code))
        self.buf.write(bytes(code.code))
        self.u16(len(code.constants))
        for c in code.constants:
            self.value(c)
        self.u16(len(code.names))
        for n in code.names:
            self.str(n)
        self.u32(len(code.lines))
        for off, line in code.lines:
            self.u32(off)
            self.u32(line)
        self.u16(len(code.local_names))
        for n in code.local_names:
            self.str(n)

    def value(self, v) -> None:
        if isinstance(v, bool) or v is None:
            raise FormatError(f"cannot serialize constant {v!r}")
        if isinstance(v, int):
            if -(2**63) <= v < 2**63:
                self.u8(TAG_INT)
                self.i64(v)
            else:
                self.u8(TAG_BIGINT)
                self.str(str(v))
        elif isinstance(v, float):
            self.u8(TAG_FLOAT)
            self.f64(v)
        elif isinstance(v, str):
            self.u8(TAG_STR)
            self.str(v)
        elif isinstance(v, CodeObject):
            self.u8(TAG_FUNC)
            self.func(v)
        else:
            raise FormatError(f"cannot serialize constant of type {type(v).__name__}")


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0
        self.depth = 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise FormatError(f"unexpected end of file at byte {self.pos}")
        chunk = self.data[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack(">I", self.take(4))[0]

    def i64(self) -> int:
        return struct.unpack(">q", self.take(8))[0]

    def f64(self) -> float:
        return struct.unpack(">d", self.take(8))[0]

    def str(self) -> str:
        n = self.u32()
        try:
            return self.take(n).decode("utf-8")
        except UnicodeDecodeError:
            raise FormatError(f"invalid UTF-8 string near byte {self.pos}") from None

    def func(self) -> CodeObject:
        self.depth += 1
        if self.depth > MAX_DEPTH:
            raise FormatError("functions nested too deeply")
        code = CodeObject(self.str())
        code.arity = self.u8()
        code.upvalue_count = self.u8()
        code.local_count = self.u16()
        code.max_stack = self.u16()
        code.upvalue_descs = [(self.u8(), self.u8()) for _ in range(code.upvalue_count)]
        n = self.u32()
        code.code = bytearray(self.take(n))
        code.constants = [self.value() for _ in range(self.u16())]
        code.names = [self.str() for _ in range(self.u16())]
        count = self.u32()
        if count > len(self.data):
            raise FormatError("line table length is larger than the file")
        lines = []
        for _ in range(count):
            lines.append((self.u32(), self.u32()))
        if any(lines[i][0] > lines[i + 1][0] for i in range(len(lines) - 1)):
            raise FormatError(f"{code.name}: line table offsets are not sorted")
        code.lines = lines
        code.local_names = [self.str() for _ in range(self.u16())]
        self.depth -= 1
        return code

    def value(self):
        tag = self.u8()
        if tag == TAG_INT:
            return self.i64()
        if tag == TAG_BIGINT:
            text = self.str()
            try:
                return int(text)
            except ValueError:
                raise FormatError(f"bad big integer {text!r}") from None
        if tag == TAG_FLOAT:
            return self.f64()
        if tag == TAG_STR:
            return self.str()
        if tag == TAG_FUNC:
            return self.func()
        raise FormatError(f"unknown constant tag {tag}")


def dumps(code: CodeObject) -> bytes:
    w = _Writer()
    w.buf.write(MAGIC)
    w.u16(FORMAT_VERSION)
    w.u16(0)
    w.func(code)
    body = w.buf.getvalue()
    return body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def loads(data: bytes, verify: bool = True) -> CodeObject:
    if len(data) < 12:
        raise FormatError("file too short to be a bytecode file")
    if data[:4] != MAGIC:
        raise FormatError("not a Tiny bytecode file (bad magic number)")
    body, crc = data[:-4], struct.unpack(">I", data[-4:])[0]
    if zlib.crc32(body) & 0xFFFFFFFF != crc:
        raise FormatError("checksum mismatch: file is corrupted")
    r = _Reader(body)
    r.take(4)
    version = r.u16()
    if version != FORMAT_VERSION:
        raise FormatError(f"unsupported format version {version} (expected {FORMAT_VERSION})")
    flags = r.u16()
    if flags != 0:
        raise FormatError(f"unknown flags {flags:#x}")
    code = r.func()
    if r.pos != len(body):
        raise FormatError(f"{len(body) - r.pos} trailing byte(s) after the entry function")
    if verify:
        from .verifier import verify as run_verify

        run_verify(code)
    return code


def save(code: CodeObject, path) -> None:
    with open(path, "wb") as f:
        f.write(dumps(code))


def load(path, verify: bool = True) -> CodeObject:
    with open(path, "rb") as f:
        return loads(f.read(), verify=verify)
