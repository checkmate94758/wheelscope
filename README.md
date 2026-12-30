# WheelScope

Find missing files in Python wheels **before publishing to PyPI**. Compare the Windows, Linux and macOS builds of one release, even if you have no previous version or trusted reference wheel.

A build can pass its tests and leave out a module, a type stub or a command. For every difference, WheelScope lists which wheels include the item and which ones omit it. It also compares dependency declarations, including environment markers.

## Try it

[Download wheelscope.pyz](https://github.com/checkmate94758/wheelscope/releases/download/v0.1.1/wheelscope.pyz) from the [release with checksums](https://github.com/checkmate94758/wheelscope/releases/tag/v0.1.1). Use Python 3.10 or newer. The file includes its dependency.

```sh
python3 wheelscope.pyz --demo
python3 wheelscope.pyz --demo -f html > demo.html
```

On Windows use `py` in place of `python3`. Already using uv? The [release notes](https://github.com/checkmate94758/wheelscope/releases/tag/v0.1.1) include a one-line `uvx` command.

The demo builds three tiny wheels locally. Open `demo.html` or [read the report](examples/report.md) to see two type stubs and a command missing from the Windows build.

[Report a missed file, unexpected difference or setup problem](https://github.com/checkmate94758/wheelscope/issues/new?template=report.md). A public PyPI filename or a small example helps. Keep private packages and reports off GitHub.

## Check your release

Put at least two `.whl` files for **one project and version** directly in `dist/`. A source archive alongside them is fine. The comparison stays offline and never installs or executes the wheels.

```sh
python3 wheelscope.pyz dist/
python3 wheelscope.pyz dist/ -f html > report.html
```

Open `report.html` in a browser. Here is a [reproducible comparison](docs/evidence.md) of three published Numba 0.66.0 wheels. The Windows wheel has all 735 Python modules, but lacks the 13 type stubs in both other builds.

![Numba 0.66.0 report showing 13 type stubs on macOS and Linux and zero on Windows](docs/numba.jpg)

[See all 24 builds](docs/evidence.md#when-only-two-windows-builds-differ) · [Repeat the comparison](docs/evidence.md#repeat-the-numba-comparison) · [中文快速入门](docs/zh-CN.md)

## Catch a missing build

Comparing the files you received cannot reveal a build that never arrived. Declare what you expect. Replace the example tag and path with your own.

```sh
python3 wheelscope.pyz dist/ --check --require-tag cp312-cp312-win_amd64 --require-file my_package/py.typed
```

For a compiled CPython module, use its path without a platform suffix. For example, `python3 wheelscope.pyz dist/ --check --require-extension pyarrow/_orc` looks for a matching `.pyd` or `.so` filename in each wheel. [See a real Windows example](docs/evidence.md#checking-a-compiled-extension).

Each option is repeatable. Tags match exact expanded wheel tags, not the compatibility of the current machine. A required file is checked even if it is missing everywhere.

By default a completed comparison returns `0`. Add `--check` to return `1` when review is needed. Invalid or incomplete input returns `2` in either mode. [A small JSON policy](docs/usage.md#intentional-differences) can document specific exceptions. If an exception stops matching, it comes up for review again.

## GitHub Actions

Run this in the job that collects your wheels, after downloading them into one directory and before uploading to PyPI. The default is a report in the job summary.

```yaml
- uses: checkmate94758/wheelscope@v0.1.1
  with:
    path: dist
```

The action needs Python 3.10+, pip, Bash and access to PyPI for a pinned dependency. It needs no write permissions or API keys. Set `check: 'true'` to stop the job on unapproved differences. [Integration details and a cibuildwheel example](docs/usage.md#github-actions) include an offline alternative.

## Scope

- Checks import paths ending in `.py` or `.pyi`, `py.typed`, raw script paths, entry points, dependencies, extras and Python constraints. Add exact package data paths with `--require-file`.
- Reports differences even when most wheels omit an item. Platform differences can be intentional.
- Checks extension filenames only when requested. Skips file contents, native code, ABI compatibility and runtime behavior. Keep testing installed wheels on each target. Review reports for private filenames and metadata before sharing.

[CLI, policies and JSON](docs/usage.md) · [Public release examples](docs/evidence.md) · [Contributing](CONTRIBUTING.md) · [MIT license](LICENSE)
