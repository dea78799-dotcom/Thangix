# Thangix Benchmark Engine

The benchmark runner uses only the Python standard library and measures the current tree-walk interpreter.

## Run

From the repository root:

    python -m benchmarks --warmup 2 --repeats 7 --scale 1

Save a machine-readable report:

    python -m benchmarks --warmup 3 --repeats 15 --scale 5 --json --output benchmark-results.json

The report includes separate lexer/parser, execution-only, and end-to-end measurements, median/minimum/maximum/p95 timings, interpreter step counts, execution milliseconds per 1,000 interpreter steps, Python/runtime metadata, and the measurement configuration.

## Workloads

Core workloads:

- `arithmetic`: integer arithmetic and loop control.
- `function_calls`: user-function invocation and return values.
- `array_iteration`: repeated `for` traversal and accumulation.

Existing broad array diagnostics:

- `array_index_iteration`: repeated `while` traversal with explicit one-dimensional indexing.
- `array_nested_index_iteration`: nested loops and two-dimensional indexing.
- `array_loop_control`: nested loop control with no array reads, as a rough reference.

Matched array diagnostics:

- `array_1d_read` and `array_1d_control`: same indexed-loop bounds and accumulation shape; the first reads a one-dimensional array element and the second accumulates the index variable instead.
- `array_2d_read` and `array_2d_control`: same nested-loop bounds and accumulation shape; the first reads a two-dimensional array element and the second accumulates the column variable instead.
- `array_1d_update`: indexed array read-modify-write, using `values[index] = values[index] + 1`.

The matched pairs improve control of loop structure and accumulation, but they are not perfectly identical: array indexing evaluates additional AST nodes and values differ. Timing deltas are evidence about the combined cost of those code paths, not exact costs for an individual operation. The update workload measures read-modify-write behavior, not an isolated write primitive. The current runtime has a scalar replacement fast path for existing array slots and dictionary keys (`null`, booleans, integers, and floats); non-scalar replacements and new dictionary keys still use full value-graph validation. Compare `array_1d_update` across revisions to assess this targeted change, while retaining the other workloads as regression controls.

Compare execution medians, p95, interpreter step counts, and `execute_ms_per_1000_steps`. The normalized metric is diagnostic only because one interpreter step does not represent a fixed amount of Python work. Never interpret it as the cost of one array operation.

Run the same command on the same device and Python build when comparing revisions.

## Profiling

Collect standard-library cProfile data for each workload and phase:

    python -m benchmarks --warmup 2 --repeats 7 --scale 3 --profile --json --output benchmark-profile.json

The profile lists the top ten functions by cumulative time for lexer/parser, execution-only, and end-to-end phases. Profiling runs happen after normal timing samples and are excluded from those measurements; profiler overhead means profile times are diagnostic only.

## Comparing revisions

Run both revisions on the same machine with the same Python version, power mode, warm-up, repetitions, and scale. Prefer medians over single samples. Close unrelated CPU-intensive applications. Repeat the complete benchmark if results vary substantially.

Benchmark timings are intentionally not CI pass/fail thresholds: shared CI machines are noisy. CI runs fifteen measured repetitions after three warm-ups at scale 3 on each supported matrix target and uploads the JSON report as a short-lived artifact. CI timings are diagnostic baselines, not portable performance claims.

This measures the current Python-hosted tree-walk implementation. It does not claim native-code performance and does not compare against other languages. No external service or paid dependency is required.
