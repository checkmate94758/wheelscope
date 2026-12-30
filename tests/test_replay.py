"""Exercise the replay script without a network connection or third-party wheels."""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from unittest.mock import patch

from wheelscope.demo import make_demo

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("replay", ROOT / "scripts" / "replay.py")
assert SPEC and SPEC.loader
replay = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(replay)


class ReplayTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory(prefix="replay sample ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder = self.root / "synthetic"
        self.folder.mkdir()
        self.paths = sorted(make_demo(self.folder))
        base = "https://files.pythonhosted.org/packages/01/23/" + "a" * 60 + "/"
        self.case: dict[str, Any] = {
            "project": "atlas-demo",
            "version": "1.4.0",
            "wheels": [
                {
                    "url": base + path.name,
                    "size": path.stat().st_size,
                    "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                }
                for path in self.paths
            ],
            "groups": [
                {
                    "kind": "stub",
                    "missing_from": [3],
                    "items": ["atlas/cli.pyi", "atlas/map.pyi"],
                },
                {
                    "kind": "entry-point",
                    "missing_from": [3],
                    "items": ["console_scripts / atlas = atlas.cli:main"],
                },
            ],
        }
        network = patch.object(replay, "HTTPSConnection")
        self.connect = network.start()
        self.addCleanup(network.stop)
        self.response = (
            self.connect.return_value.getresponse.return_value.__enter__.return_value
        )
        self.response.status = 200

    def invoke(self, *args: str, error: str | None = None) -> str:
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"synthetic": self.case, "other": {}}), encoding="utf-8")
        argv = [str(self.root), "--case", "synthetic", *args]
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(replay, "MANIFEST", manifest),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            if error is None:
                replay.main(argv)
            else:
                with self.assertRaises(SystemExit) as exc:
                    replay.main(argv)
                self.assertEqual(exc.exception.code, 2)
                self.assertIn(error, err.getvalue())
                self.assertNotIn(str(self.root), err.getvalue())
                self.assertNotIn("PASS", out.getvalue())
        return out.getvalue()

    def test_invalid_arguments_do_not_echo_input_values(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
            replay.main([str(self.root), "--case", "local-only-value"])
        self.assertEqual(raised.exception.code, 2)
        self.assertNotIn("local-only-value", err.getvalue())
        self.assertNotIn(str(self.root), err.getvalue())

    def test_manifest_pins_distinct_wheels_and_known_targets(self) -> None:
        catalog = json.loads(replay.MANIFEST.read_text(encoding="utf-8"))
        for key, case in catalog.items():
            with self.subTest(key=key):
                names = [replay._filename(w) for w in case["wheels"]]
                self.assertEqual(names, sorted(set(names)))
                self.assertGreaterEqual(len(names), 2)
                ids = set(range(1, len(names) + 1))
                for group in case["groups"]:
                    self.assertTrue(set(group["missing_from"]) < ids)
                    self.assertTrue(group["missing_from"])
                    self.assertTrue(group["items"])

    def test_real_cli_requires_exact_items_and_missing_wheels(self) -> None:
        self.assertIn("3 differences as expected", self.invoke())
        group = self.case["groups"][0]
        group["missing_from"] = [2]
        self.invoke(error="unexpected findings")
        group["missing_from"] = [3]
        group["items"][0] = "atlas/wrong.pyi"
        self.invoke(error="unexpected findings")
        self.connect.assert_not_called()

    def test_missing_is_offline_by_default_and_fetch_is_opt_in(self) -> None:
        path = self.paths[0]
        original = path.read_bytes()
        path.unlink()
        self.invoke(error="--download")
        self.invoke("--download", "--app", "absent.pyz", error="--app must name")
        self.connect.assert_not_called()
        self.response.read.return_value = original
        self.assertIn("PASS", self.invoke("--download"))
        self.assertEqual(path.read_bytes(), original)
        self.response.read.assert_called_once_with(len(original) + 1)
        self.assertIn("PASS", self.invoke("--download"))
        self.connect.assert_called_once_with("files.pythonhosted.org", timeout=30)

    def test_existing_mismatch_is_preserved_before_any_download(self) -> None:
        self.paths[0].unlink()
        path = self.paths[1]
        data = b"x" * path.stat().st_size
        path.write_bytes(data)
        self.invoke("--download", error="SHA-256 mismatch")
        self.connect.assert_not_called()
        self.assertEqual(path.read_bytes(), data)

    def test_reject_unpinned_files_and_untrusted_urls(self) -> None:
        extra = self.folder / "different.whl"
        extra.touch()
        self.invoke("--download", error="unexpected wheels")
        extra.unlink()
        wheel = self.case["wheels"][0]
        wheel["url"] = wheel["url"].replace(".org/", ".org.example/")
        self.invoke("--download", error="invalid PyPI URL")
        self.connect.assert_not_called()

    def test_bad_download_and_redirect_do_not_create_files(self) -> None:
        path = self.paths[0]
        path.unlink()
        self.response.status = 302
        self.invoke("--download", error="HTTP 302")
        self.response.read.assert_not_called()
        self.response.status = 200
        self.response.read.return_value = b"truncated"
        self.invoke("--download", error="SHA-256 mismatch")
        self.response.read.side_effect = TimeoutError
        self.invoke("--download", error="download failed")
        self.assertFalse(path.exists())

    def test_a_file_created_during_download_is_not_overwritten(self) -> None:
        path = self.paths[0]
        original = path.read_bytes()
        path.unlink()

        def incoming(_: int) -> bytes:
            path.write_bytes(b"other data")
            return original

        self.response.read.side_effect = incoming
        self.invoke("--download", error="FileExistsError")
        self.assertEqual(path.read_bytes(), b"other data")
