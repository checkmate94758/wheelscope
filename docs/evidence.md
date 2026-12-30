# Replaying published Python wheels

These are small selections from six releases. The [manifest](../examples/releases.json) lists all 17 artifact URLs, byte sizes, SHA-256 digests and expected findings. The examples show what WheelScope detects. They imply neither current defects nor endorsement or adoption by the projects.

| Published release | Sample | Result |
| --- | --- | --- |
| [Numba 0.66.0](https://pypi.org/project/numba/0.66.0/#files) | CPython 3.11, macOS arm64, Linux x86-64, Windows x64 | The Windows wheel omits 13 `.pyi` files present in both others. [Report](../examples/numba.md) · [Upstream issue](https://github.com/numba/numba/issues/10687) · [Fix](https://github.com/numba/numba/pull/10691) |
| [OpenShell 0.0.54](https://pypi.org/project/openshell/0.0.54/#files) | macOS arm64, Linux arm64 and x86-64 | Both Linux wheels omit the same eight modules and four stubs found on macOS. [Upstream issue](https://github.com/ai-openshell/openshell/issues/1705) · [Fix](https://github.com/ai-openshell/openshell/pull/2029) |
| [scrapy-rss 0.1.9](https://pypi.org/project/scrapy-rss/0.1.9/#files) | `py33` and `py38` | The checked paths match. Four dependency declarations differ. [Poetry discussion](https://github.com/python-poetry/poetry/issues/2401) |
| [Numba 0.68.1](https://pypi.org/project/numba/0.68.1/#files) | CPython 3.11, same three platform families | No differences in the checked items |
| [orjson 3.13.0](https://pypi.org/project/orjson/3.13.0/#files) | Four CPython 3.11 wheels across macOS, Linux and Windows | No differences in the checked items |
| [charset-normalizer 3.5.3](https://pypi.org/project/charset-normalizer/3.5.3/#files) | CPython 3.11, Linux and Windows x86-64 | No differences in the checked items |

The OpenShell case explains why WheelScope never takes a majority vote. The two Linux artifacts agree with each other, yet both lack files. For scrapy-rss, `py33` declares `scrapy<1.5.0`, `pyopenssl<17.3.0` and `cryptography<2.0`, while `py38` declares `scrapy>=1.3.1`. The report normalizes trailing zeros. The difference matters to dependency selection even when paths match.

## When only two Windows builds differ

We also checked [all 24 Numba 0.66.0 wheels](../examples/numba-matrix.md) listed by [PyPI for that release](https://pypi.org/pypi/numba/0.66.0/json). Only the Windows x64 builds for CPython 3.10 and 3.11 omitted the 13 stubs. The other four Windows builds contained them. A single blanket exception for Windows would be too broad.

The full report is a separate snapshot. To reproduce it, place all 24 wheels for this version in a fresh directory and run `python3 wheelscope.pyz directory/ -f markdown`. The smaller replay below needs only three wheels.

## Repeat the Numba comparison

From a checkout of this repository, place [wheelscope.pyz](https://github.com/checkmate94758/wheelscope/releases/download/v0.1.0/wheelscope.pyz) in the repository root. Use a fresh directory for samples. This example downloads about 9.3 MB from PyPI’s file host.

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

The first command fetches missing samples only. All six together total 75,043,923 bytes. For a small first check, select `--case scrapy-rss-0.1.9` to fetch just 26,901 bytes. The second command is offline. You may also omit `--app` to run the local source tree with its dependency installed.

The replay checks the size and digest of every artifact, rejects unexpected wheels in each case directory and runs the real CLI. It does not install the samples. A `PASS` means the wheel identities, differences, affected wheels and exit status agree with the manifest. For the first three cases this includes a `--check` exit of `1`. A missing or changed upstream file requires review. A clean report says nothing about unchecked files, runtime compatibility or unexamined platforms.
