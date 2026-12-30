"""Tests for the read-only declaration comparison, including hostile file contents."""

from __future__ import annotations

import traceback
import unittest

from wheelscope.metadata import entry_point_facts, metadata_facts

_BASE = b"Metadata-Version: 2.4\nName: My_Demo\nVersion: 1.0\n"


def _facts(raw: bytes) -> frozenset[tuple[str, str]]:
    return metadata_facts(raw, project="my-demo", version="1.0.0")


class MetadataTests(unittest.TestCase):
    def test_pep_440_version_and_normalized_name(self) -> None:
        raw = b"Metadata-Version: 2.1\nnAmE: MY.._Demo\nversion: V1.0"
        self.assertEqual(_facts(raw), frozenset())
        with self.assertRaisesRegex(ValueError, "filename"):
            _facts(raw.replace(b"MY.._Demo", b"another"))
        with self.assertRaisesRegex(ValueError, "filename"):
            _facts(raw.replace(b"V1.0", b"1.0+local"))

    def test_legacy_bdist_wheel_draft_2_0_headers(self) -> None:
        raw = _BASE.replace(b"2.4", b"2.0") + b"Requires-Dist: thing (<1.5)"
        self.assertEqual(_facts(raw), {("requires-dist", "thing<1.5")})

    def test_only_observed_headers_and_no_description_text(self) -> None:
        raw = (
            _BASE
            + (
                "Summary: Présentation\nSummary: 介绍\n"
                "License: line one\n  Requires-Dist: not-a-dependency\n"
                "Project-URL: not checked\nX-Future: \n"
                "Requires-Dist: first\n\nName: other\nRequires-Dist: ignored\n"
            ).encode()
        )
        self.assertEqual(_facts(raw), {("requires-dist", "first")})

    def test_wrapping_case_order_and_markers(self) -> None:
        raw = _BASE + (
            b"requires-python: (>= 3.10,\n\t < 4,)\n"
            b"provides-extra: Run_Tests\nProvides-Extra: docs\n"
            b"Requires-Dist: Lib.Blob[B_b, extraA] (>= 1.0,\n"
            b"    <3); python_version < '3.12'\n"
            b"   and extra == 'run.tests'\n"
        )
        self.assertEqual(
            _facts(raw.replace(b"\n", b"\r\n")),
            {
                ("requires-python", "<4,>=3.10"),
                ("extra", "run-tests"),
                ("extra", "docs"),
                (
                    "requires-dist",
                    'lib-blob[b-b,extraa]<3,>=1; python_version < "3.12" and extra == "run-tests"',
                ),
            },
        )

    def test_normalized_requirement_duplicates_do_not_hide_other_markers(self) -> None:
        raw = _BASE + (
            b"Requires-Dist: PyWin32>=300; sys_platform == 'win32'\n"
            b'Requires-Dist: pywin32 (>=300);sys_platform=="win32"\n'
            b"Requires-Dist: pywin32>=301; sys_platform == 'linux'\n"
            b"Requires-Dist: plugin; extra == 'extras'\n"
        )
        self.assertEqual(
            _facts(raw),
            {
                ("requires-dist", 'pywin32>=300; sys_platform == "win32"'),
                ("requires-dist", 'pywin32>=301; sys_platform == "linux"'),
                ("requires-dist", 'plugin; extra == "extras"'),
            },
        )

    def test_equivalent_padding_and_nested_extra_markers(self) -> None:
        first = _BASE + (
            b"Requires-Python: >=3.10.0\n"
            b"Requires-Dist: dep>=4.7.0; python_version < '3.15' and "
            b"(extra == 'QA_Set' or extra == 'QA_Test')"
        )
        second = (
            first.replace(b"3.10.0", b"3.10")
            .replace(b"4.7.0", b"4.7")
            .replace(b"QA_Set", b"qa-set")
            .replace(b"QA_Test", b"qa-test")
        )
        self.assertEqual(_facts(first), _facts(second))

    def test_compatible_release_precision_is_significant(self) -> None:
        for clause in (b"~=3.10", b"==3.10.*", b"!=3.10.*", b"===3.10"):
            raw = _BASE + b"Requires-Dist: dep" + clause
            self.assertNotEqual(_facts(raw), _facts(raw.replace(b"3.10", b"3.10.0")))
        short = _facts(_BASE + b"Requires-Python: ~=3.10")
        long = _facts(_BASE + b"Requires-Python: ~=3.10.0")
        self.assertNotEqual(short, long)
        self.assertEqual(
            _facts(_BASE + b"Requires-Dist: example != 3.10.*"),
            {("requires-dist", "example!=3.10.*")},
        )

    def test_identity_fields_required_once(self) -> None:
        for line in _BASE.splitlines(keepends=True):
            with self.subTest(line=line):
                with self.assertRaisesRegex(ValueError, "Missing"):
                    _facts(_BASE.replace(line, b""))
                with self.assertRaisesRegex(ValueError, "Duplicate"):
                    _facts(_BASE + line.lower())
        for old, bad in [
            (b"2.4", b"3.0"),
            (b"2.4", b"1.0"),
            (b"2.4", b"not-a-version"),
            (b"1.0", b"not-a-version"),
            (b"My_Demo", b"-My_Demo"),
        ]:
            with self.subTest(old=old, bad=bad), self.assertRaises(ValueError):
                _facts(_BASE.replace(old, bad))

    def test_malformed_and_duplicate_headers(self) -> None:
        for invalid in (
            b"Requires-Python: >=3.10\nrequires-python: >=3.10",
            b"Provides-Extra: Foo.Bar\nprovides-EXTRA: foo_bar",
            b"Requires-Python:  \t",
            b"Requires-Dist:",
            b"Provides-Extra:  ",
            b"Provides-Extra: x[bad]",
            b"Requires-Dist: bad\x00name",
            b"Requires-Dist: bad\x1bname",
            b"Requires-Dist: bad\rname",
            b"Requires-Dist: good\nmalformed line\nRequires-Dist: hidden",
            b"Requires-Dist: \xff",
            b"Requires-Dist: " + b"x" * 8193,
        ):
            with self.subTest(invalid=invalid[:50]), self.assertRaises(ValueError):
                _facts(_BASE + invalid)

    def test_invalid_versions_and_clauses_are_not_dropped(self) -> None:
        for value in (
            b"()",
            b",",
            b",>=3.10",
            b">=3.10, ,<4",
            b"3.12",
            b">=3.11; os_name == 'nt'",
            b"===https://example.invalid/",
        ):
            with (
                self.subTest(value=value),
                self.assertRaisesRegex(ValueError, "Requires-Python"),
            ):
                _facts(_BASE + b"Requires-Python: " + value)

    def test_limit_header_line_count_but_exclude_the_description(self) -> None:
        many_lines = b"X: a\n" * 16_385
        with self.assertRaisesRegex(ValueError, "lines"):
            _facts(_BASE + many_lines)
        self.assertFalse(_facts(_BASE + b"\n" + many_lines))

    def test_bad_dependency_syntax_and_lockfile_only_variables(self) -> None:
        for value in (
            "foo ()",
            "pkg [missing",
            "pkg <=broken",
            "pkg; unknown_flag == 'yes'",
            "pkg; 'dev' in dependency_groups",
            "pkg; 'x' in extras",
            r"pkg; os_name == '\x1b'",
            "pkg; " + "(" * 1200 + "os_name == 'posix'" + ")" * 1200,
        ):
            with (
                self.subTest(value=value[:40]),
                self.assertRaisesRegex(ValueError, "Requires-Dist"),
            ):
                _facts(_BASE + b"Requires-Dist: " + value.encode())

    def test_credential_bearing_or_invalid_fields_never_echo_input(self) -> None:
        for line in (
            b"Requires-Dist: pkg @ https://example.invalid/a?token=private_value",
            b"Requires-Dist: pkg @ file:///private_value",
            b"Requires-Dist: pkg===a?token=private_value",
            b"Requires-Dist: private_value ???",
            b"Requires-Python: private_value",
            b"Provides-Extra: private_value!",
        ):
            with self.subTest(field=line.partition(b":")[0]):
                with self.assertRaises(ValueError) as error:
                    _facts(_BASE + line)
                diagnostic = "".join(traceback.format_exception(error.exception))
                self.assertNotIn("private_value", diagnostic)
                self.assertNotIn("example.invalid", diagnostic)


