# Changelog

## 0.1.1

- Read compressed compatibility tags in `WHEEL` headers, as found in Linux builds of pydantic-core 2.33.2 and Ruff 0.11.13. The full set of expanded combinations must still match the filename.
- Add [a reproducible Ruff example](docs/evidence.md#reviewing-a-windows-executable) that checks a Windows executable and its Unix counterparts with precise exceptions.

## 0.1.0

First public release.

- Compare one Python release across wheel targets. Report paths, raw scripts, entry points, dependencies, extras and Python constraints with present and absent wheel IDs.
- Require exact tags, import-root files and CPython extension names. Allow specific differences and flag stale exceptions.
- Run offline from a standalone Python file or installed CLI. Produce text, JSON, GitHub Markdown or self-contained HTML.
- Check a collected release in GitHub Actions and [replay six historical releases](docs/evidence.md).
