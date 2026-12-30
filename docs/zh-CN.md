# WheelScope 快速入门

在发布 Python 软件包之前，比较同一版本在 Windows、Linux 和 macOS 上构建出来的安装包。它能指出哪些包少了模块、类型声明、脚本、命令入口，或声明了不同的依赖。没有指定“标准包”，某个文件即使只在一个平台出现，也会列出差异。

## 先跑一个例子

下载 [wheelscope.pyz](https://github.com/checkmate94758/wheelscope/releases/download/v0.1.1/wheelscope.pyz)，在下载目录打开终端。需要 Python 3.10 或更新版本。这个文件已包含所需依赖，下载后可离线使用。

```sh
python3 wheelscope.pyz --demo
```

Windows 可把 `python3` 换成 `py`。这条命令会临时创建并检查三个示例包，显示 Windows 包少了两个类型声明文件和一个命令入口。[真实案例](evidence.md)和[报告截图](numba.jpg)可直接查看。

## 检查自己的安装包

将同一项目、同一版本的至少两个 `.whl` 文件直接放在 `dist` 目录里。工具不会安装或运行被检查的包。

```sh
python3 wheelscope.pyz dist/ -f html > report.html
```

双击打开 `report.html`。先看顶部列出的差异，再检查哪些平台有这个文件、哪些没有。不同平台可能有意采用不同实现。

如果某个安装包根本没送到这个目录，单靠比较无法知道它应该存在。下面的命令会额外检查指定平台和每个包都该带的文件，请换成你实际使用的标签和路径。

```sh
python3 wheelscope.pyz dist/ --check --require-tag cp312-cp312-win_amd64 --require-file my_package/py.typed
```

如果同一个原生扩展在 Windows 叫 `_core.cp311-win_amd64.pyd`，在 Mac 上叫 `_core.cpython-311-darwin.so`，可以只写共同的路径。比如下面这条命令要求每个安装包都有这个扩展文件。检查范围仅限文件名，无法保证它能正常加载。可查看 [PyArrow 实例](evidence.md#checking-a-compiled-extension)。

```sh
python3 wheelscope.pyz dist/ --check --require-extension my_package/_core
```

默认只报告发现。加 `--check` 后需要复核时返回 1，输入无效或未能完成检查时始终返回 2。返回 0 仅说明本次检查在选定范围内完成并满足退出条件。还需要在目标机器上实际安装测试。

例如同一条命令在 Windows 上叫 `ruff.exe`，在 Linux 和 macOS 上叫 `ruff`。检查时会列出这两种名字。核实它们符合你的发布计划后，可以按[真实案例](evidence.md#reviewing-a-windows-executable)为特定平台设置例外。如果下一次整个命令不见了，检查仍会提醒。

报告包含文件名、依赖声明与例外原因，公开前请检查。GitHub Action 会把报告写进任务摘要。详见[使用说明](usage.md)和[英文首页](../README.md)。
