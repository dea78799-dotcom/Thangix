"""Reproducible comparison of Thangix Tree-walk and Bytecode VM execution.

Run from the repository root with:
    python -m benchmarks.benchmark_vm --iterations 1000 --warmups 2 --repeats 7

Timings are diagnostic measurements, not CI performance thresholds.
"""

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import time

from thangix.compiler import BytecodeCompiler
from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import Interpreter
from thangix.vm import BytecodeVM


def build_source(iterations):
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 0:
        raise ValueError("iterations must be a non-negative integer")
    return (
        "let i = 0\n"
        "let total = 0\n"
        f"while i < {iterations} {{\n"
        "    total = total + (i * 3 + 1)\n"
        "    i = i + 1\n"
        "}\n"
    )


def expected_total(iterations):
    if isinstance(iterations, bool) or not isinstance(iterations, int) or iterations < 0:
        raise ValueError("iterations must be a non-negative integer")
    return (3 * iterations * (iterations - 1)) // 2 + iterations


def parse_program(source):
    return Parser(Lexer(source).tokenize()).parse()


def compile_program(program):
    return BytecodeCompiler().compile(program)


def run_interpreter(program, max_steps):
    interpreter = Interpreter(output=lambda *args, **kwargs: None, max_steps=max_steps)
    interpreter.run(program)
    return interpreter.env.get("total")


def run_vm(bytecode, max_steps):
    vm = BytecodeVM(output=lambda *args, **kwargs: None, max_steps=max_steps)
    vm.run(bytecode)
    return vm.env.get("total")


def run_python(iterations):
    total = 0
    for index in range(iterations):
        total += index * 3 + 1
    return total


def measure(callable_, expected, warmups, repeats):
    if isinstance(warmups, bool) or not isinstance(warmups, int) or warmups < 0:
        raise ValueError("warmups must be a non-negative integer")
    if isinstance(repeats, bool) or not isinstance(repeats, int) or repeats < 1:
        raise ValueError("repeats must be a positive integer")

    def validate(actual):
        if expected is not None and actual != expected:
            raise RuntimeError(
                f"benchmark result mismatch: expected {expected}, got {actual}"
            )

    for _ in range(warmups):
        validate(callable_())

    samples = []
    for _ in range(repeats):
        started = time.perf_counter_ns()
        actual = callable_()
        elapsed = time.perf_counter_ns() - started
        validate(actual)
        samples.append(elapsed)

    return {
        "samples_ns": samples,
        "median_ns": statistics.median(samples),
        "min_ns": min(samples),
        "max_ns": max(samples),
        "stdev_ns": statistics.pstdev(samples),
    }

def collect_execution_evidence(
    program,
    bytecode,
    expected,
    tree_max_steps,
    vm_max_steps,
):
    """Collect untimed execution counters and verify equivalent results."""
    interpreter = Interpreter(
        output=lambda *args, **kwargs: None,
        max_steps=tree_max_steps,
    )
    interpreter.run(program)
    treewalk_result = interpreter.env.get("total")

    vm = BytecodeVM(
        output=lambda *args, **kwargs: None,
        max_steps=vm_max_steps,
    )
    vm.run(bytecode)
    vm_result = vm.env.get("total")

    result_equivalent = (
        treewalk_result == vm_result == expected
    )
    if not result_equivalent:
        raise RuntimeError(
            "execution evidence mismatch: "
            f"expected {expected}, Tree-walk got {treewalk_result}, "
            f"Bytecode VM got {vm_result}"
        )

    return {
        "treewalk_steps": interpreter.steps,
        "vm_instructions": vm.steps,
        "treewalk_budget": tree_max_steps,
        "vm_budget": vm_max_steps,
        "result_equivalent": result_equivalent,
        "budget_exhausted": {
            "treewalk": interpreter.steps > tree_max_steps,
            "vm": vm.steps > vm_max_steps,
        },
    }


def run_benchmark(
    iterations=1000,
    warmups=2,
    repeats=7,
    tree_max_steps=100000,
    vm_max_steps=1000000,
):
    if isinstance(tree_max_steps, bool) or not isinstance(tree_max_steps, int) or tree_max_steps < 1:
        raise ValueError("tree_max_steps must be a positive integer")
    if isinstance(vm_max_steps, bool) or not isinstance(vm_max_steps, int) or vm_max_steps < 1:
        raise ValueError("vm_max_steps must be a positive integer")

    source = build_source(iterations)
    expected = expected_total(iterations)
    program = parse_program(source)
    bytecode = compile_program(program)

    # Collect untimed execution evidence and validate Python independently.
    execution_evidence = collect_execution_evidence(
        program,
        bytecode,
        expected,
        tree_max_steps,
        vm_max_steps,
    )
    python_result = run_python(iterations)
    if python_result != expected:
        raise RuntimeError(
            f"Python result mismatch: expected {expected}, got {python_result}"
        )

    results = {
        "parse": measure(lambda: parse_program(source), None, warmups, repeats),
        "bytecode_compile": measure(
            lambda: compile_program(program), None, warmups, repeats
        ),
        "treewalk_execution": measure(
            lambda: run_interpreter(program, tree_max_steps),
            expected,
            warmups,
            repeats,
        ),
        "vm_execution": measure(
            lambda: run_vm(bytecode, vm_max_steps),
            expected,
            warmups,
            repeats,
        ),
        "python_execution": measure(
            lambda: run_python(iterations), expected, warmups, repeats
        ),
    }

    return {
        "benchmark": "bytecode-vs-treewalk-v2",
        "environment": {
            "python": sys.version,
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "commit": os.environ.get("THANGIX_BENCHMARK_COMMIT"),
        },
        "workload": {
            "iterations": iterations,
            "expected_result": expected,
            "warmups": warmups,
            "repeats": repeats,
            "treewalk_max_steps": tree_max_steps,
            "vm_max_steps": vm_max_steps,
            "source_sha256": hashlib.sha256(source.encode("utf-8")).hexdigest(),
        },
        "scope": {
            "parse": "Lexer + Parser; excludes execution",
            "bytecode_compile": "AST to BytecodeProgram; excludes parsing and execution",
            "treewalk_execution": "pre-parsed AST; includes fresh Interpreter construction",
            "vm_execution": "precompiled bytecode; includes fresh BytecodeVM construction and bytecode verification",
            "python_execution": "equivalent integer loop; excludes process startup",
            "cli_startup": "not measured",
            "file_io": "not measured",
            "native_compilation": "not measured",
            "budgets": "Tree-walk and VM use separately reported instruction budgets",
        },
        "execution_evidence": execution_evidence,
        "results": results,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Compare Thangix Bytecode VM, Tree-walk, and Python execution."
    )
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--tree-max-steps", type=int, default=100000)
    parser.add_argument("--vm-max-steps", type=int, default=1000000)
    args = parser.parse_args(argv)

    if args.iterations < 0:
        parser.error("iterations must be non-negative")
    if args.warmups < 0 or args.repeats < 1:
        parser.error("warmups must be non-negative and repeats must be positive")
    if args.tree_max_steps < 1 or args.vm_max_steps < 1:
        parser.error("execution budgets must be positive")

    report = run_benchmark(
        iterations=args.iterations,
        warmups=args.warmups,
        repeats=args.repeats,
        tree_max_steps=args.tree_max_steps,
        vm_max_steps=args.vm_max_steps,
    )
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
