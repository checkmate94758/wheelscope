"""Checks for terminal, GitHub summary, JSON and offline HTML reports."""

from __future__ import annotations

import errno
import html
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from wheelscope.cli import main
from wheelscope.demo import make_demo, run_demo
from wheelscope.html_report import render_html
from wheelscope.output import highlight, overview, refs, render_json, render_text
from wheelscope.policy import ExceptionRule, Policy, load_policy

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = "py3-none-win_amd64"


class Tags(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.names: list[str] = []
        self.urls: set[str | None] = set()
        self.text: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.names.append(tag)
        for name, value in attrs:
            if name in ("href", "src"):
                self.urls.add(value)

    def handle_data(self, data: str) -> None:
        self.text.append(data)


class OutputTests(unittest.TestCase):
    def setUp(self) -> None:
        self.report = run_demo(Policy())

    def test_windows_pipe_error_does_not_retry_or_expose_paths(self) -> None:
        class ClosedReader(io.StringIO):
            def flush(self) -> None:
                raise OSError(errno.EINVAL, "local-only-value")

            def fileno(self) -> int:
                return 1

        err = io.StringIO()
        with patch("wheelscope.cli.os.dup2") as redirect:
            with redirect_stdout(ClosedReader()), redirect_stderr(err):
                self.assertEqual(main(["--demo", "--check"]), 2)
            redirect.assert_called_once()
            self.assertEqual(redirect.call_args.args[1], 1)
        self.assertNotIn("local-only-value", err.getvalue())
        self.assertIn("could not write the report", err.getvalue())

    def test_demo_and_documented_policy_exercise_the_real_command(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            status = main(
                [
                    "--demo",
                    "--policy",
                    str(ROOT / "examples/policy.json"),
                    "--check",
                    "-f",
                    "json",
                ]
            )
        self.assertEqual(status, 1)
        data = json.loads(output.getvalue())
        self.assertEqual(data["summary"]["allowed"], 1)
        self.assertEqual(data["summary"]["differences"], 2)
        self.assertIn("macOS and Linux only", data["groups"][1]["allowed_reason"])

    def test_markup_survives_without_becoming_an_image_link_or_command(self) -> None:
        label = 'lib/![link](https://example.invalid) &#65; ##[message] <em>"q"</em> 中文.pyi'
        reason = 'www.example.invalid @team <img src="x"> | `obj` #1'
        group = replace(self.report.groups[0], items=(label,), allowed_reason=reason)
        report = replace(self.report, groups=(group,))
        page = render_html(report)
        tags = Tags()
        tags.feed(page)
        self.assertEqual(tags.urls, {"#top"})
        self.assertFalse({"img", "script", "iframe", "em"} & set(tags.names))
        self.assertIn("default-src 'none'", page)
        self.assertIn(label, "".join(tags.text))
        self.assertIn(reason, "".join(tags.text))
        markdown = render_text(report, markdown=True)
        for token in ("![", "<em>", "https://", "www.", "@team", "<img", "`obj`"):
            self.assertNotIn(token, markdown)
        self.assertIn(label, html.unescape(markdown))
        self.assertIn(reason, html.unescape(markdown))
        self.assertEqual(json.loads(render_json(report))["groups"][0]["items"], [label])
        for result in (render_text(report), page, markdown, render_json(report)):
            self.assertNotIn("##[", result)

    def test_stale_exception_and_missing_tag_are_visible_without_file_differences(self) -> None:
        rule = ExceptionRule("stub", "foo.pyi", (WINDOWS,), "Unused")
        report = replace(
            self.report,
            groups=(),
            missing_tags=("py3-none-freebsd",),
            unused_exceptions=(rule,),
        )
        self.assertTrue(report.needs_review)
        for result in (
            render_text(report),
            render_text(report, markdown=True),
            render_html(report),
        ):
            self.assertIn("py3-none-freebsd", result)
            self.assertIn("foo.pyi", result)
            self.assertIn(WINDOWS, result)
            self.assertIn("1 stale exception", result)
        allowed = replace(self.report.groups[0], allowed_reason="Intentional")
        self.assertEqual(
            overview(replace(self.report, groups=(allowed,))),
            "No unapproved differences · 2 allowed",
        )
        self.assertEqual(overview(replace(self.report, groups=())), "Checked items match")

    def test_path_absent_everywhere_has_no_fictitious_reference(self) -> None:
        report = run_demo(load_policy(None, files=("atlas/license.txt",)))
        required = replace(report, groups=(report.groups[0],))
        self.assertIn("1 file missing from every wheel", highlight(required))
        self.assertIn("Present in none", render_text(required))
        self.assertIn("Required files · 1", render_html(required))
        mixed = highlight(report)
        self.assertTrue(mixed.startswith("Review 1 file, 2 type stubs"))
        self.assertIn("across the release", mixed)

    def test_summaries_keep_the_count_and_full_formats_keep_every_item(self) -> None:
        group = replace(self.report.groups[0], items=tuple(f"file{i}.pyi" for i in range(128)))
        report = replace(self.report, groups=(group,))
        summary = render_text(report, markdown=True)
        self.assertIn("98 more", summary)
        self.assertNotIn("file127", summary)
        self.assertIn("file127", render_html(report))
        self.assertIn("file127", render_json(report))
        with patch("wheelscope.output._MAX_MARKDOWN", 400):
            fallback = render_text(report, markdown=True)
        self.assertLess(len(fallback.encode()), 400)
        self.assertIn("128 items to review", fallback)
        self.assertIn("Report too large", fallback)

    def test_specific_tags_are_visible_before_a_long_inventory(self) -> None:
        group = replace(self.report.groups[0], missing_from=(1, 3), present_in=(2,))
        report = replace(self.report, groups=(group,))
        for output in (
            render_text(report),
            render_text(report, markdown=True),
            render_html(report),
        ):
            heading = (
                html.unescape(output).split("Compared wheels")[0].split("Wheel inventory")[0]
            )
            self.assertIn(
                "2 of 3 wheels (W1 py3-none-macosx_11_0_arm64, W3 py3-none-win_amd64)", heading
            )

    def test_summarize_many_targets_and_groups_without_losing_identity(self) -> None:
        self.assertEqual(refs([1, 3, 4, 5, 6, 8, 9]), "W1, W3–W6, W8, W9")
        wheels = tuple(replace(self.report.wheels[0], id=i) for i in range(1, 21))
        groups = tuple(
            replace(self.report.groups[0], items=(f"p{i}.pyi",), missing_from=(i, i + 1))
            for i in range(1, 10)
        )
        report = replace(self.report, wheels=wheels, groups=groups)
        self.assertEqual(highlight(report), "Review 9 type stubs across the release.")
        self.assertIn("2 of 20 wheels (W1, W2)", highlight(replace(report, groups=groups[:1])))
        self.assertNotIn('id="matrix" open', render_html(report))
        text = render_text(replace(report, groups=groups * 6))
        self.assertLess(text.index("Review ·"), text.index("Compared wheels"))
        self.assertIn("4 more groups", text)

    def test_local_directory_and_ordered_errors(self) -> None:
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            make_demo(folder)
            for fmt in ("text", "markdown", "html"):
                result = io.StringIO()
                with redirect_stdout(result):
                    self.assertEqual(main([str(folder), "-f", fmt]), 0)
                self.assertIn("atlas/map.pyi", result.getvalue())
            (folder / "00-confidential.whl").write_bytes(b"")
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                main([str(folder)])
            self.assertEqual(raised.exception.code, 2)
            self.assertIn("wheel 1 in filename order", err.getvalue())
            self.assertNotIn("confidential", err.getvalue())
