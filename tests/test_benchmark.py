import unittest

from benchmarks.runner import DEFAULT_WORKLOADS, _parse, run_benchmarks
from thangix.runtime import Interpreter


class BenchmarkRunnerTests(unittest.TestCase):
    def test_default_workloads_cover_core_runtime_paths(self):
        names = {workload.name for workload in DEFAULT_WORKLOADS}
        self.assertTrue({
            "arithmetic",
            "function_calls",
            "array_iteration",
            "array_index_iteration",
            "array_nested_index_iteration",
            "array_loop_control",
            "array_1d_read",
            "array_1d_control",
            "array_2d_read",
            "array_2d_control",
            "array_1d_update",
        } <= names)

    def test_array_diagnostic_workloads_preserve_expected_results(self):
        expected = {
            "array_iteration": "5500",
            "array_index_iteration": "5500",
            "array_nested_index_iteration": "5500",
            "array_loop_control": "100",
            "array_1d_read": "5500",
            "array_1d_control": "4500",
            "array_2d_read": "5500",
            "array_2d_control": "2000",
            "array_1d_update": "100",
        }
        for workload in DEFAULT_WORKLOADS:
            if workload.name not in expected:
                continue
            with self.subTest(workload=workload.name):
                output = []
                interpreter = Interpreter(output=output.append)
                interpreter.run(_parse(workload.source(1)))
                self.assertEqual(output, [expected[workload.name]])

    def test_runner_returns_reproducible_metadata_and_measurements(self):
        result = run_benchmarks(warmup=0, repeats=2, scale=1)
        self.assertEqual(result["schema_version"], 1)
        self.assertIn("python", result["environment"])
        self.assertIn("platform", result["environment"])
        self.assertFalse(result["configuration"]["profile"])
        self.assertEqual(len(result["benchmarks"]), len(DEFAULT_WORKLOADS))
        for benchmark in result["benchmarks"]:
            self.assertGreater(benchmark["median_ms"], 0)
            self.assertGreaterEqual(benchmark["min_ms"], 0)
            self.assertEqual(benchmark["samples"], 2)
            self.assertGreater(benchmark["interpreter_steps"], 0)
            self.assertGreater(benchmark["execute_ms_per_1000_steps"], 0)
            self.assertNotIn("profile", benchmark)

    def test_profile_reports_each_phase_separately(self):
        result = run_benchmarks(warmup=0, repeats=1, scale=1, profile=True)
        for benchmark in result["benchmarks"]:
            profile = benchmark["profile"]
            self.assertEqual(set(profile) - {"note"}, {"parse", "execute", "end_to_end"})
            for phase in ("parse", "execute", "end_to_end"):
                self.assertTrue(profile[phase])
                self.assertIn("function", profile[phase][0])
                self.assertIn("cumulative_time_ms", profile[phase][0])
            self.assertIn("separate", profile["note"])

    def test_runner_rejects_invalid_measurement_counts(self):
        for kwargs in (
            {"warmup": -1, "repeats": 2},
            {"warmup": 0, "repeats": 0},
            {"warmup": True, "repeats": 2},
            {"profile": 1},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    run_benchmarks(**kwargs)


if __name__ == "__main__":
    unittest.main()
