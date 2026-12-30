"""Deterministic terminal and GitHub summary output."""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Iterable
from itertools import groupby

from .compare import Group, Inventory, Report

NAMES = {
    "module": ("Python module", "Python modules"),
    "stub": ("type stub", "type stubs"),
    "typed-marker": ("typing marker", "typing markers"),
    "script": ("script path", "script paths"),
    "entry-point": ("entry point", "entry points"),
    "requires-dist": ("dependency declaration", "dependency declarations"),
    "requires-python": ("Python constraint", "Python constraints"),
    "extra": ("extra", "extras"),
    "file": ("file", "files"),
    "extension": ("extension name", "extension names"),
}

ADVICE = {
    "module": "Check generated sources and package discovery in each build job.",
    "stub": "Check that the build backend includes .pyi files on every target.",
    "typed-marker": "Check package data rules for the py.typed marker.",
    "script": "Check .data/scripts paths. Windows commands may have an extra .exe suffix.",
    "entry-point": "Compare the scripts and plugins declared by each build.",
    "requires-dist": "Check build-time conditions. Use environment markers for conditional dependencies.",
    "requires-python": "Review the release’s Python range alongside the individual wheel tags.",
    "extra": "Check optional dependency groups across the builds.",
    "file": "Check the installed path and package data configuration.",
    "extension": "Check the native build and its filename suffix. Test the import on the target.",
}

# GitHub caps a step summary at 1 MiB. Leave room for surrounding steps.
_MAX_MARKDOWN = 750_000


def quantity(kind: str, count: int) -> str:
    return f"{count} {NAMES[kind][count != 1]}"


def overview(report: Report) -> str:
    parts: list[str] = []
    if count := report.differences:
        parts.append(f"{count} item{'s' if count != 1 else ''} to review")
    if count := len(report.missing_tags):
        parts.append(f"{count} missing tag{'s' if count != 1 else ''}")
    if count := len(report.unused_exceptions):
        parts.append(f"{count} stale exception{'s' if count != 1 else ''}")
    if not parts:
        parts.append("No unapproved differences" if report.allowed else "Checked items match")
    if report.allowed:
        parts.append(f"{report.allowed} allowed")
    return " · ".join(parts)


def short_tag(wheel: Inventory) -> str:
    """Keep the compressed tags from the filename, including ABI."""
    return "-".join(wheel.filename[:-4].split("-")[-3:])


def refs(indices: Iterable[int]) -> str:
    """Compact adjacent wheel IDs in large matrices."""
    ranges = []
    for _, segment in groupby(enumerate(indices), key=lambda pair: pair[1] - pair[0]):
        run = [f"W{num}" for _, num in segment]
        ranges.append(f"{run[0]}–{run[-1]}" if len(run) >= 3 else ", ".join(run))
    return ", ".join(ranges) or "none"


def highlight(report: Report) -> str:
    """Name the most useful group before a long list of build artifacts."""
    groups = [group for group in report.groups if not group.allowed_reason]
    if not groups:
        return ""
    ids = groups[0].missing_from
    totals: Counter[str] = Counter()
    for group in groups:
        totals[group.kind] += len(group.items)
    labels = [quantity(kind, count) for kind, count in totals.items()]
    if len(labels) > 3:
        labels = [*labels[:2], f"{len(labels) - 2} other categories"]
    subject = (
        " and ".join(labels)
        if len(labels) <= 2
        else f"{labels[0]}, {labels[1]} and {labels[2]}"
    )
    if any(g.missing_from != ids for g in groups):
        return f"Review {subject} across the release."
    if len(ids) == len(report.wheels):
        return f"{subject} missing from every wheel."
    if len(ids) == 1:
        target = f"W{ids[0]} ({short_tag(report.wheels[ids[0] - 1])})"
    else:
        target = f"{len(ids)} of {len(report.wheels)} wheels"
        labels = [short_tag(report.wheels[i - 1]) for i in ids] if len(ids) <= 3 else []
        detail = refs(ids)
        if labels and len(set(labels)) == len(ids):
            builds = ", ".join(f"W{i} {tag}" for i, tag in zip(ids, labels, strict=True))
            if len(builds) <= 120:
                detail = builds
        if len(detail) <= 120:
            target += f" ({detail})"
    return f"{subject} missing from {target}."


def _escape(value: str) -> str:
    # Keep filenames and labels inert in Markdown, HTML and Actions log streams.
    escaped = "".join(
        f"&#{ord(c)};" if c in "\\|`*_[]~!@#:$" else html.escape(c) for c in value
    )
    escaped = re.sub(r"(?i)\b(www)\.", r"\1&#46;", escaped)
    return escaped


