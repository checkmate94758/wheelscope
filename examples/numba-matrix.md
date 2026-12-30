## WheelScope · numba 0.66.0 · 24 wheels

**13 items to review**

13 type stubs missing from 2 of 24 wheels (W4 cp310-cp310-win&#95;amd64, W8 cp311-cp311-win&#95;amd64).

Checked 750 paths and 3 declarations across the supplied wheels.
Report only. Use --check to exit 1 when review is needed.

### Review · 13 type stubs

Missing from W4, W8 · Present in W1–W3, W5–W7, W9–W24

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

### Compared wheels

- W1  `numba-0.66.0-cp310-cp310-macosx_12_0_arm64.whl`
- W2  `numba-0.66.0-cp310-cp310-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W3  `numba-0.66.0-cp310-cp310-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl`
- W4  `numba-0.66.0-cp310-cp310-win_amd64.whl`
- W5  `numba-0.66.0-cp311-cp311-macosx_12_0_arm64.whl`
- W6  `numba-0.66.0-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W7  `numba-0.66.0-cp311-cp311-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl`
- W8  `numba-0.66.0-cp311-cp311-win_amd64.whl`
- W9  `numba-0.66.0-cp312-cp312-macosx_12_0_arm64.whl`
- W10  `numba-0.66.0-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W11  `numba-0.66.0-cp312-cp312-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl`
- W12  `numba-0.66.0-cp312-cp312-win_amd64.whl`
- W13  `numba-0.66.0-cp313-cp313-macosx_12_0_arm64.whl`
- W14  `numba-0.66.0-cp313-cp313-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W15  `numba-0.66.0-cp313-cp313-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl`
- W16  `numba-0.66.0-cp313-cp313-win_amd64.whl`
- W17  `numba-0.66.0-cp314-cp314-macosx_12_0_arm64.whl`
- W18  `numba-0.66.0-cp314-cp314-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W19  `numba-0.66.0-cp314-cp314-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl`
- W20  `numba-0.66.0-cp314-cp314-win_amd64.whl`
- W21  `numba-0.66.0-cp314-cp314t-macosx_12_0_arm64.whl`
- W22  `numba-0.66.0-cp314-cp314t-manylinux2014_x86_64.manylinux_2_17_x86_64.whl`
- W23  `numba-0.66.0-cp314-cp314t-manylinux_2_27_aarch64.manylinux_2_28_aarch64.whl`
- W24  `numba-0.66.0-cp314-cp314t-win_amd64.whl`

Platform differences can be intentional. File contents and native binaries are not compared.
Use --require-tag for a missing build or --require-file for a file absent everywhere.
