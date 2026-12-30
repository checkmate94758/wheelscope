# Changelog

## 0.1.0

First public release.

- Compare one Python release across wheel targets. Report paths, raw scripts, entry points, dependencies, extras and Python constraints with present and absent wheel IDs.
- Require exact tags, import-root files and CPython extension names. Allow specific differences and flag stale exceptions.
- Run offline from a standalone Python file or installed CLI. Produce text, JSON, GitHub Markdown or self-contained HTML.
- Check a collected release in GitHub Actions and [replay six historical releases](docs/evidence.md).
