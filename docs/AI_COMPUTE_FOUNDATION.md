# Thangix AI Compute Foundation — Design v0.1

**Status:** DESIGN / NOT IMPLEMENTED  
**Target:** Thangix core runtime and standard-library architecture  
**Scope:** Establish the numerical-computing foundation required for future machine-learning and AI capabilities. This document does not introduce an AI model, agent, provider SDK, or external API integration.

## 1. Objective

Build a safe, deterministic, testable numerical-computing layer that can later support tensors, automatic differentiation, neural-network primitives, and model execution.

The first milestone is a local CPU tensor engine. It must work without paid services, network access, or third-party Python packages. The initial implementation is a correctness-oriented reference backend; optimized native execution is a later backend, not a prerequisite for defining the API.

## 2. Current baseline and constraints

The stable `main` branch is Thangix v1.4.0 and uses a Python-hosted tree-walk interpreter.

Current relevant facts:

- The parser produces dataclass-based AST nodes.
- Runtime values currently include numbers, strings, booleans, null, lists, dictionaries, functions, structs, and standard-library modules.
- Standard modules are registered through `thangix/stdlib.py` and `MODULES`.
- Runtime validation currently bounds collection size, string size, integer width, nesting, and interpreter steps.
- The language does not yet expose a stable static type system or a stable native compute backend.

The tensor design must not assume that a static type checker, native backend, GPU, or bytecode VM already exists.

## 3. Layer boundaries

Keep these responsibilities separate:

1. **Language API:** user-facing tensor functions and diagnostics.
2. **Tensor value:** shape, dtype, layout, and owned storage.
3. **Compute operations:** validated numerical semantics independent of a specific backend.
4. **CPU reference backend:** simple, dependency-free implementation used as the correctness oracle.
5. **Optimized backend interface:** future native/SIMD implementation that must match reference semantics.
6. **Autodiff layer:** future graph recording and gradient computation; not part of the first tensor milestone.

The standard-library module must delegate to the tensor/compute layer. Do not place numerical kernels directly inside parser code or scatter tensor logic throughout the interpreter.

## 4. Tensor v0.1 proposal

### 4.1 Supported data types

Initial dtypes:

- `f32`
- `f64`

Integer and boolean tensor dtypes are deferred until conversion, overflow, indexing, and promotion rules are specified.

No implicit dtype promotion in v0.1. Binary operations require matching dtypes. Non-finite values must follow an explicit policy and be rejected by default at construction and operation boundaries.

### 4.2 Shape and layout

- Row-major contiguous storage in v0.1.
- Rank 0 through 8.
- Dimensions must be non-negative integers; booleans are not accepted as dimensions.
- Shape product must be checked for integer overflow before allocation.
- Scalar shape is an empty shape; zero-sized dimensions are valid and allocate no elements.
- Views, arbitrary strides, broadcasting, sparse tensors, and device placement are deferred.
- Reshape and transpose initially produce independent contiguous results; no aliasing contract is introduced yet.

### 4.3 Storage

The reference backend may use Python's standard-library `array.array` with verified item sizes (`f` for f32 and `d` for f64). The dtype-to-storage mapping must be checked at runtime rather than assuming platform sizes.

Tensor storage is opaque to Thangix programs. Programs must not receive a raw pointer or mutable backing buffer.

### 4.4 Initial API proposal

Expose through a future `tensor` standard module:

- `tensor.from_flat(values, shape, dtype)`
- `tensor.zeros(shape, dtype)`
- `tensor.ones(shape, dtype)`
- `tensor.shape(value)`
- `tensor.dtype(value)`
- `tensor.numel(value)`
- `tensor.to_list(value)` — only when conversion stays within the language collection limit
- `tensor.add(a, b)`
- `tensor.sub(a, b)`
- `tensor.mul(a, b)`
- `tensor.div(a, b)` — floating-point tensors only
- `tensor.matmul(a, b)` — rank-2 tensors only in v0.1
- `tensor.sum(value)`
- `tensor.reshape(value, shape)`
- `tensor.transpose(value)` — rank-2 tensors only in v0.1

These names are proposed, not implemented or released APIs. Exact syntax and diagnostics must be validated against the current standard-module dispatch model before implementation.

### 4.5 Operation semantics

