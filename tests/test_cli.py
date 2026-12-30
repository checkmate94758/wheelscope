"""Exercise the public module entry point as a maintainer would, from outside the repo."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import unittest
from html import unescape
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from zipfile import ZIP_DEFLATED, ZipFile

MAC = "py3-none-macosx_11_0_arm64"
LINUX = "py3-none-manylinux_2_17_x86_64"
WIN = "py3-none-win_amd64"
STUB = "demo_pkg/api.pyi"
PRIVATE = "never-print-this-value"


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        temp = TemporaryDirectory(prefix="private-staging-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.dist = self.root / "release wheels"
        self.dist.mkdir()
        self.policy = self.root / "release.json"
        # Preserve a relative PYTHONPATH=src when the child changes directory.
        # In installed-package tests, normal interpreter discovery still applies.
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", NO_COLOR="1")
        if self.env.get("PYTHONPATH"):
            paths = self.env["PYTHONPATH"].split(os.pathsep)
            self.env["PYTHONPATH"] = os.pathsep.join(os.path.abspath(p) for p in paths)

    def invoke(self, *args: str | Path, code: int = 0) -> str:
        result = subprocess.run(
            [sys.executable, "-m", "wheelscope", *map(str, args)],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(result.returncode, code, result.stderr or result.stdout[:500])
        for forbidden in ("Traceback (most recent call last)", "private-staging-", PRIVATE):
            self.assertNotIn(forbidden, result.stdout + result.stderr)
        if code == 2:
            self.assertEqual(result.stdout, "", "Never emit a partial success report")
            self.assertTrue(result.stderr.strip())
        else:
            self.assertEqual(result.stderr, "")
            self.assertTrue(result.stdout.strip())
        return result.stdout

    def report(self, *args: str | Path, code: int = 0) -> dict[str, Any]:
        output = self.invoke(*args, "-f", "json", code=code)
        report: dict[str, Any] = json.loads(output)
        self.assertEqual(report["schema_version"], 1)
        return report

    def wheel(
        self, tag: str, *files: str, version: str = "1.2.0", declaration: str = ""
    ) -> Path:
        """Build independent inputs without calling any WheelScope code."""
        stem = f"demo_pkg-{version}"
        path = self.dist / f"{stem}-{tag}.whl"
        info = f"{stem}.dist-info"
        contents = {
            f"{info}/METADATA": (
                f"Metadata-Version: 2.4\nName: Demo.Pkg\nVersion: {version}\n{declaration}"
            ),
            f"{info}/WHEEL": f"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: {tag}\n",
            "demo_pkg/__init__.py": f"raise RuntimeError('{tag} must never be imported')\n",
            **dict.fromkeys(files, ""),
        }
        records = []
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as archive:
            for name, value in contents.items():
                data = value.encode()
                digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=")
                archive.writestr(name, data)
                records.append(f"{name},sha256={digest.decode()},{len(data)}\n")
            archive.writestr(f"{info}/RECORD", "".join(records) + f"{info}/RECORD,,\n")
        return path

    def allow_windows_gap(self) -> None:
        rule = {
            "kind": "stub",
            "item": STUB,
            "missing_on": [WIN],
            "reason": "Stub generated only on Unix",
        }
        self.policy.write_text(
            json.dumps({"project": "Demo_Pkg", "allow": [rule]}), encoding="utf-8"
        )

    def test_first_run_help_and_version(self) -> None:
        text = self.invoke("--help")
        for flag in ("--demo", "--check", "--format", "--policy", "--require-tag"):
            self.assertIn(flag, text)
        self.assertRegex(self.invoke("--version"), r"(?i)wheelscope\s+\d+\.\d+")

    def test_demo_explains_the_same_findings_in_each_human_format(self) -> None:
        text = self.invoke("--demo")
        markdown = self.invoke("--demo", "--check", "--format", "markdown", code=1)
        html = self.invoke("--demo", "-f", "html")
        for output in (text, markdown, html):
            readable = unescape(output)
            self.assertIn("atlas/map.pyi", readable)
            self.assertIn("atlas.cli:main", readable)
            self.assertIn("win_amd64", readable)
            self.assertIn("synthetic", readable.lower())
        self.assertRegex(markdown, r"(?m)^#{1,6} ")
        self.assertIn("<html", html.lower())
        self.assertNotIn("<script", html.lower())
        self.assertEqual(list(self.root.iterdir()), [self.dist])
        self.assertEqual(list(self.dist.iterdir()), [])

    def test_demo_json_remains_parseable_on_check_failure(self) -> None:
        data = self.report("--demo", "--check", code=1)
        self.assertTrue(data["demo"])
        self.assertEqual(data["summary"]["differences"], 3)
        self.assertTrue(data["summary"]["needs_review"])
        self.assertEqual({g["kind"] for g in data["groups"]}, {"stub", "entry-point"})
        windows = [w["id"] for w in data["wheels"] if WIN in w["tags"]]
        self.assertEqual(len(windows), 1)
        for group in data["groups"]:
            self.assertEqual(group["missing_from"], windows)

    def test_closed_output_stream_is_an_incomplete_report(self) -> None:
        # Close the reader *before* starting Python. Unlike a shell pipe into
        # head, this fails reliably even for reports smaller than the buffer.
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, "wb") as stream:
            result = subprocess.run(
                [sys.executable, "-m", "wheelscope", "--demo"],
                cwd=self.root,
                env=self.env,
                stdout=stream,
                stderr=subprocess.PIPE,
                encoding="utf-8",
                timeout=30,
            )
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Exception ignored", result.stderr)

    def test_directory_and_explicit_files_agree_and_ignore_unselected_files(self) -> None:
        mac = self.wheel(MAC, STUB, "demo_pkg/local.dat")
        win = self.wheel(WIN, STUB)
        nested = self.dist / "previous"
        nested.mkdir()
        (nested / "broken.whl").write_bytes(b"not a wheel")
        (self.dist / "demo_pkg.tar.gz").write_bytes(b"sdist")
        self.policy.write_text("not explicit, ignore", encoding="utf-8")
        data = self.report(self.dist.name, "--check")
        self.assertEqual(data, self.report(win, "--check", mac))
        self.assertFalse(data["demo"])
        self.assertEqual(data["project"], "demo-pkg")
        self.assertFalse(data["summary"]["needs_review"])
        self.assertEqual(data["groups"], [])
        self.assertEqual([w["filename"] for w in data["wheels"]], sorted([mac.name, win.name]))

    def test_majority_missing_is_still_reported_without_check(self) -> None:
        mac = self.wheel(MAC, STUB)
        self.wheel(WIN)
        self.wheel(LINUX)
        data = self.report(self.dist)
        self.assertTrue(data["summary"]["needs_review"])
        self.assertEqual(data["summary"]["differences"], 1)
        (group,) = data["groups"]
        self.assertEqual(group["items"], [STUB])
        indices = {w["filename"]: w["id"] for w in data["wheels"]}
        self.assertEqual(group["present_in"], [indices[mac.name]])
        self.assertEqual(len(group["missing_from"]), 2)

    def test_identical_counts_can_hide_different_conditional_dependencies(self) -> None:
        self.wheel(MAC, declaration="Requires-Dist: Compat>=1; sys_platform == 'win32'\n")
        self.wheel(WIN, declaration="Requires-Dist: Compat>=1; sys_platform == 'linux'\n")
        data = self.report(self.dist, "--check", code=1)
        self.assertEqual(data["wheels"][0]["counts"], data["wheels"][1]["counts"])
        self.assertEqual(data["summary"]["differences"], 2)
        self.assertEqual(
            {item for g in data["groups"] for item in g["items"]},
            {'compat>=1; sys_platform == "win32"', 'compat>=1; sys_platform == "linux"'},
        )

    def test_cli_and_policy_requirements_detect_shared_omissions(self) -> None:
        self.wheel(MAC)
        self.wheel(LINUX)
        self.policy.write_text(
            json.dumps({"project": "demo-pkg", "require_files": [STUB], "require_tags": [MAC]}),
            encoding="utf-8",
        )
        asset = "demo_pkg/地图.json"
        data = self.report(
            self.dist,
            "--policy",
            self.policy,
            "--check",
            "--require-file",
            asset,
            "--require-file",
            "demo_pkg/__init__.py",
            "--require-tag",
            LINUX,
            "--require-tag",
            WIN,
            code=1,
        )
        self.assertEqual(data["missing_tags"], [WIN])
        self.assertEqual(data["summary"]["differences"], 2)
        self.assertEqual({item for g in data["groups"] for item in g["items"]}, {asset, STUB})
        for group in data["groups"]:
            self.assertTrue(group["required"])
            self.assertEqual(group["present_in"], [])
            self.assertEqual(len(group["missing_from"]), 2)

    def test_missing_tag_alone_fails_check(self) -> None:
        self.wheel(MAC)
        self.wheel(LINUX)
        result = self.report(self.dist, "--check", "--require-tag", WIN, code=1)
        self.assertEqual(result["missing_tags"], [WIN])
        self.assertEqual(result["groups"], [])

    def test_platform_suffixes_count_each_required_extension_once(self) -> None:
        core, codec = "demo_pkg/_core", "demo_pkg/native/codec"
        self.wheel(
            "cp311-cp311-manylinux_2_17_x86_64",
            f"{core}.cpython-311-x86_64-linux-gnu.so",
            f"{codec}.abi3.so",
            f"{codec}.so",
            "demo_pkg/unrelated.so",
        )
        self.wheel("cp311-cp311-macosx_11_0_arm64", f"{core}.abi3.so", f"{codec}.so")
        self.wheel("cp311-cp311-win_amd64", f"{core}.cp311-win_amd64.pyd", f"{codec}.pyd")
        data = self.report(
            self.dist, "--check", "--require-extension", codec, "--require-extension", core
        )
        self.assertEqual(data["require_extensions"], [core, codec])
        self.assertEqual(data["checked"]["extension"], 2)
        self.assertEqual([w["counts"]["extension"] for w in data["wheels"]], [2, 2, 2])
        self.assertEqual(data["groups"], [])

    def test_native_differences_are_opt_in_and_only_fail_in_check_mode(self) -> None:
        core = "demo_pkg/_core"
        linux = self.wheel(LINUX, f"{core}.so")
        win = self.wheel(WIN)
        default = self.report(self.dist, "--check")
        self.assertEqual(default["groups"], [])
        self.assertEqual(default["checked"].get("extension", 0), 0)

        args = (self.dist, "--require-extension", core)
        data = self.report(*args)
        self.assertEqual(data, self.report(*args, "--check", code=1))
        self.assertEqual(data["summary"]["differences"], 1)
        (group,) = data["groups"]
        self.assertEqual(group["kind"], "extension")
        self.assertTrue(group["required"])
        self.assertEqual(group["items"], [core])
        indices = {w["filename"]: w["id"] for w in data["wheels"]}
        self.assertEqual(group["present_in"], [indices[linux.name]])
        self.assertEqual(group["missing_from"], [indices[win.name]])

    def test_fallbacks_wrong_paths_and_foreign_suffixes_are_not_extensions(self) -> None:
        core = "demo_pkg/_core"
        common = (f"{core}.py", f"{core}.pyi", f"{core}.dll")
        self.wheel(MAC, *common, f"{core}.pyd", "other/_core.so", f"{core}_test.so")
        self.wheel(WIN, *common, f"{core}.so", "other/_core.pyd", f"{core}_test.pyd")
        data = self.report(self.dist, "--require-extension", core, "--check", code=1)
        (group,) = data["groups"]
        self.assertEqual(group["kind"], "extension")
        self.assertEqual(group["items"], [core])
        self.assertEqual(group["present_in"], [])
        self.assertEqual(group["missing_from"], [1, 2])
        self.assertEqual([w["counts"].get("extension", 0) for w in data["wheels"]], [0, 0])

    def test_extension_policy_and_cli_merge_at_the_installed_import_root(self) -> None:
        core, helper = "demo_pkg/_core", "demo_pkg/_helper"
        self.wheel(LINUX, f"demo_pkg-1.2.0.data/platlib/{core}.so")
        self.wheel(WIN, f"{core}.pyd")
        self.policy.write_text(
            json.dumps({"project": "demo-pkg", "require_extensions": [helper, core]}),
            encoding="utf-8",
        )
        data = self.report(
            self.dist, "--policy", self.policy, "--require-extension", core, "--check", code=1
        )
        self.assertEqual(data["require_extensions"], [core, helper])
        self.assertEqual(data["checked"]["extension"], 2)
        self.assertEqual([w["counts"]["extension"] for w in data["wheels"]], [1, 1])
        (group,) = data["groups"]
        self.assertEqual(group["items"], [helper])
        self.assertEqual(group["missing_from"], [1, 2])

    def test_extension_paths_must_be_slash_separated_identifiers(self) -> None:
        self.wheel(MAC)
        self.wheel(WIN)
        for item in (
            "demo_pkg/_core.so",
            "demo_pkg/_core.cp311-win_amd64.pyd",
            "demo_pkg/*",
            "demo-pkg/_core",
            "demo_pkg/3core",
            "demo_pkg\\_core",
            f"../{PRIVATE}",
        ):
            with self.subTest(item=item):
                self.invoke(self.dist, "--require-extension", item, code=2)
                self.policy.write_text(
                    json.dumps({"project": "demo-pkg", "require_extensions": [item]}),
                    encoding="utf-8",
                )
                self.invoke(self.dist, "--policy", self.policy, code=2)

    def test_missing_extension_is_visible_in_every_human_format(self) -> None:
        core = "demo_pkg/_core"
        self.wheel(MAC, f"{core}.so")
        self.wheel(WIN)
        for fmt in ("text", "markdown", "html"):
            with self.subTest(fmt=fmt):
                out = self.invoke(self.dist, "--require-extension", core, "-f", fmt)
                self.assertIn(core, unescape(out))

    def test_exception_must_match_the_exact_outstanding_gap(self) -> None:
        self.allow_windows_gap()
        self.wheel(MAC, STUB)
        self.wheel(WIN)
        args = (self.dist, "--check", "--policy", self.policy)
        valid = self.report(*args)
        self.assertFalse(valid["summary"]["needs_review"])
        self.assertEqual(valid["summary"]["allowed"], 1)
        self.assertIn("Unix", valid["groups"][0]["allowed_reason"])

        self.wheel(LINUX)  # The exception cannot silently grow to another platform.
        wider = self.report(*args, code=1)
        self.assertEqual(wider["summary"]["allowed"], 0)
        self.assertEqual(wider["summary"]["differences"], 1)
        self.assertEqual(wider["unused_exceptions"][0]["missing_on"], [WIN])

        self.wheel(WIN, STUB)
        self.wheel(LINUX, STUB)
        fixed = self.report(*args, code=1)
        self.assertEqual(fixed["groups"], [])
        self.assertEqual(fixed["summary"]["unused_exceptions"], 1)

    def test_conflicting_policy_or_wrong_project_cannot_pass(self) -> None:
        self.wheel(MAC, STUB)
        self.wheel(WIN)
        self.allow_windows_gap()
        args = (self.dist, "--policy", self.policy)
        self.invoke(*args, "--require-file", STUB, code=2)
        self.invoke(*args, "--policy", self.policy, code=2)
        self.policy.write_text('{"project":"unrelated"}', encoding="utf-8")
        self.invoke(*args, code=2)

    def test_incomplete_mixed_and_duplicate_inputs_are_errors(self) -> None:
        self.invoke(self.dist, code=2)
        mac = self.wheel(MAC)
        self.invoke(self.dist, "--check", code=2)
        self.invoke(self.dist, mac, code=2)
        self.wheel(WIN, version="1.3.0")
        self.invoke(self.dist, "-f", "json", code=2)

    def test_symbolic_link_to_artifact_directory_is_rejected(self) -> None:
        self.wheel(MAC)
        self.wheel(WIN)
        link = self.root / "linked"
        try:
            link.symlink_to(self.dist, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Creating directory symlinks is unavailable on this runner")
        self.invoke(link, code=2)

    def test_invalid_arguments_do_not_echo_untrusted_strings(self) -> None:
        for args in (
            (),
            ("--demo", self.dist),
            ("--demo", "--format", PRIVATE),
            ("--demo", "--require-file", f"../{PRIVATE}"),
            (f"--{PRIVATE}",),
            (f"--check={PRIVATE}",),
            (f"--demo={PRIVATE}",),
            (f"missing-{PRIVATE}",),
        ):
            with self.subTest(args=args):
                self.invoke(*args, code=2)

    def test_invalid_metadata_and_policy_never_leak_source_values(self) -> None:
        self.wheel(MAC)
        self.wheel(
            WIN, declaration=f"Requires-Dist: part @ https://example.invalid/{PRIVATE}\n"
        )
        self.invoke(self.dist, "-f", "json", code=2)
        self.policy.write_text('{"project": "' + PRIVATE, encoding="utf-8")
        self.invoke("--demo", "--policy", self.policy, code=2)
