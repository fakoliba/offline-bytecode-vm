"""Recursive-descent parser producing :mod:`bytecode_vm.ast` trees.

Grammar summary (see docs/LANGUAGE.md for the full reference)::

    program    := statement* EOF
    statement  := letStmt | fnDecl | ifStmt | whileStmt | forStmt
                | returnStmt | "break" ";" | "continue" ";"
                | printStmt | block | exprStmt
    expression := assignment
    assignment := (call ".")? IDENT assignOp assignment | ternary
    ternary    := orExpr
    orExpr     := andExpr ("or" andExpr)*
    andExpr    := notExpr ("and" notExpr)*
    notExpr    := "not" notExpr | equality
    equality   := comparison (("==" | "!=") comparison)*
    comparison := term (("<" | "<=" | ">" | ">=") term)*
    term       := factor (("+" | "-") factor)*
    factor     := unary (("*" | "/" | "//" | "%") unary)*
    unary      := "-" unary | call
    call       := primary ( "(" args ")" | "[" expr "]" | "." IDENT )*
"""

from __future__ import annotations

from . import ast as A
from .errors import ParseError
from .lexer import T, Token, tokenize

ASSIGN_OPS = {
    T.ASSIGN: None,
    T.PLUS_ASSIGN: "+",
    T.MINUS_ASSIGN: "-",
    T.STAR_ASSIGN: "*",
    T.SLASH_ASSIGN: "/",
}

MAX_PARAMS = 255
MAX_ARGS = 255


