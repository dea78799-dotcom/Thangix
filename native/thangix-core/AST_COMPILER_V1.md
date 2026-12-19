# AST-to-bytecode compiler v1

The Python frontend can compile a deliberately narrow expression subset to the
instruction representation defined by the Rust VM v1. The compiler is not yet
connected to the CLI or native execution path.

Supported:
- signed 64-bit integer and boolean literals;
- integer addition, subtraction, multiplication, and negation;
- integer comparisons;
- equality/inequality between statically matching integer or boolean operands;
- boolean negation and short-circuit `and` / `or`.

Not supported (continues to use the Python interpreter):
- variables, assignments, declarations, statements, blocks, and control-flow statements;
- floats, strings, null, collections, functions, calls, and host I/O;
- division and modulo. Python's division produces floats and Python modulo has
  different negative-operand semantics from Rust's signed remainder operation;
- integers outside signed 64-bit range.

The compiler rejects unsupported nodes with `CompileError`; it never substitutes
different semantics. It emits immutable `Instruction(opcode, operand)` records
whose numeric opcode values match `native/thangix-core/src/vm.rs`.

Run frontend tests with:

    python -m unittest discover -s tests -p 'test_native_compiler.py' -v

The next integration step is a versioned bytecode encoder and a bounded native
execution ABI, followed by cross-runtime conformance tests before CLI opt-in.
