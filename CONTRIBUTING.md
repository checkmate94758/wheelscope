# Contributing

A small, reproducible example is the easiest way to improve a release check. For a false positive or missed difference, include the WheelScope and Python versions, the exact command with private values removed, the observed result and what the build was meant to contain. Public PyPI filenames or a tiny synthetic fixture are usually enough. See [security and privacy](SECURITY.md) before sharing artifacts.

## Local development

Use a fresh virtual environment with Python 3.10 or later. The following commands use a POSIX shell. On Windows use `py -m venv .venv` and activate it with `.venv\Scripts\Activate.ps1` in PowerShell.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e . ruff==0.17.8 mypy==2.5.0 build==1.6.1
python -m unittest discover -s tests -v
ruff check src scripts tests
ruff format --check src scripts tests
mypy src scripts tests
wheelscope --demo
```

Unit tests build synthetic archives and run without external services. The [historical replay](docs/evidence.md) is optional. No third-party wheels belong in the repository.

## Design

- `archive.py` reads the index and selected metadata. `metadata.py` normalizes declarations without evaluating markers against the build host.
- `compare.py` represents each item’s presence across sorted wheel filenames. `policy.py` validates explicit requirements and per-item exceptions.
- `cli.py` owns exit codes. `output.py` and `html_report.py` render the same report. `demo.py` creates real synthetic wheel files.
- `scripts/build_zipapp.py` builds the downloadable application and lists its source modules explicitly. Update that list if you add a module.

Include a regression test with behavior changes. Keep the offline path independent of network access. Preserve stable JSON semantics or change the schema version and document the migration. Check the [release checklist](docs/maintenance.md) before tagging.
