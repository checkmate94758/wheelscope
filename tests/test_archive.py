"""Exercise the public wheel reader with small, local, synthetic archives."""

from __future__ import annotations

import io
import stat
import struct
import unittest
import warnings
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

from wheelscope.archive import read_wheel

_NAME = "Demo_Lib-1.0-py3-none-any.whl"
_INFO = "demo_lib-1.0.dist-info"
_DATA = "demo_lib-1.0.data"
_META = b"Metadata-Version: 2.4\nName: Demo-Lib\nVersion: 1.0\nRequires-Python: >=3.10\n"
_WHEEL = b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"


def _with_tags(*tags: str) -> bytes:
    return _WHEEL.replace(b"py3-none-any", "\nTag: ".join(tags).encode("ascii"))


def _headers(archive: ZipFile) -> None:
    archive.writestr(f"{_INFO}/METADATA", _META)
    archive.writestr(f"{_INFO}/WHEEL", _WHEEL)


class ArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        root = TemporaryDirectory(prefix="private-local-folder-")
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / _NAME

    def make(
        self,
        *members: str,
        wheel: bytes | None = _WHEEL,
        meta: bytes | None = _META,
        extra: Iterable[tuple[str | ZipInfo, bytes]] = (),
        method: int = ZIP_STORED,
        comment: bytes = b"",
    ) -> Path:
        with ZipFile(self.path, "w", compression=method) as archive:
            archive.comment = comment
            if wheel is not None:
                archive.writestr(f"{_INFO}/WHEEL", wheel)
            if meta is not None:
                archive.writestr(f"{_INFO}/METADATA", meta)
            for name in members:
                archive.writestr(name, b"")
            for entry, data in extra:
                archive.writestr(entry, data)
        return self.path

    def reject(self, hint: str) -> None:
        with self.assertRaisesRegex(ValueError, hint) as caught:
            read_wheel(self.path)
        self.assertNotIn("private-local-folder", str(caught.exception))
        self.assertNotIn("never-print", str(caught.exception))

    def test_setuptools_data_with_optional_build_number(self) -> None:
        self.path = self.path.with_name("demo_lib-1.0-1-py3-none-any.whl")
        for suffix in ("", "-1"):
            root = f"demo_lib-1.0{suffix}.data"
            self.make(
                f"{root}/scripts/launch",
                f"{root}/platlib/pkg/helper.py",
                wheel=_WHEEL + b"Build: 1\n",
            )
            result = read_wheel(self.path)
            self.assertEqual(result.paths, {"pkg/helper.py"})
            self.assertIn(("script", "launch"), result.facts)
        self.make("demo_lib-1.0-2.data/platlib/pkg/helper.py")
        self.reject("identity")
        self.path = self.path.with_name(_NAME)
        self.make("demo_lib-1.0-1.data/platlib/pkg/helper.py")
        self.reject("identity")

    def test_import_paths_merge_root_and_library_schemes(self) -> None:
        path = self.make(
            "pkg/",
            "pkg/a.py",
            "pkg/中文.json",
            f"{_DATA}/",
            f"{_DATA}/purelib/",
            f"{_DATA}/purelib/pkg/",
            f"{_DATA}/purelib/pkg/a.pyi",
            f"{_DATA}/platlib/pkg/py.typed",
            f"{_DATA}/scripts/script.py",
            f"{_DATA}/headers/b.h",
            f"{_DATA}/data/share/doc.py",
            f"{_INFO}/licenses/LICENSE",
            f"{_INFO}/RECORD",
            extra=[(f"{_INFO}/entry_points.txt", b"[console_scripts]\nr = pkg.a:run\n")],
            method=ZIP_DEFLATED,
            comment=b"wheel archive",
        )
        result = read_wheel(path)
        self.assertEqual(
            (result.filename, result.project, result.version), (_NAME, "demo-lib", "1.0")
        )
        self.assertEqual(result.tags, ("py3-none-any",))
        self.assertEqual(
            result.paths, {"pkg/a.py", "pkg/a.pyi", "pkg/py.typed", "pkg/中文.json"}
        )
        self.assertEqual(
            result.facts,
            {
                ("requires-python", ">=3.10"),
                ("entry-point", "console_scripts / r = pkg.a:run"),
                ("script", "script.py"),
            },
        )

    def test_compressed_filename_tags_are_compared_as_an_unordered_set(self) -> None:
        self.path = self.path.with_name("Demo.Lib-1.0-2a-py2.py3-none-any.whl")
        document = _WHEEL + b"Build: 2a\nTag: py2-none-any\n"
        result = read_wheel(self.make(wheel=document.replace(b"\n", b"\r\n")))
        self.assertEqual(result.tags, ("py2-none-any", "py3-none-any"))
        self.assertEqual(result.project, "demo-lib")
        self.make(wheel=document.replace(b"2a", b"2b"))
        self.reject("build")

    def test_compressed_linux_aliases_in_one_wheel_header(self) -> None:
        old, new = "manylinux2014_x86_64", "manylinux_2_17_x86_64"
        self.path = self.path.with_name(f"demo_lib-1.0-cp311-cp311-{old}.{new}.whl")
        for tag in (f"cp311-cp311-{old}.{new}", f"CP311-CP311-{new}.{old}"):
            with self.subTest(tag=tag):
                wheel = read_wheel(self.make(wheel=_with_tags(tag)))
                self.assertEqual(wheel.tags, (f"cp311-cp311-{old}", f"cp311-cp311-{new}"))

    def test_mixed_headers_cover_exact_interpreter_abi_and_platform_combinations(self) -> None:
        self.path = self.path.with_name("demo_lib-1.0-cp311.cp312-abi3.none-linux.win32.whl")
        headers = (
            "cp312.cp311-abi3-win32.linux",
            "cp312-none-linux",
            "cp311-none-linux.win32",
            "cp312-none-win32",
        )
        expected = tuple(
            f"{python}-{abi}-{platform}"
            for python in ("cp311", "cp312")
            for abi in ("abi3", "none")
            for platform in ("linux", "win32")
        )
        self.assertEqual(read_wheel(self.make(wheel=_with_tags(*headers))).tags, expected)
        # Every individual interpreter, ABI and platform is still represented
        # after dropping one combination. Comparing the three axes would miss it.
        for bad in (headers[:-1], (*headers, "cp311-abi3-macosx_11_0_arm64")):
            with self.subTest(headers=bad):
                self.make(wheel=_with_tags(*bad))
                self.reject("tags")

    def test_invalid_compressed_tags_are_not_silently_ignored(self) -> None:
        for tag in (
            "py3..py3-none-any",
            "py3-.none-any",
            "py3-none-any.",
            "py3-none",
            "py3-none-any-never-print",
        ):
            with self.subTest(tag=tag):
                self.make(wheel=_with_tags("py3-none-any", tag))
                self.reject("tags")

    def test_tag_budget_counts_products_across_headers_before_deduplication(self) -> None:
        # All spellings expand to the same single tag as the filename.
        def repeated(size: int) -> str:
            return "-".join(".".join([part] * size) for part in ("py3", "none", "any"))

        half = repeated(8)  # 8 × 8 × 8 = 512
        wheel = read_wheel(self.make(wheel=_with_tags(half, half)))
        self.assertEqual(wheel.tags, ("py3-none-any",))
        for values in ((repeated(11),), (half, half, "py3-none-any")):
            with self.subTest(headers=len(values)):
                self.make(wheel=_with_tags(*values))
                self.reject("tags")

    def test_no_extraction_or_payload_checksum_read(self) -> None:
        path = self.make(extra=[("pkg/a.py", b"raise SystemExit('payload')")])
        # Invalid payload CRC must not matter to a metadata-only operation.
        damaged = path.read_bytes().replace(b"payload", b"changed")
        path.write_bytes(damaged)
        self.assertEqual(read_wheel(path).paths, {"pkg/a.py"})
        self.assertEqual(path.read_bytes(), damaged)
        self.assertEqual(list(path.parent.iterdir()), [path])

    def test_streaming_writers_and_small_zip64_wheels(self) -> None:
        with patch("zipfile.ZIP64_LIMIT", 1):
            with ZipFile(self.path, "w") as archive:
                _headers(archive)
        self.assertEqual(read_wheel(self.path).tags, ("py3-none-any",))
        data = io.BytesIO()
        with patch.object(data, "seek", side_effect=io.UnsupportedOperation):
            with ZipFile(data, "w", compression=ZIP_DEFLATED) as archive:
                _headers(archive)
        self.path.write_bytes(data.getvalue())
        self.assertEqual(read_wheel(self.path).tags, ("py3-none-any",))

    def test_bad_zip64_locator_and_directory(self) -> None:
        with patch("zipfile.ZIP64_LIMIT", 1):
            with ZipFile(self.path, "w") as archive:
                _headers(archive)
        data = self.path.read_bytes()
        for marker in (b"PK\x06\x07", b"PK\x06\x06"):
            raw = bytearray(data)
            raw[raw.index(marker) + 4] ^= 1
            self.path.write_bytes(raw)
            self.reject("ZIP64")

    def test_non_regular_file_and_missing_path(self) -> None:
        self.reject("cannot read")
        self.path.mkdir()
        self.reject("regular")

    def test_symlink_to_an_actual_wheel(self) -> None:
        destination = self.make().rename(self.path.with_suffix(".real"))
        try:
            self.path.symlink_to(destination)
        except OSError:
            self.skipTest("creating symlinks is unavailable")
        self.reject("regular")

    def test_reject_invalid_and_excessive_filename_tags_before_opening(self) -> None:
        many = ".".join(["a"] * 11)
        for filename in (
            "never-print-1.0-py3-none.zip",
            "demo-abc-py3-none-any.whl",
            "demo-1.0-!.py3-none-any.whl",
            "demo-1.0-py3-.none-any.whl",
            "demo-1.0-py3-none-any..any.whl",
            f"demo-1.0-{many}-{many}-{many}.whl",
        ):
            with self.subTest(filename=filename):
                self.path = self.path.with_name(filename)
                self.reject("filename")

    def test_missing_or_inconsistent_identity(self) -> None:
        self.make("pkg/a.py", wheel=None, meta=None)
        self.reject("dist-info")
        self.make(wheel=None)
        self.reject("WHEEL")
        self.make(meta=None)
        self.reject("METADATA")
        self.make(meta=_META.replace(b"Demo-Lib", b"never-print"))
        self.reject("METADATA")
        for member in (
            "other-1.0.dist-info/LICENSE",
            "demo_lib-2.0.data/purelib/pkg/b.py",
            "Demo.Lib-1.0.dist-info/METADATA",
            "demo_lib-1.0.DIST-INFO/other",
            "demo_lib-invalid.data/headers/x",
            f"{_INFO}/entry_points.txt/unexpected",
            f"{_INFO}/ENTRY_POINTS.TXT",
        ):
            with self.subTest(member=member):
                self.make(member)
                self.reject("dist-info|data")

    def test_reject_malformed_wheel_headers(self) -> None:
        for header in (
            _WHEEL.replace(b"1.0", b"2.0"),
            _WHEEL.replace(b"true", b"no"),
            _WHEEL.replace(b"py3", b"py2"),
            _WHEEL.replace(b"Tag:", b"Other:"),
            _WHEEL + b"Wheel-Version: 1.0\n",
            _WHEEL + b"Root-Is-Purelib: false\n",
            _WHEEL + b"\nnever-print",
            _WHEEL + b"X-Note: opaque\x00never-print",
            _WHEEL + b"Generator: \xff",
        ):
            with self.subTest(header=header):
                self.make(wheel=header)
                self.reject("WHEEL")

    def test_reject_unsafe_paths_and_control_characters(self) -> None:
        for member in (
            "/root.py",
            "pkg/../a.py",
            "pkg/./a.py",
            "pkg//a.py",
            "C:/files/x",
            "pkg/\u202enever-print",
            "pkg/a\nb",
            f"{_DATA}/purelib/{_INFO}/METADATA",
            f"{_DATA}/purelib",
        ):
            with self.subTest(member=member):
                self.make(member)
                self.reject("path|directory|data")
        contents = self.make("pkg/never-print.py").read_bytes()
        self.path.write_bytes(contents.replace(b"never-print.py", b"never\0print.py"))
        self.reject("path")
        # ZipFile normalizes backslashes on Windows when writing archives.
        contents = self.make("pkg/file.py").read_bytes()
        self.path.write_bytes(contents.replace(b"pkg/file.py", b"pkg\\file.py"))
        self.reject("path")

    def test_reject_duplicate_files_and_file_directory_conflicts(self) -> None:
        for left, right in (
            ("pkg/a.py", "pkg/a.py"),
            ("pkg", "pkg/"),
            ("pkg/a.py", "pkg"),
            (f"{_DATA}/purelib/pkg", "pkg/a.py"),
            ("pkg/a.py", f"{_DATA}/purelib/pkg/a.py"),
            (f"{_DATA}/purelib/a.py", f"{_DATA}/platlib/a.py"),
        ):
            with self.subTest(left=left, right=right), warnings.catch_warnings():
                warnings.simplefilter("ignore", UserWarning)
                self.make(left, right)
                self.reject("duplicate|conflict")

    def test_reject_symlink_and_special_zip_members(self) -> None:
        for kind in (stat.S_IFLNK, stat.S_IFIFO):
            item = ZipInfo("pkg/module.py")
            item.create_system = 3
            item.external_attr = (kind | 0o777) << 16
            self.make(extra=[(item, b"never-print")])
            self.reject("special")

    def test_reject_broken_local_header_but_never_echo_names(self) -> None:
        raw = self.make("pkg/never-print.py").read_bytes()
        self.path.write_bytes(raw.replace(b"never-print.py", b"other-label.py", 1))
        self.reject("header")

    def test_reject_conflicting_member_sizes_and_offsets(self) -> None:
        valid = self.make().read_bytes()
        central = valid.index(b"PK\x01\x02")
        second = valid.index(b"PK\x01\x02", central + 4)
        for offset in (18, central + 24, second + 42):
            raw = bytearray(valid)
            struct.pack_into("<I", raw, offset, 0)
            self.path.write_bytes(raw)
            self.reject("ZIP")

    def test_reject_truncated_and_ambiguous_archives(self) -> None:
        valid = self.make().read_bytes()
        bad_index = valid.replace(b"PK\x01\x02", b"oops", 1)
        for raw in (b"", b"x" * 100, valid[:-1], valid + b"extra", b"junk" + valid, bad_index):
            with self.subTest(length=len(raw)):
                self.path.write_bytes(raw)
                self.reject("ZIP")

    def test_bound_directory_allocation_before_zipfile(self) -> None:
        raw = bytearray(self.make().read_bytes())
        struct.pack_into("<I", raw, len(raw) - 10, 0xFFFF_FFFF)
        self.path.write_bytes(raw)
        with patch("wheelscope.archive.ZipFile", side_effect=AssertionError("opened ZIP")):
            self.reject("limit")

    def test_inconsistent_entry_count(self) -> None:
        raw = bytearray(self.make().read_bytes())
        struct.pack_into("<HH", raw, len(raw) - 14, 1, 1)
        self.path.write_bytes(raw)
        self.reject("count")

    def test_reject_unsupported_compression_and_encryption(self) -> None:
        valid = self.make().read_bytes()
        for offset, value in ((8, 1), (10, 99)):
            raw = bytearray(valid)
            struct.pack_into("<H", raw, raw.index(b"PK\x01\x02") + offset, value)
            self.path.write_bytes(raw)
            self.reject("unsupported|encrypted")

    def test_check_metadata_size_ratio_and_crc(self) -> None:
        self.make(wheel=_WHEEL + b" " * 65_536)
        self.reject("WHEEL.*limit")
        self.make(meta=_META + b"\n" + b"x" * 200_000, method=ZIP_DEFLATED)
        self.reject("METADATA.*ratio")
        good = self.make().read_bytes()
        self.path.write_bytes(good.replace(b"Demo-Lib", b"Demo-Alt"))
        self.reject("METADATA")
