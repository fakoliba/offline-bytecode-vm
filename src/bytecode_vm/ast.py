"""Abstract syntax tree node definitions.

Every node records the source line it started on so later stages can
attach locations to errors and to the bytecode line table.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Node:
    line: int


# ---------------------------------------------------------------- expressions


@dataclass
class Literal(Node):
    value: object


@dataclass
class Name(Node):
    name: str


@dataclass
class Unary(Node):
    op: str
    operand: Node


@dataclass
class Binary(Node):
    op: str
    left: Node
    right: Node


@dataclass
class Logical(Node):
    op: str  # "and" | "or"
    left: Node
    right: Node


@dataclass
class Assign(Node):
    target: Node  # Name | Index | Attribute
    value: Node
    op: str | None = None  # augmented operator such as "+", or None


@dataclass
class Call(Node):
    callee: Node
    args: list[Node]


@dataclass
class Index(Node):
    obj: Node
    index: Node


@dataclass
class Attribute(Node):
    obj: Node
    name: str


@dataclass
class ListLit(Node):
    items: list[Node]


@dataclass
class MapLit(Node):
    pairs: list[tuple[Node, Node]]


@dataclass
class FunctionExpr(Node):
    name: str
    params: list[str]
    body: list[Node]


@dataclass
class Conditional(Node):
    """``if`` used as an expression: ``if (c) a else b``."""

    cond: Node
    then: Node
    otherwise: Node


# ----------------------------------------------------------------- statements


@dataclass
class ExprStmt(Node):
    expr: Node


@dataclass
class Print(Node):
    args: list[Node]


@dataclass
class Let(Node):
    name: str
    value: Node | None


@dataclass
class FnDecl(Node):
    func: FunctionExpr


@dataclass
class Block(Node):
    body: list[Node]


@dataclass
class If(Node):
    cond: Node
    then: Node
    otherwise: Node | None


@dataclass
class While(Node):
    cond: Node
    body: Node


@dataclass
class For(Node):
    init: Node | None
    cond: Node | None
    step: Node | None
    body: Node


@dataclass
class ForIn(Node):
    var: str
    iterable: Node
    body: Node


@dataclass
class Return(Node):
    value: Node | None


@dataclass
class Break(Node):
    pass


@dataclass
class Continue(Node):
    pass


@dataclass
class Program(Node):
    body: list[Node] = field(default_factory=list)


def dump(node: object, indent: int = 0) -> str:
    """Return an indented, human-readable rendering of a tree."""
    pad = "  " * indent
    if isinstance(node, list):
        if not node:
            return pad + "[]"
        return "\n".join(dump(n, indent) for n in node)
    if isinstance(node, tuple):
        return "\n".join(dump(n, indent) for n in node)
    if not isinstance(node, Node):
        return pad + repr(node)
    fields = [(k, v) for k, v in vars(node).items() if k != "line"]
    simple = [(k, v) for k, v in fields if not isinstance(v, (Node, list, tuple))]
    nested = [(k, v) for k, v in fields if isinstance(v, (Node, list, tuple))]
    head = pad + type(node).__name__
    if simple:
        head += " " + " ".join(f"{k}={v!r}" for k, v in simple)
    head += f"  @{node.line}"
    out = [head]
    for k, v in nested:
        out.append(pad + "  " + k + ":")
        out.append(dump(v, indent + 2))
    return "\n".join(out)
