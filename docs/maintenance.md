# Release and maintenance notes

## Current scope

Version 0.1.1 compares two or more wheels of one release. The current source tree has [nine published release examples](evidence.md) and a locally generated three-platform demo. [CI](https://github.com/checkmate94758/wheelscope/actions) checks installation, the command, standalone application and composite action. The [extension filename check](evidence.md#checking-a-compiled-extension) uses two additional PyArrow releases for manual verification. The historical replay is separate so normal CI does not repeatedly download third-party packages.

## Open questions

- Collect small examples of legitimate differences that are hard to express with an exact exception. Keep absence checks specific to a reviewed set of targets.
- Equivalent marker expressions can still differ after reordering. Add fixtures for real reports before changing normalization. Preserve distinctions such as `~=3.10` versus `~=3.10.0`.
- A raw script or entry point missing from every input is invisible. Evaluate explicit requirements for these if maintainers encounter this case. A fully missing platform already has `--require-tag`.
- A single surviving wheel produces an incomplete comparison. Do not infer that a multi-platform release is complete. Test new wheel formats and unusual build backends individually.
- Seek evidence that a check is useful over successive releases. Record reproducible reports and verification steps without treating examples as adoptions.

## Release checklist

1. Review the diff and update the version in `pyproject.toml` and `src/wheelscope/__init__.py`, example links, the changelog and this page. Confirm that source and dependency license files are present. Recheck upstream digests when changing the dependency pin.
2. From a clean checkout run the [development checks](../CONTRIBUTING.md). Build into a fresh output directory. This invokes pip to obtain build tools and the exact hash-pinned packaging wheel.
3. Install the built wheel in a fresh environment outside the source checkout. Test the demo, an intentional `--check` failure, malformed input, the example policy and all replay cases with the app. When changing exception handling, run the [psutil policy comparison](evidence.md#why-does-the-check-fail-when-the-wheels-match). When changing extension recognition, check the two PyArrow examples separately. Inspect the Markdown and HTML reports, including a narrow viewport.
4. Confirm the tested commit passed CI on each target. Inspect the release files for unexpected entries, paths and private data. Tag that exact commit. Attach the wheel, application and checksum file. Verify the public tag and asset digests. Keep release tags immutable.

```sh
python -m build
python -I scripts/build_zipapp.py dist/wheelscope.pyz
python -I -S dist/wheelscope.pyz --demo
python scripts/replay.py samples --app dist/wheelscope.pyz --download
cd dist
shasum -a 256 *.whl wheelscope.pyz > SHA256SUMS
```

To build the app without networking, add `--dependency /path/to/packaging-26.4-py3-none-any.whl`. The builder checks [the pinned digest](../scripts/bundle-requirements.txt) before reading the wheel, includes the dependency’s license files and refuses to replace an existing output. Source file order and timestamps are fixed. Compression libraries can differ across systems.

## Verify a download

With both release files and `SHA256SUMS` in one folder, run `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux. For a single download, compare `shasum -a 256 wheelscope.pyz` or PowerShell’s `Get-FileHash .\wheelscope.pyz -Algorithm SHA256` with the corresponding entry. Checksums detect corruption. Use a trusted source for the checksum file.
