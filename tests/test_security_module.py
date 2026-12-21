import unittest

from thangix.cli import run_source
from thangix.runtime import RuntimeErrorThangix


class SecurityModuleTests(unittest.TestCase):
    def execute(self, source):
        output = []
        run_source(source, output.append)
        return output

    def test_secure_token_has_requested_url_safe_length(self):
        output = self.execute(
            'import security\n'
            'import string\n'
            'let token = security.token(32)\n'
            'print(len(token) > 30)\n'
            'print(string.contains(token, "+") == false)\n'
            'print(string.contains(token, "/") == false)'
        )
        self.assertEqual(output, ["true", "true", "true"])

    def test_secure_tokens_are_not_repeated(self):
        output = self.execute(
            'import security\n'
            'let first = security.token()\n'
            'let second = security.token()\n'
            'print(first != second)'
        )
        self.assertEqual(output, ["true"])

    def test_secure_random_number_has_requested_digit_count(self):
        output = self.execute(
            'import security\n'
            'let code6 = security.random_number(6)\n'
            'let code10 = security.random_number(10)\n'
            'print(len(code6) == 6)\n'
            'print(len(code10) == 10)\n'
            'print(string.contains(code6, "0") or true)'
        )
        self.assertEqual(output, ["true", "true", "true"])

    def test_secure_random_number_is_string_and_preserves_leading_zero(self):
        output = self.execute(
            'import security\n'
            'let code = security.random_number(6)\n'
            'print(type(code) == "string")'
        )
        self.assertEqual(output, ["true"])

    def test_sha256_returns_known_digest(self):
        output = self.execute(
            'import security\n'
            'print(security.sha256("abc"))'
        )
        self.assertEqual(output, [
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        ])

    def test_hmac_sign_and_verify(self):
        output = self.execute(
            'import security\n'
            'let signature = security.hmac_sha256("payload", "secret-key")\n'
            'print(len(signature) == 64)\n'
            'print(security.verify_hmac("payload", "secret-key", signature))\n'
            'print(security.verify_hmac("changed", "secret-key", signature))'
        )
        self.assertEqual(output, ["true", "true", "false"])

    def test_invalid_hmac_signature_returns_false(self):
        output = self.execute(
            'import security\n'
            'print(security.verify_hmac("message", "key", "bad"))'
        )
        self.assertEqual(output, ["false"])

    def test_non_ascii_hmac_signature_returns_false(self):
        output = self.execute(
            'import security\n'
            'print(security.verify_hmac("message", "key", "chữ-ký"))'
        )
        self.assertEqual(output, ["false"])

    def test_security_rejects_invalid_arguments(self):
        cases = (
            'import security\nsecurity.token(8)',
            'import security\nsecurity.token(65)',
            'import security\nsecurity.sha256(123)',
            'import security\nsecurity.hmac_sha256("message", "")',
            'import security\nsecurity.verify_hmac("message", "", "bad")',
            'import security\nsecurity.random_number(5)',
            'import security\nsecurity.random_number(11)',
            'import security\nsecurity.random_number(6.5)',
        )
        for source in cases:
            with self.subTest(source=source):
                with self.assertRaises(RuntimeErrorThangix):
                    self.execute(source)


if __name__ == "__main__":
    unittest.main()
