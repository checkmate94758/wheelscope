"""Compare one release without treating the most common wheel as correct."""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from pathlib import Path

from packaging.utils import parse_wheel_filename
from packaging.version import Version

from . import __version__
from .archive import Wheel, read_wheel
from .policy import KINDS, ExceptionRule, Policy

MAX_WHEELS = 512
_MAX_ENTRIES = 2_000_000
_MAX_DISTINCT = 100_000
_MAX_TEXT = 16 * 1024 * 1024
_MAX_GROUP_CELLS = 1_000_000
_DEFAULT_POLICY = Policy()

Fact = tuple[str, str]


@dataclass(frozen=True)
class Inventory:
    id: int
    filename: str
    tags: tuple[str, ...]
    counts: dict[str, int]


@dataclass(frozen=True)
class Group:
    """All items with the same kind, policy decision and set of missing wheels."""

    kind: str
    items: tuple[str, ...]
    present_in: tuple[int, ...]
    missing_from: tuple[int, ...]
    required: bool
    allowed_reason: str | None


@dataclass(frozen=True)
class Report:
    project: str
    version: str
    wheels: tuple[Inventory, ...]
    groups: tuple[Group, ...]
    require_files: tuple[str, ...]
    require_extensions: tuple[str, ...]
    require_tags: tuple[str, ...]
    missing_tags: tuple[str, ...]
    unused_exceptions: tuple[ExceptionRule, ...]
    checked: dict[str, int]
    demo: bool = False

    @property
    def differences(self) -> int:
        return sum(len(g.items) for g in self.groups if not g.allowed_reason)

    @property
    def allowed(self) -> int:
        return sum(len(g.items) for g in self.groups if g.allowed_reason)

    @property
    def needs_review(self) -> bool:
        return bool(self.differences or self.missing_tags or self.unused_exceptions)

    def as_dict(self) -> dict[str, object]:
        return {
            "schema_version": 1,
            "tool_version": __version__,
            **asdict(self),
            "summary": {
                "wheels": len(self.wheels),
                "differences": self.differences,
                "allowed": self.allowed,
                "missing_tags": len(self.missing_tags),
                "unused_exceptions": len(self.unused_exceptions),
                "needs_review": self.needs_review,
            },
        }


def _file_fact(path: str) -> Fact:
    if path.endswith(".pyi"):
        return ("stub", path)
    if path.endswith(".py"):
        return ("module", path)
    if path.rsplit("/", 1)[-1] == "py.typed":
        return ("typed-marker", path)
    return ("file", path)


# Check filenames only. The host's importlib suffix list does not describe
# other platforms, and shared libraries need not be Python extensions.
_SO = re.compile(r"cpython-([0-9]{2,3})[dmtu]*(?:-(darwin|[a-z0-9_]+-linux-[a-z0-9_]+))?\.so")
_PYD = re.compile(r"cp([0-9]{2,3})[dmtu]*-(win(?:32|_amd64|_arm64))\.pyd")


def _extension_names(wheel: Wheel, required: set[str]) -> set[str]:
    """Count an explicitly requested stem only once per wheel."""
    targets = {tag.rsplit("-", 1)[1] for tag in wheel.tags}
    windows = all(t in {"win32", "win_amd64", "win_arm64"} for t in targets)
    macos = all(t.startswith("macosx_") for t in targets)
    linux = all(t.startswith(("linux_", "manylinux", "musllinux")) for t in targets)
    interpreters = {t.split("-", 1)[0] for t in wheel.tags}
    if any(not re.fullmatch(r"(?:cp|py)[0-9]+", t) for t in interpreters):
        raise ValueError("extension checks support CPython and generic Python tags only")
    versions = {t[2:] for t in interpreters if len(t) >= 4}
    if targets == {"any"}:
        return set()
    if not (windows or macos or linux):
        raise ValueError("extension checks require a Windows, macOS or Linux wheel target")
    simple = {"pyd"} if windows else {"so", "abi3.so", "abi3t.so"}
    machine = next(
        (m for m in ("x86_64", "aarch64") if all(t.endswith("_" + m) for t in targets)),
        None,
    )
    suffix = _PYD if windows else _SO
    found = set()
    for path in wheel.paths:
        name, _, tail = path.partition(".")
        if name not in required:
            continue
        if tail in simple:
            found.add(name)
            continue
        match = suffix.fullmatch(tail)
        if not match or (versions and match[1] not in versions):
            continue
        if windows and match[2] not in targets:
            continue
        if not windows and match[2] and (match[2] == "darwin") != macos:
            continue
        if linux and machine and match[2] and not match[2].startswith(machine + "-"):
            continue
        found.add(name)
    return found


def _facts(wheel: Wheel, required: set[str], extensions: set[str]) -> Iterable[Fact]:
    yield from wheel.facts
    if extensions:
        for name in _extension_names(wheel, extensions):
            yield "extension", name
    for path in wheel.paths:
        fact = _file_fact(path)
        if fact[0] != "file" or path in required:
            yield fact


