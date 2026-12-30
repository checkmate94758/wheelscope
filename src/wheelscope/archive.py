"""Read a wheel's import paths and metadata without extracting or importing it.

Only stored/deflated, single-volume ZIPs with ordinary ZIP or fixed ZIP64
trailers are supported. The index and metadata are bounded independently of
binary payload size. Payload bytes, RECORD, signatures and ABI are not verified.
"""

from __future__ import annotations

import os
import re
import stat
import struct
import zlib
from collections import defaultdict
from dataclasses import dataclass
from math import prod
from pathlib import Path
from typing import BinaryIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, BadZipFile, ZipFile, ZipInfo

from packaging.tags import parse_tag
from packaging.utils import canonicalize_name, parse_wheel_filename
from packaging.version import Version

from .metadata import entry_point_facts, metadata_facts

_MAX_DIRECTORY = 8 * 1024 * 1024
_MAX_ENTRIES = 65_535
_MAX_TAGS = 1024
_LIMITS = {"WHEEL": 64 * 1024, "METADATA": 4 * 1024 * 1024, "entry_points.txt": 1024 * 1024}
_FIELDS = frozenset(name.casefold() for name in _LIMITS)
_ZIP_ERRORS = (
    BadZipFile,
    EOFError,
    OverflowError,
    RuntimeError,
    ValueError,
    struct.error,
    zlib.error,
)


@dataclass(frozen=True)
class Wheel:
    filename: str
    project: str
    version: str
    tags: tuple[str, ...]
    paths: frozenset[str]
    facts: frozenset[tuple[str, str]]


class _Invalid(ValueError):
    """An error whose message never includes input values or local paths."""


def _identity(filename: str) -> tuple[str, str, tuple[str, ...], str | None]:
    # Bound the Cartesian product *before* packaging expands compressed tags.
    # Early packaging 26.x releases also accept empty or malformed tag parts.
    parts = filename.removesuffix(".whl").split("-", 6)
    if (
        len(filename) > 512
        or len(parts) not in (5, 6)
        or not re.fullmatch(r"[a-zA-Z0-9_.!+\-]+\.whl", filename)
        or any(not re.fullmatch(r"\w+(?:\.\w+)*", s) for s in parts[-3:])
        or any(not name.isidentifier() for name in parts[-3].split("."))
        or prod(p.count(".") + 1 for p in parts[-3:]) > _MAX_TAGS
    ):
        raise _Invalid("invalid wheel filename or too many compatibility tags")
    try:
        canonicalize_name(parts[0], validate=True)
        name, version, build, tags = parse_wheel_filename(filename)
    except ValueError:
        raise _Invalid("invalid wheel filename") from None
    return name, str(version), tuple(sorted(map(str, tags))), parts[2] if build else None


def _directory(stream: BinaryIO, size: int) -> tuple[int, int]:
    """Check the ZIP trailer before ZipFile allocates the entire index.

    The ZIP end records (PKWARE APPNOTE 4.3.14–16) give the byte count as
    well as the entry count. An entry count alone cannot bound the allocation.
    """
    if size < 42:
        raise _Invalid("missing ZIP directory")
    end = size - 22
    stream.seek(end)
    trailer = stream.read(22)
    if not (trailer.startswith(b"PK\x05\x06") and trailer.endswith(b"\0\0")):
        # A ZIP comment adds at most 65535 bytes after the end record.
        start = max(0, end - 65_535)
        stream.seek(start)
        tail = stream.read(size - start)
        index = tail.rfind(b"PK\x05\x06")
        if index < 0 or index + 22 > len(tail):
            raise _Invalid("invalid ZIP end record")
        end = start + index
        trailer = tail[index : index + 22]
    _, disk, origin, here, count, length, offset, comment = struct.unpack("<4s4H2IH", trailer)
    if end < 20 or end + 22 + comment != size or disk or origin:
        raise _Invalid("invalid ZIP length or multi-volume archive")
    stream.seek(end - 20)
    locator = stream.read(20)
    if locator.startswith(b"PK\x06\x07"):
        _, disk, position, volumes = struct.unpack("<4sIQI", locator)
        if disk or volumes != 1 or position != end - 76:
            raise _Invalid("unsupported ZIP64 locator")
        stream.seek(position)
        sig, extra, disk, origin, here, count, length, offset = struct.unpack(
            "<4sQ4x2I4Q", stream.read(56)
        )
        if sig != b"PK\x06\x06" or extra != 44 or disk or origin:
            raise _Invalid("unsupported ZIP64 directory")
        end = position
    if length > _MAX_DIRECTORY or count > _MAX_ENTRIES:
        raise _Invalid("ZIP directory exceeds the size or entry limit")
    if not count or count != here or offset + length != end:
        raise _Invalid("inconsistent ZIP directory")
    return offset, count


