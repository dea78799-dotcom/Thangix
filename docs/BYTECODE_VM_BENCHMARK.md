# Bytecode VM versus Tree-walk benchmark

This benchmark compares the opt-in Bytecode VM with the reference Tree-walk interpreter and an equivalent Python loop. Version 2 also records untimed execution counters and result-equivalence evidence. It is a diagnostic tool, not a CI performance gate.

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

Before timing, Tree-walk and VM each run once in an untimed evidence pass. The JSON report records `treewalk_steps`, `vm_instructions`, each engine's configured budget, `result_equivalent`, and per-engine `budget_exhausted` flags. The Python reference result is also validated. Every warmup and timed execution is checked again. These counters are different units: AST runtime steps and bytecode instructions must not be compared as if they represented equivalent work.

Tree-walk and VM have different execution models and therefore use separate step budgets. Both values are recorded in the report. If either engine exceeds its budget, the benchmark fails rather than emitting a partial comparison; no incomplete evidence report is written. A successful run therefore records both budget-exhaustion flags as false. The evidence pass is outside all timed regions. Do not assume equal budget numbers imply equal amounts of work.

## Interpretation

Run on the same physical machine, power mode, Python build, and workload when comparing revisions. Avoid background load and retain raw JSON samples. Compare medians and variability; do not infer a universal speedup from one run.

Shared GitHub Actions runners are suitable for correctness checks, not release performance claims. No CI timing threshold is defined.

## Version 2 evidence fields

The top-level `execution_evidence` object contains:

- `treewalk_steps`: AST execution/evaluation steps counted by the Tree-walk interpreter during the evidence pass.
- `vm_instructions`: bytecode instructions executed by the VM during the evidence pass.
- `treewalk_budget` and `vm_budget`: the independent configured limits used for that pass.
- `result_equivalent`: true only when both engines match the expected workload result.
- `budget_exhausted`: separate Boolean flags for Tree-walk and VM. A budget exception aborts the benchmark, so a successful report has false flags.

The evidence pass adds one untimed run per Thangix engine. It does not change the timed sample definitions or the CLI's default execution engine.
