# Parameter Constraint Inference v1 — Design

**Status:** Implemented candidate; exact-head CI Run #50703519059 passed on `9a3ae28c0993d87d726a88c12acd0f93c026e5cd` across three matrix jobs  
**Target:** Thangix Type System v1  
**Compatibility:** Static-analysis precision only; no parser, syntax, interpreter, or runtime changes

## 1. Objective

Infer a function parameter type only when the function body itself establishes a deterministic constraint. A call site's argument type must not, by itself, become a global parameter contract.

Parameters with no useful evidence, conflicting evidence, or reassignment remain `Unknown`. This intentionally prefers missed diagnostics over false-positive rejection of valid programs.

## 2. Supported constraints

The initial implementation supports the following evidence:

- Unary numeric negation constrains a direct parameter operand to `Union<Int, Float>`.
- Subtraction, multiplication, division, and remainder constrain direct parameter operands to `Union<Int, Float>`.
- Addition constrains a direct parameter operand when the peer operand establishes a compatible numeric or String type.
- Ordered comparisons constrain a direct parameter operand to the known peer type when that peer is Int, Float, or String.
- An index expression constrains a direct parameter used as the index to Int for arrays/strings or String for dictionaries, but only when the collection type is known and all possible collection members agree.
- Calls to reviewed built-ins, standard-module functions, or already-inferred user functions propagate their declared/inferred parameter type to a direct parameter argument.

Constraints are collected from expressions in the function body, including nested lexical blocks, branches, loops, and try/catch branches. The checker does not execute user code.

## 3. Constraint intersection

Each parameter begins as `Unknown`. A supported use contributes an expected type. Subsequent constraints narrow the candidate by intersecting compatible type members.

Examples:

- Numeric arithmetic plus a numeric built-in constraint retains the numeric intersection.
- String use plus numeric arithmetic has no compatible intersection and leaves the parameter `Unknown`.
- Two unconstrained parameters used only together in an expression remain `Unknown`; the checker does not invent a relationship or type.
- An unknown peer operand does not establish a constraint.

Constraint intersection uses a specificity relation distinct from permissive call assignability. A broad `Array<Any>` constraint must narrow to `Array<String>` when another use requires strings; it must not erase the more specific contract. The implementation does not add a new type kind or change union normalization.

## 4. Mutation and lexical scope

A parameter reassigned in its function body is not assigned a stable inferred contract in v1; its inferred type remains `Unknown`. A parameter whose collection value is mutated through indexed assignment, `push`, `pop`, or an unresolved dynamic function/method call also remains `Unknown`, including mutation through a local variable alias. This includes `list.push`, `list.pop`, `list.sort`, and `list.reverse`, which mutate their array argument. For ordinary bindings, direct collection aliases share a tracked identity so mutation widens every known alias; nested collection aliases without a precise identity model invalidate the parent binding to `Any`. Mutation effects from already-inferred direct user-function callees are propagated to their caller's corresponding argument. Recursive function and struct-method components repeat this effect analysis for a bounded number of passes until the mutation-effect set stabilizes. Top-level functions are re-analyzed after struct method effects are known. These operations can change the collection's element type under the dynamic runtime.

Constraint attribution is binding-aware. A variable reference contributes evidence only when lexical lookup resolves to the active parameter binding. A nested local with the same name must not constrain the outer parameter. A same-scope declaration that replaces a parameter binding conservatively disables inference for that parameter.

This rule prevents a shadowed local expression from causing the checker to reject a valid call to the outer function.

## 5. Return-value alias identity

Mutable collection identity is tracked separately from the inferred value type. A function return may preserve an alias to a captured lexical binding or to one of its parameters. The summary uses stable binding identity rather than a variable name, so lexical shadowing cannot redirect an alias to an unrelated binding. Parameter summaries are substituted through call arguments, which permits identity helpers, local aliases of captured collections or dynamic parameters, and direct helper forwarding to preserve the caller's collection identity.

A function that returns a fresh collection does not inherit the identity of an unrelated collection. A single proven source is tracked precisely. If return paths may refer to different sources, every known possible source is invalidated to `Any` rather than incorrectly merging unrelated identities. Nested collection returns invalidate the known parent binding; struct-field returns invalidate the corresponding field conservatively. An unresolved computed return invalidates visible mutable collection bindings. Snapshot scopes preserve binding identities while keeping collection mutation tokens isolated.

This initial slice tracks direct variable returns, parameter returns, local aliases, and direct function-call forwarding. Nested collection and struct-field return paths are not tracked precisely; their parent collection or field is invalidated. Struct-method returns, unresolved computed returns, and recursive alias-summary cycles use conservative invalidation rather than optimistic identity propagation.

## 6. Calls and signatures

Inferred parameter types are stored in the function signature and are used when checking known direct calls. A known incompatible argument produces the existing argument-type diagnostic (`E5104`). Parameters without reliable evidence remain permissive through `Unknown`.

Acyclic functions use the already-established dependency-first inference order. Recursive functions and struct methods preserve their inferred parameter types while the bounded return-inference process updates return types.

No parameter type is inferred solely from a caller's actual argument. No runtime parameter checks are added.

## 7. Conservative boundaries

The first version does not infer:

- A parameter's type from only its return position or identity use.
- A relationship between two unknown parameters.
- Collection element/value types from arbitrary indexing constraints or unknown collection receivers.
- Return aliases through nested collection paths, struct fields, arbitrary computed expressions, or recursive alias-summary cycles.
- A stable type for a parameter that is reassigned.
- A type when multiple constraints conflict.

When the checker cannot prove the binding or expected type, it keeps `Unknown`.

## 8. Regression requirements

The test suite covers numeric operators, unary negation, built-in constraints, propagation through known callees, incompatible call arguments, conflicting constraints, unconstrained identity functions, recursive functions, struct methods, ordered comparisons, array and dictionary index positions (including indexed assignment), unknown collection receivers, parameter reassignment, and lexical shadowing.

Acceptance requires the complete unit suite and every `.thx` example to pass on the exact implementation head in all configured GitHub Actions environments. The diff must remain limited to static analysis, tests, and documentation.