def _check_member(info: ZipInfo) -> str:
    name = info.filename
    path = name.removesuffix("/")
    if (
        not path
        or len(path) > 4096
        or name != info.orig_filename
        or not path.isprintable()
        or (not path.isascii() and not info.flag_bits & 0x800)
        or "\\" in path
        or ":" in path
        or path.count("/") > 64
        or any(p in ("", ".", "..") for p in path.split("/"))
    ):
        raise _Invalid("unsafe or ambiguous ZIP member path")
    kind = stat.S_IFMT(info.external_attr >> 16)
    if kind not in (0, stat.S_IFDIR if info.is_dir() else stat.S_IFREG):
        raise _Invalid("symlink or special ZIP member")
    # Only the DEFLATE level, data descriptor and UTF-8 flags are meaningful.
    if (
        info.volume
        or info.flag_bits & ~0x80E
        or info.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
    ):
        raise _Invalid("encrypted, split or unsupported ZIP member")
    if (info.is_dir() and info.file_size) or (
        info.compress_type == ZIP_STORED and info.file_size != info.compress_size
    ):
        raise _Invalid("inconsistent ZIP member size")
    return path


def _check_layout(stream: BinaryIO, entries: list[ZipInfo], boundary: int) -> None:
    # Compare central and local names, flags and bounds without reading any
    # package bodies. Adjacent entries may have a ZIP data descriptor between them.
    for item in sorted(entries, key=lambda i: i.header_offset, reverse=True):
        if not 0 <= item.header_offset < boundary:
            raise _Invalid("overlapping or invalid ZIP members")
        stream.seek(item.header_offset)
        sig, flags, method, crc, compressed, size, name_size, extra = struct.unpack(
            "<4s2xHH4xIIIHH", stream.read(30)
        )
        name = item.filename.encode("utf-8")
        if (
            sig != b"PK\x03\x04"
            or flags != item.flag_bits
            or method != item.compress_type
            or name_size != len(name)
            or stream.read(name_size) != name
        ):
            raise _Invalid("ZIP local header disagrees with directory")
        gap = boundary - stream.tell() - extra - item.compress_size
        if flags & 8:
            if gap not in (12, 16, 20, 24):
                raise _Invalid("invalid ZIP data descriptor length")
        elif (
            gap
            or crc != item.CRC
            or compressed not in (item.compress_size, 0xFFFFFFFF)
            or size not in (item.file_size, 0xFFFFFFFF)
        ):
            raise _Invalid("inconsistent ZIP local size, checksum or member bounds")
        boundary = item.header_offset
    if boundary:
        raise _Invalid("unexpected prefix before ZIP members")


def _record(
    paths: dict[str, bool], name: str, directory: bool, *, merged: bool = False
) -> None:
    if name in paths and not (merged and paths[name] and directory):
        raise _Invalid("duplicate installed path" if merged else "duplicate ZIP member")
    paths[name] = directory


def _check_parents(paths: dict[str, bool]) -> None:
    for name in paths:
        parent = name.rpartition("/")[0]
        while parent:
            if paths.get(parent) is False:
                raise _Invalid("file and directory conflict in wheel paths")
            parent = parent.rpartition("/")[0]


def _check_stem(stem: str, project: str, version: str) -> None:
    name, _, release = stem.partition("-")
    try:
        if (
            canonicalize_name(name, validate=True) == project
            and release == release.strip()
            and str(Version(release)) == version
        ):
            return
    except ValueError:
        pass
    raise _Invalid("dist-info or data directory identity differs from filename")


def _index(
    entries: list[ZipInfo], project: str, version: str, build: str | None
) -> tuple[str, frozenset[str], frozenset[str]]:
    raw: dict[str, bool] = {}
    installed: dict[str, bool] = {}
    scripts: set[str] = set()
    roots: dict[str, str] = {}
    for info in entries:
        name = _check_member(info)
        directory = info.is_dir()
        _record(raw, name, directory)
        head, _, rest = name.partition("/")
        if head.casefold().endswith((".dist-info", ".data")):
            stem, _, kind = head.rpartition(".")
            if kind not in ("dist-info", "data"):
                raise _Invalid("unexpected casing of dist-info or data directory")
            if kind not in roots:
                # setuptools can include the exact optional build number in
                # .data even though .dist-info has only name and version.
                if kind == "data" and build and stem.count("-") == 2:
                    stem = stem.removesuffix("-" + build)
                _check_stem(stem, project, version)
                roots[kind] = head
            if roots[kind] != head or (not directory and not rest):
                raise _Invalid("invalid or multiple dist-info or data directories")
            if kind == "dist-info":
                # A directory, or a second spelling on a case-insensitive
                # filesystem, must not be mistaken for an absent optional file.
                if rest.partition("/")[0].casefold() in _FIELDS and (
                    rest not in _LIMITS or directory
                ):
                    raise _Invalid("ambiguous metadata path in dist-info")
                continue
            scheme, _, name = rest.partition("/")
            if not name and not directory:
                raise _Invalid("missing install path inside data directory")
            if scheme == "scripts" and name and not directory:
                scripts.add(name)
            if scheme not in ("purelib", "platlib") or not name:
                continue
            if name.partition("/")[0].casefold().endswith((".dist-info", ".data")):
                raise _Invalid("reserved directory in installed import path")
        _record(installed, name, directory, merged=True)
    _check_parents(raw)
    _check_parents(installed)
    if "dist-info" not in roots:
        raise _Invalid("missing dist-info directory")
    paths = frozenset(k for k, is_dir in installed.items() if not is_dir)
    return roots["dist-info"], paths, frozenset(scripts)


