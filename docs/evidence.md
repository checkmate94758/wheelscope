# Replaying published Python wheels

These are small selections from nine releases. The [manifest](../examples/releases.json) lists all 26 artifact URLs, byte sizes, SHA-256 digests and expected findings. The examples show what WheelScope detects. They imply neither current defects nor endorsement or adoption by the projects.

| Published release | Sample | Result |
| --- | --- | --- |
| [Numba 0.66.0](https://pypi.org/project/numba/0.66.0/#files) | CPython 3.11, macOS arm64, Linux x86-64, Windows x64 | The Windows wheel omits 13 `.pyi` files present in both others. [Report](../examples/numba.md) · [Upstream issue](https://github.com/numba/numba/issues/10687) · [Fix](https://github.com/numba/numba/pull/10691) |
| [OpenShell 0.0.54](https://pypi.org/project/openshell/0.0.54/#files) | macOS arm64, Linux arm64 and x86-64 | Both Linux wheels omit the same eight modules and four stubs found on macOS. [Upstream issue](https://github.com/ai-openshell/openshell/issues/1705) · [Fix](https://github.com/ai-openshell/openshell/pull/2029) |
| [scrapy-rss 0.1.9](https://pypi.org/project/scrapy-rss/0.1.9/#files) | `py33` and `py38` | The checked paths match. Four dependency declarations differ. [Poetry discussion](https://github.com/python-poetry/poetry/issues/2401) |
| [Numba 0.68.1](https://pypi.org/project/numba/0.68.1/#files) | CPython 3.11, same three platform families | No differences in the checked items |
| [orjson 3.13.0](https://pypi.org/project/orjson/3.13.0/#files) | Four CPython 3.11 wheels across macOS, Linux and Windows | No differences in the checked items |
| [charset-normalizer 3.5.3](https://pypi.org/project/charset-normalizer/3.5.3/#files) | CPython 3.11, Linux and Windows x86-64 | No differences in the checked items |
| [Ruff 0.11.13](https://pypi.org/project/ruff/0.11.13/#files) | Python 3, macOS arm64, Linux x86-64, Windows x64 | The Windows script has an `.exe` suffix. [Example policy](../examples/ruff-policy.json) |
| [psutil 7.0.0](https://pypi.org/project/psutil/7.0.0/#files) | abi3, macOS arm64, Linux x86-64, Windows x64 | Seven optional dependency declarations appear only in the Windows sample. |
| [psutil 7.1.0](https://pypi.org/project/psutil/7.1.0/#files) | Same three targets | All checked items match. [The old policy needs review](#why-does-the-check-fail-when-the-wheels-match). |

The OpenShell case explains why WheelScope never takes a majority vote. The two Linux artifacts agree with each other, yet both lack files. For scrapy-rss, `py33` declares `scrapy<1.5.0`, `pyopenssl<17.3.0` and `cryptography<2.0`, while `py38` declares `scrapy>=1.3.1`. The report normalizes trailing zeros. The difference matters to dependency selection even when paths match.

## When only two Windows builds differ

We also checked [all 24 Numba 0.66.0 wheels](../examples/numba-matrix.md) listed by [PyPI for that release](https://pypi.org/pypi/numba/0.66.0/json). Only the Windows x64 builds for CPython 3.10 and 3.11 omitted the 13 stubs. The other four Windows builds contained them. A single blanket exception for Windows would be too broad.

The full report is a separate snapshot. To reproduce it, place all 24 wheels for this version in a fresh directory and run `python3 wheelscope.pyz directory/ -f markdown`. The smaller replay below needs only three wheels.

## Checking a compiled extension

In [an earlier Windows report](https://github.com/apache/arrow/issues/24042), importing PyArrow's ORC support failed. [Arrow's maintainers](https://github.com/apache/arrow/issues/37381) later [enabled ORC for Windows wheels](https://github.com/apache/arrow/pull/40609). This is an example of a platform feature difference. Release requirements determine whether it matters.

We checked two releases independently. For each version we verified the sizes and SHA-256 digests of three CPython 3.11 wheels against PyPI. We also inspected their archive listings independently of WheelScope.

| Required stem `pyarrow/_orc` | macOS arm64 | Linux x86-64 | Windows x64 | Check |
| --- | --- | --- | --- | --- |
| [15.0.2](https://pypi.org/project/pyarrow/15.0.2/#files) | .so present | .so present | No matching .pyd | [1 item to review](../examples/pyarrow.md) |
| [16.0.0](https://pypi.org/project/pyarrow/16.0.0/#files) | .so present | .so present | .pyd present | Checked items match |

The path `pyarrow/orc.py` was present in all six. In 16.0.0 the Windows wheel also had `pyarrow/_orc.cp311-win_amd64.pyd`. The filename check says nothing about whether Python can load the library. See [supported suffixes and limits](usage.md#require-an-extension-on-every-target).

To repeat this optional check, download the wheels below from PyPI's file host into separate directories named for each version. Keep the original filenames. The six files total about 180 MB and are separate from the smaller replay suite.

| File | Bytes |
| --- | ---: |
| [pyarrow-15.0.2-cp311-cp311-macosx_11_0_arm64.whl](https://files.pythonhosted.org/packages/47/cb/be17c4879e60e683761be281d955923d586a572fbc2503e08f08ca713349/pyarrow-15.0.2-cp311-cp311-macosx_11_0_arm64.whl) | 24,217,346 |
| [pyarrow-15.0.2-cp311-cp311-manylinux_2_28_x86_64.whl](https://files.pythonhosted.org/packages/61/94/0b28417737ea56a4819603c0024c8b24365f85154bb938785352e09bea55/pyarrow-15.0.2-cp311-cp311-manylinux_2_28_x86_64.whl) | 38,346,410 |
| [pyarrow-15.0.2-cp311-cp311-win_amd64.whl](https://files.pythonhosted.org/packages/96/2f/0092154f3e1ebbc814de1f8a9075543d77a7ecc691fbad407df174799abe/pyarrow-15.0.2-cp311-cp311-win_amd64.whl) | 24,799,922 |
| [pyarrow-16.0.0-cp311-cp311-macosx_11_0_arm64.whl](https://files.pythonhosted.org/packages/75/97/5c1e0169ea1ee22f675801956682ef44731c0ccf1c0361a37e9701f46107/pyarrow-16.0.0-cp311-cp311-macosx_11_0_arm64.whl) | 25,991,316 |
| [pyarrow-16.0.0-cp311-cp311-manylinux_2_28_x86_64.whl](https://files.pythonhosted.org/packages/d5/73/d5588e2bd671aabe02e1e11b12966fa1a066767b20340885964f5d4e1862/pyarrow-16.0.0-cp311-cp311-manylinux_2_28_x86_64.whl) | 40,766,741 |
| [pyarrow-16.0.0-cp311-cp311-win_amd64.whl](https://files.pythonhosted.org/packages/51/e6/83d51c9822ea0232548f73e39bc25e9a4b658422100d5b23d7abc9e871b0/pyarrow-16.0.0-cp311-cp311-win_amd64.whl) | 25,875,894 |

```sh
python3 wheelscope.pyz 15.0.2/ --check --require-extension pyarrow/_orc
python3 wheelscope.pyz 16.0.0/ --check --require-extension pyarrow/_orc
```

The first command should exit 1 and the second should exit 0. Run them separately if your shell stops on a failed check.

## Reviewing a Windows executable

The three Ruff wheels in this example put a command in `.data/scripts/`. Windows has `ruff.exe`. Linux and macOS have `ruff`. WheelScope compares the exact paths, so both names appear in the report. It cannot tell whether the commands behave the same.

From a checkout with `wheelscope.pyz` in the repository root, download the three pinned wheels (about 34 MB), then run the check with the [example policy](../examples/ruff-policy.json).

```sh
python3 scripts/replay.py samples --case ruff-0.11.13 --download --app wheelscope.pyz
python3 wheelscope.pyz samples/ruff-0.11.13/
python3 wheelscope.pyz samples/ruff-0.11.13/ --policy examples/ruff-policy.json --check
```

Without the policy there are two items to review. With it, both paths remain visible as allowed differences and the check exits 0. If the Windows command disappears entirely, its exception is now unused and the check fails. If the entire Windows wheel is missing, the required tag catches that too.

The Linux wheel lists two manylinux aliases on one `Tag` line. The [same header style](https://pypi.org/project/pydantic-core/2.33.2/#files) occurs in the CPython 3.12 manylinux x86-64 build of pydantic-core 2.33.2. WheelScope 0.1.0 rejected these examples. Starting in 0.1.1 the [expanded tags](usage.md#set-release-requirements) match their filenames.

## Why does the check fail when the wheels match?

An old exception can outlive the difference it allowed. In psutil 7.0.0, the Windows wheel has four extra declarations for `dev` and three for `test`. Our [example policy](../examples/psutil-7.0.0-policy.json) accepts those exact differences and requires all three targets. It is a teaching example, independent of psutil's own release process.

In 7.1.0 the three wheels share the same declarations. For example, each now declares `pyreadline` for the `dev` extra with an `os_name == "nt"` condition. Other declarations changed too, and `pdbpp` is gone. Identical declarations can still lead to different installations.

From the current repository root with `wheelscope.pyz` alongside the README, fetch the six pinned samples (1.55 MB). The replay checks each version separately, without a policy.

```sh
python3 scripts/replay.py samples --case psutil-7.0.0 --download --app wheelscope.pyz
python3 scripts/replay.py samples --case psutil-7.1.0 --download --app wheelscope.pyz
```

Apply the same policy to both releases. Run these commands separately in a shell that stops on errors.

```sh
python3 wheelscope.pyz samples/psutil-7.0.0 --policy examples/psutil-7.0.0-policy.json --check
python3 wheelscope.pyz samples/psutil-7.1.0 --policy examples/psutil-7.0.0-policy.json --check
```

| Input | Without a policy, with `--check` | With the 7.0.0 policy and `--check` |
| --- | --- | --- |
| 7.0.0 | Exit 1 · seven differences | Exit 0 · seven allowed |
| 7.1.0 | Exit 0 · no differences | Exit 1 · seven stale exceptions |

For 7.1.0, review the metadata first. Then save a copy of the policy as `reviewed.json`, replace the `allow` array with `[]` and keep `project` and `require_tags`. Run `python3 wheelscope.pyz samples/psutil-7.1.0 --policy reviewed.json --check`. It should exit 0. If a platform goes missing or an old difference returns, the revised policy will flag it.

## Repeat the Numba comparison

From a checkout of this repository, place [wheelscope.pyz](https://github.com/checkmate94758/wheelscope/releases/download/v0.1.1/wheelscope.pyz) in the repository root. Use a fresh directory for samples. This example downloads about 9.3 MB from PyPI’s file host.

```sh
python3 scripts/replay.py samples --case numba-0.66.0 --download --app wheelscope.pyz
python3 wheelscope.pyz samples/numba-0.66.0 -f html > report.html
```

Open `report.html` to see the [example report](numba.jpg). To compare against the later Numba release, use `--case numba` and inspect `samples/numba/`.

## Replay all cases

```sh
python3 scripts/replay.py samples --download --app wheelscope.pyz
python3 scripts/replay.py samples --app wheelscope.pyz
```

The first command fetches missing samples only. All nine together total 110,132,472 bytes. For a small first check, select `--case scrapy-rss-0.1.9` to fetch just 26,901 bytes. The second command is offline. You may also omit `--app` to run the local source tree with its dependency installed.

The replay checks the size and digest of every artifact, rejects unexpected wheels in each case directory and runs the real CLI. It does not install the samples. A `PASS` means the wheel identities, differences, affected wheels and exit status agree with the manifest. For samples with expected differences this includes a `--check` exit of `1`. A missing or changed upstream file requires review. A clean report says nothing about unchecked files, runtime compatibility or unexamined platforms.