- Elementwise operations require equal shapes and equal dtypes; no broadcasting.
- Matrix multiplication requires rank-2 inputs and matching inner dimensions.
- Reductions return a scalar of the input dtype.
- Shape and element-count checks occur before allocation or iteration.
- Floating-point operation order must be deterministic within a backend where practical; cross-backend bit-for-bit identity is not promised until specified.
- Division by zero and non-finite outputs must produce stable Thangix diagnostics, not raw host exceptions.

## 5. Resource and safety model

The existing interpreter step counter is insufficient to account for a large numerical kernel. Tensor operations need a separate, explicit compute budget.

Proposed initial guardrails:

- Maximum rank: 8.
- Maximum individual tensor storage: 64 MiB.
- Maximum total tensor storage per interpreter: 128 MiB.
- Maximum materialized Thangix collection returned by `to_list`: the existing 100,000-item limit.
- Validate shape products and byte counts before allocation.
- Reject unsupported dtypes and malformed nested/flat inputs before allocating.
- No arbitrary file access, process execution, network access, or GPU initialization in the tensor module.
- Compute work must be estimated before running expensive operations and charged against a configurable compute budget.

These limits are initial design values and must be benchmarked on supported platforms before release. Host applications may later expose safe configuration, but user programs must not bypass the limits.

## 6. Backend contract

Define a small internal backend contract before implementing optimized kernels. It should specify:

- supported dtypes and operations;
- shape and layout requirements;
- input validation ownership;
- output allocation and ownership;
- error translation;
- determinism guarantees;
- resource accounting;
- capability discovery.

The CPU reference backend is authoritative for correctness. An optimized backend may be selected only when it passes the same conformance suite. Backend selection must be explicit and observable; silent fallback must not hide unsupported behavior.

Future native integration must define buffer lifetime, ownership, alignment, ABI versioning, and error boundaries before exposing FFI to the runtime. GPU support is out of scope for v0.1.

## 7. Future AI layers (not part of v0.1)

After tensor semantics and backend conformance are stable:

1. **Automatic differentiation:** computational graph, gradient tracking, reverse-mode differentiation, gradient accumulation, and graph lifetime.
2. **Neural-network primitives:** activation functions, losses, parameter storage, optimizers, and layers.
3. **Model runtime:** model representation, loading, execution, and resource scheduling.

Do not begin these layers until the tensor API, memory accounting, and compute backend contract have passing conformance tests.

## 8. Performance engineering track

Performance work proceeds independently but must support the compute foundation:

1. Restore a reproducible baseline benchmark on current `main`.
2. Profile representative workloads and separate parse, runtime, and end-to-end costs.
3. Review existing scalar-update and AST-dispatch optimizations.
4. Compare revisions on the same machine, Python build, and configuration.
5. Preserve interpreter step counts and language semantics.
6. Consider bytecode or native execution only after measured hotspots justify the added complexity.

Benchmark timing is diagnostic evidence, not a noisy CI pass/fail gate.

## 9. Required test plan

Before any tensor feature is considered implemented, tests must cover:

- dtype storage size and round-trip conversion;
- scalar, zero-sized, and multidimensional shapes;
- invalid dimensions, rank overflow, and shape-product overflow;
- allocation limits and compute-budget enforcement;
- shape/dtype mismatch behavior;
- elementwise numerical results and edge cases;
- matrix multiplication dimensions and known results;
- reduction behavior;
- reshape/transpose shape and value correctness;
- non-finite values and division by zero;
- conversion limits and tensor stringification;
- repeated interpreter runs and resource cleanup;
- backend conformance against the CPU reference.

Performance benchmarks must report workload, environment, warm-up, repetitions, median, and dispersion. Never claim a speedup without paired measurements.

## 10. Acceptance gates

The design is ready for implementation only when:

- the public API and dtype semantics are agreed;
- the storage and memory-ownership model is explicit;
- resource accounting is specified;
- the reference backend can be tested independently;
- runtime integration does not weaken existing validation or diagnostics.

A feature is not considered shipped until its tests pass on the supported CI matrix and its documentation accurately describes the implemented behavior.

## 11. Explicit non-goals

This design does not claim that Thangix currently builds, trains, or runs AI models. It does not implement neural networks, autodiff, AI agents, external AI APIs, GPU execution, a native compiler, or a production-grade ML framework.