class EntryPointTests(unittest.TestCase):
    def test_parse_all_groups_case_sensitively_without_interpolation(self) -> None:
        raw = (
            b"[console_scripts]\r\nRun = pkg.mod : Main.run\r\nrun=pkg.other:main\r\n"
            b"[plugin.hooks]\r\n50% plugin = pkg.module\r\n"
            b"[DEFAULT]\r\nRun = no_such_module:foo\r\n"
        )
        self.assertEqual(
            entry_point_facts(raw),
            {
                ("entry-point", "console_scripts / Run = pkg.mod:Main.run"),
                ("entry-point", "console_scripts / run = pkg.other:main"),
                ("entry-point", "plugin.hooks / 50% plugin = pkg.module"),
                ("entry-point", "DEFAULT / Run = no_such_module:foo"),
            },
        )

    def test_continuations_legacy_extras_comments_and_unicode(self) -> None:
        raw = (
            "# plugins\n[gui_scripts]\n启动 =\n"
            "    demo : run [ X.Y, abc,\n"
            "    ABC,  feature_one ]\n; legacy\n"
        ).encode()
        self.assertEqual(
            entry_point_facts(raw),
            {("entry-point", "gui_scripts / 启动 = demo:run [abc,feature-one,x-y]")},
        )
        self.assertEqual(entry_point_facts(b""), frozenset())
        self.assertEqual(entry_point_facts(b"; comment\n[empty]\n"), frozenset())
        self.assertEqual(
            entry_point_facts(b"[g]\nplugin = demo [ ]"),
            entry_point_facts(b"[g]\nplugin = demo"),
        )

    def test_reject_ambiguous_or_invalid_groups_and_entries(self) -> None:
        for raw in (
            b"no_group = module",
            b"[invalid.group.]",
            b"[bad-group]\nx = a",
            b"[group] trailing text\nx = a",
            b"[group]\n[group]",
            b"[group]\nx = a\nx = b",
            b"[group]\nx: mod:func",
            b"[group]\n= module",
            b"[group]\nx = ",
            b"[group]\nx = module\n  y = module",
            b"[group]\n\xff = module",
            b"[group]\n\x1bx = module",
            b"[group]\nuser@example.invalid = module",
            b"[group]\nx = " + b"a" * 8193,
        ):
            with self.subTest(raw=raw[:50]), self.assertRaises(ValueError):
                entry_point_facts(raw)

    def test_invalid_references_and_extra_lists(self) -> None:
        for target in (
            b"9module",
            b"a..b",
            b"a:",
            b"a:b:c",
            b":run",
            b"pkg:func()",
            b"pkg [foo",
            b"pkg [foo,]",
            b"pkg [a][b]",
            b"pkg [bad extra]",
        ):
            with self.subTest(target=target), self.assertRaises(ValueError):
                entry_point_facts(b"[g]\nname = " + target)

    def test_limit_ini_lines_and_group_name_expansion(self) -> None:
        with self.assertRaisesRegex(ValueError, "lines"):
            entry_point_facts(b"# a\n" * 16_385)
        with self.assertRaisesRegex(ValueError, "exceeds"):
            entry_point_facts(b"[g]\nx =\n" + b" " + b"a" * 4096 + b"\n" + b" " + b"b" * 4096)
        group = "[" + "A" * 4096 + "]\n"
        names = "".join(f"n{i} = mod\n" for i in range(1024))
        with self.assertRaisesRegex(ValueError, "Expanded"):
            entry_point_facts((group + names).encode())

    def test_ini_parser_errors_never_echo_private_data(self) -> None:
        for raw in (
            b"[g]\nprivate_value=foo\nprivate_value=bar",
            b"[g]\nfoo = https://example.invalid/private_value",
            b"[g]\nfoo = bar [private_value,]",
            b"[g]\nprivate_value broken line",
        ):
            with self.assertRaises(ValueError) as error:
                entry_point_facts(raw)
            self.assertNotIn(
                "private_value", "".join(traceback.format_exception(error.exception))
            )
