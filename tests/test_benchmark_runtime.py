import unittest

from benchmarks.benchmark_runtime import (
    build_source,
    expected_total,
    parse_program,
    run_interpreter,
    run_python,
    measure,
)


class RuntimeBenchmarkTests(unittest.TestCase):
    def test_interpreter_and_python_baseline_produce_identical_result(self):
        iterations = 25
        program = parse_program(build_source(iterations))

        self.assertEqual(run_interpreter(program, max_steps=10000), expected_total(iterations))
        self.assertEqual(run_python(iterations), expected_total(iterations))

    def test_source_builder_rejects_invalid_iteration_counts(self):
        for value in (-1, True, 1.5, "10"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    build_source(value)

    def test_expected_total_handles_zero_iterations(self):
        self.assertEqual(expected_total(0), 0)

    def test_measure_records_samples_without_result_assertion_for_parser_work(self):
        result = measure(lambda: object(), expected=None, warmups=0, repeats=2)

        self.assertEqual(len(result["samples_ns"]), 2)
        self.assertGreaterEqual(result["median_ns"], 0)


if __name__ == "__main__":
    unittest.main()
