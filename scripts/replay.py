"""Replay pinned release samples. Offline unless --download is specified."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any, NoReturn, TypedDict

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "examples" / "releases.json"
HOST = "files.pythonhosted.org"
URL = re.compile(
    rf"https://{re.escape(HOST)}/packages/"
    r"[a-f0-9]{2}/[a-f0-9]{2}/[a-f0-9]{60}/"
    r"([a-zA-Z0-9_][a-zA-Z0-9_.+-]*\.whl)"
)


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        super().error("invalid replay arguments, see --help for options and cases")

    def fail(self, message: str) -> NoReturn:
        super().error(message)


class Wheel(TypedDict):
    url: str
    sha256: str
    size: int


class Case(TypedDict):
    project: str
    version: str
    wheels: list[Wheel]
    groups: list[dict[str, Any]]


def _filename(wheel: Wheel) -> str:
    match = URL.fullmatch(wheel["url"])
    if not match or not re.fullmatch("[a-f0-9]{64}", wheel["sha256"]):
        raise ValueError("invalid PyPI URL or SHA-256 in releases.json")
    if not 0 < wheel["size"] <= 32 * 1024 * 1024:
        raise ValueError("invalid sample size in releases.json")
    return match[1]


def _verify(data: bytes, wheel: Wheel) -> None:
    if len(data) != wheel["size"] or hashlib.sha256(data).hexdigest() != wheel["sha256"]:
        raise ValueError(f"size or SHA-256 mismatch for {_filename(wheel)}")


def _fetch(path: Path, wheel: Wheel) -> None:
    """Read at most the pinned size plus one byte. Never follow redirects."""
    print(f"Downloading {path.name} ({wheel['size']:,} bytes)", file=sys.stderr)
    try:
        with closing(HTTPSConnection(HOST, timeout=30)) as conn:
            conn.request("GET", wheel["url"].removeprefix(f"https://{HOST}"))
            with conn.getresponse() as response:
                if response.status != 200:
                    raise ValueError(f"HTTP {response.status} for {path.name}")
                data = response.read(wheel["size"] + 1)
    except (HTTPException, OSError) as exc:
        raise ValueError(f"download failed for {path.name} ({type(exc).__name__})") from exc
    _verify(data, wheel)
    # Exclusive creation also protects a file created while the download ran.
    with path.open("xb") as output:
        output.write(data)


def _samples(folder: Path, case: Case, download: bool) -> list[Path]:
    files = {folder / _filename(w): w for w in case["wheels"]}
    if len(files) < 2 or len(files) != len(case["wheels"]):
        raise ValueError("expected at least two distinct wheels in releases.json")
    if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
        raise ValueError("use a regular directory for each case")
    if set(folder.glob("*.whl")) - files.keys():
        raise ValueError("unexpected wheels in sample directory, use a separate directory")
    missing = []
    for path, wheel in files.items():
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise ValueError(f"expected a regular file for {path.name}")
        if path.is_file():
            with path.open("rb") as sample:
                _verify(sample.read(wheel["size"] + 1), wheel)
        else:
            missing.append(path)
    if missing:
        if not download:
            raise ValueError(f"missing {missing[0].name}, supply it or pass --download")
        folder.mkdir(parents=True, exist_ok=True)
        for path in missing:
            _fetch(path, files[path])
    return sorted(files)


def _check(paths: list[Path], case: Case, app: Path | None) -> int:
    # Run from trusted source, never from the directory containing the wheels.
    entry = ["-I", "-S", str(app.absolute())] if app else ["-m", "wheelscope"]
    result = subprocess.run(
        [sys.executable, "-B", *entry, "--check", "-f", "json", *paths],
        cwd=ROOT if app else ROOT / "src",
        capture_output=True,
        timeout=90,
    )
    if result.returncode not in (0, 1) or not result.stdout:
        raise ValueError("WheelScope failed, check the source dependencies or --app")
    report = json.loads(result.stdout)
    names = [(i, path.name) for i, path in enumerate(paths, 1)]
    if (
        report["schema_version"] != 1
        or report["project"] != case["project"]
        or report["version"] != case["version"]
        or [(w["id"], w["filename"]) for w in report["wheels"]] != names
    ):
        raise ValueError("unexpected release or wheel inventory in the report")
    # IDs in the manifest count from one in filename order, as in the CLI report.
    expected = [
        {
            **group,
            "present_in": [i for i, _ in names if i not in group["missing_from"]],
            "required": False,
            "allowed_reason": None,
        }
        for group in case["groups"]
    ]
    count = sum(len(group["items"]) for group in case["groups"])
    if (
        result.returncode != int(bool(count))
        or report["summary"]["needs_review"] != bool(count)
        or report["summary"]["differences"] != count
        or report["groups"] != expected
    ):
        raise ValueError("unexpected findings, compare --check -f json with releases.json")
    return count


def main(argv: Sequence[str] | None = None) -> None:
    parser = _Parser(
        prog="replay.py",
        description=__doc__,
        allow_abbrev=False,
        epilog="A replay passes when the exact findings match, including expected differences.",
    )
    try:
        cases: dict[str, Case] = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if not isinstance(cases, dict) or not cases:
            raise ValueError
        if not all(re.fullmatch("[a-z0-9][a-z0-9.-]*", k) for k in cases):
            raise ValueError
    except (ValueError, TypeError, OSError):
        parser.fail("cannot read cases from examples/releases.json")
    parser.add_argument(
        "directory", type=Path, help="Sample directory with one folder per case"
    )
    parser.add_argument("--case", choices=cases, help="Run a single case (default: all)")
    parser.add_argument(
        "--download", action="store_true", help=f"Fetch missing samples from {HOST} only"
    )
    parser.add_argument("--app", type=Path, help="Run a trusted .pyz instead of the source CLI")
    args = parser.parse_args(argv)
    if args.app and (args.app.suffix != ".pyz" or not args.app.is_file()):
        parser.fail("--app must name an existing .pyz file")
    if args.directory.is_symlink():
        parser.fail("use a sample directory without a symbolic link")
    for key in [args.case] if args.case else cases:
        case = cases[key]
        try:
            paths = _samples(args.directory.absolute() / key, case, args.download)
            count = _check(paths, case, args.app)
            size = sum(w["size"] for w in case["wheels"])
            print(
                f"PASS {case['project']} {case['version']} | {len(paths)} wheels | "
                f"{size:,} bytes | {count} differences as expected"
            )
        except (KeyError, TypeError, json.JSONDecodeError):
            parser.fail(f"{key} has invalid manifest or report data")
        except (OSError, subprocess.TimeoutExpired) as exc:
            parser.fail(f"{key} could not finish ({type(exc).__name__})")
        except ValueError as exc:
            parser.fail(f"{key} failed. {exc}")


if __name__ == "__main__":
    main()
