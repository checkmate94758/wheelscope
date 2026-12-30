"""Build three small synthetic wheels so the demo exercises the real reader."""

import base64
import hashlib
from pathlib import Path
from zipfile import ZipFile

from .compare import Report, compare
from .policy import Policy


def make_demo(folder: Path) -> list[Path]:
    """Create a toy release inside a fresh temporary directory."""
    stem = "atlas_demo-1.4.0"
    info = f"{stem}.dist-info"
    paths = []
    for platform in ("macosx_11_0_arm64", "manylinux_2_17_x86_64", "win_amd64"):
        tag = f"py3-none-{platform}"
        path = folder / f"{stem}-{tag}.whl"
        files = {
            f"{info}/WHEEL": f"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: {tag}\n",
            f"{info}/METADATA": (
                "Metadata-Version: 2.4\nName: atlas-demo\nVersion: 1.4.0\n"
                'Requires-Python: >=3.10\nRequires-Dist: colorama; sys_platform == "win32"\n'
            ),
            "atlas/__init__.py": "",
            "atlas/map.py": "def area():\n    return 1\n",
            "atlas/cli.py": 'def main():\n    print("atlas")\n',
            "atlas/py.typed": "",
        }
        if platform != "win_amd64":
            files["atlas/map.pyi"] = "def area() -> int: ...\n"
            files["atlas/cli.pyi"] = "def main() -> None: ...\n"
            files[f"{info}/entry_points.txt"] = "[console_scripts]\natlas = atlas.cli:main\n"
        with ZipFile(path, "x") as archive:
            records = []
            for name, body in files.items():
                raw = body.encode()
                digest = (
                    base64.urlsafe_b64encode(hashlib.sha256(raw).digest()).decode().rstrip("=")
                )
                records.append(f"{name},sha256={digest},{len(raw)}\n")
                archive.writestr(name, raw)
            archive.writestr(f"{info}/RECORD", "".join(records) + f"{info}/RECORD,,\n")
        paths.append(path)
    return paths


def run_demo(policy: Policy) -> Report:
    from tempfile import TemporaryDirectory

    with TemporaryDirectory(prefix="wheelscope-") as tmp:
        return compare(make_demo(Path(tmp)), policy, demo=True)
