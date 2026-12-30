# Thangix Benchmarking

## Purpose

`benchmarks/benchmark_runtime.py` provides a dependency-free, repeatable baseline for the current tree-walk interpreter. It measures three distinct operations:

- Lexer + parser time.
- Execution of a pre-parsed Thangix AST, including interpreter construction.
- An equivalent Python integer loop.

It verifies that Thangix and Python produce the same result before accepting each timing sample.

## Run

From the repository root:

```bash
python benchmarks/benchmark_runtime.py
```

Set workload and sampling explicitly when comparing revisions:

```bash
python benchmarks/benchmark_runtime.py --iterations 1000 --warmups 3 --repeats 9
```

The script prints JSON containing the Python version, platform, architecture, workload, configured Thangix step budget, raw samples, median, minimum, maximum, population standard deviation, and the median Thangix/Python ratio.

## Measurement boundaries

- The parser measurement includes lexing and parsing.
- Thangix execution reuses the parsed AST and includes construction of a fresh `Interpreter` for every sample.
- The Python baseline executes the same integer recurrence and excludes process startup.
- CLI startup, source-file I/O, and native compilation are not measured.
- `--max-steps` configures the interpreter's existing execution guard for this benchmark. It does not change the default CLI limit or represent a language-level performance feature.

## Comparison protocol

1. Use the same physical machine, operating system, Python build, power mode, and thermal conditions.
2. Use the exact same command and workload for both revisions.
3. Close unrelated CPU-intensive applications and avoid comparing a hot run with a cold run.
4. Keep all raw JSON outputs and record both commit SHAs.
5. Compare medians and variability. If sample distributions overlap substantially or environmental conditions differ, report the result as inconclusive.
6. Do not treat shared GitHub Actions runner timings as release performance thresholds.

This is a small integer-loop microbenchmark, not a representative measure of every Thangix program. A future benchmark suite should add independent workloads for function calls, collections, string processing, parsing, and standard-library operations before any broad performance claim is made.
