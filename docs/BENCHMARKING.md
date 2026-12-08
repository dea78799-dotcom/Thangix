# Thangix Benchmark Engine

The benchmark runner uses only the Python standard library. It measures three core workloads through the current tree-walk interpreter:

- arithmetic: integer arithmetic and loop control
- function_calls: user-function invocation and return values
- array_iteration: nested loops and array iteration

## Run

From the repository root:

    python -m benchmarks --warmup 2 --repeats 7 --scale 1

Save a machine-readable report:

    python -m benchmarks --warmup 3 --repeats 15 --scale 5 --json --output benchmark-results.json

The report includes separate lexer/parser, execution-only, and end-to-end measurements, median/minimum/maximum/p95 timings, interpreter step counts, execution milliseconds per 1,000 interpreter steps, Python/runtime metadata, and the measurement configuration.

## Array diagnostics

In addition to the original workloads, the runner includes focused array-related workloads:

- `array_iteration`: repeated `for` traversal and accumulation; use as the baseline.
- `array_index_iteration`: repeated `while` traversal with explicit one-dimensional indexing.
- `array_nested_index_iteration`: nested loops and two-dimensional indexing.
- `array_loop_control`: nested loop control with no array reads, to provide a rough control-flow reference.

These workloads help separate broad costs, but they are not instruction-for-instruction equivalents: loop forms, scopes, and executed AST nodes differ. Compare both median execution time and `execute_ms_per_1000_steps`. The normalized metric is only a diagnostic aid because one interpreter step does not represent a fixed amount of Python work. It must not be interpreted as the cost of a single array operation.

Run the same command on the same device and Python build when comparing results.

## Profiling

Collect standard-library cProfile data for each workload and phase:

    python -m benchmarks --warmup 2 --repeats 7 --scale 3 --profile --json --output benchmark-profile.json

The profile lists the top ten functions by cumulative time for lexer/parser, execution-only, and end-to-end phases. The text report displays the top five end-to-end entries per workload. Profiling runs happen after normal timing samples and are excluded from those measurements; profiler overhead means profile times are diagnostic only. Use the execution-only profile to locate runtime hotspots and the parse profile to locate frontend hotspots.

## Comparing revisions

Run both revisions on the same machine with the same Python version, power mode, warm-up, repetitions, and scale. Prefer medians over single samples. Close unrelated CPU-intensive applications. Repeat the complete benchmark if results vary substantially.

Benchmark timings are intentionally not CI pass/fail thresholds: shared CI machines are noisy. CI runs only a small smoke test to verify that workloads execute and the report schema remains valid.

This measures the current Python-hosted tree-walk implementation. It does not claim native-code performance and does not compare against other languages. No external service or paid dependency is required.
