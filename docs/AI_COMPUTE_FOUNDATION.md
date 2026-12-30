# Thangix AI Compute Foundation — Design v0.1

**Status:** DESIGN / TENSOR PROTOTYPE IN DRAFT PRs #178 AND #180; NOT RELEASED  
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

The draft implementation in PR #180 exposes this subset through the `tensor` standard module: `from_flat`, `zeros`, `ones`, `shape`, `dtype`, `to_list`, `add`, `sub`, `mul`, `div`, `matmul`, `sum`, `reshape`, and `transpose`. It is based on the Tensor Core in PR #178. Both PRs are Draft and unmerged, so this API is not part of stable `main` and is not released.

`tensor.numel(value)` remains a proposal and is not exposed by the draft API. Any further public API change requires tests and documentation updates.

### 4.5 Operation semantics

- Elementwise operations require equal shapes and equal dtypes; no broadcasting.
- Matrix multiplication requires rank-2 inputs and matching inner dimensions.
- Reductions return a scalar of the input dtype.
- Shape and element-count checks occur before allocation or iteration.
- Floating-point operation order must be deterministic within a backend where practical; cross-backend bit-for-bit identity is not promised until specified.
- Division by zero and non-finite outputs must produce stable Thangix diagnostics, not raw host exceptions.

## 5. Resource and safety model

The existing interpreter step counter is insufficient to account for a large numerical kernel. Tensor operations need a separate, explicit compute budget.

The draft implementation in PR #180 currently enforces:

- Maximum rank: 8.
- Maximum individual tensor storage: 64 MiB.
- Default maximum live Tensor payload storage per Interpreter: 128 MiB, configurable by the host through `Interpreter(max_tensor_bytes=...)`.
- Maximum materialized Thangix collection returned by `to_list`: 100,000 items.
- A fixed 16,000,000-operation ceiling for elementwise operations, matrix multiplication, and sum.

The per-interpreter budget uses object-lifetime tracking: storage is released from the budget when a Tensor becomes unreachable and is garbage-collected. The Tensor prototype now reserves the expected output payload before creating managed Tensor buffers in constructors, elementwise operations, matrix multiplication, and transpose. A reservation is transferred to the resulting Tensor only after successful construction; validation or kernel failures release it. Managed allocations without a reservation are rejected. The budget covers Tensor payload storage, not all Python process memory or every temporary created by the host/runtime.

These values remain prototype guardrails, not stable-main guarantees. They require review and device-aware benchmarking before release. Thangix user programs must not be able to bypass host-enforced resource limits.

## 6. CPU backend contract

The first backend is a dependency-free CPU reference implementation. Its purpose is semantic correctness and reproducible conformance, not peak performance. The current PR #178 prototype stores contiguous buffers and executes kernels directly in the Tensor layer; it does not yet implement a pluggable backend interface. The contract below is the next architecture boundary, not existing runtime behavior.

### 6.1 Backend identity and capabilities

Every backend must expose immutable capability metadata to the host runtime:

- stable backend identifier and backend API version;
- device class (initially CPU only);
- supported dtypes, operations, ranks, and layouts;
- deterministic-operation guarantees;
- implementation/build identifier for diagnostics and benchmark reports.

Capability discovery must be queryable without allocating a Tensor or executing a kernel. A caller must be able to determine whether a requested operation is supported before dispatch.

### 6.2 Execution boundary

The internal execution contract is conceptually:

`execute(operation, inputs, output_spec) -> output_buffer`

Where:

- `operation` is a closed, validated operation identifier, never arbitrary source text;
- `inputs` are immutable Tensor input views with validated shape, dtype, and layout;
- `output_spec` contains the expected shape, dtype, and contiguous layout;
- `output_buffer` is an owned buffer whose dtype, element count, and byte size are checked before it becomes a Tensor.

The language API and Tensor layer own argument validation, shape/dtype compatibility, operation-cost estimation, and diagnostic mapping. A backend owns only kernel execution and must not reinterpret the language API or bypass validation.

### 6.3 Allocation and ownership

- Output byte size is computed and reserved against the active Interpreter budget before allocating the output buffer.
- If allocation or kernel execution fails, the reservation is rolled back exactly once.
- On success, ownership transfers to the resulting Tensor; the reservation remains charged until that Tensor is released.
- Inputs remain alive and immutable for the duration of execution.
- Output storage is independent and contiguous in v0.1; no aliasing or in-place mutation is allowed.
- Backends may not expose writable backing storage or raw pointers to Thangix programs.
- Native buffers must define their deallocator and lifetime explicitly; Python garbage collection alone must not be assumed to free native memory.

### 6.4 Errors and determinism

- Backend-specific exceptions are translated at the backend boundary into stable internal compute errors, then into the documented Thangix diagnostic family.
- Raw C/C++ exceptions, segmentation faults, or platform error codes must never cross into language-level diagnostics.
- The reference backend uses a documented, deterministic traversal and reduction order.
- Optimized backends must document any floating-point differences and pass tolerance-based conformance tests. Reassociation or fast-math transformations are prohibited unless the numerical policy explicitly permits them.
- Unsupported operations fail explicitly. Backend selection must not silently fall back to a different implementation without an observable host-level record.

### 6.5 Conformance and performance gates

Every backend must pass the same tests for:

- numerical results and edge cases;
- shape, dtype, and layout validation;
- zero-sized and scalar tensors;
- allocation failure and rollback;
- operation-budget enforcement;
- finite-value and division-by-zero behavior;
- ownership, lifetime, and repeated-run cleanup;
- deterministic behavior within the backend's declared guarantees.

The CPU reference backend is the correctness oracle. An optimized backend is eligible only after full conformance. Performance comparisons must use paired workloads, identical inputs, documented environments, warm-up, repetitions, medians, and dispersion. A faster result does not waive correctness or resource-safety requirements.

Future native integration must additionally define buffer lifetime, ownership, alignment, ABI versioning, and error boundaries before exposing FFI to the runtime. GPU support is out of scope for v0.1.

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
