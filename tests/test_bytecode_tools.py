import io
import os
import tempfile
import unittest

from helpers import run
from bytecode_vm.assembler import assemble
from bytecode_vm.code import CodeObject
from bytecode_vm.compiler import compile_source
from bytecode_vm.disassembler import disassemble, to_assembly
from bytecode_vm.errors import AssemblyError, FormatError, VerifyError
from bytecode_vm.opcodes import INFO, Op, stack_effect
from bytecode_vm import serializer
from bytecode_vm.verifier import verify
from bytecode_vm.vm import VM

SAMPLE = """
let base = 10;
fn make(k) {
  let total = base;
  return fn(x) { total += x * k; return total; };
}
let acc = make(2);
acc(1);
let words = {"pi": 3.25, "big": 123456789012345678901234567890, "s": "tab\\there"};
for (w in keys(words)) print(w, words[w]);
print(acc(3), -0.5, "unicode \\u00e9");
"""


def execute(code: CodeObject) -> str:
    out = io.StringIO()
    VM(out=out).run(code)
    return out.getvalue()


class OpcodeTableTests(unittest.TestCase):
    def test_every_opcode_has_info(self):
        for op in Op:
            self.assertIn(op, INFO)

    def test_sizes(self):
        self.assertEqual(INFO[Op.ADD].size, 1)
        self.assertEqual(INFO[Op.GET_LOCAL].size, 2)
        self.assertEqual(INFO[Op.CONST].size, 3)

    def test_variable_stack_effects(self):
        self.assertEqual(stack_effect(Op.CALL, 3), -3)
        self.assertEqual(stack_effect(Op.BUILD_LIST, 4), -3)
        self.assertEqual(stack_effect(Op.BUILD_MAP, 2), -3)
        self.assertEqual(stack_effect(Op.PRINT, 2), -2)


class DisassemblerTests(unittest.TestCase):
    def test_listing_shows_lines_constants_and_names(self):
        text = disassemble(compile_source("let x = 40;\nprint(x + 2);"))
        self.assertIn("== <script>", text)
        self.assertIn("CONST", text)
        self.assertIn("(40)", text)
        self.assertIn("DEFINE_GLOBAL        0     (x)", text)
        self.assertRegex(text, r"\n\d{4}    2 GET_GLOBAL")

    def test_listing_includes_nested_functions_and_captures(self):
        text = disassemble(compile_source(SAMPLE))
        self.assertIn("== make (arity 1", text)
        self.assertIn("[local:", text)
        self.assertIn("GET_UPVALUE", text)

    def test_local_names_shown(self):
        text = disassemble(compile_source("fn f(alpha) { let beta = alpha; return beta; }"))
        self.assertIn("(alpha)", text)
        self.assertIn("(beta)", text)


class AssemblerTests(unittest.TestCase):
    def test_round_trip_through_assembly(self):
        code = compile_source(SAMPLE)
        text = to_assembly(code)
        again = assemble(text)
        self.assertEqual(to_assembly(again), text)
        self.assertEqual(execute(again), execute(code))

    def test_hand_written_program(self):
        text = """
        .func main 0
          CONST 0
          DEFINE_GLOBAL i
        loop:
          GET_GLOBAL i
          CONST 3
          LT
          JUMP_IF_FALSE done
          GET_GLOBAL i
          PRINT 1
          GET_GLOBAL i
          CONST 1
          ADD
          SET_GLOBAL i
          POP
          LOOP loop
        done:
          NIL
          RETURN
        .end
        """
        self.assertEqual(execute(assemble(text)), "0\n1\n2\n")

    def test_strings_with_semicolons_are_not_comments(self):
        text = '.func m 0\n  CONST "a;b" ; real comment\n  PRINT 1\n  NIL\n  RETURN\n.end\n'
        self.assertEqual(execute(assemble(text)), "a;b\n")

    def test_closure_with_upvalues(self):
        text = """
        .func main 0
          CONST 5
          DEFINE_GLOBAL dummy
          CLOSURE @maker
          CALL 0
          CALL 0
          PRINT 1
          NIL
          RETURN
        .end
        .func maker 0
          CONST 41
          CLOSURE @inner
          RETURN
        .end
        .func inner 0
        .upvalues 1:1
          GET_UPVALUE 0
          CONST 1
          ADD
          RETURN
        .end
        """
        self.assertEqual(execute(assemble(text)), "42\n")

    def test_errors(self):
        cases = {
            "BOGUS": ".func m 0\n BOGUS\n.end",
            "takes no operand": ".func m 0\n ADD 1\n.end",
            "needs an operand": ".func m 0\n CONST\n.end",
            "undefined label": ".func m 0\n JUMP nowhere\n.end",
            "unknown function": ".func m 0\n CLOSURE @ghost\n.end",
            "missing .end": ".func m 0\n NIL",
            "outside of .func": "NIL",
            "duplicate label": ".func m 0\na:\na:\n NIL\n RETURN\n.end",
        }
        for needle, text in cases.items():
            with self.subTest(needle=needle):
                with self.assertRaises(AssemblyError) as cm:
                    assemble(text)
                self.assertIn(needle.lower(), str(cm.exception).lower())

    def test_error_line_numbers(self):
        with self.assertRaises(AssemblyError) as cm:
            assemble(".func m 0\n  NIL\n  FROB\n.end")
        self.assertEqual(cm.exception.line, 3)

    def test_assembler_runs_verifier(self):
        with self.assertRaises(VerifyError):
            assemble(".func m 0\n  POP\n  POP\n  NIL\n  RETURN\n.end")


