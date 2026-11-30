import subprocess
import io
import stat
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.release_files import auto_data_file, data_refresh_source_allowed, file_delta, manifest_bytes, public_files, release_manifest, requires_website_approval, selected_manifest, verify_remote_files


ROOT = Path(__file__).resolve().parents[1]


class ReleaseFilesTests(unittest.TestCase):
    def test_public_allowlist_excludes_source_and_unapproved_maintenance(self):
        dev = public_files(ROOT, include_maintenance=True)
        prod = public_files(ROOT, include_maintenance=False)
        self.assertIn(Path("index.html"), dev)
        self.assertIn(Path("forms-config.json"), prod)
        self.assertTrue(any(path.parts[0] == "wartung" for path in dev))
        self.assertFalse(any(path.parts[0] == "wartung" for path in prod))
        self.assertFalse(any(path.parts[0] == "workers" for path in dev))
        self.assertFalse(any(path.parts[0] == "scripts" for path in dev))

    def test_manifest_is_stable_and_records_file_content(self):
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        files = [Path("index.html"), Path("forms-config.json")]
        first = release_manifest(ROOT, files, sha)
        self.assertEqual(manifest_bytes(first), manifest_bytes(release_manifest(ROOT, files, sha)))
        self.assertEqual(first["files"]["index.html"]["bytes"], (ROOT / "index.html").stat().st_size)

    def test_remote_verification_detects_corrupted_content_of_same_size(self):
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        manifest = release_manifest(ROOT, [Path("forms-config.json")], sha)
        original = (ROOT / "forms-config.json").read_bytes()

        class Remote:
            def lstat(self, name):
                return type("Info", (), {"st_mode": stat.S_IFREG, "st_size": len(original)})()

            def open(self, name, mode):
                return io.BytesIO(b"X" + original[1:])

        with self.assertRaisesRegex(RuntimeError, "checksum differs"):
            verify_remote_files(Remote(), manifest)

    def test_delta_selects_only_changed_and_removed_files(self):
        previous = {"files": {"a.css": {"sha256": "old"}, "b.js": {"sha256": "same"}, "gone.html": {"sha256": "old"}}}
        current = {"files": {"a.css": {"sha256": "new"}, "b.js": {"sha256": "same"}, "new.webp": {"sha256": "new"}}}
        self.assertEqual(file_delta(previous, current), (["a.css", "new.webp"], ["gone.html"]))
        self.assertEqual(set(selected_manifest(current, ["a.css"])["files"]), {"a.css"})

    def test_automatic_promotion_rejects_layout_and_form_changes(self):
        for name in ("inventory.json", "google-reviews.json", "sitemap.xml", "angebote/c3-123/index.html"):
            self.assertTrue(auto_data_file(name))
        for name in ("forms.js", "index.html", "header.html", "assets/logo-header.png", "angebote.html"):
            self.assertFalse(auto_data_file(name))
            self.assertTrue(requires_website_approval(name))
        for name in ("inventory.json", "google-reviews.json", "sitemap.xml", "angebote/c3-123/index.html",
                     "workers/forms/src/index.js", "tests/forms-worker.test.mjs", "scripts/send-live-test-mails.mjs"):
            self.assertFalse(requires_website_approval(name))
        for name in ("scripts/deploy_prod_preview.py", "scripts/release_files.py", ".github/workflows/deploy-prod-preview.yml"):
            self.assertTrue(requires_website_approval(name))

    def test_auto_refresh_ignores_unrelated_code_but_blocks_release_code(self):
        with patch("scripts.release_files.subprocess.check_output", return_value="inventory.json\nworkers/forms/src/index.js\nscripts/send-live-test-mails.mjs\n"):
            self.assertTrue(data_refresh_source_allowed("old", "new"))
        with patch("scripts.release_files.subprocess.check_output", return_value="inventory.json\nscripts/deploy_prod_preview.py\n"):
            self.assertFalse(data_refresh_source_allowed("old", "new"))


if __name__ == "__main__":
    unittest.main()
