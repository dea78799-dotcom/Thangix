import unittest

from thangix.cli import run_source


class ElifSyntaxTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_elif_selects_first_matching_branch(self):
        self.assertEqual(
            self.execute(
                "let score = 75\n"
                "if score >= 90 {\n"
                "    print(\"A\")\n"
                "} elif score >= 70 {\n"
                "    print(\"B\")\n"
                "} elif score >= 50 {\n"
                "    print(\"C\")\n"
                "} else {\n"
                "    print(\"F\")\n"
                "}\n"
            ),
            ["B"],
        )

    def test_elif_falls_through_to_else(self):
        self.assertEqual(
            self.execute(
                "let value = 1\n"
                "if value == 2 { print(\"two\") }\n"
                "elif value == 3 { print(\"three\") }\n"
                "else { print(\"other\") }\n"
            ),
            ["other"],
        )

    def test_elif_without_else_is_valid(self):
        self.assertEqual(
            self.execute(
                "if false { print(\"first\") }\n"
                "elif true { print(\"second\") }\n"
            ),
            ["second"],
        )

    def test_nested_if_inside_elif(self):
        self.assertEqual(
            self.execute(
                "if false { print(\"outer\") }\n"
                "elif true {\n"
                "    if true { print(\"nested\") }\n"
                "}\n"
            ),
            ["nested"],
        )


if __name__ == "__main__":
    unittest.main()
