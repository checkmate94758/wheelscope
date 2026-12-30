"""Strict, explicit release expectations. No configuration is discovered implicitly."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from packaging.utils import InvalidName, canonicalize_name

KINDS = (
    "module",
    "stub",
    "typed-marker",
    "script",
    "entry-point",
    "requires-dist",
    "requires-python",
    "extra",
)
_TAG = re.compile(r"[a-z_][a-z0-9_]*-[a-z0-9_]+-[a-z0-9_]+")
_MAX_POLICY = 256 * 1024


@dataclass(frozen=True)
class ExceptionRule:
    kind: str
    item: str
    missing_on: tuple[str, ...]
    reason: str


@dataclass(frozen=True)
class Policy:
    project: str | None = None
    require_files: tuple[str, ...] = ()
    require_tags: tuple[str, ...] = ()
    allow: tuple[ExceptionRule, ...] = ()
    require_extensions: tuple[str, ...] = ()


def _clean_string(value: object, label: str, limit: int = 8192) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value.strip() != value
        or not value.isprintable()
        or len(value) > limit
    ):
        raise ValueError(
            f"{label} must be a nonempty, printable string of up to {limit} characters"
        )
    return value


def _strings(value: object, label: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list of strings")
    items = [_clean_string(v, label) for v in value]
    if len(items) != len(set(items)):
        raise ValueError(f"{label} contains duplicates")
    return tuple(sorted(items))


def _file(value: str) -> str:
    if (
        "\\" in value
        or ":" in value
        or any(part in {"", ".", ".."} for part in value.split("/"))
        or any(c in value for c in "*?")
        or value.split("/")[0].endswith((".dist-info", ".data"))
    ):
        raise ValueError("use exact import-root paths like acme/py.typed, without wildcards")
    return value


def _tags(value: object, label: str) -> tuple[str, ...]:
    tags = _strings(value, label)
    if any(not _TAG.fullmatch(tag) for tag in tags):
        raise ValueError(f"{label} expects individual tags like cp312-cp312-win_amd64")
    return tags


def _extensions(value: object, label: str) -> tuple[str, ...]:
    items = _strings(value, label)
    if any(not part.isidentifier() for item in items for part in item.split("/")):
        raise ValueError(f"{label} expects paths like acme/_core without a filename suffix")
    return items


def _unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate policy key")
    return obj


def _policy_data(path: Path) -> dict[str, object]:
    try:
        if not path.is_file() or path.is_symlink():
            raise ValueError("policy must be a regular JSON file")
        with path.open("rb") as fh:
            raw = fh.read(_MAX_POLICY + 1)
    except OSError:
        raise ValueError("cannot read policy file") from None
    if len(raw) > _MAX_POLICY:
        raise ValueError("policy exceeds 256 KiB")
    try:
        data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_keys)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("policy must be valid UTF-8 JSON") from None
    if not isinstance(data, dict) or not data.keys() <= {
        "project",
        "require_files",
        "require_extensions",
        "require_tags",
        "allow",
    }:
        raise ValueError(
            "policy accepts only project, require_files, require_extensions, require_tags and allow"
        )
    if "project" not in data:
        raise ValueError("policy must name its project")
    return data


def _exceptions(value: object, required: tuple[str, ...]) -> tuple[ExceptionRule, ...]:
    if not isinstance(value, list):
        raise ValueError("allow must be a list")
    rules: dict[tuple[str, str], ExceptionRule] = {}
    for pos, row in enumerate(value):
        label = f"allow[{pos}]"
        if not isinstance(row, dict) or row.keys() != {"kind", "item", "missing_on", "reason"}:
            raise ValueError(f"{label} needs exactly kind, item, missing_on and reason")
        kind = _clean_string(row["kind"], label + ".kind")
        item = _clean_string(row["item"], label + ".item")
        tags = _tags(row["missing_on"], label + ".missing_on")
        reason = _clean_string(row["reason"], label + ".reason", 500)
        if not tags:
            raise ValueError(f"{label} must specify at least one tag in missing_on")
        if kind not in KINDS:
            raise ValueError(f"{label}.kind must be one of {', '.join(KINDS)}")
        if kind in ("module", "stub", "typed-marker") and item in required:
            raise ValueError(f"{label} conflicts with a required file")
        if (kind, item) in rules:
            raise ValueError(f"{label} repeats an earlier item")
        rules[kind, item] = ExceptionRule(kind, item, tags, reason)
    return tuple(rules[key] for key in sorted(rules))


def load_policy(
    path: Path | None,
    *,
    files: tuple[str, ...] = (),
    tags: tuple[str, ...] = (),
    extensions: tuple[str, ...] = (),
) -> Policy:
    """Merge explicit command-line requirements with a project-bound JSON policy."""
    data = _policy_data(path) if path is not None else {}
    project = None
    if "project" in data:
        try:
            project = str(
                canonicalize_name(_clean_string(data["project"], "project"), validate=True)
            )
        except InvalidName:
            raise ValueError("invalid project name in policy") from None
    required = tuple(
        sorted(
            {
                _file(f)
                for f in (
                    *_strings(data.get("require_files", []), "require_files"),
                    *_strings(list(files), "--require-file"),
                )
            }
        )
    )
    required_tags = tuple(
        sorted(
            set(_tags(data.get("require_tags", []), "require_tags"))
            | set(_tags(list(tags), "--require-tag"))
        )
    )
    required_extensions = tuple(
        sorted(
            set(_extensions(data.get("require_extensions", []), "require_extensions"))
            | set(_extensions(list(extensions), "--require-extension"))
        )
    )
    return Policy(
        project=project,
        require_files=required,
        require_tags=required_tags,
        allow=_exceptions(data.get("allow", []), required),
        require_extensions=required_extensions,
    )
