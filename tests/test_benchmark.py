import unittest

from benchmarks.runner import DEFAULT_WORKLOADS, run_benchmarks


class BenchmarkRunnerTests(unittest.TestCase):
    def test_default_workloads_cover_core_runtime_paths(self):
        names = {workload.name for workload in DEFAULT_WORKLOADS}
        self.assertTrue({"arithmetic", "function_calls", "array_iteration"} <= names)

    def test_runner_returns_reproducible_metadata_and_measurements(self):
        result = run_benchmarks(warmup=0, repeats=2, scale=1)
        self.assertEqual(result["schema_version"], 1)
        self.assertIn("python", result["environment"])
        self.assertIn("platform", result["environment"])
        self.assertEqual(len(result["benchmarks"]), len(DEFAULT_WORKLOADS))
        for benchmark in result["benchmarks"]:
            self.assertGreater(benchmark["median_ms"], 0)
            self.assertGreaterEqual(benchmark["min_ms"], 0)
            self.assertEqual(benchmark["samples"], 2)
            self.assertGreater(benchmark["interpreter_steps"], 0)

    def test_runner_rejects_invalid_measurement_counts(self):
        for kwargs in (
            {"warmup": -1, "repeats": 2},
            {"warmup": 0, "repeats": 0},
            {"warmup": True, "repeats": 2},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    run_benchmarks(**kwargs)


if __name__ == "__main__":
    unittest.main()
