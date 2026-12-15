"""Command-line interface: ``python -m bytecode_vm <command> ...``.

Commands::

    run FILE            compile (if source) and execute a .tiny or .tbc file
    compile FILE -o OUT write a binary .tbc file
    disasm FILE         print a bytecode listing (source or .tbc)
    asm FILE -o OUT     assemble a .tasm text file into .tbc
    to-asm FILE         print assembly text that 'asm' accepts
    verify FILE         check a .tbc or .tasm file with the verifier
    tokens FILE         print the token stream
    ast FILE            print the syntax tree
    profile FILE        run and print an instruction profile
    debug FILE          run under the breakpoint debugger
    repl                interactive prompt

Exit codes: 0 success, 1 program error, 2 usage or file error.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .code import CodeObject
from .errors import TinyError, VMRuntimeError


def _read_text(path: str) -> str:
    return Path(path).read_text(encoding="utf-8")


def load_code(path: str, optimize: bool = False) -> CodeObject:
    p = Path(path)
    if p.suffix == ".tbc":
        from .serializer import load

        code = load(p)
    elif p.suffix == ".tasm":
        from .assembler import assemble

        code = assemble(_read_text(path))
    else:
        from .compiler import compile_source

        code = compile_source(_read_text(path))
    if optimize:
        from .optimizer import optimize as run_opt

        code = run_opt(code)
    return code


def _make_vm(args, out):
    from .vm import VM

    return VM(out=out, max_steps=getattr(args, "max_steps", None), max_frames=getattr(args, "max_frames", 1000))


def cmd_run(args, out, err) -> int:
    code = load_code(args.file, args.optimize)
    vm = _make_vm(args, out)
    if args.trace:
        from .debugger import Tracer

        vm.trace_hook = Tracer(err, limit=args.trace_limit)
    vm.run(code)
    return 0


def cmd_compile(args, out, err) -> int:
    from .serializer import save

    code = load_code(args.file, args.optimize)
    target = args.output or str(Path(args.file).with_suffix(".tbc"))
    save(code, target)
    out.write(f"wrote {target}\n")
    return 0


def cmd_disasm(args, out, err) -> int:
    from .disassembler import disassemble

    out.write(disassemble(load_code(args.file, args.optimize)))
    return 0


def cmd_asm(args, out, err) -> int:
    from .assembler import assemble
    from .serializer import save

    code = assemble(_read_text(args.file))
    target = args.output or str(Path(args.file).with_suffix(".tbc"))
    save(code, target)
    out.write(f"wrote {target}\n")
    return 0


def cmd_to_asm(args, out, err) -> int:
    from .disassembler import to_assembly

    out.write(to_assembly(load_code(args.file, args.optimize)))
    return 0


def cmd_verify(args, out, err) -> int:
    from .verifier import verify

    code = load_code(args.file)
    verify(code)
    count = sum(1 for _ in code.functions())
    out.write(f"ok: {count} function(s) verified\n")
    return 0


def cmd_tokens(args, out, err) -> int:
    from .lexer import tokenize

    for t in tokenize(_read_text(args.file)):
        value = "" if t.value is None or t.kind.name == "IDENT" else f" {t.value!r}"
        out.write(f"{t.line}:{t.column}\t{t.kind.name}\t{t.text}{value}\n")
    return 0


def cmd_ast(args, out, err) -> int:
    from .ast import dump
    from .parser import parse

    out.write(dump(parse(_read_text(args.file))) + "\n")
    return 0


def cmd_profile(args, out, err) -> int:
    from .debugger import Profiler

    code = load_code(args.file, args.optimize)
    vm = _make_vm(args, out)
    prof = Profiler()
    vm.trace_hook = prof
    vm.run(code)
    err.write(prof.profile.report(args.top) + "\n")
    return 0


def cmd_debug(args, out, err) -> int:
    from .debugger import Debugger, DebuggerQuit

    code = load_code(args.file)
    vm = _make_vm(args, out)
    bps = set(args.breakpoint or [])
    dbg = Debugger(lambda: input("(tdb) "), out, bps)
    if not bps:
        dbg.mode = "step"
    vm.trace_hook = dbg
    try:
        vm.run(code)
    except DebuggerQuit:
        out.write("quit\n")
    return 0


def cmd_repl(args, out, err) -> int:
    from .repl import run_repl

    out.write(f"Tiny {__version__} - type :quit to exit\n")
    return run_repl(out=out)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="bytecode_vm", description="Tiny bytecode compiler and VM")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="command", required=True)

    def add(name, fn, help_text, file=True, opt=True):
        sp = sub.add_parser(name, help=help_text)
        if file:
            sp.add_argument("file")
        if opt:
            sp.add_argument("-O", "--optimize", action="store_true", help="run the bytecode optimizer")
        sp.set_defaults(func=fn)
        return sp

    r = add("run", cmd_run, "execute a program")
    r.add_argument("--trace", action="store_true", help="print each instruction to stderr")
    r.add_argument("--trace-limit", type=int, default=None)
    r.add_argument("--max-steps", type=int, default=None)
    r.add_argument("--max-frames", type=int, default=1000)
    c = add("compile", cmd_compile, "write a .tbc file")
    c.add_argument("-o", "--output")
    add("disasm", cmd_disasm, "print a bytecode listing")
    a = add("asm", cmd_asm, "assemble .tasm into .tbc", opt=False)
    a.add_argument("-o", "--output")
    add("to-asm", cmd_to_asm, "print assembly text")
    add("verify", cmd_verify, "verify bytecode", opt=False)
    add("tokens", cmd_tokens, "print tokens", opt=False)
    add("ast", cmd_ast, "print syntax tree", opt=False)
    pr = add("profile", cmd_profile, "run with an instruction profile")
    pr.add_argument("--top", type=int, default=10)
    pr.add_argument("--max-steps", type=int, default=None)
    d = add("debug", cmd_debug, "run under the debugger", opt=False)
    d.add_argument("-b", "--breakpoint", type=int, action="append")
    add("repl", cmd_repl, "interactive prompt", file=False, opt=False)
    return p


def main(argv: list[str] | None = None, out=None, err=None) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    try:
        return args.func(args, out, err)
    except FileNotFoundError as e:
        err.write(f"error: file not found: {e.filename}\n")
        return 2
    except VMRuntimeError as e:
        err.write(e.format_trace() + "\n")
        return 1
    except TinyError as e:
        err.write(str(e) + "\n")
        return 1
