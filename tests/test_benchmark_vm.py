import contextlib
import io
import json
import unittest
from unittest.mock import patch

from benchmarks.benchmark_vm import (
    build_source,
    expected_total,
    parse_program,
    compile_program,
    run_interpreter,
    run_vm,
    run_python,
    run_benchmark,
    collect_execution_evidence,
    measure,
    main,
)
from thangix.runtime import ExecutionLimitError


class BytecodeBenchmarkTests(unittest.TestCase):
    def test_treewalk_vm_and_python_produce_identical_results(self):
        iterations = 25
        program = parse_program(build_source(iterations))
        bytecode = compile_program(program)

        expected = expected_total(iterations)
        self.assertEqual(run_interpreter(program, max_steps=10000), expected)
        self.assertEqual(run_vm(bytecode, max_steps=10000), expected)
        self.assertEqual(run_python(iterations), expected)

    def test_benchmark_reports_all_execution_engines(self):
        report = run_benchmark(
            iterations=20,
            warmups=0,
            repeats=2,
            tree_max_steps=10000,
            vm_max_steps=10000,
        )

        self.assertEqual(
            set(report["results"]),
            {
                "parse",
                "bytecode_compile",
                "treewalk_execution",
                "vm_execution",
                "python_execution",
            },
        )
        for name in (
            "treewalk_execution",
            "vm_execution",
            "python_execution",
        ):
            self.assertEqual(len(report["results"][name]["samples_ns"]), 2)

    def test_source_builder_emits_real_line_breaks(self):
        source = build_source(2)
        self.assertIn("\\n", source)
        self.assertNotIn("\\\\n", source)

    def test_measure_excludes_validation_from_timing_and_rejects_mismatch(self):
        with self.assertRaisesRegex(RuntimeError, "result mismatch"):
            measure(lambda: 3, expected=4, warmups=0, repeats=1)

    def test_source_builder_rejects_invalid_iteration_counts(self):
        for value in (-1, True, 1.5, "10"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    build_source(value)

    def test_benchmark_rejects_invalid_sampling_and_budgets(self):
        with self.assertRaises(ValueError):
            run_benchmark(iterations=1, warmups=-1, repeats=1)
        with self.assertRaises(ValueError):
            run_benchmark(iterations=1, warmups=0, repeats=0)
        with self.assertRaises(ValueError):
            run_benchmark(iterations=1, warmups=0, repeats=1, vm_max_steps=0)

    def test_benchmark_rejects_non_integer_execution_budgets(self):
        for value in (True, 1.5, "100"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    run_benchmark(
                        iterations=1,
                        warmups=0,
                        repeats=1,
                        tree_max_steps=value,
                    )
                with self.assertRaises(ValueError):
                    run_benchmark(
                        iterations=1,
                        warmups=0,
                        repeats=1,
                        vm_max_steps=value,
                    )

    def test_expected_total_handles_boundary_iteration_counts(self):
        for iterations, expected in ((0, 0), (1, 1), (2, 5), (3, 12), (10, 145)):
            with self.subTest(iterations=iterations):
                self.assertEqual(expected_total(iterations), expected)

    def test_expected_total_rejects_invalid_values(self):
        for value in (-1, True, 2.5, "4"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    expected_total(value)

    def test_execution_evidence_reports_counts_budgets_and_equivalence(self):
        program = parse_program(build_source(10))
        bytecode = compile_program(program)

        evidence = collect_execution_evidence(
            program,
            bytecode,
            expected=expected_total(10),
            tree_max_steps=10000,
            vm_max_steps=20000,
        )

        self.assertGreater(evidence["treewalk_steps"], 0)
        self.assertGreater(evidence["vm_instructions"], 0)
        self.assertEqual(evidence["treewalk_budget"], 10000)
        self.assertEqual(evidence["vm_budget"], 20000)
        self.assertTrue(evidence["result_equivalent"])
        self.assertEqual(
            evidence["budget_exhausted"],
            {"treewalk": False, "vm": False},
        )

    def test_execution_evidence_supports_zero_iteration_workload(self):
        program = parse_program(build_source(0))
        bytecode = compile_program(program)

        evidence = collect_execution_evidence(
            program,
            bytecode,
            expected=0,
            tree_max_steps=100,
            vm_max_steps=100,
        )

        self.assertGreater(evidence["treewalk_steps"], 0)
        self.assertGreater(evidence["vm_instructions"], 0)
        self.assertTrue(evidence["result_equivalent"])

    def test_benchmark_embeds_execution_evidence(self):
        report = run_benchmark(
            iterations=8,
            warmups=0,
            repeats=1,
            tree_max_steps=1000,
            vm_max_steps=1000,
        )

        evidence = report["execution_evidence"]
        self.assertEqual(evidence["treewalk_budget"], 1000)
        self.assertEqual(evidence["vm_budget"], 1000)
        self.assertTrue(evidence["result_equivalent"])
        self.assertFalse(any(evidence["budget_exhausted"].values()))

    def test_treewalk_budget_exhaustion_is_reported_as_failure(self):
        with self.assertRaises(ExecutionLimitError):
            run_benchmark(
                iterations=10,
                warmups=0,
                repeats=1,
                tree_max_steps=1,
                vm_max_steps=1000,
            )

    def test_vm_budget_exhaustion_is_reported_as_failure(self):
        with self.assertRaises(ExecutionLimitError):
            run_benchmark(
                iterations=10,
                warmups=0,
                repeats=1,
                tree_max_steps=1000,
                vm_max_steps=1,
            )

    def test_execution_evidence_rejects_mismatched_expected_result(self):
        program = parse_program(build_source(3))
        bytecode = compile_program(program)

        with self.assertRaisesRegex(RuntimeError, "execution evidence mismatch"):
            collect_execution_evidence(
                program,
                bytecode,
                expected=999,
                tree_max_steps=1000,
                vm_max_steps=1000,
            )

    def test_report_is_json_serializable_and_contains_environment_metadata(self):
        report = run_benchmark(
            iterations=2,
            warmups=0,
            repeats=1,
            tree_max_steps=1000,
            vm_max_steps=1000,
        )

        encoded = json.dumps(report, sort_keys=True)
        decoded = json.loads(encoded)
        self.assertEqual(decoded["benchmark"], "bytecode-vs-treewalk-v2")
        self.assertIn("python", decoded["environment"])
        self.assertIn("source_sha256", decoded["workload"])

    def test_measure_reports_consistent_sample_statistics(self):
        report = measure(lambda: 7, expected=7, warmups=2, repeats=3)

        self.assertEqual(len(report["samples_ns"]), 3)
        self.assertEqual(report["min_ns"], min(report["samples_ns"]))
        self.assertEqual(report["max_ns"], max(report["samples_ns"]))
        self.assertGreaterEqual(report["stdev_ns"], 0)
        self.assertGreaterEqual(report["median_ns"], report["min_ns"])
        self.assertLessEqual(report["median_ns"], report["max_ns"])

    def test_measure_rejects_invalid_warmups_and_repeats(self):
        for warmups, repeats in ((-1, 1), (True, 1), (0, 0), (0, True)):
            with self.subTest(warmups=warmups, repeats=repeats):
                with self.assertRaises(ValueError):
                    measure(lambda: 1, expected=1, warmups=warmups, repeats=repeats)

    def test_cli_emits_parseable_json(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = main([
                "--iterations", "3",
                "--warmups", "0",
                "--repeats", "1",
                "--tree-max-steps", "1000",
                "--vm-max-steps", "1000",
            ])

        self.assertEqual(exit_code, 0)
        report = json.loads(output.getvalue())
        self.assertEqual(report["workload"]["iterations"], 3)
        self.assertTrue(report["execution_evidence"]["result_equivalent"])


if __name__ == "__main__":
    unittest.main()
