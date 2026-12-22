# Bytecode VM v0.1 — Experimental Usage

## Status

The Bytecode VM is an experimental, opt-in execution path. The CLI and public default runtime continue to use the tree-walk interpreter. Do not use this prototype as a drop-in replacement for the full Thangix language runtime.

## Python API

The compiler consumes the existing parsed AST. The VM accepts only a verified `BytecodeProgram`.

```python
from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.compiler import BytecodeCompiler
from thangix.vm import BytecodeVM

source = """
let total = 2 + 3 * 4
if total > 10 {
    print("result", total)
}
"""

syntax_tree = Parser(Lexer(source).tokenize()).parse()
bytecode = BytecodeCompiler().compile(syntax_tree)
BytecodeVM(output=print, max_steps=100_000).run(bytecode)
```

Compilation completes before the VM starts. If any statement or expression is unsupported, compilation raises `BytecodeCompileError`; no bytecode from that program is executed.

## Supported v0.1 syntax

- Integer, float, string, boolean, and null literals.
- Variable declaration, variable read, and assignment to an existing variable.
- Unary `-` and `!`.
- Arithmetic, comparison, and equality operators supported by the current language parser.
- Short-circuit `and` and `or`, returning booleans as the tree-walk interpreter does.
- `print(...)`.
- `if/else`, `while`, `break`, and `continue`.
- Lexical scopes for conditional and loop bodies.

Functions, closures, structs, arrays, dictionaries, indexing, imports, standard-library calls, `for`, and `try/catch/throw` are not supported in this prototype. Unsupported syntax fails compilation rather than falling back to the tree-walk interpreter.

## Execution and safety

- The VM has an independent instruction budget. Its step count is not equivalent to AST interpreter steps.
- Execution-limit failures use the existing `ExecutionLimitError` diagnostic type and cannot be caught by this prototype's language subset.
- Bytecode is checked before execution for opcode validity, operand types, constant bounds, jump bounds, source locations, and constant size/type limits.
- Stack underflow and invalid scope unwinds are rejected.
- Numeric and string operations preserve the existing integer, finite-float, and string-size limits implemented for the supported operations.

## Validation status

The v0.1 contract tests and the repository's full CI test suite passed on Python 3.10/Linux, Python 3.12/Linux, and Python 3.12/Windows for the implementation commit recorded in PR #190. The VM has not yet been benchmarked against the tree-walk interpreter. No performance claim is made.
