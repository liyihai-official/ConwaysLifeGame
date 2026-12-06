# analysis/ — Conway 扩展性结果分析

分析 `benchmark_script/conway_aurora.sh` 在超算上写出的结果（目前是 `results/Aurora/conway/`），
生成表格、图和一份 Markdown 报告。只读结果目录，不会改动原始数据。

## 运行

在项目根目录（含 `CMakeLists.txt` 的 `ConwaysLifeGame/`）执行：

```bash
python analysis/analyze.py
```

常用参数：

| 参数 | 作用 |
|---|---|
| `--platform Aurora` | 读 `results/<platform>/conway`，写 `results/<platform>/analysis`（默认 Aurora） |
| `--results DIR` / `--out DIR` | 指定输入/输出目录 |
| `--exclude-job 9174611` | 忽略某个 PBS 作业的全部运行（可重复） |
| `--min-points 2` | 只保留至少有 N 个进程数的序列（默认 2，用来去掉试跑作业的单点序列） |
| `--formats pdf png` | 图的格式（默认两种都出） |
| `--paper acm` / `--paper ieee` | 图按哪种双栏模板的版心尺寸绘制：ACM sigconf（HPDC，默认）或 IEEE 会议模板 |
| `--usetex` | 用 LaTeX 排图中文字，字体与正文一致（ACM：Libertine；IEEE：newtx Times），需要本机有 LaTeX，约慢 20 秒 |
| `--skip-logs` / `--skip-figures` | 不解析日志 / 只出表格和报告 |

依赖：Python ≥ 3.9、numpy、pandas（2.x 或 3.x）、matplotlib。

> 本机注意：`/opt/anaconda3` base 环境里的 matplotlib 与 numpy 二进制不匹配，存 **PNG** 时会报
> `ValueError: object __array__ method not producing an array`（任何图都会，跟脚本无关）。
> 可用 `/opt/anaconda3/envs/py312/bin/python analysis/analyze.py`，或在 base 环境下加 `--formats pdf`。

测试（不需要 MPI，也不需要 matplotlib）：

```bash
python -m unittest discover analysis/tests
```

## 文件

| 文件 | 内容 |
|---|---|
| `analyze.py` | 命令行入口：读数据 → 统计 → 表格 → 图 → `report.md` |
| `conway_data.py` | 读 `runs_*.csv` / `checks_*.csv` / `meta_*.txt`；去重、筛选序列；中位数、CV、加速比、效率、Karp–Flatt、节点内/节点间效率分解 |
| `conway_logs.py` | 解析 `logs/<job>/*.log`；逐 rank 校验子块形状、缓冲区大小、绑核、保留核、rank 放置方式；CSV 时间与日志对账 |
| `conway_comm.py` | 复现代码里的 `MPI_Dims_create` + 块分解，计算负载不均、面体比、以及跨节点 halo 流量模型 |
| `conway_plots.py` | 五张会议论文风格的图（matplotlib，PDF/PNG）和 `figures.tex` |
| `conway_report.py` | CSV / Markdown / LaTeX(booktabs) 表格与报告生成 |
| `tests/test_analysis.py` | 单元测试，外加对 Aurora 实际结果的一致性测试 |

## 输出（`results/Aurora/analysis/`）

- `report.md`：作业信息、配置差异、数据质量（正确性检查、日志校验、重复间波动）、强/弱扩展、节点内 vs 节点间、分解与 halo 模型、全部图。
- `tables/`：`strong_scaling`、`weak_scaling`、`node_scaling`、`decomposition` 各有 `.csv`（全精度）、`.md`、`.tex`；`points.csv` 是每个 (序列, 进程数) 的全部指标；`halo_model.csv`、`log_checks.csv` 是明细。
- `figures/`：`strong_scaling`、`weak_scaling`、`efficiency_vs_ppn`、`halo_model`（通栏，`figure*`）和 `node_scaling`（单栏，`figure`）；`figures.tex` 是带图注和 `\label{fig:...}` 的 LaTeX 图环境，可直接 `\input`（先设 `\graphicspath`）。

## 图的风格（SC / HPDC 论文）

- 按最终印刷尺寸绘制：ACM 单栏 3.34 in、通栏 7.01 in；IEEE 单栏 3.49 in、通栏 7.14 in。论文里用 `width=\columnwidth` / `width=\textwidth` 引用即不缩放，图中字号保持 7–8 pt。
- 衬线字体（Times New Roman，缺失时用 matplotlib 自带的 STIX）；`--usetex` 时与正文字体一致。
- 封闭坐标框、刻度朝内、浅色实线主网格；图内不放标题，面板下方是 “(a) …” 子图注，图注写在 `figures.tex` 和 `report.md` 里。
- 共享图例放在顶部一行；每条曲线同时用颜色、线型、标记区分（2D 蓝色实线圆点，3D 橙色虚线方块），黑白打印也能分辨。
- 灰色底纹表示节点数：按整个测试里出现过的节点数排序，相邻的节点数交替加底纹，所以各面板一致、相邻节点数不会连成一片；黑色虚线为理想值。
- `efficiency_vs_ppn`：单节点上效率随每节点进程数的变化（线），以及没有占满核的多节点运行（空心标记，如 2×64、3×86）；占满核的多节点运行在 `node_scaling` 里。
- PDF 字体以 TrueType（Type 42）嵌入，没有 Type 3 字体（ACM / IEEE 投稿检查会拒 Type 3）。

## 指标定义

- 时间：`Total evolving time`，即各 rank 累加的 `conway::evolve()` 时间取 `MPI_MAX`（不含初始化与输出）。每个点取重复运行的**中位数**。
- 强扩展：`S = t0·p0 / t`，`E = S / p`；弱扩展：`E = t0 / t`，缩放加速比 `S = E·p / p0`。基准为该序列最小进程数。
- Karp–Flatt：`e = (1/S − 1/p) / (1 − 1/p)`，只对从 p = 1 开始的强扩展序列计算。
- 节点内/节点间分解：`intra-node eff.` 是同样每节点进程数（ppn）的单节点效率；`inter-node eff.` = 效率 / intra-node eff.，即 N 个节点相对 1 个节点（同 ppn）的效率。没有同 ppn 单节点数据的点（如 3 节点 × 86）为空。
- `ns/cell/gen/core` = `t·p / (格点数·代数)`；`Gcell/s` = 每秒更新的格点数（10⁹）。

## 数据处理规则

- 与 `conway_aurora.sh summary` 一致：同一个 key 出现多次时按文件名顺序保留第一次。因此 strong 2D np=102 的第 1 次重复来自 debug 队列的试跑作业 9174611，报告里会列出。
- 只有一个进程数的序列（试跑作业的 3D 50 代、弱扩展 400/200 代）不参与分析，报告里列出被丢弃的行及原因。
- `summary.csv` 由 `conway_aurora.sh summary` 生成，可能早于最新的作业；一致性测试只比对其中列出的点。新作业（如 12 节点）结果放进 `results/Aurora/conway/` 后重跑 `analyze.py` 即可，图和报告会自动包含。
- halo 模型假设 rank 按块放置到节点（rank // ppn = 节点号）。日志没有记录每个 rank 的主机名，但每个 rank 的绑核恰好是绑核列表第 `rank % ppn` 项（报告中的 `block_placement`），与块放置一致。
