## WheelScope · numba 0.66.0 · 3 wheels

**13 items to review**

13 type stubs missing from W3 (cp311-cp311-win&#95;amd64).

Checked 750 paths and 3 declarations across the supplied wheels.
Report only. Use --check to exit 1 when review is needed.

### Compared wheels

- W1  `numba-0.66.0-cp311-cp311-macosx_12_0_arm64.whl`
- W2  `numba-0.66.0-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W3  `numba-0.66.0-cp311-cp311-win_amd64.whl`

### Review · 13 type stubs

Missing from W3 · Present in W1, W2

- numba/&#95;dispatcher.pyi
- numba/&#95;helperlib.pyi
- numba/core/ccallback.pyi
- numba/core/decorators.pyi
- numba/core/dispatcher.pyi
- numba/core/extending.pyi
- numba/core/types/&#95;&#95;init&#95;&#95;.pyi
- numba/core/types/abstract.pyi
- numba/core/types/function&#95;type.pyi
- numba/core/types/functions.pyi
- numba/np/ufunc/dufunc.pyi
- numba/np/ufunc/gufunc.pyi
- numba/np/ufunc/ufunc&#95;base.pyi

Check that the build backend includes .pyi files on every target.

Platform differences can be intentional. File contents and native binaries are not compared.
Use --require-tag for a missing build or --require-file for a file absent everywhere.
