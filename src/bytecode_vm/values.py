"""Runtime value model.

Tiny values map onto Python objects:

=========  ==============================
Tiny       Python representation
=========  ==============================
nil        ``None``
bool       ``bool``
number     ``int`` or ``float``
string     ``str``
list       :class:`TinyList`
map        :class:`TinyMap`
function   :class:`Closure` or :class:`NativeFunction`
=========  ==============================

Lists and maps are wrapped so that the VM controls equality and printing
rather than inheriting Python's semantics.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .code import CodeObject


class Upvalue:
    """A captured variable.

    While the enclosing frame is alive the upvalue is *open* and reads and
    writes go to the VM stack slot ``index``. When the frame returns (or the
    block declaring the variable ends) the value is copied into ``closed``
    and the upvalue becomes *closed*. Every closure capturing the same
    variable shares one Upvalue object, which is what makes captured state
    shared.
    """

    __slots__ = ("stack", "index", "closed", "is_open")

    def __init__(self, stack: list, index: int):
        self.stack = stack
        self.index = index
        self.closed = None
        self.is_open = True

    def get(self):
        return self.stack[self.index] if self.is_open else self.closed

    def set(self, value) -> None:
        if self.is_open:
            self.stack[self.index] = value
        else:
            self.closed = value

    def close(self) -> None:
        self.closed = self.stack[self.index]
        self.is_open = False
        self.stack = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        state = f"open@{self.index}" if self.is_open else f"closed={self.closed!r}"
        return f"<upvalue {state}>"


@dataclass(eq=False)
class Closure:
    code: CodeObject
    upvalues: list[Upvalue] = field(default_factory=list)

    @property
    def name(self) -> str:
        return self.code.name

    @property
    def arity(self) -> int:
        return self.code.arity


@dataclass(eq=False)
class NativeFunction:
    name: str
    arity: int | None  # None = variadic
    fn: Callable
    min_arity: int = 0
    wants_vm: bool = False


class TinyList:
    __slots__ = ("items",)

    def __init__(self, items=None):
        self.items = list(items) if items is not None else []

    def __len__(self) -> int:
        return len(self.items)

    def __repr__(self) -> str:
        return f"TinyList({self.items!r})"


class TinyMap:
    __slots__ = ("entries",)

    def __init__(self, entries=None):
        self.entries: dict = dict(entries) if entries is not None else {}

    def __len__(self) -> int:
        return len(self.entries)

    def __repr__(self) -> str:
        return f"TinyMap({self.entries!r})"


class Iterator:
    """Iterator state used by ``for (x in ...)`` loops."""

    __slots__ = ("items", "pos")

    def __init__(self, items: list):
        self.items = items
        self.pos = 0


HASHABLE = (type(None), bool, int, float, str)


def type_name(v) -> str:
    if v is None:
        return "nil"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, (int, float)):
        return "number"
    if isinstance(v, str):
        return "string"
    if isinstance(v, TinyList):
        return "list"
    if isinstance(v, TinyMap):
        return "map"
    if isinstance(v, (Closure, NativeFunction)):
        return "function"
    if isinstance(v, Iterator):
        return "iterator"
    return type(v).__name__


def truthy(v) -> bool:
    """Only ``nil`` and ``false`` are falsey; 0 and "" are truthy."""
    return not (v is None or v is False)


def equal(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, TinyList) and isinstance(b, TinyList):
        if a is b:
            return True
        return len(a.items) == len(b.items) and all(equal(x, y) for x, y in zip(a.items, b.items))
    if isinstance(a, TinyMap) and isinstance(b, TinyMap):
        if a is b:
            return True
        if a.entries.keys() != b.entries.keys():
            return False
        return all(equal(a.entries[k], b.entries[k]) for k in a.entries)
    if type(a) is not type(b):
        return False
    if isinstance(a, (Closure, NativeFunction)):
        return a is b
    return a == b


def map_key(v):
    """Normalise a map key. Booleans and numbers must stay distinct."""
    if not isinstance(v, HASHABLE):
        raise TypeError(f"{type_name(v)} cannot be used as a map key")
    if isinstance(v, bool):
        return ("bool", v)
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def unmap_key(k):
    if isinstance(k, tuple) and k and k[0] == "bool":
        return k[1]
    return k


def format_number(n) -> str:
    if isinstance(n, float):
        if n != n:
            return "nan"
        if n in (float("inf"), float("-inf")):
            return "inf" if n > 0 else "-inf"
        if n.is_integer() and abs(n) < 1e16:
            return str(int(n))
        return repr(n)
    return str(n)


def to_str(v, _seen: set[int] | None = None) -> str:
    """Render a value the way ``print`` shows it."""
    if v is None:
        return "nil"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if isinstance(v, (int, float)):
        return format_number(v)
    if isinstance(v, str):
        return v
    seen = _seen if _seen is not None else set()
    if isinstance(v, TinyList):
        if id(v) in seen:
            return "[...]"
        seen.add(id(v))
        try:
            return "[" + ", ".join(to_repr(x, seen) for x in v.items) + "]"
        finally:
            seen.discard(id(v))
    if isinstance(v, TinyMap):
        if id(v) in seen:
            return "{...}"
        seen.add(id(v))
        try:
            return "{" + ", ".join(f"{to_repr(unmap_key(k), seen)}: {to_repr(x, seen)}" for k, x in v.entries.items()) + "}"
        finally:
            seen.discard(id(v))
    if isinstance(v, Closure):
        return f"<fn {v.name}>"
    if isinstance(v, NativeFunction):
        return f"<native fn {v.name}>"
    if isinstance(v, Iterator):
        return "<iterator>"
    return f"<{type(v).__name__}>"


def to_repr(v, seen: set[int] | None = None) -> str:
    """Like :func:`to_str` but quotes strings (used inside containers)."""
    if isinstance(v, str):
        out = v.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t")
        return f'"{out}"'
    return to_str(v, seen)