class SerializerTests(unittest.TestCase):
    def test_round_trip_preserves_behaviour(self):
        code = compile_source(SAMPLE)
        data = serializer.dumps(code)
        self.assertTrue(data.startswith(serializer.MAGIC))
        self.assertEqual(execute(serializer.loads(data)), execute(code))

    def test_deterministic(self):
        self.assertEqual(serializer.dumps(compile_source(SAMPLE)), serializer.dumps(compile_source(SAMPLE)))

    def test_double_round_trip_is_identical(self):
        data = serializer.dumps(compile_source(SAMPLE))
        self.assertEqual(serializer.dumps(serializer.loads(data)), data)

    def test_file_save_and_load(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "prog.tbc")
            serializer.save(compile_source("print(6 * 7);"), path)
            self.assertEqual(execute(serializer.load(path)), "42\n")

    def test_bad_magic(self):
        with self.assertRaises(FormatError):
            serializer.loads(b"NOPE" + b"\x00" * 20)

    def test_too_short(self):
        with self.assertRaises(FormatError):
            serializer.loads(b"TBC")

    def test_every_single_byte_corruption_is_detected(self):
        data = serializer.dumps(compile_source("let a = [1, 2]; print(a[1]);"))
        for i in range(len(data)):
            corrupted = bytearray(data)
            corrupted[i] ^= 0x41
            with self.subTest(byte=i), self.assertRaises(FormatError):
                serializer.loads(bytes(corrupted))

    def test_truncation_is_detected(self):
        data = serializer.dumps(compile_source("print(1);"))
        for n in range(len(data) - 1):
            with self.subTest(length=n), self.assertRaises(FormatError):
                serializer.loads(data[:n])

    def test_wrong_version(self):
        import struct
        import zlib

        data = bytearray(serializer.dumps(compile_source("print(1);")))
        data[4:6] = struct.pack(">H", 99)
        body = bytes(data[:-4])
        fixed = body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        with self.assertRaises(FormatError) as cm:
            serializer.loads(fixed)
        self.assertIn("version 99", str(cm.exception))

    def test_loader_verifies_code(self):
        import struct
        import zlib

        code = assemble(".func m 0\n  NIL\n  RETURN\n.end")
        code.code = bytearray([int(Op.POP), int(Op.RETURN)])
        body = serializer.dumps(code)[:-4]
        data = body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)
        with self.assertRaises(VerifyError):
            serializer.loads(data)
        serializer.loads(data, verify=False)  # explicit opt-out still parses


class VerifierTests(unittest.TestCase):
    def make(self, ops, constants=(), names=(), arity=0):
        code = CodeObject("t", arity)
        code.constants = list(constants)
        code.names = list(names)
        for item in ops:
            if isinstance(item, tuple):
                code.emit(item[0], *item[1:])
            else:
                code.emit(item)
        return code

    def test_compiled_programs_verify(self):
        verify(compile_source(SAMPLE))

    def test_underflow(self):
        with self.assertRaises(VerifyError):
            verify(self.make([Op.POP, Op.NIL, Op.RETURN]))

    def test_bad_jump_target(self):
        with self.assertRaises(VerifyError) as cm:
            verify(self.make([(Op.JUMP, 2), Op.NIL, Op.RETURN]))
        self.assertIn("not an instruction boundary", str(cm.exception))

    def test_inconsistent_depth(self):
        code = self.make([Op.TRUE, (Op.JUMP_IF_FALSE, 6), Op.NIL, Op.NIL, Op.RETURN])
        with self.assertRaises(VerifyError):
            verify(code)

    def test_falls_off_end(self):
        with self.assertRaises(VerifyError):
            verify(self.make([Op.NIL]))

    def test_constant_index_range(self):
        with self.assertRaises(VerifyError):
            verify(self.make([(Op.CONST, 3), Op.RETURN], constants=[1]))

    def test_name_index_range(self):
        with self.assertRaises(VerifyError):
            verify(self.make([(Op.GET_GLOBAL, 0), Op.RETURN]))

    def test_local_slot_range(self):
        with self.assertRaises(VerifyError):
            verify(self.make([(Op.GET_LOCAL, 4), Op.RETURN]))
        verify(self.make([(Op.GET_LOCAL, 1), Op.RETURN], arity=1))

    def test_upvalue_range(self):
        with self.assertRaises(VerifyError):
            verify(self.make([(Op.GET_UPVALUE, 0), Op.RETURN]))

    def test_unknown_opcode(self):
        code = self.make([Op.NIL, Op.RETURN])
        code.code[0] = 250
        with self.assertRaises(VerifyError):
            verify(code)

    def test_max_stack_matches_runtime(self):
        code = compile_source("print([1, [2, 3], 4], 5);")
        # slot 0 + 1 + 2 + 3 is the deepest point, before the inner list is built
        self.assertEqual(code.max_stack, 4)


if __name__ == "__main__":
    unittest.main()
