import unittest

from benchmarks.benchmark_vm import (
    build_source,
    expected_total,
    parse_program,
    compile_program,
    run_interpreter,
    run_vm,
    run_python,
    run_benchmark,
    measure,
)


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
        self.assertIn("\n", source)
        self.assertNotIn("\\n", source)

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


if __name__ == "__main__":
    unittest.main()
