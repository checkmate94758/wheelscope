"""Release checks that need neither a package index nor a cached dependency wheel."""

from __future__ import annotations

import runpy
import shutil
import subprocess
import sys
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from packaging.requirements import Requirement
from packaging.version import Version

from wheelscope import __version__

if sys.version_info >= (3, 11):
    import tomllib
else:
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
BUILDER = ROOT / "scripts" / "build_zipapp.py"
PIN = ROOT / "scripts" / "bundle-requirements.txt"


class BundleTests(unittest.TestCase):
    def setUp(self) -> None:
        staging = TemporaryDirectory(prefix="private-staging-")
        self.addCleanup(staging.cleanup)
        self.root = Path(staging.name)
        self.dependency = self.root / "untrusted input.whl"
        self.dependency.write_bytes(b"not a ZIP archive")
        self.output = self.root / "wheelscope.pyz"

    def reject(self, hint: str, *, builder: Path = BUILDER) -> None:
        result = subprocess.run(
            [sys.executable, "-I", "-S", builder, self.output, "--dependency", self.dependency],
            cwd=self.root,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertRegex(result.stderr, hint)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("private-staging-", result.stdout + result.stderr)
        self.assertNotIn(self.dependency.name, result.stdout + result.stderr)

    def checkout(self) -> Path:
        """Stage the builder and the module names without touching the checkout."""
        builder = self.root / "scripts" / BUILDER.name
        builder.parent.mkdir()
        shutil.copyfile(BUILDER, builder)
        shutil.copyfile(PIN, builder.parent / PIN.name)
        package = self.root / "src" / "wheelscope"
        package.mkdir(parents=True)
        for module in (ROOT / "src" / "wheelscope").glob("*.py"):
            (package / module.name).write_bytes(b"# example\r\n")
        (self.root / "LICENSE").write_bytes(b"Test license\r\n")
        return builder

    def test_unverified_input_is_rejected_before_opening_an_archive(self) -> None:
        self.reject("digest")
        self.assertFalse(self.output.exists())

    def test_missing_and_oversize_inputs_are_reported_without_local_paths(self) -> None:
        self.dependency.unlink()
        self.reject("regular file")
        with self.dependency.open("wb") as stream:
            stream.truncate(8 * 1024 * 1024 + 1)
        self.reject("limit")
        self.assertFalse(self.output.exists())

    def test_existing_output_is_preserved(self) -> None:
        self.output.write_bytes(b"previous build")
        self.reject("already exists")
        self.assertEqual(self.output.read_bytes(), b"previous build")

    def test_extra_python_source_is_never_silently_shipped(self) -> None:
        builder = self.checkout()
        local = self.root / "src" / "wheelscope" / ".private-staging-notes.py"
        local.write_bytes(b"# local notes")
        self.reject("manifest", builder=builder)
        self.assertFalse(self.output.exists())

    def test_project_license_and_modules_use_consistent_newlines(self) -> None:
        builder = self.checkout()
        files = runpy.run_path(str(builder))["_project_files"]()
        self.assertEqual(files["LICENSE"], b"Test license\n")
        self.assertEqual(files["wheelscope/cli.py"], b"# example\n")

    def test_symbolic_links_in_a_release_checkout_are_rejected(self) -> None:
        builder = self.checkout()
        for relative in (
            "LICENSE",
            "src/wheelscope/cli.py",
            "src",
            f"scripts/{PIN.name}",
            self.dependency.name,
        ):
            with self.subTest(relative=relative):
                path = self.root / relative
                original = path.rename(path.with_suffix(".original"))
                try:
                    path.symlink_to(original, target_is_directory=original.is_dir())
                except (OSError, NotImplementedError):
                    self.skipTest("Creating symlinks is unavailable on this runner")
                self.reject("symbolic link", builder=builder)
                path.unlink()
                original.rename(path)
        self.assertFalse(self.output.exists())

    def test_pin_must_contain_one_exact_hashed_requirement(self) -> None:
        builder = self.checkout()
        pin = builder.parent / PIN.name
        for raw in (b"packaging>=26", PIN.read_bytes() + b"\nprivate-staging-example\n"):
            pin.write_bytes(raw)
            self.reject("digest", builder=builder)
        self.assertFalse(self.output.exists())

    def test_download_failure_does_not_expose_paths_or_leave_files(self) -> None:
        errors = StringIO()
        failure = subprocess.CalledProcessError(1, ["pip", str(self.dependency)])
        with (
            patch.object(subprocess, "run", side_effect=failure) as download,
            patch.object(sys, "argv", [BUILDER.name, str(self.output)]),
            redirect_stderr(errors),
            self.assertRaises(SystemExit) as exit_info,
        ):
            runpy.run_path(str(BUILDER), run_name="__main__")
        self.assertEqual(exit_info.exception.code, 2)
        self.assertIn("use --dependency", errors.getvalue())
        self.assertNotIn("private-staging-", errors.getvalue())
        download.assert_called_once()
        command = download.call_args.args[0]
        for flag in ("--isolated", "--require-hashes", "--only-binary=:all:", "--no-deps"):
            self.assertIn(flag, command)
        for channel in ("stdin", "stdout", "stderr"):
            self.assertEqual(download.call_args.kwargs[channel], subprocess.DEVNULL)
        self.assertFalse(Path(command[command.index("-d") + 1]).exists())
        self.assertFalse(self.output.exists())

    def test_bundle_pin_and_version_match_the_installable_project(self) -> None:
        if tomllib is None:
            self.skipTest("Reading pyproject.toml requires the standard library tomllib")

        with (ROOT / "pyproject.toml").open("rb") as stream:
            project = tomllib.load(stream)["project"]
        self.assertEqual(project["version"], __version__)
        # A release must not quietly bundle an incompatible packaging version.
        requirement, _, digest = (
            PIN.read_text(encoding="ascii").strip().partition("--hash=sha256:")
        )
        self.assertRegex(digest, r"^[0-9a-f]{64}$")
        pinned = Requirement(requirement.strip())
        self.assertEqual(pinned.name, "packaging")
        (spec,) = pinned.specifier
        self.assertEqual(spec.operator, "==")
        (declared,) = [
            r for r in map(Requirement, project["dependencies"]) if r.name == pinned.name
        ]
        self.assertIn(Version(spec.version), declared.specifier)
