"""Regression tests: python3 -B -m unittest discover -s scripts/tests -v."""

from __future__ import annotations

import contextlib
import copy
import importlib.util
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "scripts"))
import generate_legacy_redirects as generator

spec = importlib.util.spec_from_file_location(
    "validate_site", ROOT / ".agents/skills/manage-landscapecalc-growth/scripts/validate_site.py"
)
validator = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validator)


class ManifestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manifest = json.loads(generator.MANIFEST_PATH.read_text(encoding="utf-8"))

    def test_approved_inventory(self) -> None:
        redirects = generator.validate_manifest(self.manifest)
        self.assertEqual(len(redirects), 45)
        self.assertEqual(len({item["source"] for item in redirects}), 45)
        self.assertEqual(len({item["target"] for item in redirects}), 5)
        self.assertFalse(any("cubic-metre-weight" in item["source"] for item in redirects))

    def test_rejects_missing_or_duplicate_routes(self) -> None:
        missing = copy.deepcopy(self.manifest)
        missing["redirects"].pop()
        duplicate = copy.deepcopy(self.manifest)
        duplicate["redirects"][1] = duplicate["redirects"][0].copy()
        for invalid in (missing, duplicate):
            with self.subTest(manifest=invalid), self.assertRaises(ValueError):
                generator.validate_manifest(invalid)

    def test_rejects_unsafe_sources(self) -> None:
        for source in (
            "/gravel-calculator/../../privacy/",
            "/gravel-calculator/cubic-metre-weight/",
            "/gravel-calculator/",
            "https://example.com/old/",
            "/gravel-calculator/driveway/?depth=200",
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                invalid = copy.deepcopy(self.manifest)
                invalid["redirects"][0]["source"] = source
                generator.validate_manifest(invalid)

    def test_rejects_wrong_material_external_targets_and_presets(self) -> None:
        for target in (
            "/mulch-calculator/", "https://example.com/", "//example.com/",
            "/gravel-calculator/?depth=200", "/gravel-calculator/driveway/",
            "/gravel-calculator/#calculator",
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                invalid = copy.deepcopy(self.manifest)
                invalid["redirects"][0]["target"] = target
                generator.validate_manifest(invalid)

    def test_redirect_template_has_no_scripts_presets_noindex_or_extra_links(self) -> None:
        for target in {item["target"] for item in generator.load_redirects()}:
            with self.subTest(target=target):
                source = generator.render_redirect(target)
                parser = validator.PageParser()
                parser.feed(source)
                errors = []
                validator.validate_redirect("example/index.html", source, parser, target, errors)
                self.assertEqual(errors, [])
                self.assertIn("enter or check your own measurements", source)


class SiteRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="landscape-redirect-test-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "site"
        shutil.copytree(ROOT, self.root, ignore=shutil.ignore_patterns(".git", ".agents", "__pycache__"))

    def validate(self) -> tuple[int, str]:
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            result = validator.main(self.root)
        return result, output.getvalue()

    def test_complete_current_site_passes(self) -> None:
        result, output = self.validate()
        self.assertEqual(result, 0, output)
        self.assertIn("13 maintained pages + 45 exact static redirects", output)

    def test_rejects_redirect_content_and_metadata_regressions(self) -> None:
        path = self.root / "gravel-calculator/driveway/index.html"
        original = path.read_text(encoding="utf-8")
        mutations = {
            "restored article": original.replace("</body>", "<p>Old project advice</p></body>"),
            "noindex": original.replace("</head>", '<meta name="robots" content="noindex"></head>'),
            "analytics": original.replace("</body>", '<script src="/js/calculator.js"></script></body>'),
            "ads": original.replace("</body>", f"<!-- {validator.ADSENSE_ID} --></body>"),
            "canonical": original.replace(generator.DOMAIN + "/gravel-calculator/", generator.DOMAIN + "/soil-calculator/"),
            "delayed refresh": original.replace("0; url=", "5; url="),
            "missing fallback": original.replace('<a href="/gravel-calculator/">', "<a>"),
            "query preset": original.replace('url=/gravel-calculator/"', 'url=/gravel-calculator/?depth=200"'),
        }
        for name, source in mutations.items():
            with self.subTest(regression=name):
                path.write_text(source, encoding="utf-8")
                result, output = self.validate()
                self.assertEqual(result, 1, output)
                self.assertIn("generated redirect differs", output)
        path.write_text(original, encoding="utf-8")

    def test_rejects_missing_and_undeclared_html(self) -> None:
        (self.root / "gravel-calculator/driveway/index.html").unlink()
        (self.root / "surprise.html").write_text("<html><body>Unknown page</body></html>", encoding="utf-8")
        result, output = self.validate()
        self.assertEqual(result, 1, output)
        self.assertIn("missing declared page: gravel-calculator/driveway/index.html", output)
        self.assertIn("undeclared HTML page: surprise.html", output)

    def test_rejects_retired_route_in_sitemap(self) -> None:
        path = self.root / "sitemap.xml"
        source = path.read_text(encoding="utf-8")
        path.write_text(source.replace("</urlset>", "<url><loc>https://landscapecalc.com.au/gravel-calculator/driveway/</loc></url></urlset>"), encoding="utf-8")
        result, output = self.validate()
        self.assertEqual(result, 1, output)
        self.assertIn("URL has no matching indexable page canonical", output)

    def test_rejects_maintained_link_to_retired_route(self) -> None:
        path = self.root / "gravel-calculator/index.html"
        source = path.read_text(encoding="utf-8")
        path.write_text(source.replace("</body>", '<a href="/gravel-calculator/driveway/">Old guide</a></body>'), encoding="utf-8")
        result, output = self.validate()
        self.assertEqual(result, 1, output)
        self.assertIn("link must point directly to a maintained page", output)


if __name__ == "__main__":
    unittest.main()
