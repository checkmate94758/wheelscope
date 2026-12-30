"""Compare declarations in wheel metadata without importing code or evaluating markers.

Only identity and the reported fields are interpreted. This is not a full metadata
validator or a dependency resolver. In particular, equivalent marker expressions may
have different spellings. Diagnostics never interpolate values from either file.
"""

from __future__ import annotations

import re
from configparser import ConfigParser, Error
from email.parser import HeaderParser
from email.policy import compat32

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet
from packaging.utils import canonicalize_name, canonicalize_version
from packaging.version import Version

_REQUIRED = ("Metadata-Version", "Name", "Version")
_REPEATED = ("Requires-Dist", "Provides-Extra")
_FIELDS = {f.lower(): f for f in (*_REQUIRED, *_REPEATED, "Requires-Python")}
_MAX_DECLARATION = 8192
_MAX_LINES = 16_384
_MAX_ENTRY_OUTPUT = 4 * 1024 * 1024


def _decode(raw: bytes, filename: str) -> str:
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise ValueError(f"{filename} is not valid UTF-8") from None
    if "\r" in text or "\0" in text:
        raise ValueError(f"{filename} contains invalid control characters")
    return text


def _check_lines(text: str, source: str) -> None:
    # Bound the structures built by the email and INI parsers before parsing.
    if text.count("\n") + int(not text.endswith("\n")) > _MAX_LINES:
        raise ValueError(f"{source} exceeds {_MAX_LINES} lines")


def _headers(raw: bytes) -> dict[str, list[str]]:
    # Stop before the long description. HeaderParser alone may silently move
    # malformed declarations into the body, so always check the parser's defects.
    header = _decode(raw, "METADATA").partition("\n\n")[0]
    _check_lines(header, "METADATA header")
    message = HeaderParser(policy=compat32).parsestr(header)
    if message.defects or message.get_unixfrom() is not None:
        raise ValueError("Malformed METADATA headers")
    fields: dict[str, list[str]] = {}
    for key, raw_value in message.raw_items():
        field = _FIELDS.get(key.lower())
        if field is None:
            continue
        # Unfold by deleting only the newline, preserving continuation whitespace.
        value = raw_value.replace("\n", "").strip(" \t")
        if not value or not value.replace("\t", " ").isprintable():
            raise ValueError(f"Invalid or empty METADATA {field}")
        if len(value) > _MAX_DECLARATION:
            raise ValueError(f"METADATA {field} exceeds {_MAX_DECLARATION} characters")
        if field in fields and field not in _REPEATED:
            raise ValueError(f"Duplicate METADATA {field}")
        fields.setdefault(field, []).append(value)
    for field in _REQUIRED:
        if field not in fields:
            raise ValueError(f"Missing METADATA {field}")
    return fields


def _versions(specifiers: SpecifierSet) -> SpecifierSet:
    """Normalize zero padding only when version precision is immaterial."""
    normalized: list[str] = []
    for specifier in specifiers:
        # Arbitrary equality (===) also accepts opaque strings, including URLs.
        if specifier.operator == "===" and not re.fullmatch(
            r"[A-Za-z0-9._+*!-]+", specifier.version
        ):
            raise ValueError
        if specifier.operator in {"===", "~="} or specifier.version.endswith(".*"):
            normalized.append(str(specifier))
        else:
            normalized.append(specifier.operator + canonicalize_version(specifier.version))
    if not normalized:
        return specifiers
    candidate = SpecifierSet(",".join(normalized))
    return candidate if specifiers == candidate else specifiers


def _python_spec(value: str) -> str:
    if value.startswith("(") and value.endswith(")"):
        value = value[1:-1].strip()
    # SpecifierSet drops empty clauses. Only a single trailing comma is allowed.
    if value.startswith(",") or re.search(r",\s*,", value):
        raise ValueError("Invalid METADATA Requires-Python")
    try:
        spec = SpecifierSet(value)
        if not spec:
            raise ValueError
        return str(_versions(spec))
    except ValueError:
        raise ValueError("Invalid METADATA Requires-Python") from None


def _requirement(value: str) -> str:
    # Direct references can contain credentials. Backslash escapes are outside
    # the marker grammar and some parsers decode them into control characters.
    if "@" in value or "://" in value:
        raise ValueError("Direct URLs in METADATA Requires-Dist are unsupported")
    if "\\" in value or re.search(r"\(\s*\)", value.partition(";")[0]):
        raise ValueError("Invalid METADATA Requires-Dist")
    try:
        req = Requirement(value)
        req.specifier = _versions(req.specifier)
        req.name = canonicalize_name(req.name, validate=True)
        req.extras = {canonicalize_name(e, validate=True) for e in req.extras}
        if req.marker is not None:
            # These two variables are available in lock files only. Skip literals.
            variables = re.sub(r"""("[^"]*"|'[^']*')""", "", str(req.marker))
            if re.search(r"\b(extras|dependency_groups)\b", variables):
                raise ValueError
        return str(req)
    except (ValueError, RecursionError, SyntaxError):
        raise ValueError("Invalid METADATA Requires-Dist") from None


