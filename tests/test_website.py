from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
WEBSITE = ROOT / "website"


class WebsiteFoundationTests(unittest.TestCase):
    def test_static_entry_and_assets_exist(self):
        html = (WEBSITE / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="main"', html)
        self.assertIn('href="/assets/site.css"', html)
        self.assertIn('src="/assets/site.js"', html)
        self.assertTrue((WEBSITE / "assets" / "site.css").is_file())
        self.assertTrue((WEBSITE / "assets" / "site.js").is_file())

    def test_cloudflare_spa_fallback_is_present(self):
        redirects = (WEBSITE / "_redirects").read_text(encoding="utf-8").strip()
        self.assertEqual(redirects, "/* /index.html 200")

    def test_documented_routes_have_renderers(self):
        script = (WEBSITE / "assets" / "site.js").read_text(encoding="utf-8")
        routes = (
            '"/docs"', '"/tutorials"', '"/playground"', '"/models"',
            '"/use-cases"', '"/api"', '"/libraries"', '"/examples"',
            '"/releases"', '"/community"', '"/about"',
        )
        for route in routes:
            with self.subTest(route=route):
                self.assertIn(route, script)

    def test_playground_does_not_claim_to_execute_code_yet(self):
        script = (WEBSITE / "assets" / "site.js").read_text(encoding="utf-8")
        self.assertIn("chưa thực thi code", script)
        self.assertIn("disabled", script)
        self.assertIn("Không có kết quả giả lập", script)

    def test_website_documents_current_compiler_version_cautiously(self):
        script = (WEBSITE / "assets" / "site.js").read_text(encoding="utf-8")
        self.assertIn("Thangix v1.3.0", script)
        self.assertIn("LANGUAGE_SPECIFICATION.md", script)
        self.assertIn("v0.10.0", script)


if __name__ == "__main__":
    unittest.main()
