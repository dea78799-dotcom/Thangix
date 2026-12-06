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

    def test_function_and_return(self):
        source = 'fn add(a, b) { return a + b }\nprint(add(7, 5))'
        self.assertEqual(self.execute(source), ["12"])

    def test_recursive_function(self):
        source = 'fn factorial(n) { if n <= 1 { return 1 } return n * factorial(n - 1) }\nprint(factorial(5))'
        self.assertEqual(self.execute(source), ["120"])

    def test_function_without_return(self):
        self.assertEqual(self.execute('fn announce() { print("ready") }\nannounce()'), ["ready"])

    def test_function_arity_error(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "expects 2 argument"):
            self.execute("fn add(a, b) { return a + b }\nadd(1)")

    def test_block_scope(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "Undefined variable 'inside'"):
            self.execute("if true { let inside = 9 }\nprint(inside)")

    def test_outer_variable_assignment(self):
        self.assertEqual(self.execute("let total = 1\nif true { total = total + 4 }\nprint(total)"), ["5"])

    def test_return_outside_function(self):
        with self.assertRaisesRegex(RuntimeErrorThangix, "only be used inside a function"):
            self.execute("return 5")

    def test_function_closure(self):
        source = "let offset = 8\nfn addOffset(value) { return value + offset }\nprint(addOffset(4))"
        self.assertEqual(self.execute(source), ["12"])

    def test_bare_return(self):
        self.assertEqual(self.execute("fn stop() { return }\nprint(stop())"), ["null"])

if __name__ == "__main__":
    unittest.main()
