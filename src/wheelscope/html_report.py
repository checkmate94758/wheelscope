"""Portable HTML report with native, keyboard-accessible disclosure controls."""

from __future__ import annotations

from html import escape

from . import __version__
from .compare import Group, Inventory, Report
from .output import ADVICE, highlight, overview, quantity, refs, scope, short_tag

_CSS = """
:root{--ink:#1c2024;--muted:#545c65;--rule:#dcdfe3;--accent:#9a3909}
*{box-sizing:border-box}
body{margin:0;background:#fff;color:var(--ink);font:15px/1.55 system-ui,sans-serif;
 font-variant-numeric:tabular-nums}
main{max-width:1080px;margin:auto;padding:36px 5%;box-sizing:content-box}
header,.row,footer,.pair{display:flex;gap:10px 24px;align-items:center;flex-wrap:wrap}
header,.row,footer{justify-content:space-between}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(26px,4vw,34px);letter-spacing:-.03em;line-height:1.25;overflow-wrap:anywhere}
h1 span{font-weight:400;color:var(--muted)}
h2{font-size:20px}
h3{font-size:17px}
.verdict,.gap{color:var(--accent);font-weight:600}
.good{color:var(--ink)}
.finding{margin-top:14px;overflow-wrap:anywhere;font-size:17px}
.help,small,footer{color:var(--muted);font-size:14px;font-weight:400}
.help{margin-top:6px}
footer{padding-top:16px;border-top:1px solid var(--rule);margin-top:28px}
footer span{max-width:88ch}
a{color:inherit;text-underline-offset:3px}
:focus-visible{outline:2px solid;outline-offset:3px}
section,#matrix{margin-top:28px}
summary{cursor:pointer;font-weight:600}
#matrix>summary{font-size:18px}
.matrix{overflow:auto;margin:10px 0}
table{border-collapse:collapse;width:100%;min-width:660px;font-size:14px}
th,td{text-align:right;padding:11px 10px;border-bottom:1px solid var(--rule)}
thead{color:var(--muted);font-size:13px}
thead th{white-space:nowrap;font-weight:550;border-top:1px solid var(--rule)}
th:first-child{text-align:left;padding-left:0;width:48%}
th:last-child,td:last-child{padding-right:4px}
tbody th{font-weight:400;min-width:290px}
tbody tr:hover{background:#fafafa}
code{font:13px/1.6 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere}
.artifact{display:grid;grid-template-columns:32px minmax(0,1fr);gap:5px;align-items:center}
.id{color:var(--muted);font-size:13px}
.hot{color:var(--accent);background:#fff1e7;font-weight:650;padding:2px 6px;border-radius:3px}
article{border-top:1px solid var(--rule);padding:16px 0}
article:first-of-type{margin-top:7px}
.pair{margin-top:8px;font-size:14px}
.pair span{overflow-wrap:anywhere}
.pair b{font-weight:600}
.evidence{margin:14px 0;font-size:14px}
ul{margin:8px 0 0;padding:0 0 0 18px;overflow-wrap:anywhere}
.items{list-style:none;columns:2;column-gap:28px;padding:8px 14px;background:#f6f7f8}
.items li{break-inside:avoid;padding:2px 0}
@media screen and (max-width:860px){
 main{padding:24px 4%}
 .finding{font-size:16px}
 .items{columns:1}
 .pair{flex-direction:column;align-items:flex-start;gap:6px}
 .matrix{overflow:visible}
 table,tbody{display:block;min-width:0}
 thead{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
 tbody tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;
  border-top:1px solid var(--rule);padding:14px 0}
 tbody tr th:first-child{grid-column:1/-1;min-width:0;width:100%;border:0;padding:0 0 3px}
 td,td:last-child{border:0;padding:0;text-align:left}
 td::before{content:attr(data-label);color:var(--muted);display:block;font-size:12px;overflow-wrap:anywhere}
}
@media print{
 main{padding:0}
 footer a{display:none}
 tbody th{min-width:0}
 th,td{padding:6px}
 table{min-width:0}
 .matrix{overflow:visible}
 h2,h3,summary{break-after:avoid}
 tr,li{break-inside:avoid}
}
"""

_COLUMNS = (
    ("module", "Modules"),
    ("stub", "Stubs"),
    ("typed-marker", "py.typed"),
    ("script", "Scripts"),
    ("entry-point", "Entry points"),
    ("requires-dist", "Dependencies"),
    ("requires-python", "Python ranges"),
    ("extra", "Extras"),
    ("file", "Other required files"),
    ("extension", "Required extensions"),
)


