# Thangix Type System — Architecture Design v1

**Status:** Design baseline; Type System Core and initial expression inference are implemented on the feature branch, pending CI verification.
**Target:** Thangix language core
**Baseline:** `main` at `7c5f29753745c8eb473e0b569ef3ead2ea81cd17`
**Compatibility goal:** Existing unannotated Thangix programs retain their current behavior.

## 1. Purpose

Introduce an opt-in static type system that can detect supported type errors before execution, provide type information to future compiler stages, and preserve the current dynamic language mode during migration.

The first implementation must be small, deterministic, testable, and independent of the Python interpreter implementation. Type analysis must operate on the language AST and must not execute user code.

## 2. Design principles

1. **Backward compatibility:** Existing programs without type annotations remain valid and keep their current runtime semantics.
2. **Opt-in strictness:** Explicit annotations enable static guarantees for the annotated declarations and expressions whose types can be established.
3. **No implicit unsafe coercion:** Type checking must not silently convert strings, booleans, or collections to unrelated types.
4. **Unknown is not Any:** An unknown inferred type means the checker lacks enough information. Any is an explicit escape hatch and must be treated as dynamically checked.
5. **Determinism:** The same source and compiler options produce the same diagnostics and type results.
6. **No evaluation:** The checker must never invoke functions, import modules, read files, access the network, or execute host-language code.
7. **Source locations:** Type diagnostics must preserve source locations and use stable diagnostic codes.
8. **Compiler readiness:** The type representation must be reusable by future IR and native backends without depending on runtime Python objects.

## 3. Initial type model

The initial internal type model should support:

- `Int`
- `Float`
- `Bool`
- `String`
- `Null`
- `Array<T>`
- `Map<String, T>`
- `Function<(T1, ...), R>`
- `Struct<Name>`
- `Any`
- `Unknown`
- `Never` (reserved for control-flow analysis)

The current language permits heterogeneous arrays and dictionaries. Therefore, inferred collection types may use a union element type, for example `Array<Int | String>`. The first implementation may conservatively infer `Array<Any>` when a precise common type cannot be established.

Integer and float are distinct types. Numeric widening from `Int` to `Float` may be allowed in explicitly defined numeric contexts, but narrowing from `Float` to `Int` must not happen implicitly.

`Unknown` represents missing information and must not silently satisfy a strict annotation. `Any` represents an intentional dynamic boundary.

## 4. Proposed source syntax

The following syntax is a proposal and is not supported by the current parser:

```thangix
let count: Int = 10
let title: String = "Thangix"
let values: Array<Int> = [1, 2, 3]

fn add(a: Int, b: Int) -> Int {
    return a + b
}
```

Type names are case-sensitive in this proposal. The final spelling and grammar must be frozen only after parser compatibility tests and a language-specification review.

Initial annotations should be limited to variable declarations. Function parameter and return annotations are a later increment because they require function signature collection and return-path analysis.

## 5. Analysis pipeline

The intended front-end pipeline is:

```text
Source
  -> Lexer
  -> Parser
  -> AST
  -> Declaration Collection
  -> Type Checker
  -> Typed AST / Type Facts
  -> Existing Interpreter
```

The first version may attach type facts through a separate analysis result rather than mutating AST nodes. This keeps the current parser AST contract stable.

The checker should expose a small API:

- `TypeChecker.check(program) -> TypeCheckResult`
- `TypeCheckResult.diagnostics`
- `TypeCheckResult.expression_types`
- `TypeCheckResult.declaration_types`

The exact public API must be reviewed against existing package conventions before implementation.

## 6. Scope and symbol model

Each lexical block introduces a type-checking scope, matching the interpreter's lexical environment behavior.

The checker must model:

- Variable declarations and assignments.
- Function declarations and closures.
- Struct declarations, fields, and methods.
- Branches and loops.
- Return statements.
- Catch variables.
- Built-in functions and standard modules through explicit trusted signatures.

Declaration collection should happen before body analysis where necessary so that recursion and forward references can be handled deliberately. The checker must not assume that runtime declaration behavior permits a reference unless the language specification says so.

## 7. Inference and compatibility

Inference should initially cover literals, unary and binary expressions, arrays, dictionaries, and known built-ins.

For unannotated declarations, inference records a best-effort type but must not reject a program merely because the type is unknown. This preserves existing dynamic behavior.

For annotated declarations, the checker validates the initializer and subsequent assignments against the declared type. Dynamic values crossing an `Any` boundary remain runtime-checked.

The implementation must define operator typing explicitly. In particular, `+` supports numeric addition or string concatenation in the current language; mixed or unsupported operands must produce a type diagnostic only in strict, statically knowable contexts.

## 8. Diagnostics

Reserve a new stable diagnostic family for type errors:

- `E5001`: Type mismatch.
- `E5002`: Unknown type name.
- `E5003`: Invalid type annotation.
- `E5004`: Incompatible assignment.
- `E5005`: Invalid operator operand types.
- `E5006`: Incompatible return type.
- `E5007`: Incompatible function argument type.
- `E5008`: Unresolved type in strict context.

Diagnostics must include the source location, expected type, actual type, and a concise corrective hint where possible. Codes must be documented and tested before release.

## 9. Implementation increments

### Increment A — Type representation
Create immutable internal type values, equality, formatting, and union normalization. No parser or runtime changes.

### Increment B — Inference for existing AST
Infer types for existing expressions and declarations without rejecting programs. Add unit tests for each AST category.

**Current implementation:** `thangix/inference.py` provides conservative expression inference for literals, variables supplied through a type environment, arrays, dictionaries, unary and binary operators, indexing, and selected built-ins. Unsupported expressions return `Unknown`. The inference module does not execute code or alter the interpreter. Declaration-flow analysis, lexical scope tracking, and branch merging remain future work.

### Increment C — Annotation grammar
Add opt-in variable annotations, AST representation, parser tests, and syntax documentation. Preserve all existing syntax.

### Increment D — Static validation
Validate annotated initializers and assignments. Add diagnostics and regression tests.

### Increment E — Function signatures
Add parameter and return annotations, signature collection, call checking, and return-path analysis.

### Increment F — Compiler integration
Expose stable type facts for future IR lowering. Do not introduce a native backend as part of this change.

## 10. Non-goals for v1

- Full Hindley–Milner inference.
- Traits, protocols, generics, or higher-kinded types.
- Ownership, borrowing, or lifetime checking.
- Compile-time execution or macros.
- Runtime representation changes.
- Native compilation or JIT implementation.
- Removing dynamic behavior from existing programs.

## 11. Required verification

Every implementation increment must include:

- Unit tests for type representation and checker behavior.
- Parser and AST compatibility tests where syntax changes.
- Regression tests proving existing unannotated programs remain accepted.
- Stable diagnostic-code tests.
- Full repository test suite on the exact commit.
- CI verification before merge.

No performance claim should be made until a reproducible benchmark compares the same workload and environment.

## 12. Open decisions

The following decisions require explicit language-design review before their implementation:

1. Whether type names use PascalCase (`Int`) or lowercase names (`int`).
2. Whether arrays and maps are invariant or permit safe covariance.
3. Whether `Int` to `Float` widening is implicit.
4. Whether nullability uses union types or a dedicated optional type.
5. Whether unannotated function parameters default to `Any` or `Unknown`.
6. Whether strict checking is enabled by a CLI flag, project configuration, or both.

Until these decisions are resolved, the proposed syntax and semantics are design material, not implemented language behavior.
