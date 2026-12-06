import unittest
from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix

class ThangixTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_operator_precedence(self):
        self.assertEqual(self.execute("print(2 + 3 * 4)"), ["14"])

    def test_variables_and_assignment(self):
        self.assertEqual(self.execute("let x = 4\nx = x + 3\nprint(x)"), ["7"])

    def test_if_else(self):
        self.assertEqual(self.execute('if 2 > 1 { print("yes") } else { print("no") }'), ["yes"])

    def test_while(self):
        self.assertEqual(self.execute("let i = 1\nwhile i <= 3 { print(i)\ni = i + 1 }"), ["1", "2", "3"])

    def test_literals(self):
        self.assertEqual(self.execute("print(true)\nprint(false)\nprint(null)"), ["true", "false", "null"])

    def test_undefined_variable(self):
        with self.assertRaises(RuntimeErrorThangix):
            self.execute("print(missing)")

if __name__ == "__main__":
    unittest.main()
