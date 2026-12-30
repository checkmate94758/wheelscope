"""Independent expectations for sets of targets, release requirements and policy drift."""

from __future__ import annotations

import itertools
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from wheelscope.archive import Wheel
from wheelscope.compare import Report, compare
from wheelscope.policy import ExceptionRule, Policy, load_policy


def wheel(
    tag: str,
    *files: str,
    version: str = "1.0",
    project: str = "box",
    build: str = "",
) -> Wheel:
    name = f"{project}-{version}{build}-{tag}.whl"
    interpreter, abi, platforms = tag.split("-")
    return Wheel(
        name,
        project,
        version,
        tuple(f"{interpreter}-{abi}-{platform}" for platform in platforms.split(".")),
        frozenset(files),
        frozenset(),
    )


A, B, C = ("py3-none-macosx_11_0_arm64", "py3-none-manylinux_2_17_x86_64", "py3-none-win_amd64")
API = "box/main.py"
STUB = "box/main.pyi"


def evaluate(wheels: list[Wheel], policy: Policy | None = None) -> Report:
    by_path = {Path(w.filename): w for w in wheels}
    with patch("wheelscope.compare.read_wheel", side_effect=by_path.__getitem__):
        return compare(by_path, policy or Policy())


class ComparisonTests(unittest.TestCase):
    def test_all_presence_patterns_and_all_input_permutations(self) -> None:
        tags = (A, B, C, "py3-none-win_arm64")
        inventory: dict[str, set[str]] = {tag: set() for tag in tags}
        expected: dict[str, set[str]] = {}
        for size in range(len(tags) + 1):
            for members in itertools.combinations(tags, size):
                path = f"box/t{len(expected)}.py"
                if size < len(tags):
                    expected[path] = set(members)
                for tag in members:
                    inventory[tag].add(path)
        samples = [wheel(tag, *paths) for tag, paths in inventory.items()]
        policy = Policy(require_files=("box/t0.py",))
        baseline = evaluate(samples, policy)
        self.assertEqual(baseline.differences, 15)
        self.assertEqual(baseline.checked, {"module": 16})
        for order in itertools.permutations(samples):
            report = evaluate(list(order), policy)
            self.assertEqual(report, baseline)
            actual = {}
            for group in report.groups:
                self.assertFalse(set(group.present_in) & set(group.missing_from))
                self.assertEqual(set(group.present_in) | set(group.missing_from), {1, 2, 3, 4})
                for item in group.items:
                    actual[item] = {report.wheels[i - 1].tags[0] for i in group.present_in}
                    self.assertEqual(group.required, item == "box/t0.py")
            self.assertEqual(actual, expected)

    def test_compressed_tags_cannot_silently_extend_permission(self) -> None:
        arm = "py3-none-win_arm64"
        samples = [wheel(A, API, STUB), wheel(C + ".win_arm64", API)]
        for targets in [(C,), (arm,), (C, arm), (C, arm, B)]:
            rule = ExceptionRule("stub", STUB, targets, "Separate platform implementation")
            report = evaluate(samples, Policy(allow=(rule,), require_tags=(C, arm)))
            self.assertEqual(report.missing_tags, ())
            if targets == (C, arm):
                self.assertEqual(report.allowed, 1)
                self.assertFalse(report.needs_review)
                self.assertEqual(report.groups[0].allowed_reason, rule.reason)
            else:
                self.assertEqual(report.differences, 1)
                self.assertEqual(report.unused_exceptions, (rule,))
                self.assertTrue(report.needs_review)

    def test_build_overlapping_tags_cannot_waive_one_inconsistent_wheel(self) -> None:
        samples = [wheel(C, API, STUB, build="-1"), wheel(C, API, build="-2")]
        rule = ExceptionRule("stub", STUB, (C,), "Windows target")
        self.assertEqual(evaluate(samples, Policy(allow=(rule,))).differences, 1)

    def test_reject_equivalent_repeated_targets_and_different_projects(self) -> None:
        with self.assertRaisesRegex(ValueError, "duplicate build"):
            evaluate([wheel(A, API), wheel(A, API, version="1.0.0")])
        with self.assertRaisesRegex(ValueError, "mixed"):
            evaluate([wheel(A, API), wheel(B, API, project="tool")])
        self.assertFalse(evaluate([wheel(A, API), wheel(B, API, version="1.0.0")]).needs_review)

    def test_exclude_native_payloads_but_honor_explicit_data_files(self) -> None:
        samples = [
            wheel(A, API, "box/local.so", "box/data.json"),
            wheel(C, API, "box/local.pyd"),
        ]
        self.assertFalse(evaluate(samples).needs_review)
        report = evaluate(samples, Policy(require_files=("box/data.json",)))
        self.assertEqual(report.differences, 1)
        self.assertEqual(report.groups[0].kind, "file")
        self.assertEqual(report.groups[0].missing_from, (2,))
        native = [wheel(A, "box/local.so"), wheel(C, "box/local.pyd")]
        with self.assertRaisesRegex(ValueError, "no comparable"):
            evaluate(native)
        self.assertFalse(evaluate(native, Policy(require_tags=(C, A))).needs_review)

    def test_distinguish_marker_from_substring(self) -> None:
        samples = [wheel(A, API, "box/numpy.typed", "box/py.typed"), wheel(B, API)]
        (group,) = evaluate(samples).groups
        self.assertEqual((group.kind, group.items), ("typed-marker", ("box/py.typed",)))

    def test_extension_names_cannot_match_stale_foreign_builds(self) -> None:
        prefix = "box/_core"
        policy = Policy(require_extensions=(prefix,))
        linux = "cp311-cp311-manylinux_2_17_x86_64"
        mac = "cp311-cp311-macosx_11_0_arm64"
        win = "cp311-cp311-win_amd64"
        for tag, suffix in (
            (mac, "cpython-311-x86_64-linux-gnu.so"),
            (linux, "cpython-311-darwin.so"),
            (linux, "cpython-310-x86_64-linux-gnu.so"),
            (linux, "cpython-311-aarch64-linux-gnu.so"),
            (linux, "cpython-311-backup.so"),
            (win, "cp310-win_amd64.pyd"),
            (win, "cp311-win_arm64.pyd"),
            ("py3-none-any", "so"),
        ):
            with self.subTest(tag=tag, suffix=suffix):
                sample = wheel(tag, f"{prefix}.{suffix}")
                report = evaluate([sample, wheel(A, f"{prefix}.so")], policy)
                (group,) = report.groups
                self.assertEqual(group.items, (prefix,))
                self.assertEqual(len(group.missing_from), 1)
                self.assertEqual(report.wheels[group.missing_from[0] - 1].tags, (tag,))

    def test_extension_names_across_cpython_builds(self) -> None:
        policy = Policy(require_extensions=("_native",))
        samples = [
            wheel("cp37-cp37m-macosx_10_9_x86_64", "_native.cpython-37m-darwin.so"),
            wheel("cp314-cp314t-win_amd64", "_native.cp314t-win_amd64.pyd"),
            wheel(
                "cp314-cp314t-musllinux_1_2_aarch64",
                "_native.cpython-314t-aarch64-linux-musl.so",
            ),
            wheel("cp315-abi3t-manylinux_2_28_x86_64", "_native.abi3t.so"),
        ]
        report = evaluate(samples, policy)
        self.assertFalse(report.needs_review)
        self.assertEqual(report.checked, {"extension": 1})

    def test_unrecognized_targets_do_not_get_a_native_result(self) -> None:
        for tag in ("pp311-pypy311_pp73-win_amd64", "cp312-cp312-unknown", C + ".linux_x86_64"):
            with self.subTest(tag=tag):
                samples = [wheel(A, API), wheel(tag, API, "_core.so")]
                self.assertFalse(evaluate(samples).needs_review)
                with self.assertRaisesRegex(ValueError, "extension checks"):
                    evaluate(samples, Policy(require_extensions=("_core",)))

    def test_budgets_refuse_partial_reports(self) -> None:
        for name in ("_MAX_TEXT", "_MAX_ENTRIES", "_MAX_DISTINCT", "_MAX_GROUP_CELLS"):
            with self.subTest(name=name), patch(f"wheelscope.compare.{name}", 1):
                with self.assertRaises(ValueError):
                    evaluate([wheel(A, API), wheel(B, API, STUB)])


class PolicyTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "policy.json"

    def test_example_script_policy_detects_disappearing_commands(self) -> None:
        policy = load_policy(Path(__file__).resolve().parents[1] / "examples/ruff-policy.json")

        def sample(tag: str, *scripts: str) -> Wheel:
            return replace(
                wheel(tag, "ruff/__init__.py", project="ruff"),
                facts=frozenset(("script", name) for name in scripts),
            )

        linux = B + ".manylinux2014_x86_64"
        mac, lin, win = sample(A, "ruff"), sample(linux, "ruff"), sample(C, "ruff.exe")
        checked = evaluate([mac, lin, win], policy)
        self.assertEqual(checked.allowed, 2)
        self.assertFalse(checked.needs_review)
        for changed in (
            [mac, lin],
            [mac, lin, sample(C)],
            [mac, sample(linux), win],
            [mac, lin, sample(C, "ruff", "ruff.exe")],
            [sample(A), sample(linux), sample(C)],
        ):
            with self.subTest(changed=changed):
                self.assertTrue(evaluate(changed, policy).needs_review)

    def test_policy_merges_without_weakening_cli_checks(self) -> None:
        self.path.write_bytes(
            json.dumps(
                {
                    "project": "Box",
                    "require_tags": [A],
                    "require_files": [API],
                    "allow": [
                        {
                            "kind": "stub",
                            "item": STUB,
                            "missing_on": [B],
                            "reason": "Only on macOS",
                        }
                    ],
                }
            ).encode("utf-8-sig")
        )
        policy = load_policy(self.path, files=(API, "box/config.toml"), tags=(B, C))
        report = evaluate([wheel(A, API, STUB), wheel(B, API)], policy)
        self.assertEqual(report.missing_tags, (C,))
        self.assertEqual(report.differences, 1)
        self.assertTrue(report.needs_review)
        self.assertEqual(report.allowed, 1)
        self.assertEqual(len(report.require_files), 2)

    def test_invalid_keys_shape_or_encoding(self) -> None:
        for data in (
            b"[]",
            b"{}",
            b"\xff",
            b'{"project": "box", "unrecognized": []}',
            b'{"project": "box", "allow": {}, "allow":[]}',
            b'{"project":"-box"}',
            b'{"project":null}',
            b'{"project":"box","require_files":"box/py.typed"}',
            b'{"project":"box","require_tags":["x","x"]}',
            b'{"project":"box","allow":{}}',
            b'{"project":"box","allow":[{}]}',
            b" " * (256 * 1024 + 1),
        ):
            self.path.write_bytes(data)
            with self.subTest(data=data[:80]), self.assertRaises(ValueError):
                load_policy(self.path)
        with self.assertRaises(ValueError):
            load_policy(self.path.parent)

    def test_exact_paths_and_tags(self) -> None:
        for path in (
            "",
            "a//b",
            "a\tb",
            ".",
            "/root",
            "a/../x",
            "D:/file",
            "a\\b",
            "*",
            "lib/*.py",
            "p.data/purelib/x",
            "p-1.dist-info/METADATA",
            "other/",
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                load_policy(None, files=(path,))
        for tag in (".", "win_amd64", "py*-none-any", "py2.py3-none-any", "3-none-any", " "):
            with self.subTest(tag=tag), self.assertRaises(ValueError):
                load_policy(None, tags=(tag,))

    def test_malformed_rules_are_rejected(self) -> None:
        base = {"kind": "stub", "item": STUB, "missing_on": [C], "reason": "Intentional"}
        for rules in (
            [dict(base, reason="")],
            [dict(base, missing_on=[])],
            [dict(base, kind="dll")],
            [dict(base, reason="x" * 501)],
            [dict(base, item="\n")],
            [base, base],
        ):
            self.path.write_text(
                json.dumps({"project": "box", "allow": rules}), encoding="utf-8"
            )
            with self.subTest(rules=rules), self.assertRaises(ValueError):
                load_policy(self.path)
