"""WheelScope command-line entry point."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from contextlib import suppress
from pathlib import Path
from typing import NoReturn

from . import __version__
from .compare import MAX_WHEELS, compare
from .demo import run_demo
from .output import render_json, render_text
from .policy import load_policy


def _discover(inputs: list[Path]) -> list[Path]:
    """Never follow directory links or descend into unrelated subdirectories."""
    wheels: list[Path] = []
    for index, path in enumerate(inputs, 1):
        if path.is_symlink():
            raise ValueError(f"input {index} is a symbolic link")
        if path.is_dir():
            before = len(wheels)
            for member in path.iterdir():
                if member.suffix == ".whl":
                    wheels.append(member)
                if len(wheels) > MAX_WHEELS:
                    raise ValueError(f"too many wheels, use at most {MAX_WHEELS} at once")
            if len(wheels) == before:
                raise ValueError(f"input {index} contains no .whl files directly inside it")
        elif path.is_file() and path.suffix == ".whl":
            wheels.append(path)
        else:
            raise ValueError(f"input {index} must be an existing local .whl file or directory")
    return wheels


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse's localized messages can contain raw arguments, including secrets.
        super().error("invalid command-line arguments, see --help for options and examples")

    def invalid(self, message: str) -> NoReturn:
        super().error(message)


def _path(value: str) -> Path:
    if not value.strip() or "\x00" in value:
        raise argparse.ArgumentTypeError("invalid path")
    return Path(value)


def _parser() -> _Parser:
    parser = _Parser(
        prog="wheelscope",
        description="Compare Python wheels from one release locally, without installing them.",
        allow_abbrev=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Scope
  Compare .py, .pyi, py.typed, script paths, entry points, dependencies, extras
  and Python requirements. File contents and native code are not compared.
  Require files, extension names or tags to catch omissions in every wheel.

Examples
  wheelscope --demo
  wheelscope dist/
  wheelscope dist/ --check --require-file atlas/py.typed
  wheelscope dist/ --policy release.json -f markdown --check

Exit codes
  0  Report produced. Without --check this includes differences.
  1  --check found differences, missing tags or stale policy exceptions.
  2  Invalid input or incomplete comparison.
""",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "paths",
        metavar="PATH",
        nargs="*",
        type=_path,
        help="Directories (nonrecursive) or .whl files, at least two wheels",
    )
    parser.add_argument(
        "--demo", action="store_true", help="Compare a synthetic release offline"
    )
    parser.add_argument(
        "-f",
        "--format",
        choices=("text", "markdown", "json", "html"),
        default="text",
        help="Write a report to stdout (default: text)",
    )
    parser.add_argument("--check", action="store_true", help="Exit 1 if review is needed")
    parser.add_argument(
        "--policy",
        type=_path,
        metavar="FILE",
        action="append",
        help="Explicit JSON release policy",
    )
    parser.add_argument(
        "--require-file",
        action="append",
        default=[],
        metavar="PATH",
        help="Require an exact import-root path in every wheel (repeatable)",
    )
    parser.add_argument(
        "--require-extension",
        action="append",
        default=[],
        metavar="STEM",
        help="Require a CPython extension filename like atlas/_core on every target (repeatable)",
    )
    parser.add_argument(
        "--require-tag",
        action="append",
        default=[],
        metavar="TAG",
        help="Require an exact tag in the release, e.g. cp312-cp312-win_amd64 (repeatable)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_intermixed_args(argv)
    if bool(args.paths) == args.demo:
        parser.invalid("provide wheel files or a directory, or run --demo on its own")
    if args.policy and len(args.policy) > 1:
        parser.invalid("use only one --policy file")
    try:
        policy = load_policy(
            args.policy[0] if args.policy else None,
            files=tuple(args.require_file),
            tags=tuple(args.require_tag),
            extensions=tuple(args.require_extension),
        )
        report = run_demo(policy) if args.demo else compare(_discover(args.paths), policy)
        if args.format == "json":
            output = render_json(report)
        elif args.format == "html":
            from .html_report import render_html

            output = render_html(report)
        else:
            output = render_text(report, markdown=args.format == "markdown", check=args.check)
    except ValueError as exc:
        parser.invalid(str(exc))
    except RecursionError:
        parser.invalid("input nesting is too deep")
    except OSError:
        parser.invalid("could not read input or prepare the report")

    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        print(output, flush=True)
    except (OSError, ValueError):
        # Windows may raise EINVAL where POSIX raises BrokenPipeError. Avoid
        # retrying a failed flush at shutdown, which changes the exit code to 120.
        with suppress(OSError, ValueError), open(os.devnull, "wb") as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        print("wheelscope: error: could not write the report", file=sys.stderr)
        return 2
    return int(args.check and report.needs_review)
