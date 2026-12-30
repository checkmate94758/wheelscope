# Using WheelScope

## Choose an installation

With Python 3.10 or newer, [download wheelscope.pyz](https://github.com/checkmate94758/wheelscope/releases/download/v0.1.1/wheelscope.pyz) and run `python3 wheelscope.pyz --help`. For an isolated comparison, `python3 -I -S wheelscope.pyz --demo` skips user paths and site packages. On Windows use `py` in place of `python3`.

For a permanent command, install the [wheel from the same release](https://github.com/checkmate94758/wheelscope/releases/tag/v0.1.1) in a virtual environment. This installs `packaging>=26.4` if needed.

```sh
python3 -m pip install ./wheelscope-0.1.1-py3-none-any.whl
wheelscope --version
wheelscope --demo
```

From a source checkout, `python3 -m pip install .` also provides `wheelscope` and `python3 -m wheelscope`. The CLI does no networking during comparisons. See [release checks](maintenance.md) for checksum verification.

## Pick a release

Pass a directory, several directories, or explicit wheel filenames. WheelScope looks directly inside each directory, never recurses, and ignores other extensions. Each directory must contain a wheel. Supply 2–512 wheels from one project and version. Repeated artifact names and equivalent duplicate build targets are rejected. Use a clean directory per release so an older artifact cannot mask a missing target.

```sh
wheelscope dist/
wheelscope linux/ macos/ windows/ -f html > report.html
wheelscope a/pkg-1-py3-none-win_amd64.whl b/pkg-1-py3-none-any.whl -f json
```

The first wheel in filename order is W1. The numbers in a report refer only to its own inventory. Each difference is an individual item, even when it is absent on several targets. A changed dependency or command target can produce two entries, one for each declaration.

| Exit | Meaning |
| --- | --- |
| `0` | Completed. In report-only mode, read the report to see differences. With `--check`, no review is needed. |
| `1` | `--check` found unapproved differences, missing required tags or stale exceptions. A full report is still available in JSON or HTML. |
| `2` | Bad arguments, invalid or unsupported artifacts, or an incomplete comparison. Check stderr and do not rely on redirected output. |

## What is compared

| Kind | Compared item |
| --- | --- |
| `module`, `stub`, `typed-marker` | Paths ending in `.py` or `.pyi` and files named `py.typed` |
| `file` | Other exact paths requested via `--require-file` or `require_files` |
| `extension` | A CPython extension stem explicitly requested with `--require-extension` or `require_extensions` |
| `script` | The relative path under a wheel’s `.data/scripts/` |
| `entry-point` | Group, case-sensitive name, object target and any legacy extras from `entry_points.txt` |
| `requires-dist` | Each normalized dependency declaration, including extras, constraints and environment markers |
| `requires-python`, `extra` | The declared Python constraint and individual provided extras |

Import paths use the wheel root and the installed locations of `.data/purelib` and `.data/platlib`. Names are case sensitive. A release containing only binaries and no comparable items needs an explicit file, extension or tag requirement.

Dependency names and extras are normalized. Ordinary versions such as `>=4.7` and `>=4.7.0` compare equally. Precision is preserved in `~=`, wildcard and arbitrary equality constraints. Markers are compared across declarations without evaluating them against the host. Reordering equivalent boolean expressions can still produce a difference. A conditional dependency declared consistently in every wheel produces no difference.

The tool cannot determine which wheel is right. A changed file with the same path, native library behavior, actual package installation and runtime imports are outside its scope. See [input limits and privacy](../SECURITY.md).

## Set release requirements

The line continuations below are for POSIX shells. On Windows, join the lines with spaces and drop the backslashes.

```sh
wheelscope dist/ --check \
  --require-tag cp312-cp312-win_amd64 \
  --require-tag cp312-cp312-macosx_11_0_arm64 \
  --require-file library/py.typed \
  --require-file library/templates/index.html
```

Use each **exact expanded tag** in `python-abi-platform` form. A wheel tagged `py2.py3-none-any` supplies both `py2-none-any` and `py3-none-any`. WheelScope does not infer that a universal, `abi3` or newer platform wheel covers a different exact tag. Build your expected list from your release plan, independently of the files received.

The [wheel specification](https://packaging.python.org/en/latest/specifications/binary-distribution-format/#file-contents) describes expanded `Tag` headers. For compatibility with existing builds, WheelScope also reads [compressed tags](https://packaging.python.org/en/latest/specifications/platform-compatibility-tags/#compressed-tag-sets) in these headers. It compares the full set of combinations with the filename. The limit of 1,024 expansions applies across all headers before deduplication.

Use `/` in import-root paths, without globs, leading `./` or a wheel name. Required files must appear in every wheel. This covers a template or typing marker missing everywhere. A raw script, plugin or dependency omitted everywhere cannot be inferred by this comparison.

### Require an extension on every target

The same compiled module can have different filenames on Windows, macOS and Linux. Specify its case-sensitive path from the import root without the platform suffix. Separate Python identifiers with `/`. Use `--require-file` for an exact filename.

```sh
wheelscope dist/ --check --require-extension my_package/_core
```

An equivalent policy for the example project is

```json
{"project": "my-package", "require_extensions": ["my_package/_core"]}
```

This checks for common [CPython extension filenames](https://docs.python.org/3/c-api/extension-modules.html). It never opens the native library. A pure Python fallback, a stub or a DLL with the same stem does not satisfy the request. Several matching filenames count once.

| Target | Examples for `my_package/_core` |
| --- | --- |
| Windows | `my_package/_core.pyd`, `my_package/_core.cp311-win_amd64.pyd` |
| macOS | `my_package/_core.cpython-311-darwin.so` |
| Linux | `my_package/_core.cpython-311-x86_64-linux-gnu.so` |
| macOS or Linux | `my_package/_core.so`, `my_package/_core.abi3.so`, `my_package/_core.abi3t.so` |

The check uses the target wheel tags, independent of the machine running WheelScope. A universal `any` wheel cannot satisfy a native requirement. Unrecognized platform families, mixed OS tags or non-CPython interpreter tags other than generic Python tags stop the extension check. Without a requirement, these restrictions do not apply.

The check catches some visibly incompatible filenames, such as a Darwin suffix in a Linux wheel. It does not verify architecture, ABI, library dependencies, actual imports or implementation quality. Unusual build backends may use unrecognized suffixes. Review [the PyArrow example](evidence.md#checking-a-compiled-extension) before requiring a feature that is optional on some platforms.

## Intentional differences

Use one explicitly named UTF-8 JSON policy. Its `project` field is required. CLI requirements are added to the policy. Use `require_extensions` for extension names you need on every target. The [working demo policy](../examples/policy.json) requires three targets and two files and allows only a missing Windows command. Run this example from the repository root, or download that policy and substitute its path.

```sh
wheelscope --demo --policy examples/policy.json --check
```

Expect exit `1` because the two missing Windows stubs still need review. To approve an intentional difference in your own release, copy its exact `kind` and an item from the JSON report, inspect the absent wheels and specify their complete expanded tags. Record a short reason without secrets.

```json
{
  "project": "atlas-demo",
  "allow": [
    {
      "kind": "entry-point",
      "item": "console_scripts / atlas = atlas.cli:main",
      "missing_on": ["py3-none-win_amd64"],
      "reason": "The example CLI is intended for macOS and Linux only."
    }
  ]
}
```

One exception covers one item. All listed tags must exist. They must identify exactly the affected wheels and include every tag on those wheels. An exception cannot hide an inconsistent rebuild that shares a tag with a wheel containing the item. Required files and extension names cannot be waived. Delete obsolete exceptions when a gap closes. If a gap grows or disappears, `--check` returns `1` until you review the policy. Keep the policy in trusted version control, separate from unreviewed artifacts.

If a Windows script ends in `.exe` and its Unix counterpart has no suffix, check that each target actually ships its intended command. [The Ruff example](evidence.md#reviewing-a-windows-executable) shows how to approve these two paths and keep detecting a missing command.

If all checked items match but `--check` exits 1, look for missing tags and stale exceptions. [Replay two psutil releases](evidence.md#why-does-the-check-fail-when-the-wheels-match) to see how to retire obsolete exceptions while keeping required platforms.

## GitHub Actions

Insert the check between [collecting cibuildwheel artifacts](https://cibuildwheel.pypa.io/en/stable/deliver-to-pypi/) and publishing. This example assumes each build uploaded an artifact named `wheels-*` with unique wheel filenames at its root. Avoid merging colliding names, as an earlier file could be overwritten before the comparison.

```yaml
jobs:
  compare:
    needs: build_wheels
    permissions:
      contents: read
    runs-on: ubuntu-latest
    steps:
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: '3.13'
      - uses: actions/download-artifact@9000827ccba6bdab643e8b6fd33ac0654aef8333 # v8.0.2
        with:
          pattern: wheels-*
          path: dist
          merge-multiple: true
      - uses: checkmate94758/wheelscope@v0.1.1
        with:
          path: dist
          check: 'true'
```

Make your publish job depend on `compare`. To start in report-only mode, remove `check`. An invalid input still fails the action. The action’s `exit-code` output records the CLI status when it runs and is empty if setup fails.

To add `policy: release.json`, check out a trusted policy before this step. Pin actions to reviewed commit SHAs in protected release workflows and keep publishing credentials out of comparison jobs. For self-hosted runners confirm compatibility with the versions of [setup-python](https://github.com/actions/setup-python) and [download-artifact](https://github.com/actions/download-artifact).

The action builds a temporary app using Bash, Python and pip, with a [pinned, hash-checked dependency](../scripts/bundle-requirements.txt) fetched from PyPI. It appends a Markdown report to the GitHub job summary, which can be public. To work offline, place a verified `wheelscope.pyz` on the runner ahead of time and use a shell step instead.

```yaml
- name: Check wheels
  shell: bash
  run: python -I -S wheelscope.pyz dist/ --check -f markdown >> "$GITHUB_STEP_SUMMARY"
```

## Read JSON

```sh
wheelscope --demo -f json > result.json
```

Check the exit code and `schema_version` first. In version 1, `summary.needs_review` is independent of `--check`. `summary.differences` counts unapproved items. `summary.allowed` counts approved items. `checked` counts distinct comparison items per kind across the release, including explicit requirements. `wheels` lists one-based IDs, filenames, expanded tags and observed counts.

Each object in `groups` contains a `kind`, `items` sharing an absence pattern, `present_in` and `missing_from` ID lists, a `required` flag and an `allowed_reason` string or null. Inspect `missing_tags` and `unused_exceptions` even when `groups` is empty. Text and Markdown show up to 50 groups and 30 entries per group. Large Markdown summaries shrink to a short notice. JSON and HTML include every group.

## If a check fails

- **No wheels found** — inspect the artifact layout. With separate download folders, pass each directory explicitly to the CLI.
- **Mixed projects or versions** — separate release outputs and remove old artifacts from the selection.
- **Wheel N in filename order** — inspect that wheel’s filename and metadata. Rebuild malformed files using the packaging backend. Renaming an archive alone can make it disagree with its internal tags.
- **Unexpected differences** — compare build dependencies, package discovery and generated files on the named target. Rebuild, rerun the comparison, and test an actual installation on that platform.
