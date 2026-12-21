# Function Return Inference v2 — Design

**Status:** Implemented candidate; exact-head validation passed in GitHub Actions Run #50703519059 on `9a3ae28c0993d87d726a88c12acd0f93c026e5cd`  
**Target:** Thangix Type System v1 follow-up  
**Base:** Type System v1 candidate `9a3ae28c0993d87d726a88c12acd0f93c026e5cd`  
**Compatibility:** Static-analysis precision only; no parser, syntax, interpreter, or runtime semantic changes

## 1. Problem

The current checker predeclares function signatures with `Unknown`, then infers each function once in source declaration order. A function that calls a later-declared function therefore sees the callee's placeholder return type and may remain `Unknown`, even when the callee has a statically inferable return type.

Repeatedly running the existing inference pass is not safe. Return collection evaluates statements through the normal checker, and assignments can mutate captured parent scopes. Repeating that process can make results depend on pass order and leak one function's analysis effects into another function's environment.

## 2. Goals

1. Infer acyclic same-block function calls independently of declaration order.
2. Infer recursive components when concrete non-recursive return paths establish a stable result type.
3. Keep callers that depend on unresolved recursive components conservative.
4. Preserve current arity diagnostics, return/fallthrough rules, closure visibility, and declaration execution semantics.
5. Prevent one function's inference from mutating another function's captured-variable snapshot.
6. Keep analysis deterministic and bounded for adversarial source input.
7. Make no runtime or source-language behavior changes.

## 3. Non-goals

- Inferring parameter types from call sites.
- Inferring struct field value types.
- Inferring dependencies through arbitrary receiver expressions or across different structs.
- Solving recursive return types with unbounded or whole-program fixed-point iteration.
- Inferring calls through aliases, computed callees, or dynamic member access.
- Changing closure initialization timing or runtime name resolution.
- Adding type annotations, generic syntax, or runtime type enforcement.

## 4. Dependency model

### 4.1 Nodes

For each lexical block, create one node for each function declaration directly contained in that block. A node is identified by its declaration identity, not only by its name. The existing symbol table remains authoritative for name lookup and duplicate-name diagnostics.

Each struct has a separate method dependency group. Direct `self.method()` calls create edges only to methods declared on the same struct. Arbitrary receiver expressions and cross-struct method dependencies are excluded.

### 4.2 Edges

An edge `A -> B` means the body of function A contains a direct call that resolves to function B in the same lexical declaration group. Within a struct method group, a direct `self.method()` call creates an edge to that method on the same struct.

The collector must traverse expressions and ordinary control-flow blocks, including conditions, return expressions, assignments, loops, and try/catch branches. It must not descend into a nested function declaration's body while collecting dependencies for its enclosing function; that nested function belongs to its own lexical analysis group.

Only statically resolved direct calls are edges. Built-ins, standard-library calls, struct constructors, parameters, local variables, imports, and unresolved names are not function-dependency edges.

Name resolution must respect nearer bindings. If a parameter or local binding shadows a same-named function, the call must not create an edge to that function. When the collector cannot prove which declaration a call resolves to, it must omit the edge; omitted edges may reduce inference precision but must never create an unsound inferred type.

### 4.3 Scope boundary

The first implementation handles dependencies among functions declared directly in one lexical block. Calls to functions in enclosing scopes use the already available enclosing signature. Calls through aliases or across unresolved nested declaration groups remain `Unknown` when the current checker cannot establish a safe signature.

This boundary is intentional. It avoids pretending that a partial dependency graph is a whole-program call graph.

## 5. Graph algorithm

1. Build the direct-call graph for the current lexical block.
2. Compute strongly connected components using an iterative algorithm, avoiding recursion proportional to user-controlled function count.
3. A component is recursive when it contains more than one node or a single node with a self-edge.
4. Collapse components into a directed acyclic graph and process components in dependency-first order.
5. Infer acyclic singleton components once, using finalized dependency signatures.
6. For each recursive component, run at most `component_size + 1` inference rounds. Direct return expressions that call a still-Unknown member of the same component are temporarily omitted from the concrete return set. When another reachable return path establishes a concrete type, later rounds propagate that type through the component.
7. Merge newly established types monotonically, widening to a union when distinct concrete return paths are found. Never replace an established type with `Unknown`.
8. Components without any concrete reachable return type remain `Unknown`. Recursive calls embedded in unsupported expressions remain conservative.
9. Re-infer acyclic callers in dependency-first order after recursive components have settled, so callers can use newly inferred recursive signatures.