def _group_lines(group: Group, *, markdown: bool, limit: int) -> list[str]:
    mark = "### " if markdown else ""
    action = "Allowed" if group.allowed_reason else "Required" if group.required else "Review"
    heading = f"{mark}{action} · {quantity(group.kind, len(group.items))}"
    missing, present = refs(group.missing_from), refs(group.present_in)
    body = [heading, "", f"Missing from {missing} · Present in {present}", ""]
    for item in group.items[:limit]:
        body.append(f"- {_escape(item) if markdown else item}")
    if len(group.items) > limit:
        body.append(f"- … {len(group.items) - limit} more. See JSON or HTML for all items.")
    if group.allowed_reason:
        reason = _escape(group.allowed_reason) if markdown else group.allowed_reason
        body.extend(("", f"Reason · {reason}"))
    else:
        body.extend(("", ADVICE[group.kind]))
    return body


def scope(report: Report) -> str:
    paths = sum(
        report.checked.get(k, 0) for k in ("module", "stub", "typed-marker", "script", "file")
    )
    extensions = report.checked.get("extension", 0)
    declarations = sum(report.checked.values()) - paths - extensions
    result = (
        f"Checked {paths} path{'s' if paths != 1 else ''} and "
        f"{declarations} declaration{'s' if declarations != 1 else ''} across the supplied wheels."
    )
    if extensions:
        result += f" Required {quantity('extension', extensions)} by filename only."
    return result


def render_text(report: Report, *, markdown: bool = False, check: bool = False) -> str:
    """Summarize a release. JSON and HTML preserve the complete item lists."""
    heading = "## " if markdown else ""
    subheading = "### " if markdown else ""
    label = " · Synthetic demo" if report.demo else ""
    title = f"WheelScope · {report.project} {report.version} · {len(report.wheels)} wheels"
    status = overview(report)
    lines = [f"{heading}{title}{label}", "", f"**{status}**" if markdown else status]
    if tip := highlight(report):
        if markdown:
            lines.append("")
        lines.append(_escape(tip) if markdown else tip)
    if markdown:
        lines.append("")
    lines.append(scope(report))
    if not check and report.needs_review:
        lines.append("Report only. Use --check to exit 1 when review is needed.")
    if report.missing_tags:
        lines.extend(("", f"{subheading}Missing required tags", ""))
        lines.extend(f"- {tag}" for tag in report.missing_tags)
    if report.unused_exceptions:
        lines.extend(("", f"{subheading}Stale exceptions · review the policy", ""))
        for rule in report.unused_exceptions:
            item = _escape(rule.item) if markdown else rule.item
            targets = ", ".join(rule.missing_on)
            lines.append(f"- {rule.kind} · {item} · expected absent on {targets}")
    at = len(lines)
    lines.extend(("", f"{subheading}Compared wheels", ""))
    for wheel in report.wheels:
        name = f"`{wheel.filename}`" if markdown else wheel.filename
        lines.append(f"- W{wheel.id}  {name}")
    end = len(lines)
    for group in report.groups[:50]:
        lines.append("")
        lines.extend(_group_lines(group, markdown=markdown, limit=30))
    if len(report.groups) > 50:
        lines.extend(
            ("", f"{len(report.groups) - 50} more groups. See JSON or HTML for details.")
        )
    if len(report.wheels) > 8 and report.groups:
        lines = lines[:at] + lines[end:] + lines[at:end]
    if report.require_tags or report.require_files:
        lines.extend(
            (
                "",
                f"Required files · {len(report.require_files)}   Required tags · {len(report.require_tags)}",
            )
        )
    lines.extend(
        (
            "",
            "Platform differences can be intentional. File contents and native binaries are not compared.",
            "Use --require-tag for a missing build or --require-file for a file absent everywhere.",
        )
    )
    result = "\n".join(lines)
    if markdown and len(result.encode()) > _MAX_MARKDOWN:
        result = "\n".join(
            (*lines[:3], "", "Report too large for a summary. Use JSON or HTML for details.")
        )
    return result.replace("##[", "# #[")


def render_json(report: Report) -> str:
    # Escape legacy Actions commands even if a caller prints JSON into a job log.
    return json.dumps(report.as_dict(), indent=2, sort_keys=True, allow_nan=False).replace(
        "##[", "\\u0023\\u0023["
    )
