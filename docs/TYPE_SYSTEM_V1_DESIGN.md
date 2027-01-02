# Type System V1 — Architecture Proposal

## Status

Design baseline for the first static type-checking implementation. This document does not claim that static type checking is implemented. The current interpreter remains dynamically typed and keeps its existing runtime checks.

## Goals

- Detect clear type errors before execution.
- Preserve existing Thangix programs when type checking is not requested.
- Reuse the existing lexer, parser, AST, diagnostics, and test conventions.
- Keep type checking deterministic and independent of Python runtime objects.
- Make the checker usable by the CLI, editor tooling, and future compiler passes.

## V1 type set

| Type | Meaning |
| --- | --- |
| Int | Integer values (bool is not Int) |
| Float | Finite floating-point values |
| Number | Int or Float |
| String | Text |
| Bool | Boolean |
| Null | The null value |
| Any | Explicit escape hatch; disables static guarantees for that value |
| Array[T] | Array whose checked elements have type T |
| Map[String, T] | Dictionary with string keys and values of type T |
| Unknown | Internal inference state, not a user annotation |

Int may widen to Number and Float may widen to Number. V1 does not implicitly convert Number to Int or Float. Any is permissive and must be visible in diagnostics or type reports rather than silently inferred as a precise type.

## Proposed syntax

Type annotations are optional. The proposed syntax is:

```thangix
let count: Int = 3
let title: String = "Thangix"

fn add(left: Int, right: Int): Int {
    return left + right
}
```

Generic collection annotations:

```thangix
let scores: Array[Int] = [10, 20, 30]
let labels: Map[String, String] = {"main": "stable"}
```

The exact grammar must be implemented and tested before these examples are treated as supported language syntax.

## Type rules

- A declared annotation must accept the inferred initializer type.
- Assignment must be compatible with the variable's declared or inferred type.
- Arithmetic operators require numeric operands, except + may also concatenate two strings.
- Comparisons require compatible numeric operands; equality permits values of compatible types.
- Logical operators require Bool operands in strict mode.
- Conditions in if and while require Bool in strict mode.
- Array literals infer a common element type. Empty arrays require an annotation or remain Array[Any].
- Dictionary keys remain String; values infer a common type.
- Function arguments are checked against declared parameter types.
- A declared return type must accept every returned expression; a function without a return annotation remains inferred/unknown in V1.
- Any and Unknown must not cause false precision. The checker must not claim a proof where it has insufficient information.

## Architecture

1. Parser: preserve source locations and store optional type annotations in AST nodes.
2. Type model: immutable representations for primitive and generic types, with one central compatibility relation.
3. Type checker: a pure AST pass with lexical scopes; it must not execute user code or call the runtime.
4. Diagnostics: stable type-error codes and source locations.
5. Integration: begin as an explicit opt-in check. Do not change default execution semantics until compatibility is demonstrated.

## Initial implementation scope

The first implementation should cover annotations and checking for let, assignment, primitive literals, unary/binary expressions, if/while, and function signatures/returns. Structs, methods, imports, standard-library signatures, and full generic inference are follow-up work; unsupported constructs should be reported as unknown or explicitly unsupported, not guessed.

## Safety and compatibility

- Type checking is not a security sandbox and does not replace runtime validation.
- Runtime value/resource limits remain authoritative.
- The checker must not import or execute host code.
- Existing source files without annotations must continue to parse and run unchanged.
- The Bytecode VM remains experimental; type checking must not silently enable VM execution or claim VM compatibility.

## Acceptance criteria

- Parser tests cover valid and invalid annotation syntax with stable locations.
- Type model tests cover widening, generic compatibility, and rejection cases.
- Checker tests cover valid programs and each supported type error.
- Existing tests pass unchanged on Python 3.10 and 3.12, Linux and Windows.
- CLI integration is opt-in and documents that static checking supplements runtime checks.