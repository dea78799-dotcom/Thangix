import unittest

from thangix.cli import run_source


class ConditionalSyntaxTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_elif_selects_first_matching_branch(self):
        source = """
let score = 75
if score >= 90 {
    print("A")
} elif score >= 70 {
    print("B")
} elif score >= 50 {
    print("C")
} else {
    print("F")
}
"""
        self.assertEqual(self.execute(source), ["B"])

    def test_elif_skips_non_matching_branches(self):
        source = """
let value = 3
if value == 1 {
    print("one")
} elif value == 2 {
    print("two")
} else if value == 3 {
    print("three")
} else {
    print("other")
}
"""
        self.assertEqual(self.execute(source), ["three"])

    def test_elif_allows_nested_conditionals(self):
        source = """
let value = 8
if value < 0 {
    print("negative")
} elif value > 0 {
    if value > 5 {
        print("positive-large")
    } else {
        print("positive-small")
    }
} else {
    print("zero")
}
"""
        self.assertEqual(self.execute(source), ["positive-large"])

    def test_elif_without_matching_branch_runs_else(self):
        source = """
let value = 0
if value < 0 {
    print("negative")
} elif value > 0 {
    print("positive")
} else {
    print("zero")
}
"""
        self.assertEqual(self.execute(source), ["zero"])


if __name__ == "__main__":
    unittest.main()