def _matrix(report: Report) -> str:
    columns = [
        (key, title)
        for key, title in _COLUMNS
        if key in {"module", "stub", "typed-marker", "entry-point", "requires-dist"}
        or any(g.kind == key for g in report.groups)
        or (
            key in {"file", "extra", "script", "extension"}
            and any(w.counts.get(key) for w in report.wheels)
        )
    ]
    gaps = {
        (num, g.kind) for g in report.groups if not g.allowed_reason for num in g.missing_from
    }
    head = "".join(f'<th scope="col">{title}</th>' for _, title in columns)
    rows: list[str] = []
    for wheel in report.wheels:
        values = []
        for key, title in columns:
            amount = str(wheel.counts.get(key, 0))
            if (wheel.id, key) in gaps:
                amount = f'<span class="hot" title="One or more items absent">{amount}</span>'
            values.append(f'<td data-label="{title}">{amount}</td>')
        rows.append(
            f'<tr><th scope="row"><div class="artifact"><span class="id">W{wheel.id}</span>'
            f"<code>{escape(wheel.filename)}</code></div></th>{''.join(values)}</tr>"
        )
    note = "Highlighted counts have items to review. " if gaps else ""
    expanded = " open" if len(rows) <= 12 else ""
    return f"""<details id="matrix"{expanded}>
<summary>Wheel inventory <small> · {len(rows)} wheels</small></summary>
<div class="matrix" role="region" tabindex="0" aria-label="Scrollable wheel inventory">
<table aria-label="Counts by artifact"><thead><tr><th scope="col">Wheel</th>{head}</tr></thead>
<tbody>{"".join(rows)}</tbody></table></div>
<p class="help">{note}Comparison uses individual paths and declarations, even when counts match.</p>
</details>"""


def _targets(ids: tuple[int, ...], wheels: tuple[Inventory, ...]) -> str:
    if len(ids) > 3 or not ids:
        return refs(ids)
    return ", ".join(f"W{i} <code>{escape(short_tag(wheels[i - 1]))}</code>" for i in ids)


def _finding(group: Group, wheels: tuple[Inventory, ...], *, expand: bool) -> str:
    title = quantity(group.kind, len(group.items))
    label = "Required" if group.required else "Review"
    status = '<span class="gap">' + label + "</span>"
    advice = ADVICE[group.kind]
    if group.allowed_reason:
        status = "<small>Allowed by policy</small>"
        advice = "Reason · " + escape(group.allowed_reason)
    present = _targets(group.present_in, wheels)
    missing = _targets(group.missing_from, wheels)
    items = "".join(f"<li><code>{escape(item)}</code></li>" for item in group.items)
    category = "Declarations"
    if group.kind == "script":
        category = "Paths under .data/scripts"
    elif group.kind == "extension":
        category = "Required extension names"
    elif group.kind in {"module", "stub", "typed-marker", "file"}:
        category = "Installed paths"
    return f"""<article>
<div class="row"><h3>{title}</h3>{status}</div>
<div class="pair"><span><b>Missing from</b> {missing}</span><span><b>Present in</b> {present}</span></div>
<details class="evidence"{" open" if expand else ""}><summary>{category}</summary>
<ul class="items">{items}</ul></details><p class="help">{advice}</p></article>"""


def _policy(report: Report) -> str:
    rows = []
    if report.missing_tags:
        items = "".join(f"<li><code>{escape(tag)}</code></li>" for tag in report.missing_tags)
        rows.append(f"<article><h3>Missing required tags</h3><ul>{items}</ul></article>")
    if report.unused_exceptions:
        items = "".join(
            f"<li>{escape(rule.kind)} · <code>{escape(rule.item)}</code>"
            f" · expected absent on <code>{escape(', '.join(rule.missing_on))}</code></li>"
            for rule in report.unused_exceptions
        )
        rows.append(f"""<article><h3>Stale exceptions</h3><ul>{items}</ul>
<p class="help">The observed absence no longer matches the policy. Review the affected wheels.</p></article>""")
    return "<section><h2>Policy checks</h2>" + "".join(rows) + "</section>" if rows else ""


def render_html(report: Report) -> str:
    """Render one self-contained document with no JavaScript or external resources."""
    name = escape(report.project)
    version = escape(report.version)
    result_class = "verdict" if report.needs_review else "verdict good"
    demo = '<p class="help">Synthetic demo</p>' if report.demo else ""
    findings = ""
    if report.groups:
        rows = "".join(
            _finding(group, report.wheels, expand=i < 4 and len(group.items) <= 40)
            for i, group in enumerate(report.groups)
        )
        findings = f'<section id="findings"><h2>Differences</h2>{rows}</section>'
    policy_note = (
        f"Required files · {len(report.require_files)}. Required tags · {len(report.require_tags)}."
        if report.require_files or report.require_tags or report.require_extensions
        else "No explicit files or tags required."
    )
    if report.require_extensions:
        policy_note += f" Required extensions · {len(report.require_extensions)}."
    tip = f'<p class="finding">{escape(highlight(report))}</p>' if report.differences else ""
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{name} {version} · WheelScope</title><style>{_CSS}</style></head>
<body><main id="top">
<header><h1>{name} <span>{version}</span></h1>
<div class="{result_class}">{overview(report)}</div></header>{demo}{tip}
<p class="help">{scope(report)}</p>
{_matrix(report)}{_policy(report)}{findings}
<footer><span>WheelScope {__version__} · {policy_note} File contents, native binaries and runtime behavior are outside this check.</span>
<a href="#top">Back to top ↑</a></footer></main></body></html>""".replace("##[", "&#35;&#35;[")
