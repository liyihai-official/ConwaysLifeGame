# Conways Life Game：并行 2D / 3D 生命游戏

<b>项目网站：<https://conway.liyihai.com/?lang=zh></b> —— 2D/3D 在线演示、halo 交换与 `evolve()` 的交互讲解、Aurora 扩展性结果。English version of this reference: [API reference (English)](../index.html)。

## 项目概览

本项目用 C++20 和 MPI 笛卡尔域分解实现了并行的 2D 与 3D 康威生命游戏。新版程序把 MPI halo 通信与 OpenMP 共享内存计算、SIMD 单元更新结合起来；最初的纯 MPI 实现作为单独的 legacy 可执行文件保留。

## 核心功能

- <b>并行生命游戏</b>
  - <b>2D 演化</b>：`conway2D.cc` 使用标准规则（存活：2–3 个邻居；繁殖：恰好 3 个邻居），棋盘分布在 2D 进程网格上。
  - <b>3D 演化</b>：`conway3D.cc` 扩展到 3D 空间，使用 Carter Bays 4555 规则（存活：4–5 个邻居；繁殖：恰好 5 个邻居）。
- <b>高性能拓扑与 halo 交换</b>：核心容器 mpi_array::array_cartesian 管理全局/局部数组形状 multi_array::multi_array_shape，并自动创建 MPI 数据类型，支持阻塞交换（`MPI_Sendrecv`）、分阶段的非阻塞面交换，以及一次性发出全部面、棱、角消息的 Moore 邻域交换。
- <b>并行二进制 I/O</b>：通过 MPI-IO 与自定义 subarray，用 `MPI_File_write_all` 集体写入，把笛卡尔分布的数据快速写入同一个文件。
- <b>现代 C++ 工具</b>：轻量的 N 维数组容器 multi_array::array（多维下标访问）、编译期 C++ 到 MPI 数据类型的映射，以及兼容 C++20 span 的随机数生成器 array_randomizer。

## MPI + OpenMP / SIMD 混合并行

新版程序默认启用 OpenMP。MPI 交换周期性的笛卡尔 halo，OpenMP 把各行（2D）或 Z/Y 行（3D）分给线程，SIMD 则沿内存连续的 X 方向更新单元。所有面、棱、角的 halo 消息（2D 8 条，3D 26 条）一次性发出，严格内部的计算与整个交换重叠。

命令行选项：`--generations N` 设置代数，`--shape Y X`（2D）或 `--shape Z Y X`（3D）设置网格大小，`--no-output` 用于纯计算的基准测试，`--output-dir PATH` 指定快照目录。构建时设置 `-DCONWAY_ENABLE_OPENMP=OFF` 可以得到纯 MPI 版本。

同一次构建生成四个可执行文件：

| 源文件 | 可执行文件 | 实现方式 |
|---|---|---|
| `conway2D.cc` | `conways-game-2D` | MPI + OpenMP/SIMD |
| `conway3D.cc` | `conways-game-3D` | MPI + OpenMP/SIMD |
| `conway2D_legacy.cc` | `conways-game-2D-legacy` | 最初的 MPI 实现 |
| `conway3D_legacy.cc` | `conways-game-3D-legacy` | 最初的 MPI 实现 |

legacy 源文件保持第一版的原样（固定代数、每代输出二进制文件），与新版共用笛卡尔拓扑和 MPI-IO 模块，不链接 OpenMP。

## 依赖

- 完整支持 C++20 的编译器（GCC、Clang 等）
- MPI 库（如 Open MPI、MPICH）
- 支持 OpenMP 的编译器与运行时（默认的混合并行构建需要）
- CMake 3.15 或更新版本
- （可选）Doxygen 和 Graphviz，用于生成本 API 文档

## 构建与测试

网格大小和元素类型等编译期定义可以通过 CMake 缓存变量覆盖：

```bash
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release \
  -DCONWAY_ENABLE_OPENMP=ON \
  -DDIM_X=124 -DDIM_Y=124 -DDIM_Z=124 -DDATA_TYPE=uint8_t
cmake --build build -j 4
ctest --test-dir build --output-on-failure
```

`DATA_TYPE` 可选 `uint8_t`、`uint16_t`、`int`、`float`、`double` 和 `long`（MPI-IO 模块中显式实例化的类型）。

CTest 对 1、2、4、8 个 MPI 进程 × 1、2 个 OpenMP 线程的每种组合运行 `tests/conway_correctness.cc`：它用一个标量参考实现在全局坐标下枚举每个周期性邻居，并在每一代之后逐格比对各 rank 拥有的单元。

## 运行

```bash
OMP_NUM_THREADS=4 OMP_DYNAMIC=FALSE \
  mpiexec --bind-to none -np 2 ./build/conways-game-2D \
  --generations 50 --output-dir runs/new-2d/frames

OMP_NUM_THREADS=4 OMP_DYNAMIC=FALSE \
  mpiexec --bind-to none -np 2 ./build/conways-game-3D \
  --generations 30 --output-dir runs/new-3d/frames
```

新版程序默认 2D 运行 200 代、3D 运行 100 代。快照是不含 halo 的全局网格的行主序原始二进制，可以用 `numpy.fromfile(path, dtype).reshape(shape)` 读回。

## 基准测试与分析

- `benchmark_script/conway_aurora.sh` 在 ALCF Aurora 上构建程序，并为每个节点数提交一个 PBS 作业，覆盖 2D/3D 的强扩展与弱扩展；每个进程数计时之前都先运行一次正确性测试。
- `analysis/analyze.py` 把 `results/Aurora/conway` 中的运行 CSV 和日志整理成表格、图和`results/Aurora/analysis/report.md`。
- 在 Aurora 上最多使用 64 个节点、6,528 个 MPI 进程：2D 强扩展加速比约 1558 倍，3D 约 1130 倍。详见[项目网站的实验结果](https://conway.liyihai.com/?lang=zh#results)。

## 关于本文档

本文档由 Doxygen 根据源码注释生成，界面和注释都已译成中文；源码浏览页显示的是原始代码（注释为英文）。