def metadata_facts(raw: bytes, *, project: str, version: str) -> frozenset[tuple[str, str]]:
    """Validate wheel identity and return dependency, extra and Python declarations.

    Names and extras accept historical spelling. Repeated requirements form a set.
    Direct URL dependencies fail closed. Absent optional fields add no facts.
    """
    fields = _headers(raw)
    # Legacy bdist_wheel emitted a draft 2.0 header (pypa/wheel#96).
    # We compare the selected declarations, without certifying the format.
    if not re.fullmatch(r"1\.[12]|2\.(?:0|[1-9][0-9]*)", fields["Metadata-Version"][0]):
        raise ValueError("Invalid or unsupported METADATA Metadata-Version")
    try:
        name = canonicalize_name(fields["Name"][0], validate=True)
        same_version = Version(fields["Version"][0]) == Version(version)
    except ValueError:
        raise ValueError("Invalid METADATA Name or Version") from None
    if name != project or not same_version:
        raise ValueError("METADATA Name or Version does not match the wheel filename")

    facts: set[tuple[str, str]] = set()
    for value in fields.get("Provides-Extra", []):
        try:
            extra = canonicalize_name(value, validate=True)
        except ValueError:
            raise ValueError("Invalid METADATA Provides-Extra") from None
        if ("extra", extra) in facts:
            raise ValueError("Duplicate METADATA Provides-Extra after normalization")
        facts.add(("extra", extra))
    if "Requires-Python" in fields:
        facts.add(("requires-python", _python_spec(fields["Requires-Python"][0])))
    for value in fields.get("Requires-Dist", []):
        facts.add(("requires-dist", _requirement(value)))
    return frozenset(facts)


class _EntryPoints(ConfigParser):
    # ConfigParser normally accepts trailing junk after a section header.
    SECTCRE = re.compile(r"\[(?P<header>\w+(?:\.\w+)*)\]\Z")

    def optionxform(self, optionstr: str) -> str:
        return optionstr  # Entry point names are case sensitive.


def _target(value: str) -> str:
    reference, bracket, suffix = value.partition("[")
    parts = [part.strip() for part in reference.split(":", 1)]
    if not all(item.isidentifier() for part in parts for item in part.split(".")):
        raise ValueError("Invalid entry_points.txt object reference")
    target = ":".join(parts)
    if bracket:
        if not suffix.endswith("]"):
            raise ValueError("Invalid entry_points.txt extras")
        if suffix[:-1].strip():
            try:
                extras = {
                    canonicalize_name(e.strip(), validate=True) for e in suffix[:-1].split(",")
                }
            except ValueError:
                raise ValueError("Invalid entry_points.txt extras") from None
            target += f" [{','.join(sorted(extras))}]"
    return target


def entry_point_facts(raw: bytes) -> frozenset[tuple[str, str]]:
    """Read all INI groups, preserving name case, module targets and legacy extras."""
    text = _decode(raw, "entry_points.txt")
    _check_lines(text, "entry_points.txt")
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u2028\u2029]", text):
        raise ValueError("Invalid control character in entry_points.txt")
    if any(len(line) > _MAX_DECLARATION for line in text.split("\n")):
        raise ValueError(f"Entry point line exceeds {_MAX_DECLARATION} characters")
    # A literal [DEFAULT] is a plugin group, never a template for other groups.
    parser = _EntryPoints(
        delimiters=("=",), interpolation=None, default_section="\0", empty_lines_in_values=False
    )
    try:
        parser.read_string(text)
    except Error:
        raise ValueError("Invalid or duplicate entry_points.txt section or entry") from None

    facts: set[tuple[str, str]] = set()
    output_size = 0
    for group in parser.sections():
        for name, value in parser.items(group):
            if (
                not name
                or name.startswith("[")
                or not name.isprintable()
                or "://" in name
                or "@" in name
            ):
                raise ValueError("Invalid entry_points.txt name")
            if len(group) + len(name) + len(value) > _MAX_DECLARATION:
                raise ValueError(f"Entry point exceeds {_MAX_DECLARATION} characters")
            item = f"{group} / {name} = {_target(value)}"
            # A long group repeated for every short name can amplify a tiny INI.
            output_size += len(item.encode("utf-8"))
            if output_size > _MAX_ENTRY_OUTPUT:
                raise ValueError("Expanded entry_points.txt declarations are too large")
            facts.add(("entry-point", item))
    return frozenset(facts)
