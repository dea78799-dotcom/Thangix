# Thangix Type System v1 — Design

**Status:** Implementation/test candidate `9caf0b5fbd496fb9da4f7cc9b4437e903d9b1bc2` passed exact-head CI Run #235 across three matrix jobs; later commits are documentation-only; Android/Termux and final acceptance remain pending  
**Target:** Thangix v1.x development  
**Prerequisite:** Semantic Core v1  
**Compatibility rule:** Source syntax and the normal execution pipeline remain unchanged. One explicit runtime-contract alignment sets a 10,000-argument ceiling for built-in `print` and `io.print`, matching their static signatures; calls above that ceiling now fail with `E2005` and `E3002`, respectively.

## 1. Purpose

Type System v1 adds a static type-analysis pass to the explicit check command. It should identify operations that are provably incompatible with the values reaching them, before the interpreter executes the program.

The type checker is an analysis pass, not an evaluator. It must not call the interpreter, built-ins, standard-library functions, file APIs, input providers, or network providers.

The first version is inference-based because the current grammar has no type-annotation syntax. It must not invent annotation syntax or change the parser as part of the initial checker.

## 2. Current language constraints

The current runtime is dynamically typed:

- A variable may be assigned a value of a different type after declaration.
- Arrays may contain values of different types and may be mutated.
- Dictionary values may have different types and may be mutated.
- Struct fields start as null and may later receive values.
- Conditions use Thangix truthiness; they are not restricted to booleans.
- Functions have positional parameters and may return any supported value; falling off the end returns null.
- Standard-module APIs validate their arguments at runtime.
- Dynamic object members and values returned by some standard-library operations are not statically described today.

The type checker must model these facts. It must not impose a static-language rule that contradicts current runtime behavior.

## 3. Type model

The internal type representation should be immutable and independent of runtime Python values.

### 3.1 Primitive types

| Type | Thangix value |
|---|---|
| Null | null |
| Bool | true, false |
| Int | Integer |
| Float | Floating-point number |
| String | String |

Int and Float remain distinct. Both are numeric for arithmetic. Python bool must never be classified as Int, because the runtime uses exact type checks for numeric operations.

### 3.2 Composite and callable types

- Array<T>: array whose element type is T; heterogeneous arrays use a union element type.
- Dict<String, T>: dictionary with string keys and value type T.
- Struct<Name>: nominal type for one declared Thangix struct.
- Function<Parameters, Return>: known function arity, inferred return type, and parameter types inferred only from reliable constraints visible in the function body; unconstrained or conflicting parameters remain Unknown.
- Module<Name>: trusted standard-library module.
- Union<A, B, ...>: normalized set of possible types.
- Any: intentionally dynamic or unsupported type information.
- Unknown: analysis has not established a type.

Any and Unknown are permissive: the checker must not report a mismatch solely because a value has either type. They are not interchangeable with Null.

Union members must be deduplicated and deterministically ordered. Union growth is capped at 64 members; larger unions conservatively become Any. Composite type shapes are validated at construction, and nested type depth is capped at 128 levels. Opaque extension type kinds remain supported when they carry no malformed composite metadata. Type analysis converts Python recursion exhaustion into diagnostic E5198 rather than exposing an internal RecursionError.

## 4. Inference and mutation

1. Literal expressions have their corresponding primitive type.
2. Array literals infer the union of their element types. An empty array is Array<Unknown>.
3. Dictionary literals infer the union of their value types. An empty dictionary is Dict<String, Unknown>.
4. A variable declaration initially receives the initializer's inferred type.
5. A variable assignment may change its runtime type. If analysis can prove one stable type, retain it. If assignments or control-flow joins make the type ambiguous, widen conservatively to Any rather than produce a false-positive diagnostic.
6. An array or dictionary mutation widens its element/value type when the inserted value is known. All statically tracked direct aliases receive the same widened type. If a nested collection is aliased without a precise identity model, invalidate the parent binding to Any. If the collection or mutation target is dynamic, use Any.
7. Struct fields are mutable and initialized to Null. The checker unions Null with statically known writes across the analyzed program. A write through an unresolved receiver, a dynamic method call, or an unresolved value invalidates the affected field type to Unknown; reads never assume that the initial Null is permanent.
8. A for loop over Array<T> binds its loop variable as T; over String it binds String; over Dict<String, T> it binds String because dictionary iteration yields keys.
9. A function's return type is the union of its explicit return-value types and Null when a path can fall through. Recursive return inference uses bounded, deterministic component iteration. Recursive calls with no concrete reachable return type remain Unknown; components with concrete base return paths infer their reachable return-type union.
10. Function parameters remain Unknown unless the function body supplies sound, deterministic constraints. Supported constraints include numeric operators, a known peer operand for string/numeric addition and ordered comparison, collection-aware index types for known array/string or dictionary receivers, and reviewed built-in, module, or already-inferred user-function signatures. Index types are not inferred from unknown or mixed receiver types. Constraints are intersected; conflicting or mutable parameter uses fall back to Unknown. Call-site values alone never establish a global parameter contract.

