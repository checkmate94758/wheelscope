# Handling artifacts and reports

Use the latest release on a supported Python runtime. The CLI reads local archives without extracting, importing or executing their code. It does not follow dependency URLs or send telemetry. The GitHub Action downloads a pinned dependency and puts results in the job summary. The separate sample replay script contacts PyPI’s file host only with `--download`.

Treat all artifacts as untrusted. Run checks in an isolated, unprivileged job with no secrets, no publishing credentials and resource limits. Keep inputs in a stable, trusted directory and supply policies independently of incoming artifacts. Avoid running scripts, installing software or loading a policy from an unreviewed checkout in a privileged workflow.

Reports include project names, filenames, paths inside wheels, selected metadata and exception reasons. These can contain private information. Review them before publishing. The command rejects direct URL requirements. The HTML report uses no JavaScript or external resources.

## Limits

- Only ordinary single-volume stored or deflated ZIP wheels with version 1.0 wheel metadata are supported. Each may have up to 65,535 archive entries, 8 MiB of central directory and 1,024 expanded tags. Symlinks and special members are rejected.
- Size limits are 64 KiB for `WHEEL`, 4 MiB for `METADATA`, 1 MiB for `entry_points.txt` and 256 KiB for a JSON policy. Highly compressed metadata can also exceed the reader’s safety limits.
- A comparison accepts 2–512 wheels, up to two million observed paths, facts and tags, 100,000 distinct comparison items, 16 MiB of distinct labels and expanded tags, and one million wheel/group combinations. Large outputs can consume additional memory.
- This is a comparison of selected paths and declarations. It does not verify all payload bytes, `RECORD`, signatures, ABI, package safety or successful installation. Run the usual integrity, build and installation checks separately.

## Reporting a problem

If the repository’s Security tab offers **Report a vulnerability**, use that private channel. Otherwise open a [minimal issue](https://github.com/checkmate94758/wheelscope/issues/new) asking for a private reporting channel. Do not post sensitive reproductions, working credentials, private wheels or private reports publicly.