class Parser:
    def __init__(self, tokens: list[Token]):
        self.toks = tokens
        self.i = 0
        self.loop_depth = 0
        self.fn_depth = 0
        self.anon_counter = 0

    # ------------------------------------------------------------ helpers
    @property
    def cur(self) -> Token:
        return self.toks[self.i]

    def peek_kind(self, offset: int = 1) -> T:
        j = min(self.i + offset, len(self.toks) - 1)
        return self.toks[j].kind

    def check(self, *kinds: T) -> bool:
        return self.cur.kind in kinds

    def match(self, *kinds: T) -> Token | None:
        if self.cur.kind in kinds:
            tok = self.cur
            self.i += 1
            return tok
        return None

    def expect(self, kind: T, what: str) -> Token:
        if self.cur.kind is kind:
            tok = self.cur
            self.i += 1
            return tok
        raise self.error(f"expected {what}")

    def error(self, msg: str, tok: Token | None = None) -> ParseError:
        tok = tok or self.cur
        found = "end of input" if tok.kind is T.EOF else repr(tok.text)
        return ParseError(f"{msg}, found {found}", tok.line, tok.column)

    # --------------------------------------------------------- statements
    def program(self) -> A.Program:
        body = []
        while not self.check(T.EOF):
            body.append(self.statement())
        return A.Program(1, body)

    def statement(self) -> A.Node:
        tok = self.cur
        k = tok.kind
        if k is T.LET:
            return self.let_stmt()
        if k is T.FN and self.peek_kind() is T.IDENT:
            return self.fn_decl()
        if k is T.IF:
            return self.if_stmt()
        if k is T.WHILE:
            return self.while_stmt()
        if k is T.FOR:
            return self.for_stmt()
        if k is T.RETURN:
            return self.return_stmt()
        if k is T.BREAK:
            self.i += 1
            if self.loop_depth == 0:
                raise ParseError("'break' outside of a loop", tok.line, tok.column)
            self.expect(T.SEMI, "';' after 'break'")
            return A.Break(tok.line)
        if k is T.CONTINUE:
            self.i += 1
            if self.loop_depth == 0:
                raise ParseError("'continue' outside of a loop", tok.line, tok.column)
            self.expect(T.SEMI, "';' after 'continue'")
            return A.Continue(tok.line)
        if k is T.PRINT:
            return self.print_stmt()
        if k is T.LBRACE:
            return self.block()
        expr = self.expression()
        self.expect(T.SEMI, "';' after expression")
        return A.ExprStmt(tok.line, expr)

    def let_stmt(self) -> A.Let:
        tok = self.expect(T.LET, "'let'")
        name = self.expect(T.IDENT, "variable name").text
        value = None
        if self.match(T.ASSIGN):
            value = self.expression()
        self.expect(T.SEMI, "';' after variable declaration")
        return A.Let(tok.line, name, value)

    def fn_decl(self) -> A.FnDecl:
        tok = self.expect(T.FN, "'fn'")
        name = self.expect(T.IDENT, "function name").text
        func = self.function_rest(name, tok.line)
        return A.FnDecl(tok.line, func)

    def function_rest(self, name: str, line: int) -> A.FunctionExpr:
        self.expect(T.LPAREN, "'(' after function name")
        params: list[str] = []
        if not self.check(T.RPAREN):
            while True:
                ptok = self.expect(T.IDENT, "parameter name")
                if ptok.text in params:
                    raise ParseError(f"duplicate parameter {ptok.text!r}", ptok.line, ptok.column)
                params.append(ptok.text)
                if len(params) > MAX_PARAMS:
                    raise ParseError(f"too many parameters (max {MAX_PARAMS})", ptok.line, ptok.column)
                if not self.match(T.COMMA):
                    break
        self.expect(T.RPAREN, "')' after parameters")
        saved_loop = self.loop_depth
        self.loop_depth = 0
        self.fn_depth += 1
        try:
            body = self.block().body
        finally:
            self.fn_depth -= 1
            self.loop_depth = saved_loop
        return A.FunctionExpr(line, name, params, body)

    def if_stmt(self) -> A.If:
        tok = self.expect(T.IF, "'if'")
        self.expect(T.LPAREN, "'(' after 'if'")
        cond = self.expression()
        self.expect(T.RPAREN, "')' after condition")
        then = self.statement()
        otherwise = None
        if self.match(T.ELSE):
            otherwise = self.statement()
        return A.If(tok.line, cond, then, otherwise)

    def while_stmt(self) -> A.While:
        tok = self.expect(T.WHILE, "'while'")
        self.expect(T.LPAREN, "'(' after 'while'")
        cond = self.expression()
        self.expect(T.RPAREN, "')' after condition")
        body = self.loop_body()
        return A.While(tok.line, cond, body)

    def loop_body(self) -> A.Node:
        self.loop_depth += 1
        try:
            return self.statement()
        finally:
            self.loop_depth -= 1

    def for_stmt(self) -> A.Node:
        tok = self.expect(T.FOR, "'for'")
        self.expect(T.LPAREN, "'(' after 'for'")
        # for (x in expr)
        if self.check(T.IDENT) and self.toks[self.i + 1].kind is T.IDENT and self.toks[self.i + 1].text == "in":
            var = self.cur.text
            self.i += 2
            iterable = self.expression()
            self.expect(T.RPAREN, "')' after for-in clause")
            body = self.loop_body()
            return A.ForIn(tok.line, var, iterable, body)
        init: A.Node | None = None
        if self.check(T.LET):
            init = self.let_stmt()
        elif not self.match(T.SEMI):
            e = self.expression()
            init = A.ExprStmt(e.line, e)
            self.expect(T.SEMI, "';' after loop initializer")
        cond = None if self.check(T.SEMI) else self.expression()
        self.expect(T.SEMI, "';' after loop condition")
        step = None if self.check(T.RPAREN) else self.expression()
        self.expect(T.RPAREN, "')' after for clauses")
        body = self.loop_body()
        return A.For(tok.line, init, cond, step, body)

    def return_stmt(self) -> A.Return:
        tok = self.expect(T.RETURN, "'return'")
        if self.fn_depth == 0:
            raise ParseError("'return' outside of a function", tok.line, tok.column)
        value = None
        if not self.check(T.SEMI):
            value = self.expression()
        self.expect(T.SEMI, "';' after return value")
        return A.Return(tok.line, value)

    def print_stmt(self) -> A.Print:
        tok = self.expect(T.PRINT, "'print'")
        self.expect(T.LPAREN, "'(' after 'print'")
        args = self.arguments()
        self.expect(T.SEMI, "';' after print")
        return A.Print(tok.line, args)

    def block(self) -> A.Block:
        tok = self.expect(T.LBRACE, "'{'")
        body = []
        while not self.check(T.RBRACE, T.EOF):
            body.append(self.statement())
        if self.check(T.EOF):
            raise ParseError("unclosed '{'", tok.line, tok.column)
        self.expect(T.RBRACE, "'}'")
        return A.Block(tok.line, body)

    # -------------------------------------------------------- expressions
    def expression(self) -> A.Node:
        return self.assignment()

    def assignment(self) -> A.Node:
        target = self.or_expr()
        tok = self.cur
        if tok.kind in ASSIGN_OPS:
            self.i += 1
            value = self.assignment()
            if not isinstance(target, (A.Name, A.Index, A.Attribute)):
                raise ParseError("invalid assignment target", tok.line, tok.column)
            return A.Assign(tok.line, target, value, ASSIGN_OPS[tok.kind])
        return target

    def or_expr(self) -> A.Node:
        left = self.and_expr()
        while (tok := self.match(T.OR)):
            left = A.Logical(tok.line, "or", left, self.and_expr())
        return left

    def and_expr(self) -> A.Node:
        left = self.not_expr()
        while (tok := self.match(T.AND)):
            left = A.Logical(tok.line, "and", left, self.not_expr())
        return left

    def not_expr(self) -> A.Node:
        if (tok := self.match(T.NOT)):
            return A.Unary(tok.line, "not", self.not_expr())
        return self.equality()

    def _binary(self, sub, kinds: dict[T, str]) -> A.Node:
        left = sub()
        while self.cur.kind in kinds:
            tok = self.cur
            self.i += 1
            left = A.Binary(tok.line, kinds[tok.kind], left, sub())
        return left

    def equality(self) -> A.Node:
        return self._binary(self.comparison, {T.EQ: "==", T.NE: "!="})

    def comparison(self) -> A.Node:
        return self._binary(self.term, {T.LT: "<", T.LE: "<=", T.GT: ">", T.GE: ">="})

    def term(self) -> A.Node:
        return self._binary(self.factor, {T.PLUS: "+", T.MINUS: "-"})

    def factor(self) -> A.Node:
        return self._binary(self.unary, {T.STAR: "*", T.SLASH: "/", T.SLASHSLASH: "//", T.PERCENT: "%"})

    def unary(self) -> A.Node:
        if (tok := self.match(T.MINUS)):
            return A.Unary(tok.line, "-", self.unary())
        return self.call()

    def call(self) -> A.Node:
        expr = self.primary()
        while True:
            if (tok := self.match(T.LPAREN)):
                args = self.arguments()
                expr = A.Call(tok.line, expr, args)
            elif (tok := self.match(T.LBRACKET)):
                idx = self.expression()
                self.expect(T.RBRACKET, "']' after index")
                expr = A.Index(tok.line, expr, idx)
            elif (tok := self.match(T.DOT)):
                name = self.expect(T.IDENT, "property name after '.'").text
                expr = A.Attribute(tok.line, expr, name)
            else:
                return expr

    def arguments(self) -> list[A.Node]:
        args: list[A.Node] = []
        if not self.check(T.RPAREN):
            while True:
                args.append(self.expression())
                if len(args) > MAX_ARGS:
                    raise self.error(f"too many arguments (max {MAX_ARGS})")
                if not self.match(T.COMMA):
                    break
        self.expect(T.RPAREN, "')' after arguments")
        return args

    def primary(self) -> A.Node:
        tok = self.cur
        k = tok.kind
        if k is T.NUMBER or k is T.STRING:
            self.i += 1
            return A.Literal(tok.line, tok.value)
        if k is T.TRUE:
            self.i += 1
            return A.Literal(tok.line, True)
        if k is T.FALSE:
            self.i += 1
            return A.Literal(tok.line, False)
        if k is T.NIL:
            self.i += 1
            return A.Literal(tok.line, None)
        if k is T.IDENT:
            self.i += 1
            return A.Name(tok.line, tok.text)
        if k is T.LPAREN:
            self.i += 1
            e = self.expression()
            self.expect(T.RPAREN, "')' after expression")
            return e
        if k is T.LBRACKET:
            self.i += 1
            items: list[A.Node] = []
            while not self.check(T.RBRACKET):
                items.append(self.expression())
                if not self.match(T.COMMA):
                    break
            self.expect(T.RBRACKET, "']' after list items")
            return A.ListLit(tok.line, items)
        if k is T.LBRACE:
            self.i += 1
            pairs: list[tuple[A.Node, A.Node]] = []
            while not self.check(T.RBRACE):
                key = self.expression()
                self.expect(T.COLON, "':' after map key")
                pairs.append((key, self.expression()))
                if not self.match(T.COMMA):
                    break
            self.expect(T.RBRACE, "'}' after map entries")
            return A.MapLit(tok.line, pairs)
        if k is T.FN:
            self.i += 1
            self.anon_counter += 1
            name = f"<anon{self.anon_counter}@{tok.line}>"
            return self.function_rest(name, tok.line)
        if k is T.IF:
            self.i += 1
            self.expect(T.LPAREN, "'(' after 'if'")
            cond = self.expression()
            self.expect(T.RPAREN, "')' after condition")
            then = self.expression()
            self.expect(T.ELSE, "'else' in if-expression")
            otherwise = self.expression()
            return A.Conditional(tok.line, cond, then, otherwise)
        raise self.error("expected expression")


def parse(source: str) -> A.Program:
    return Parser(tokenize(source)).program()