def _match(
    rule: ExceptionRule, tags: dict[str, int], wheels: list[Inventory], missing: int
) -> bool:
    """Require every expanded tag, including aliases for compressed wheels."""
    expected = 0
    covered_pairs = 0
    for tag in rule.missing_on:
        if tag not in tags:
            return False
        expected |= tags[tag]
        covered_pairs += tags[tag].bit_count()
    if expected != missing:
        return False
    # Each (tag, wheel) pair is unique. Count the observed pairs once per
    # missing wheel, without rescanning all tags in unrelated artifacts.
    return covered_pairs == sum(len(w.tags) for w in wheels if missing & (1 << (w.id - 1)))


def compare(
    paths: Iterable[Path], policy: Policy = _DEFAULT_POLICY, *, demo: bool = False
) -> Report:
    """Read wheels one by one. Each bit in a mask represents one sorted filename."""
    ordered = sorted(paths, key=lambda path: path.name)
    if not 2 <= len(ordered) <= MAX_WHEELS:
        raise ValueError(
            f"compare 2 to {MAX_WHEELS} wheels from one release, got {len(ordered)}"
        )
    if len({p.name for p in ordered}) != len(ordered):
        raise ValueError("duplicate wheel filename, include each artifact just once")

    required = {_file_fact(item) for item in policy.require_files}
    required.update(("extension", item) for item in policy.require_extensions)
    file_paths = set(policy.require_files)
    extensions = set(policy.require_extensions)
    masks = dict.fromkeys(required, 0)
    tag_masks: dict[str, int] = {}
    inventories: list[Inventory] = []
    targets: set[tuple[tuple[int, str] | tuple[()], tuple[str, ...]]] = set()
    total = 0
    text_bytes = sum(len(item.encode()) for _, item in required)
    project = version = ""
    for index, path in enumerate(ordered):
        try:
            wheel = read_wheel(path)
        except ValueError as exc:
            # The filename is untrusted, so use the same sorted index as reports.
            raise ValueError(f"wheel {index + 1} in filename order: {exc}") from None
        if index == 0:
            project, version = wheel.project, wheel.version
            if policy.project is not None and project != policy.project:
                raise ValueError(f"policy is for a different project than {project}")
        elif wheel.project != project or Version(wheel.version) != Version(version):
            raise ValueError("mixed projects or versions, compare a single release at a time")

        build = parse_wheel_filename(wheel.filename)[2]
        identity = build, wheel.tags
        if identity in targets:
            raise ValueError("duplicate build and compatibility tags after normalization")
        targets.add(identity)
        total += len(wheel.paths) + len(wheel.facts) + len(wheel.tags)
        if total > _MAX_ENTRIES:
            raise ValueError("release exceeds 2 million entries, compare smaller batches")
        bit = 1 << index
        for tag in wheel.tags:
            text_bytes += len(tag.encode())
            tag_masks[tag] = tag_masks.get(tag, 0) | bit
        counts: Counter[str] = Counter()
        for key in _facts(wheel, file_paths, extensions):
            if key not in masks:
                text_bytes += len(key[1].encode())
            masks[key] = masks.get(key, 0) | bit
            counts[key[0]] += 1
        if len(masks) > _MAX_DISTINCT:
            raise ValueError("release exceeds 100,000 distinct comparison items")
        if text_bytes > _MAX_TEXT:
            raise ValueError("comparison exceeds 16 MiB of distinct labels and expanded tags")
        inventories.append(
            Inventory(index + 1, wheel.filename, wheel.tags, dict(sorted(counts.items())))
        )

    if not masks and not policy.require_tags:
        raise ValueError(
            "no comparable items, use --require-extension, --require-file or --require-tag"
        )
    rules = {(rule.kind, rule.item): rule for rule in policy.allow}
    grouped: dict[tuple[str, int, bool, str], list[str]] = defaultdict(list)
    full = (1 << len(ordered)) - 1
    for key, mask in masks.items():
        if mask == full:
            continue
        kind, item = key
        reason = ""
        if (
            (rule := rules.get(key))
            and key not in required
            and _match(rule, tag_masks, inventories, mask ^ full)
        ):
            reason = rules.pop(key).reason
        grouped[kind, mask, key in required, reason].append(item)

    if len(grouped) * len(ordered) > _MAX_GROUP_CELLS:
        raise ValueError("too many distinct wheel groups, compare smaller batches")

    def ids(bits: int) -> tuple[int, ...]:
        return tuple(w.id for w in inventories if bits & (1 << (w.id - 1)))

    kinds = (*KINDS, "file", "extension")
    groups = [
        Group(kind, tuple(sorted(items)), ids(mask), ids(mask ^ full), must, reason or None)
        for (kind, mask, must, reason), items in grouped.items()
    ]
    groups.sort(
        key=lambda g: (
            bool(g.allowed_reason),
            not g.required,
            g.missing_from,
            kinds.index(g.kind),
            g.items,
        )
    )
    return Report(
        project=project,
        version=version,
        wheels=tuple(inventories),
        groups=tuple(groups),
        require_files=policy.require_files,
        require_extensions=policy.require_extensions,
        require_tags=policy.require_tags,
        missing_tags=tuple(sorted(set(policy.require_tags) - tag_masks.keys())),
        unused_exceptions=tuple(rules.values()),
        checked=dict(sorted(Counter(kind for kind, _ in masks).items())),
        demo=demo,
    )