The checker must prefer a missed diagnostic over a diagnostic that rejects a program whose runtime behavior may be valid. Runtime validation remains authoritative.

## 5. Operator rules

| Operation | Accepted known operand types | Result |
|---|---|---|
| Unary - | Int, Float | Same numeric type |
| Unary ! | Any value (uses truthiness) | Bool |
| + | Two numeric values, or two String values | Numeric promotion, or String |
| -, * | Two numeric values | Numeric promotion |
| / | Two numeric values | Float |
| % | Two numeric values | Int for Int/Int; otherwise Float |
| < <= > >= | Matching types among Int, Float, or String | Bool |
| == != | Any two values | Bool |
| and, or | Any values (short-circuit truthiness) | Bool |

For a known, incompatible operand pair, emit a type diagnostic. If either operand is Any or Unknown, preserve the dynamic behavior and do not report a mismatch based only on that operand.

The checker must not report division-by-zero as a type error; that is a value/runtime property.

## 6. Indexing, calls, and control flow

- Array indexing requires an Int index and returns the array element type.
- String indexing requires an Int index and returns String.
- Dictionary indexing requires a String key and returns the dictionary value type.
- Indexed assignment follows the same key/index rules. Collection bounds and missing dictionary keys remain runtime checks.
- A known user function call checks argument count and validates arguments against parameter types inferred from sound body constraints. Parameters without reliable constraints remain Unknown.
- A known struct constructor accepts zero arguments in the current language.
- Inside a struct method, `self` has the enclosing `Struct<Name>` type. Declared field and method names are validated. Field reads use a conservative program-wide field type: the union of initial Null and statically known writes, or Unknown when unresolved writes or dynamic calls may mutate the field.
- A known function call returns its inferred return type. Same-block acyclic direct calls are inferred in dependency-first order, independent of declaration order. Recursive components with concrete reachable base-case return paths infer their reachable return-type union through bounded iteration; components without a concrete reachable return type remain Unknown. Calls through aliases or unresolved dynamic references remain conservative.
- Return inference can use typed bindings captured from the enclosing lexical block, including later declarations in that same block. Conflicting assignments widen the captured binding conservatively.
- A closure may reference a later declaration in the same lexical block, but the binding becomes available only when its declaration executes. Calling the closure before initialization can still raise a runtime undefined-name error.
- Function return inference follows reachable statements in source order. Statements after an unconditional return or throw, or after an exhaustive if/else or try/catch whose branches both terminate, do not contribute return types.
- A function path that terminates by throwing does not contribute Null to the inferred return type. Null is added only when a path can fall through to the end of the function.
- Loops are not assumed to execute, and therefore do not by themselves prove that a function terminates.
- Conditions retain existing truthiness semantics. The checker must not require Bool for if or while.
- break, continue, return, and lexical scope validation remain the responsibility of Semantic Core.

## 7. Built-in function signatures

The first implementation should use one declarative signature table shared by type analysis and tests. It must not duplicate or alter runtime implementations.

| Built-in | Accepted arguments | Result |
|---|---|---|
| print(...Any) | 0 to 10,000 values | Null |
| len(Array<T> or Dict<String,T> or String) | One supported collection/string | Int |
| push(Array<T>, Any) | Array and value | Int |
| pop(Array<T>) | One array | T |
| upper/lower/trim(String) | One string | String |
| contains/starts_with/ends_with(String, String) | Two strings | Bool |
| replace(String, String, String) | Three strings | String |
| to_string(Any) | One value | String |
| to_number(String or Int or Float) | One convertible value | Int or Float |
| range(Int, ...) | One to three integers | Array<Int> |

