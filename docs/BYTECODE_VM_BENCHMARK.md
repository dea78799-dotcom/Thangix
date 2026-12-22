# Bytecode VM versus Tree-walk benchmark

This benchmark compares the opt-in Bytecode VM with the reference Tree-walk interpreter and an equivalent Python loop. It is a diagnostic tool, not a CI performance gate.

## Run

From the repository root:

```bash
python -m benchmarks.benchmark_vm --iterations 1000 --warmups 2 --repeats 7
```

For a reproducible record, set the commit identifier before running:

```bash
THANGIX_BENCHMARK_COMMIT="$(git rev-parse HEAD)" python -m benchmarks.benchmark_vm
```

The command writes one JSON report to standard output. Preserve the complete report when comparing revisions.

## What is measured

- **Parse:** Lexer plus Parser.
- **Bytecode compilation:** Parsed AST to immutable BytecodeProgram.
- **Tree-walk execution:** Pre-parsed AST, including construction of a fresh Interpreter per sample.
- **VM execution:** Precompiled bytecode, including construction of a fresh BytecodeVM per sample and the VM's bytecode verification pass.
- **Python execution:** Equivalent integer loop.

Parsing and bytecode compilation are outside the execution-only measurements. The VM's verification pass remains inside VM execution because `BytecodeVM.run()` performs verification on every run; this overhead is intentionally visible rather than silently excluded. CLI startup, file I/O, and native compilation are not measured.

## Correctness and budgets

Before timing, all three execution engines must produce the same expected integer result. Every warmup and timed execution is checked again.

Tree-walk and VM have different execution models and therefore use separate step budgets. Both values are recorded in the report. If either engine exceeds its budget, the benchmark fails rather than emitting a partial comparison. Do not assume equal budget numbers imply equal amounts of work.

## Interpretation

Run on the same physical machine, power mode, Python build, and workload when comparing revisions. Avoid background load and retain raw JSON samples. Compare medians and variability; do not infer a universal speedup from one run.

Shared GitHub Actions runners are suitable for correctness checks, not release performance claims. No CI timing threshold is defined.
