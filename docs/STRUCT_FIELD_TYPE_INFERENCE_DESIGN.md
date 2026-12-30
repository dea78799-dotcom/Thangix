# Struct Field Type Inference v1 — Design

**Status:** Implemented candidate; pending exact-head CI validation  
**Target:** Thangix Type System v1  
**Compatibility:** Static-analysis precision only; no parser, syntax, interpreter, or runtime semantic changes

## 1. Problem

Struct fields are initialized to Null at runtime and are mutable. Previously, the checker validated declared member names but returned Unknown for every field read. This lost useful information even when all visible writes had known types.

## 2. Inference rule

For each declared field, start with Null because every instance initializes that field to Null. Collect statically visible writes across the analyzed program and union their value types with the initial Null type.

Examples:
- An unwritten field is Null.
- A field assigned an Int may be inferred as Union<Null, Int>.
- Writes of multiple known types produce their normalized union.
- A write whose value type is Unknown or Any makes the field Unknown or Any, respectively.

## 3. Conservative invalidation

A field type must not claim precision when the checker cannot enumerate its possible writes:
- A field write through an Unknown, Any, or union receiver invalidates that field name across declared structs.
- A dynamic method call on an unresolved receiver invalidates all struct field types because the call may mutate an instance.
- A call through an unresolved function value invalidates all struct field types for the same reason.
- A field write whose value reads another member remains Unknown until inter-field dataflow is modeled soundly.
- User-function parameters remain Unknown; assigning a parameter to a field therefore invalidates that field's inferred type.

This intentionally prefers Unknown over an unsound narrow type.

## 4. Analysis boundaries

The field-write scan traverses lexical blocks, branches, loops, try/catch, function bodies, and struct methods. It uses isolated TypeScope snapshots and does not execute Thangix code. Field types are nominally associated with the declared struct name, not individual instances.

The first version does not infer alias-sensitive per-instance state, inter-field dependencies, or parameter constraints. It does not change runtime initialization, assignment, or member-access behavior.

## 5. Acceptance tests

- Unwritten field remains Null.
- Known writes in methods and top-level code widen the field type.
- Writes across branches are unioned.
- Unknown parameter writes remain Unknown.
- Writes through unresolved receivers invalidate the matching field.
- Dynamic method calls invalidate field precision.
- Existing type-checker, runtime-contract, language, and example suites remain green.

