# 归档

2026-12-22 大改时，仓库只保留在用的代码，退役实验、旧派工流程和一次性脚本已删除。报告、票据和台账里提到而现在找不到的代码文件，都在本机 git 引用 `refs/backup/pre-overhaul`（提交 `a56eda16`）里，路径不变：

- 看一个文件：`git show refs/backup/pre-overhaul:tests/b7/fie/arena.cpp`
- 取回一个文件：`git restore --source refs/backup/pre-overhaul -- <路径>`

仍可重新编译的旧冠军：HV11（`tests/fw1/build.py`）、HV10 双明（`tests/n9/build.py`）。更早的版本从上面的引用取回。
