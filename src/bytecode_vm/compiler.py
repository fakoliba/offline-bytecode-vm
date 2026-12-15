"""Single-pass compiler from AST to bytecode.

Scoping follows the classic "locals on the stack" design:

* Variables declared at the top level outside any block are globals and
  live in a dictionary keyed by name.
* Everything else (parameters, ``let`` inside blocks or functions) is a
  local occupying a fixed stack slot relative to the frame base.
* A local referenced from a nested function becomes an upvalue. Captured
  locals are closed (moved off the stack) by ``CLOSE_UPVALUE`` at scope end
  or by ``RETURN``.

Slot 0 of every frame holds the function being called, so parameters start
at slot 1.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import ast as A
from .code import CodeObject
from .errors import CompileError
from .opcodes import BINARY_OPS, Op
from .parser import parse

MAX_LOCALS = 256
MAX_UPVALUES = 256


@dataclass
class Local:
    name: str
    depth: int  # -1 while the initializer is being compiled
    captured: bool = False


@dataclass
class Loop:
    depth: int                       # scope depth outside the loop body
    continue_target: int | None      # known for while loops (backward jump)
    breaks: list[int] = field(default_factory=list)
    continues: list[int] = field(default_factory=list)


class FunctionState:
    def __init__(self, code: CodeObject, enclosing: "FunctionState | None", kind: str):
        self.code = code
        self.enclosing = enclosing
        self.kind = kind  # "script" | "function"
        self.locals: list[Local] = [Local("" if kind == "script" else code.name, 0)]
        self.upvalues: list[tuple[int, int]] = []  # (is_local, index)
        self.scope_depth = 0
        self.loops: list[Loop] = []

    def resolve_local(self, name: str, line: int) -> int | None:
        for i in range(len(self.locals) - 1, -1, -1):
            loc = self.locals[i]
            if loc.name == name:
                if loc.depth == -1:
                    raise CompileError(f"cannot read local variable {name!r} in its own initializer", line)
                return i
        return None

    def add_upvalue(self, is_local: int, index: int, line: int) -> int:
        key = (is_local, index)
        if key in self.upvalues:
            return self.upvalues.index(key)
        if len(self.upvalues) >= MAX_UPVALUES:
            raise CompileError("too many captured variables in one function", line)
        self.upvalues.append(key)
        return len(self.upvalues) - 1

    def resolve_upvalue(self, name: str, line: int) -> int | None:
        if self.enclosing is None:
            return None
        idx = self.enclosing.resolve_local(name, line)
        if idx is not None:
            self.enclosing.locals[idx].captured = True
            return self.add_upvalue(1, idx, line)
        up = self.enclosing.resolve_upvalue(name, line)
        if up is not None:
            return self.add_upvalue(0, up, line)
        return None


class Compiler:
    def __init__(self) -> None:
        self.fs: FunctionState = FunctionState(CodeObject("<script>"), None, "script")
        self.line = 1

    # ------------------------------------------------------------ helpers
    @property
    def code(self) -> CodeObject:
        return self.fs.code

    def emit(self, op: Op, *operands: int) -> int:
        try:
            return self.code.emit(op, *operands, line=self.line)
        except OverflowError as e:
            raise CompileError(str(e), self.line) from None

    def emit_jump(self, op: Op) -> int:
        start = self.emit(op, 0xFFFF)
        return start + 1  # position of the operand to patch

    def patch_jump(self, operand_at: int, target: int | None = None) -> None:
        dest = len(self.code.code) if target is None else target
        try:
            self.code.patch_u16(operand_at, dest)
        except OverflowError:
            raise CompileError("function body too large for 16-bit jumps", self.line) from None

    def emit_loop(self, target: int) -> None:
        self.emit(Op.LOOP, target)

    def constant(self, value) -> None:
        try:
            idx = self.code.add_constant(value)
        except OverflowError as e:
            raise CompileError(str(e), self.line) from None
        self.emit(Op.CONST, idx)

    def name_index(self, name: str) -> int:
        idx = self.code.add_name(name)
        if idx > 0xFFFF:
            raise CompileError("too many names in one function", self.line)
        return idx

    # ------------------------------------------------------------- scopes
    def begin_scope(self) -> None:
        self.fs.scope_depth += 1

    def end_scope(self) -> None:
        fs = self.fs
        fs.scope_depth -= 1
        while fs.locals and fs.locals[-1].depth > fs.scope_depth:
            loc = fs.locals.pop()
            self.emit(Op.CLOSE_UPVALUE if loc.captured else Op.POP)

    def pop_locals_above(self, depth: int) -> None:
        """Emit pops for locals deeper than ``depth`` without forgetting them."""
        for loc in reversed(self.fs.locals):
            if loc.depth <= depth:
                break
            self.emit(Op.CLOSE_UPVALUE if loc.captured else Op.POP)

    def declare_local(self, name: str, line: int) -> None:
        fs = self.fs
        for loc in reversed(fs.locals):
            if loc.depth != -1 and loc.depth < fs.scope_depth:
                break
            if loc.name == name:
                raise CompileError(f"variable {name!r} already declared in this scope", line)
        if len(fs.locals) >= MAX_LOCALS:
            raise CompileError("too many local variables in one function", line)
        fs.locals.append(Local(name, -1))
        fs.code.local_count = max(fs.code.local_count, len(fs.locals))
        slot = len(fs.locals) - 1
        names = fs.code.local_names
        while len(names) <= slot:
            names.append("")
        if not names[slot]:
            names[slot] = name
        elif name not in names[slot].split("|"):
            names[slot] = names[slot] + "|" + name

    def mark_initialized(self) -> None:
        self.fs.locals[-1].depth = self.fs.scope_depth

    def is_global_scope(self) -> bool:
        return self.fs.kind == "script" and self.fs.scope_depth == 0

    # -------------------------------------------------------------- entry
    def compile_program(self, program: A.Program) -> CodeObject:
        for stmt in program.body:
            self.stmt(stmt)
        self.emit(Op.NIL)
        self.emit(Op.RETURN)
        self.finish(self.fs)
        return self.code

    def finish(self, fs: FunctionState) -> None:
        from .verifier import compute_max_stack

        fs.code.upvalue_count = len(fs.upvalues)
        fs.code.upvalue_descs = list(fs.upvalues)
        fs.code.max_stack = compute_max_stack(fs.code)

    # --------------------------------------------------------- statements
    def stmt(self, node: A.Node) -> None:
        self.line = node.line
        method = getattr(self, "stmt_" + type(node).__name__, None)
        if method is None:
            raise CompileError(f"cannot compile statement {type(node).__name__}", node.line)
        method(node)

    def stmt_ExprStmt(self, node: A.ExprStmt) -> None:
        self.expr(node.expr)
        self.emit(Op.POP)

    def stmt_Print(self, node: A.Print) -> None:
        for a in node.args:
            self.expr(a)
        self.line = node.line
        self.emit(Op.PRINT, len(node.args))

    def stmt_Let(self, node: A.Let) -> None:
        if self.is_global_scope():
            if node.value is None:
                self.emit(Op.NIL)
            else:
                self.expr(node.value)
            self.line = node.line
            self.emit(Op.DEFINE_GLOBAL, self.name_index(node.name))
            return
        self.declare_local(node.name, node.line)
        if node.value is None:
            self.emit(Op.NIL)
        else:
            self.expr(node.value)
        self.mark_initialized()

    def stmt_FnDecl(self, node: A.FnDecl) -> None:
        name = node.func.name
        if self.is_global_scope():
            self.function(node.func)
            self.emit(Op.DEFINE_GLOBAL, self.name_index(name))
            return
        self.declare_local(name, node.line)
        self.mark_initialized()  # allow recursion
        self.function(node.func)

    def stmt_Block(self, node: A.Block) -> None:
        self.begin_scope()
        for s in node.body:
            self.stmt(s)
        self.end_scope()

    def stmt_If(self, node: A.If) -> None:
        self.expr(node.cond)
        self.line = node.line
        else_jump = self.emit_jump(Op.JUMP_IF_FALSE)
        self.scoped_stmt(node.then)
        if node.otherwise is not None:
            end_jump = self.emit_jump(Op.JUMP)
            self.patch_jump(else_jump)
            self.scoped_stmt(node.otherwise)
            self.patch_jump(end_jump)
        else:
            self.patch_jump(else_jump)

    def scoped_stmt(self, node: A.Node) -> None:
        """Compile a branch/loop body so a bare ``let`` is local to it."""
        if isinstance(node, A.Block):
            self.stmt(node)
        else:
            self.begin_scope()
            self.stmt(node)
            self.end_scope()

    def stmt_While(self, node: A.While) -> None:
        start = len(self.code.code)
        loop = Loop(self.fs.scope_depth, start)
        self.expr(node.cond)
        self.line = node.line
        exit_jump = self.emit_jump(Op.JUMP_IF_FALSE)
        self.fs.loops.append(loop)
        self.scoped_stmt(node.body)
        self.fs.loops.pop()
        self.line = node.line
        self.emit_loop(start)
        self.patch_jump(exit_jump)
        for b in loop.breaks:
            self.patch_jump(b)

    def stmt_For(self, node: A.For) -> None:
        self.begin_scope()
        if node.init is not None:
            self.stmt(node.init)
        self.line = node.line
        start = len(self.code.code)
        exit_jump = None
        if node.cond is not None:
            self.expr(node.cond)
            exit_jump = self.emit_jump(Op.JUMP_IF_FALSE)
        loop = Loop(self.fs.scope_depth, None)
        self.fs.loops.append(loop)
        self.scoped_stmt(node.body)
        self.fs.loops.pop()
        for c in loop.continues:
            self.patch_jump(c)
        if node.step is not None:
            self.expr(node.step)
            self.emit(Op.POP)
        self.line = node.line
        self.emit_loop(start)
        if exit_jump is not None:
            self.patch_jump(exit_jump)
        for b in loop.breaks:
            self.patch_jump(b)
        self.end_scope()

    def stmt_ForIn(self, node: A.ForIn) -> None:
        self.begin_scope()
        self.expr(node.iterable)
        self.line = node.line
        self.emit(Op.GET_ITER)
        self.declare_local(" iter", node.line)
        self.mark_initialized()
        start = len(self.code.code)
        loop = Loop(self.fs.scope_depth, start)
        exit_jump = self.emit_jump(Op.FOR_ITER)
        self.begin_scope()
        self.declare_local(node.var, node.line)
        self.mark_initialized()
        self.fs.loops.append(loop)
        if isinstance(node.body, A.Block):
            for s in node.body.body:
                self.stmt(s)
        else:
            self.stmt(node.body)
        self.fs.loops.pop()
        self.line = node.line
        self.end_scope()
        self.emit_loop(start)
        self.patch_jump(exit_jump)
        for b in loop.breaks:
            self.patch_jump(b)
        self.end_scope()

    def stmt_Break(self, node: A.Break) -> None:
        if not self.fs.loops:
            raise CompileError("'break' outside of a loop", node.line)
        loop = self.fs.loops[-1]
        self.pop_locals_above(loop.depth)
        loop.breaks.append(self.emit_jump(Op.JUMP))

    def stmt_Continue(self, node: A.Continue) -> None:
        if not self.fs.loops:
            raise CompileError("'continue' outside of a loop", node.line)
        loop = self.fs.loops[-1]
        self.pop_locals_above(loop.depth)
        if loop.continue_target is not None:
            self.emit_loop(loop.continue_target)
        else:
            loop.continues.append(self.emit_jump(Op.JUMP))

    def stmt_Return(self, node: A.Return) -> None:
        if self.fs.kind == "script":
            raise CompileError("'return' outside of a function", node.line)
        if node.value is None:
            self.emit(Op.NIL)
        else:
            self.expr(node.value)
        self.line = node.line
        self.emit(Op.RETURN)

    # -------------------------------------------------------- expressions
    def expr(self, node: A.Node) -> None:
        self.line = node.line
        method = getattr(self, "expr_" + type(node).__name__, None)
        if method is None:
            raise CompileError(f"cannot compile expression {type(node).__name__}", node.line)
        method(node)

    def expr_Literal(self, node: A.Literal) -> None:
        v = node.value
        if v is None:
            self.emit(Op.NIL)
        elif v is True:
            self.emit(Op.TRUE)
        elif v is False:
            self.emit(Op.FALSE)
        else:
            self.constant(v)

    def expr_Name(self, node: A.Name) -> None:
        self.load_name(node.name, node.line)

    def load_name(self, name: str, line: int) -> None:
        idx = self.fs.resolve_local(name, line)
        if idx is not None:
            self.emit(Op.GET_LOCAL, idx)
            return
        up = self.fs.resolve_upvalue(name, line)
        if up is not None:
            self.emit(Op.GET_UPVALUE, up)
            return
        self.emit(Op.GET_GLOBAL, self.name_index(name))

    def store_name(self, name: str, line: int) -> None:
        idx = self.fs.resolve_local(name, line)
        if idx is not None:
            self.emit(Op.SET_LOCAL, idx)
            return
        up = self.fs.resolve_upvalue(name, line)
        if up is not None:
            self.emit(Op.SET_UPVALUE, up)
            return
        self.emit(Op.SET_GLOBAL, self.name_index(name))

    def expr_Unary(self, node: A.Unary) -> None:
        self.expr(node.operand)
        self.line = node.line
        self.emit(Op.NEG if node.op == "-" else Op.NOT)

    def expr_Binary(self, node: A.Binary) -> None:
        self.expr(node.left)
        self.expr(node.right)
        self.line = node.line
        self.emit(BINARY_OPS[node.op])

    def expr_Logical(self, node: A.Logical) -> None:
        self.expr(node.left)
        self.line = node.line
        op = Op.JUMP_IF_FALSE_KEEP if node.op == "and" else Op.JUMP_IF_TRUE_KEEP
        jump = self.emit_jump(op)
        self.expr(node.right)
        self.patch_jump(jump)

    def expr_Conditional(self, node: A.Conditional) -> None:
        self.expr(node.cond)
        self.line = node.line
        else_jump = self.emit_jump(Op.JUMP_IF_FALSE)
        self.expr(node.then)
        end_jump = self.emit_jump(Op.JUMP)
        self.patch_jump(else_jump)
        self.expr(node.otherwise)
        self.patch_jump(end_jump)

    def expr_Assign(self, node: A.Assign) -> None:
        t = node.target
        if isinstance(t, A.Name):
            if node.op is not None:
                self.load_name(t.name, node.line)
                self.expr(node.value)
                self.line = node.line
                self.emit(BINARY_OPS[node.op])
            else:
                self.expr(node.value)
            self.line = node.line
            self.store_name(t.name, node.line)
            return
        # Index or attribute target: obj key value INDEX_SET
        self.expr(t.obj)
        if isinstance(t, A.Index):
            self.expr(t.index)
        else:
            self.constant(t.name)
        if node.op is not None:
            self.emit(Op.DUP2)
            self.emit(Op.INDEX_GET)
            self.expr(node.value)
            self.line = node.line
            self.emit(BINARY_OPS[node.op])
        else:
            self.expr(node.value)
        self.line = node.line
        self.emit(Op.INDEX_SET)

    def expr_Call(self, node: A.Call) -> None:
        self.expr(node.callee)
        for a in node.args:
            self.expr(a)
        self.line = node.line
        self.emit(Op.CALL, len(node.args))

    def expr_Index(self, node: A.Index) -> None:
        self.expr(node.obj)
        self.expr(node.index)
        self.line = node.line
        self.emit(Op.INDEX_GET)

    def expr_Attribute(self, node: A.Attribute) -> None:
        self.expr(node.obj)
        self.line = node.line
        self.emit(Op.GET_ATTR, self.name_index(node.name))

    def expr_ListLit(self, node: A.ListLit) -> None:
        for item in node.items:
            self.expr(item)
        self.line = node.line
        self.emit(Op.BUILD_LIST, len(node.items))

    def expr_MapLit(self, node: A.MapLit) -> None:
        for k, v in node.pairs:
            self.expr(k)
            self.expr(v)
        self.line = node.line
        self.emit(Op.BUILD_MAP, len(node.pairs))

    def expr_FunctionExpr(self, node: A.FunctionExpr) -> None:
        self.function(node)

    def function(self, node: A.FunctionExpr) -> None:
        code = CodeObject(node.name, len(node.params))
        fs = FunctionState(code, self.fs, "function")
        outer_line = self.line
        self.fs = fs
        try:
            self.begin_scope()
            for p in node.params:
                self.declare_local(p, node.line)
                self.mark_initialized()
            code.local_names[0:1] = [node.name] if code.local_names else [node.name]
            for s in node.body:
                self.stmt(s)
            self.line = node.body[-1].line if node.body else node.line
            self.emit(Op.NIL)
            self.emit(Op.RETURN)
            self.finish(fs)
        finally:
            self.fs = fs.enclosing  # type: ignore[assignment]
        self.line = outer_line
        idx = self.code.add_constant(code)
        self.emit(Op.CLOSURE, idx)
        for is_local, index in fs.upvalues:
            self.code.emit_byte(is_local)
            self.code.emit_byte(index)


def compile_source(source: str, optimize: bool = False) -> CodeObject:
    program = parse(source)
    code = Compiler().compile_program(program)
    if optimize:
        from .optimizer import optimize as run_optimizer

        code = run_optimizer(code)
    return code