The table describes static contracts, not a replacement for runtime checks. Value-dependent errors (empty pop, invalid numeric text, zero range step, size limits) remain runtime diagnostics.

## 8. Standard-library typing

Standard modules are trusted values, not arbitrary imports. Type information for their members must come from reviewed declarative metadata that matches the implemented API and its tests.

Do not guess module signatures from names. Until a member's signature is documented and verified, treat its result as Any and avoid argument-type diagnostics for that member. Add modules incrementally, beginning with APIs whose contracts are already explicit in docs/STANDARD_LIBRARY.md.

The metadata must describe arity, accepted argument types, result type, and whether the operation mutates an argument. It must not execute a module operation during analysis. Contract tests compare runtime and static module/member inventories, arity limits, constants, and representative return values; they must be extended whenever a Standard Library API changes.

## 9. Diagnostics

Use the existing DiagnosticError and source-location formatter. Proposed stable codes:

| Code | Meaning |
|---|---|
| E5101 | Incompatible unary/binary operand types |
| E5102 | Invalid index or key type |
| E5103 | Invalid known built-in argument type or arity |
| E5104 | Incompatible argument type for a known function or invalid known function/constructor arity |
| E5105 | Unknown module or struct member, or module function accessed without a direct call |
| E5198 | Type-analysis nesting/recursion limit exceeded |
| E5199 | Unsupported type-analysis node or internal type-analysis failure |

Every diagnostic must include the smallest useful source location and an actionable hint. Do not expose Python exception traces to Thangix users. Unsupported AST nodes must fail closed with E5199; they must never silently be treated as a valid type.

## 10. Pipeline and compatibility

The intended static-check pipeline is:

1. Lexer
2. Parser
3. Semantic Core (names, imports, lexical scopes, control flow)
4. Type checker (inference and compatible-operation checks)
5. Success result

The normal program execution path remains separate from the static-check pipeline. The explicit `check` command gains type analysis after Semantic Core and must not execute code or mutate the runtime environment. The only intentional runtime-contract change in this implementation slice is the 10,000-argument ceiling for built-in `print` and `io.print`; all other runtime behavior is subject to compatibility review.

No new type annotation syntax, generic syntax, casts, nullable operators, user-defined module imports, package manager, IR, VM, or runtime enforcement is part of this first slice.

## 11. Implementation sequence and acceptance gates

### Phase A — Type model
- Add immutable internal type representations and normalization helpers.
- Unit-test primitive, union, collection, function, struct, Any, and Unknown behavior.
- No parser or runtime changes.

### Phase B — Expression inference
- Infer literal, collection, variable, unary, binary, and indexing expression types.
- Add operator and index compatibility diagnostics.
- Keep ambiguous mutable bindings dynamic.

### Phase C — Calls and declarations
- Infer struct and function symbols, function arity, and conservative return types.
- Add the reviewed built-in signature table.
- Infer parameter constraints only from operations and trusted signatures inside each function body; reject incompatible known call arguments.
- Keep unresolved, conflicting, or mutable parameter uses and unsupported standard-module members dynamic.

### Phase D — CLI integration
- Run type analysis only in the explicit check command, after Semantic Core.
- Preserve the existing execution path and runtime diagnostics.
- Verify that analysis does not invoke built-ins, file operations, input, or provider callbacks.

### Phase E — Compatibility and validation
- Add positive and negative tests for every supported rule and every fallback.
- Run the complete unit suite and all examples/*.thx on Termux.
- Require GitHub Actions on supported Python/OS targets before declaring the phase complete.
- Compare existing examples and behavior before/after; do not accept unexplained regressions.

## 12. Explicit open decisions

These are intentionally deferred until evidence and language-design review:

- Whether and how users should declare parameter, variable, field, and return types.
- Whether future type annotations are immutable contracts or permit explicit dynamic escape hatches.
- Whether arrays and dictionaries should remain heterogeneous permanently.
- Whether function parameter inference should use constraints, whole-program call-site analysis, or annotations only.
- Whether strict type checking should be opt-in or become part of normal execution.

No syntax or runtime policy should be chosen implicitly by the implementation.