The graph uses iterative SCC traversal and deterministic heap-based component ordering, with O((V + E) log V) worst-case graph-ordering cost, apart from AST traversal and existing expression-inference cost. The implementation must avoid unbounded retry loops and must not rely on Python recursion depth for graph traversal.

## 6. Captured-scope isolation

Before inferring one function, create a structural snapshot of the visible TypeScope chain after the enclosing block has completed its existing declaration/binding pre-analysis and after dependency signatures required by that function have been finalized.

The snapshot must:
- Preserve lexical parent/child lookup and shadowing.
- Reuse immutable `Type` values safely.
- Copy each scope's mutable name-to-type mapping.
- Include the latest finalized signatures of same-block dependencies.
- Keep unresolved recursive signatures as `Unknown`.
- Be private to that function's inference.

All assignments, collection widening, and local declarations performed while collecting a function's returns must affect only its private snapshot. They must not modify the enclosing block, sibling function snapshots, or another function's inferred signature.

The implementation must not share mutable `TypeScope.values` dictionaries between the original scope and a function snapshot.

## 7. Determinism and safety limits

- Component ordering must be deterministic, using source declaration order as the stable tie-breaker.
- Dependency collection must visit each relevant AST node a bounded number of times.
- Graph traversal must be iterative.
- No repeated whole-program inference passes.
- No evaluation of Thangix code, built-ins, standard-library functions, file operations, input providers, or network providers.
- If a dependency cannot be resolved safely, retain the current conservative `Unknown` behavior.
- Existing type union limits remain authoritative.

## 8. Required regression matrix

### A. Forward and reverse declaration order

- Caller declared before a later acyclic callee: caller infers the callee's return type.
- Callee declared before caller: result matches the forward-declaration case.
- Three-function acyclic chain in reverse declaration order: all return types resolve.
- Diamond dependency graph: shared callee is inferred once and both callers receive the same type.
- Independent functions: declaration order does not affect either result.

### B. Recursive components

- Direct self-recursion with a concrete base return infers the base return type.
- Two-function mutual recursion with concrete base returns converges to the union of reachable base return types.
- Three-function cycles converge within the component-size bound when concrete base returns exist.
- Pure direct or mutual recursion without a concrete return path remains `Unknown`.
- A non-recursive caller of a recursive function uses the inferred component return type when available.
- Recursive calls hidden inside unsupported expressions remain conservative.

### C. Dependency resolution and lexical shadowing

- A parameter shadows a same-named function; no dependency edge is added.
- A local binding shadows a same-named function according to lexical visibility.
- Built-in names do not create user-function edges.
- Struct constructor calls do not create function edges.
- Nested function bodies are analyzed in their own declaration group.
- Each struct's direct `self.method()` calls are analyzed in that struct's method dependency group.
- Direct `self.method()` calls inside a struct method are analyzed in that struct's method dependency group.
- A function call to an enclosing-scope function uses the enclosing signature when available.
- A method call through `self` to a later-declared method infers in dependency-first order.

### D. Captured-scope isolation

- Two functions read the same captured immutable binding and infer identical results.
- One function's captured-variable assignment does not change a sibling function's inferred return.
- Collection mutation inside one function does not widen the outer snapshot used by another function.
- A function can still infer from a later outer declaration using the existing lexical-block pre-analysis.
- Closure calls before runtime initialization remain runtime errors; static inference must not change execution order.

### E. Existing contracts

- Function arity diagnostics remain unchanged.
- Return, throw, exhaustive branch, try/catch, loop, and fallthrough inference remain unchanged.
- Parameters remain `Unknown`.
- Runtime tests and all existing examples remain unchanged.
- Type-checking does not execute user code or mutate runtime state.

## 9. Acceptance gates

The implementation follows the dependency collector's AST coverage and conservative name-resolution rules above. The implementation PR is considered validated only when the exact latest head passes every acceptance gate below.

The implementation PR must include:
1. Unit tests for graph components and deterministic dependency ordering.
2. Type-checker regression tests covering every matrix section above.
3. A test proving sibling inference is isolated from captured-scope mutation.
4. Existing full unit suite and all `examples/*.thx` passing.
5. GitHub Actions passing on the exact implementation head SHA.
6. A diff review confirming no parser, interpreter, runtime, or source-syntax changes.

A missing workflow run for the exact head is not a pass. A previous successful run on an older commit does not validate a newer head.

## 10. Rollout

The dependency graph, captured-scope snapshots, and bounded recursive return inference are implemented together. Recursive components without a concrete return path intentionally remain Unknown. Direct `self.method()` dependencies are supported within each struct; arbitrary receiver expressions and cross-struct method dependencies remain out of scope.