def _read(archive: ZipFile, root: str, field: str) -> bytes:
    try:
        member = archive.getinfo(f"{root}/{field}")
    except KeyError:
        if field == "entry_points.txt":
            return b""
        raise _Invalid(f"missing dist-info/{field}") from None
    limit = _LIMITS[field]
    if (
        member.file_size > limit
        or member.compress_size > limit + 65_536
        or member.file_size > max(65_536, member.compress_size * 200)
    ):
        raise _Invalid(f"dist-info/{field} exceeds size or compression ratio limit")
    try:
        with archive.open(member) as reader:
            data = reader.read(limit + 1)
    except _ZIP_ERRORS:
        raise _Invalid(f"cannot decode dist-info/{field}") from None
    if len(data) != member.file_size:
        raise _Invalid(f"truncated dist-info/{field}")
    return data


def _declared_tags(values: list[str]) -> set[str]:
    """Some builds put the compressed filename tags on a single WHEEL line."""
    tags: set[str] = set()
    remaining = _MAX_TAGS
    for value in values:
        parts = value.split("-", 3)
        if len(parts) != 3 or len(value) > 512 or not value.isascii():
            raise _Invalid("invalid tags in dist-info/WHEEL")
        # Count the full product across all headers before expanding or deduplicating.
        remaining -= prod(part.count(".") + 1 for part in parts)
        if remaining < 0:
            raise _Invalid("too many tags in dist-info/WHEEL")
        try:
            tags.update(map(str, parse_tag(value)))
        except ValueError:
            raise _Invalid("invalid tags in dist-info/WHEEL") from None
    return tags


def _check_wheel(raw: bytes, tags: tuple[str, ...], build: str | None) -> None:
    fields: dict[str, list[str]] = defaultdict(list)
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n").rstrip("\n")
    except UnicodeError:
        raise _Invalid("dist-info/WHEEL is not UTF-8") from None
    for line in text.split("\n"):
        key, sep, value = line.partition(":")
        if (
            not sep
            or not re.fullmatch("[A-Za-z0-9-]+", key)
            or not value.replace("\t", "").isprintable()
        ):
            raise _Invalid("invalid header in dist-info/WHEEL")
        fields[key.lower()].append(value.strip(" \t"))
    if fields["wheel-version"] != ["1.0"]:
        raise _Invalid("expected exactly one Wheel-Version 1.0 in dist-info/WHEEL")
    if [v.lower() for v in fields["root-is-purelib"]] not in (["true"], ["false"]):
        raise _Invalid("missing or invalid Root-Is-Purelib in dist-info/WHEEL")
    if _declared_tags(fields["tag"]) != set(tags):
        raise _Invalid("dist-info/WHEEL tags differ from filename")
    if fields["build"] and fields["build"] != [build]:
        raise _Invalid("dist-info/WHEEL build differs from filename")


def _opener(path: str, flags: int) -> int:
    return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))


def read_wheel(path: Path) -> Wheel:
    """Read a local regular file. Report unusable inputs as path-free ValueErrors."""
    project, version, tags, build = _identity(path.name)
    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode):
            raise _Invalid("expected a regular wheel file, not a symlink or directory")
        with open(path, "rb", opener=_opener) as stream:
            if not os.path.samestat(before, os.fstat(stream.fileno())):
                raise _Invalid("wheel changed while opening it")
            offset, count = _directory(stream, before.st_size)
            with ZipFile(stream) as archive:
                entries = archive.infolist()
                if len(entries) != count:
                    raise _Invalid("incorrect ZIP directory entry count")
                root, paths, scripts = _index(entries, project, version, build)
                _check_layout(stream, entries, offset)
                _check_wheel(_read(archive, root, "WHEEL"), tags, build)
                metadata = _read(archive, root, "METADATA")
                points = _read(archive, root, "entry_points.txt")
            after = os.fstat(stream.fileno())
            if before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns:
                raise _Invalid("wheel changed while reading it")
    except _Invalid:
        raise
    except OSError:
        raise ValueError("cannot read local wheel file") from None
    except _ZIP_ERRORS:
        raise ValueError("invalid or unsupported ZIP archive") from None
    facts = metadata_facts(metadata, project=project, version=version)
    facts |= frozenset(("script", name) for name in scripts)
    if points:
        facts |= entry_point_facts(points)
    return Wheel(path.name, project, version, tags, paths, facts)
