import unittest

from thangix.cli import run_source


class DoWhileSyntaxTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_do_while_executes_body_once_when_condition_is_false(self):
        self.assertEqual(
            self.execute('let count = 0\ndo { count = count + 1 } while false\nprint(count)'),
            ["1"],
        )

    def test_do_while_repeats_until_condition_becomes_false(self):
        self.assertEqual(
            self.execute(
                'let count = 0\n'
                'do {\n'
                '    count = count + 1\n'
                '    print(count)\n'
                '} while count < 3'
            ),
            ["1", "2", "3"],
        )

    def test_continue_evaluates_condition_after_current_iteration(self):
        self.assertEqual(
            self.execute(
                'let count = 0\n'
                'do {\n'
                '    count = count + 1\n'
                '    if count < 3 { continue }\n'
                '    print(count)\n'
                '} while count < 3'
            ),
            ["3"],
        )

    def test_break_exits_do_while(self):
        self.assertEqual(
            self.execute(
                'let count = 0\n'
                'do {\n'
                '    count = count + 1\n'
                '    if count == 2 { break }\n'
                '} while true\n'
                'print(count)'
            ),
            ["2"],
        )

    def test_nested_do_while_break_only_exits_inner_loop(self):
        self.assertEqual(
            self.execute(
                'let outer = 0\n'
                'let inner = 0\n'
                'do {\n'
                '    outer = outer + 1\n'
                '    do {\n'
                '        inner = inner + 1\n'
                '        break\n'
                '    } while true\n'
                '} while outer < 2\n'
                'print(outer, inner)'
            ),
            ["2 2"],
        )


if __name__ == "__main__":
    unittest.main()
