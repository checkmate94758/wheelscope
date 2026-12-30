## WheelScope · atlas-demo 1.4.0 · 3 wheels · Synthetic demo

**3 items to review**

2 type stubs and 1 entry point missing from W3 (py3-none-win&#95;amd64).

Checked 6 paths and 3 declarations across the supplied wheels.
Report only. Use --check to exit 1 when review is needed.

### Compared wheels

- W1  `atlas_demo-1.4.0-py3-none-macosx_11_0_arm64.whl`
- W2  `atlas_demo-1.4.0-py3-none-manylinux_2_17_x86_64.whl`
- W3  `atlas_demo-1.4.0-py3-none-win_amd64.whl`

### Review · 2 type stubs

Missing from W3 · Present in W1, W2

- atlas/cli.pyi
- atlas/map.pyi

Check that the build backend includes .pyi files on every target.

### Review · 1 entry point

Missing from W3 · Present in W1, W2

- console&#95;scripts / atlas = atlas.cli&#58;main

Compare the scripts and plugins declared by each build.

Platform differences can be intentional. File contents and native binaries are not compared.
Use --require-tag for a missing build or --require-file for a file absent everywhere.
