"""Build the downloadable application from source and one verified dependency."""

from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NoReturn
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
PIN = ROOT / "scripts" / "bundle-requirements.txt"
MODULES = (
    "__init__.py",
    "__main__.py",
    "archive.py",
    "cli.py",
    "compare.py",
    "demo.py",
    "html_report.py",
    "metadata.py",
    "output.py",
    "policy.py",
)
_LICENSES = ("LICENSE", "LICENSE.APACHE", "LICENSE.BSD")
_MAX_WHEEL = 8 * 1024 * 1024


class _BuildError(ValueError):
    """A diagnostic without local filenames or untrusted input."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        # argparse otherwise echoes unexpected arguments, including paths.
        super().error("invalid build arguments, see --help")

    def fail(self, message: str) -> NoReturn:
        super().error(message)


def _read(path: Path, label: str, limit: int) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise _BuildError(f"{label} must be a regular file (symbolic links are unsupported)")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    if len(data) > limit:
        raise _BuildError(f"{label} exceeds the {limit}-byte limit")
    return data


def _pin() -> tuple[str, str]:
    # Only this exact requirement may be sent to pip, even if the lock changes.
    pin = _read(PIN, "dependency pin", 1024).strip()
    match = re.fullmatch(
        rb"packaging==([0-9]+(?:\.[0-9]+)+)[ \t]+--hash=sha256:([0-9a-f]{64})", pin
    )
    if not match:
        raise _BuildError("expected a single packaging version and SHA-256 digest")
    return match[1].decode("ascii"), match[2].decode("ascii")


def _project_files() -> dict[str, bytes]:
    package = ROOT / "src" / "wheelscope"
    if package.resolve() != package:
        raise _BuildError("the source directory must not be a symbolic link")
    # Untracked Python files must not silently become part of a public release.
    if {path.name for path in package.glob("*.py")} != set(MODULES):
        raise _BuildError("source modules differ from the bundle manifest, check the checkout")
    files = {"__main__.py": b"from wheelscope.cli import main\nraise SystemExit(main())\n"}
    for path in [ROOT / "LICENSE", *(package / name for name in MODULES)]:
        data = _read(path, "project source or license", 1024 * 1024)
        if not data.strip():
            raise _BuildError("empty project source or license")
        key = "LICENSE" if path.name == "LICENSE" else f"wheelscope/{path.name}"
        files[key] = data.replace(b"\r\n", b"\n")
    return files


def _get_dependency(folder: Path, version: str, digest: str) -> Path:
    requirement = folder / "requirements.txt"
    requirement.write_text(f"packaging=={version} --hash=sha256:{digest}\n", encoding="ascii")
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--no-input",
            "--disable-pip-version-check",
            "download",
            "--index-url",
            "https://pypi.org/simple",
            "--no-deps",
            "--only-binary=:all:",
            "--require-hashes",
            "--no-cache-dir",
            "-q",
            "-r",
            str(requirement),
            "-d",
            str(folder),
        ],
        check=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    wheels = list(folder.glob("*.whl"))
    if len(wheels) != 1:
        raise _BuildError("expected one downloaded packaging wheel")
    return wheels[0]


def _bundle(destination: Path, wheel: Path | None) -> None:
    """Use a fixed file order and timestamp. Never ship host paths or user IDs."""
    if destination.exists() or destination.is_symlink():
        raise _BuildError("output already exists, choose a new file")
    version, digest = _pin()
    files = _project_files()
    if wheel is None:
        with TemporaryDirectory(prefix="wheelscope-build-") as tmp:
            downloaded = _get_dependency(Path(tmp), version, digest)
            payload = _read(downloaded, "packaging wheel", _MAX_WHEEL)
    else:
        payload = _read(wheel, "packaging wheel", _MAX_WHEEL)
    if hashlib.sha256(payload).hexdigest() != digest:
        raise _BuildError("packaging wheel does not match the pinned digest")

    # Parse the same bytes that passed verification, without reopening the path.
    licenses = f"packaging-{version}.dist-info/licenses/"
    with ZipFile(BytesIO(payload)) as package:
        for name in package.namelist():
            if name.startswith(("packaging/", licenses)):
                files[name] = package.read(name)
    if not all(files.get(licenses + name) for name in _LICENSES):
        raise _BuildError("missing packaging license")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "x") as output:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            output.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)


def main() -> None:
    parser = _Parser(prog="build_zipapp.py", description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=Path, help="New .pyz file")
    parser.add_argument(
        "--dependency", type=Path, help="Use the pinned packaging wheel offline"
    )
    args = parser.parse_args()
    if sys.version_info < (3, 10):  # noqa: UP036 - also invoked before installation
        parser.fail("Python 3.10 or later is required")
    try:
        _bundle(args.output, args.dependency)
    except _BuildError as exc:
        parser.fail(str(exc))
    except subprocess.CalledProcessError:
        parser.fail(
            "pip could not fetch pinned packaging, check PyPI access or use --dependency"
        )
    except (OSError, ValueError, RuntimeError, BadZipFile):
        parser.fail("could not read build inputs or write the application")


if __name__ == "__main__":
    main()
