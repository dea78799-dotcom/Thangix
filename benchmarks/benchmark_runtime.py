"""Reproducible, dependency-free Thangix interpreter benchmark.

This measures parser time and AST execution separately. It does not measure
CLI process startup, file I/O, or native compilation.
"""

import argparse
import json
import platform
import statistics
import sys
import time

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import Interpreter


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


def run_interpreter(program, max_steps):
    interpreter = Interpreter(output=lambda *args, **kwargs: None, max_steps=max_steps)
    interpreter.run(program)
    return interpreter.env.get("total")


def run_python(iterations):
    total = 0
    for index in range(iterations):
        total += index * 3 + 1
    return total


def measure(callable_, expected, warmups, repeats):
    if warmups < 0:
        raise ValueError("warmups must be non-negative")
    if repeats < 1:
        raise ValueError("repeats must be at least one")

    for _ in range(warmups):
        actual = callable_()
        if expected is not None and actual != expected:
            raise RuntimeError(f"benchmark result mismatch: expected {expected}, got {actual}")

    samples = []
    for _ in range(repeats):
        started = time.perf_counter_ns()
        actual = callable_()
        elapsed = time.perf_counter_ns() - started
        if expected is not None and actual != expected:
            raise RuntimeError(f"benchmark result mismatch: expected {expected}, got {actual}")
        samples.append(elapsed)

    return {
        "samples_ns": samples,
        "median_ns": statistics.median(samples),
        "min_ns": min(samples),
        "max_ns": max(samples),
        "stdev_ns": statistics.pstdev(samples),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Benchmark Thangix tree-walk execution.")
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--warmups", type=int, default=2)
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--max-steps", type=int, default=100000)
    args = parser.parse_args(argv)

    if args.iterations < 0 or args.warmups < 0 or args.repeats < 1 or args.max_steps < 1:
        parser.error("iterations/warmups must be non-negative; repeats/max-steps must be positive")

    source = build_source(args.iterations)
    expected = expected_total(args.iterations)
    program = parse_program(source)

    parse_result = measure(
        lambda: parse_program(source),
        None,
        args.warmups,
        args.repeats,
    )
    thangix_result = measure(
        lambda: run_interpreter(program, args.max_steps),
        expected,
        args.warmups,
        args.repeats,
    )
    python_result = measure(
        lambda: run_python(args.iterations),
        expected,
        args.warmups,
        args.repeats,
    )

    output = {
        "benchmark": "integer-loop-v1",
        "environment": {
            "python": sys.version,
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "workload": {
            "iterations": args.iterations,
            "expected_result": expected,
            "warmups": args.warmups,
            "repeats": args.repeats,
            "thangix_max_steps": args.max_steps,
        },
        "scope": {
            "parse": "Lexer + Parser; excludes execution",
            "thangix_execution": "pre-parsed AST; includes Interpreter construction",
            "python_baseline": "equivalent integer loop; excludes process startup",
            "cli_startup": "not measured",
            "native_compilation": "not measured",
        },
        "results": {
            "thangix_parse": parse_result,
            "thangix_execution": thangix_result,
            "python_execution": python_result,
            "thangix_over_python_ratio": (
                thangix_result["median_ns"] / python_result["median_ns"]
                if python_result["median_ns"]
                else None
            ),
        },
    }
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
