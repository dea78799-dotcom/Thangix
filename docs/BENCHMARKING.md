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

The report includes separate lexer/parser, execution-only, and end-to-end measurements, median/minimum/maximum/p95 timings, interpreter step counts, Python/runtime metadata, and the measurement configuration.

## Profiling

Collect standard-library cProfile data for each workload and phase:

    python -m benchmarks --warmup 2 --repeats 7 --scale 3 --profile --json --output benchmark-profile.json

The profile lists the top ten functions by cumulative time for lexer/parser, execution-only, and end-to-end phases. The text report displays the top five end-to-end entries per workload. Profiling runs happen after normal timing samples and are excluded from those measurements; profiler overhead means profile times are diagnostic only. Use the execution-only profile to locate runtime hotspots and the parse profile to locate frontend hotspots.

## Comparing revisions

Run both revisions on the same machine with the same Python version, power mode, warm-up, repetitions, and scale. Prefer medians over single samples. Close unrelated CPU-intensive applications. Repeat the complete benchmark if results vary substantially.

Benchmark timings are intentionally not CI pass/fail thresholds: shared CI machines are noisy. CI runs only a small smoke test to verify that workloads execute and the report schema remains valid.

This measures the current Python-hosted tree-walk implementation. It does not claim native-code performance and does not compare against other languages. No external service or paid dependency is required.
