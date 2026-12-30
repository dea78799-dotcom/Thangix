"""Dependency-free, repeatable benchmarks for the Thangix tree-walk runtime."""

import argparse
import cProfile
import json
import math
import platform
import pstats
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from thangix.lexer import Lexer
from thangix.parser import Parser
from thangix.runtime import Interpreter


@dataclass(frozen=True)
class BenchmarkWorkload:
    name: str
    description: str
    source_template: str

    def source(self, scale):
        return self.source_template.format(iterations=100 * scale)


DEFAULT_WORKLOADS = (
    BenchmarkWorkload(
        "arithmetic",
        "Integer arithmetic and loop control",
        """let index = 0
let total = 0
while index < {iterations} {{
    total = total + index
    index = index + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "function_calls",
        "User-function calls and return values",
        """fn increment(value) {{
    return value + 1
}}
let index = 0
let total = 0
while index < {iterations} {{
    total = increment(total)
    index = index + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_iteration",
        "Nested iteration and array access",
        """let values = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
let pass = 0
let total = 0
while pass < {iterations} {{
    for value in values {{
        total = total + value
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_index_iteration",
        "Repeated array access using indexed while-loop traversal",
        """let values = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
let pass = 0
let total = 0
while pass < {iterations} {{
    let index = 0
    while index < 10 {{
        total = total + values[index]
        index = index + 1
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_nested_index_iteration",
        "Nested loops with two-dimensional array indexing",
        """let matrix = [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]
let pass = 0
let total = 0
while pass < {iterations} {{
    let row = 0
    while row < 2 {{
        let column = 0
        while column < 5 {{
            total = total + matrix[row][column]
            column = column + 1
        }}
        row = row + 1
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_loop_control",
        "Nested loop control without array reads",
        """let pass = 0
let completed = 0
while pass < {iterations} {{
    let row = 0
    while row < 2 {{
        let column = 0
        while column < 5 {{
            column = column + 1
        }}
        row = row + 1
    }}
    completed = completed + 1
    pass = pass + 1
}}
print(completed)
""",
    ),
    BenchmarkWorkload(
        "array_1d_read",
        "One-dimensional array reads with a matched indexed-loop structure",
        """let values = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]
let pass = 0
let index = 0
let total = 0
while pass < {iterations} {{
    index = 0
    while index < 10 {{
        total = total + values[index]
        index = index + 1
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_1d_control",
        "Matched one-dimensional indexed loops without array access",
        """let pass = 0
let index = 0
let total = 0
while pass < {iterations} {{
    index = 0
    while index < 10 {{
        total = total + index
        index = index + 1
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_2d_read",
        "Two-dimensional array reads with matched nested-loop structure",
        """let matrix = [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]
let pass = 0
let row = 0
let column = 0
let total = 0
while pass < {iterations} {{
    row = 0
    while row < 2 {{
        column = 0
        while column < 5 {{
            total = total + matrix[row][column]
            column = column + 1
        }}
        row = row + 1
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_2d_control",
        "Matched two-dimensional nested loops without array access",
        """let pass = 0
let row = 0
let column = 0
let total = 0
while pass < {iterations} {{
    row = 0
    while row < 2 {{
        column = 0
        while column < 5 {{
            total = total + column
            column = column + 1
        }}
        row = row + 1
    }}
    pass = pass + 1
}}
print(total)
""",
    ),
    BenchmarkWorkload(
        "array_1d_update",
        "One-dimensional array element read-modify-write operations",
        """let values = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0]
let pass = 0
let index = 0
while pass < {iterations} {{
    index = 0
    while index < 10 {{
        values[index] = values[index] + 1
        index = index + 1
    }}
    pass = pass + 1
}}
print(values[0])
""",
    ),
)


def _parse(source):
    return Parser(Lexer(source).tokenize()).parse()


def _measure(action, repeats):
    samples = []
    last_result = None
    for _ in range(repeats):
        started = time.perf_counter_ns()
        last_result = action()
        samples.append((time.perf_counter_ns() - started) / 1_000_000)
    ordered = sorted(samples)
    p95_index = max(0, min(len(ordered) - 1, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "median_ms": statistics.median(samples),
        "min_ms": ordered[0],
        "max_ms": ordered[-1],
        "p95_ms": ordered[p95_index],
        "samples": len(samples),
    }, last_result


def _profile(action, limit=10):
    profiler = cProfile.Profile()
    profiler.runcall(action)
    entries = []
    for (filename, line, function), (primitive_calls, calls, total, cumulative, _) in pstats.Stats(profiler).stats.items():
        entries.append({
            "function": f"{Path(filename).name}:{line}({function})",
            "calls": calls,
            "primitive_calls": primitive_calls,
            "total_time_ms": total * 1000,
            "cumulative_time_ms": cumulative * 1000,
        })
    entries.sort(
        key=lambda item: (
            -item["cumulative_time_ms"],
            -item["total_time_ms"],
            item["function"],
        )
    )
    return entries[:limit]


def run_benchmarks(warmup=2, repeats=7, scale=1, profile=False):
    for name, value in (("warmup", warmup), ("repeats", repeats), ("scale", scale)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"{name} must be an integer")
        if value < (1 if name != "warmup" else 0):
            raise ValueError(f"{name} must be at least {1 if name != 'warmup' else 0}")
    if not isinstance(profile, bool):
        raise ValueError("profile must be a boolean")

    results = []
    for workload in DEFAULT_WORKLOADS:
        source = workload.source(scale)
        program = _parse(source)

        def execute():
            interpreter = Interpreter(output=lambda *_: None)
            interpreter.run(program)
            return interpreter.steps

        def parse_only():
            return _parse(source)

        def end_to_end():
            parsed = _parse(source)
            interpreter = Interpreter(output=lambda *_: None)
            interpreter.run(parsed)
            return interpreter.steps

        for _ in range(warmup):
            parse_only()
            execute()
            end_to_end()

        parse_stats, _ = _measure(parse_only, repeats)
        execute_stats, steps = _measure(execute, repeats)
        end_to_end_stats, _ = _measure(end_to_end, repeats)
        result = {
            "name": workload.name,
            "description": workload.description,
            "interpreter_steps": steps,
            "execute_ms_per_1000_steps": execute_stats["median_ms"] * 1000 / steps,
            "parse": parse_stats,
            "execute": execute_stats,
            "end_to_end": end_to_end_stats,
            "median_ms": end_to_end_stats["median_ms"],
            "min_ms": end_to_end_stats["min_ms"],
            "max_ms": end_to_end_stats["max_ms"],
            "samples": repeats,
        }
        if profile:
            result["profile"] = {
                "parse": _profile(parse_only),
                "execute": _profile(execute),
                "end_to_end": _profile(end_to_end),
                "note": "cProfile measurements are separate from benchmark timings and include profiler overhead.",
            }
        results.append(result)

    return {
        "schema_version": 1,
        "benchmark": "thangix-tree-walk",
        "configuration": {"warmup": warmup, "repeats": repeats, "scale": scale, "profile": profile},
        "environment": {
            "python": sys.version.split()[0],
            "implementation": platform.python_implementation(),
            "platform": platform.platform(),
            "machine": platform.machine(),
            "processor": platform.processor() or "unknown",
        },
        "benchmarks": results,
        "notes": [
            "Times are local measurements, not cross-machine performance claims.",
            "Parse, execution-only, and end-to-end timings are reported separately.",
            "Execution time per 1000 interpreter steps is a diagnostic normalization, not a per-operation cost.",
            "Matched array/control pairs use the same loop bounds and accumulation shape; remaining AST and value differences still prevent treating timing deltas as exact operation costs.",
            "The array update workload measures indexed read-modify-write behavior, not an isolated write primitive.",
            "Use the same machine, Python build, power mode, and configuration when comparing revisions.",
            "Optional cProfile data is collected separately and must not be compared as benchmark timing.",
        ],
    }


def _format_text(report):
    lines = [
        "Thangix Benchmark Engine",
        f"Python: {report['environment']['python']} ({report['environment']['implementation']})",
        f"Platform: {report['environment']['platform']}",
        f"Warm-up: {report['configuration']['warmup']} | Repeats: {report['configuration']['repeats']} | Scale: {report['configuration']['scale']}",
        "",
        f"{'Workload':<28} {'Parse ms':>12} {'Execute ms':>12} {'End-to-end ms':>16} {'Steps':>12}",
    ]
    for item in report["benchmarks"]:
        lines.append(
            f"{item['name']:<28} "
            f"{item['parse']['median_ms']:>12.3f} "
            f"{item['execute']['median_ms']:>12.3f} "
            f"{item['end_to_end']['median_ms']:>16.3f} "
            f"{item['interpreter_steps']:>12}"
        )
        if "profile" in item:
            lines.append("  Profile top functions (end-to-end):")
            for entry in item["profile"]["end_to_end"][:5]:
                lines.append(
                    f"    {entry['cumulative_time_ms']:>9.3f} ms  "
                    f"{entry['calls']:>7} calls  {entry['function']}"
                )
    lines.extend(["", "Measurements are machine- and Python-version-dependent."])
    return "\n".join(lines)


def main(argv=None):
    cli = argparse.ArgumentParser(description="Measure Thangix lexer/parser/runtime performance.")
    cli.add_argument("--warmup", type=int, default=2, help="Unmeasured execution runs per workload (default: 2)")
    cli.add_argument("--repeats", type=int, default=7, help="Measured repetitions per phase (default: 7)")
    cli.add_argument("--scale", type=int, default=1, help="Workload size multiplier (default: 1)")
    cli.add_argument("--profile", action="store_true", help="Collect separate cProfile data for each measurement phase")
    cli.add_argument("--json", action="store_true", help="Print machine-readable JSON")
    cli.add_argument("--output", help="Optional path for a JSON report")
    args = cli.parse_args(argv)

    try:
        report = run_benchmarks(args.warmup, args.repeats, args.scale, profile=args.profile)
    except ValueError as error:
        cli.error(str(error))

    serialized = json.dumps(report, indent=2, sort_keys=True)
    if args.output:
        Path(args.output).write_text(serialized + "\n", encoding="utf-8")
    print(serialized if args.json else _format_text(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
