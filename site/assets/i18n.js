// English / Chinese switch. English is the text in index.html; elements with
// data-i18n="key" get the Chinese innerHTML below. Strings the scripts build
// at run time come from STR via t(key, vars). Switching fires "langchange".

const ZH = {
  // navigation
  "nav.arch": "架构",
  "nav.halo": "Halo 交换",
  "nav.overlap": "通信重叠",
  "nav.kernel": "计算内核",
  "nav.io": "I/O",
  "nav.testing": "测试",
  "nav.results": "实验结果",
  "nav.build": "构建",
  "nav.docs": "API 文档",

  // hero
  "hero.eyebrow": "Yihai Li 的 CIS 5590 高性能计算课程项目",
  "hero.lede": `用 <strong>2D 与 3D</strong> 实现康威生命游戏，在 <span data-stat="nodes-max">64</span> 个 Aurora 节点上扩展到
    <strong><span data-stat="np-max">6,528</span> 个 MPI 进程</strong>。基于 C++20 与 MPI 笛卡尔域分解；halo 交换一次性发出所有面、棱、角消息，
    并与计算重叠；计算内核没有分支，由编译器自动向量化。`,
  "hero.src": "GitHub 源码",
  "hero.api": "API 文档",
  "hero.report": "Aurora 实验报告",
  "sim.step": "单步",
  "sim.seed": "重新随机",
  "sim.ranks": "进程数",
  "sim.halos": "Halo",
  "sim.rotate": "旋转",
  "sim.caption": `棋盘是周期性的，切分方式与 <code>MPI_Dims_create</code> 和 <code>Cartesian</code> 中的块分解一致。
    着色带是每一代各 rank 发送给邻居、或从邻居接收的单元。更新规则就是 <code>update_row_2d</code> 中的无分支规则。点击或拖动可以画细胞。`,
  "stat.strong2d": "2D 强扩展加速比",
  "stat.strong3d": "3D 强扩展加速比",
  "stat.weak2d": `2D 吞吐量（<span data-stat="nodes-max">64</span> 节点）`,
  "stat.weak2d-note": "每秒单元更新数（弱扩展）",
  "stat.checks": "Aurora 上的正确性检查",

  // 01 architecture
  "arch.h2": "四层结构，核心全在头文件中",
  "arch.p": "每一层只依赖它下面的一层。除 MPI-IO 写入模块外，其余都是头文件中的模板，所以 2D 和 3D 驱动程序共用全部并行代码。",
  "arch.l1": "驱动程序<small>main()</small>",
  "arch.l1d": `解析 <code>--generations</code>、<code>--shape</code>、<code>--no-output</code>；初始化棋盘；为每次
    <code>evolve()</code> 计时，并报告各 rank 的 <code>MPI_MAX</code> 以及每个线程的 CPU 绑定。`,
  "arch.l2": "计算内核<small>conway::evolve</small>",
  "arch.l2d": `一代的计算：先启动 halo 交换，在通信进行时更新严格内部，再更新边界层。无分支的行更新用
    <code>omp simd</code> 向量化，各行用 <code>omp for</code> 分给线程。`,
  "arch.l3": "分布式数组<small>mpi_array, mpi_topology, mpi_io</small>",
  "arch.l3d": `周期性的 <code>MPI_Cart_create</code> 拓扑、块分解、每条 halo 消息各自的 subarray 数据类型、三种交换策略，
    以及集体 MPI-IO 写入。通信子和数据类型由 RAII 自动释放。`,
  "arch.l4": "基础层<small>multi_array, mpi_type</small>",
  "arch.l4d": "单块连续内存、行主序步长的 N 维数组，编译期的 C++ 到 MPI 数据类型映射，以及固定种子的随机数生成器，保证每次运行的初始棋盘相同。",
  "arch.exe": "一个 CMake 项目，四个可执行文件",
  "arch.th1": "目标",
  "arch.th2": "规则",
  "arch.th3": "并行方式",
  "arch.staged": "MPI，分阶段交换",
  "arch.legacy": "legacy 版本保留第一版 MPI 实现的原始代码作为基线，与新版共用笛卡尔拓扑和 MPI-IO 模块。",

  // 02 halo
  "halo.h2": "一次交换覆盖整个 Moore 邻域",
  "halo.p": `分阶段交换按维度逐个发送面，角上的单元要经过两跳才能到达，而且每个阶段都要等上一阶段完成。
    <code>begin_halo_exchange()</code> 则为每个面、棱、角各建一个 subarray 数据类型，并一次性全部发出：
    2D 是 8 个接收和 8 个发送，3D 是 26 个和 26 个。消息之间互不依赖。`,
  "halo.pick": "选择一个邻居",
  "halo.all": "显示全部 8 条",
  "halo.lg1": "发送给邻居",
  "halo.lg2": "接收到 halo",
  "halo.lg3": "拥有的单元",
  "halo.lg4": "halo 单元",
  "halo.codes": "3 进制方向编码",
  "halo.codes-p": `偏移 <code>o</code> ∈ {−1, 0, 1}<sup>N</sup> 对应编码 Σ (o<sub>d</sub> + 1)·3<sup>d</sup>，第 0 维是最低位。
    沿方向 <code>o</code> 发出的消息 tag 为 <code>code(o)</code>；<code>o</code> 侧的 halo 由位于 <code>o</code> 的邻居填充，
    它沿 −o 方向发送，所以接收的 tag 是 <code>3<sup>N</sup> − 1 − code(o)</code>。当某一维上的进程少于 3 个、
    同一个 rank 同时是多侧的邻居时，不同的 tag 能把消息区分开。`,
  "halo.codes-hint": "点击一个方向：蓝色是沿该方向发送的消息的 tag，橙色是从该邻居接收的消息的 tag。",
  "halo.strat": "<code>array_cartesian</code> 中的三种交换策略",
  "halo.th1": "方法",
  "halo.th2": "每代消息",
  "halo.th3": "角",
  "halo.r1": "<code>MPI_Sendrecv</code> 每维 2 次，按维度依次进行",
  "halo.r2": "每维 4 个 <code>Isend/Irecv</code>，每维结束时等待（legacy 驱动）",
  "halo.r3": "2·(3<sup>N</sup>−1) 条一起发出：2D 16 条，3D 52 条（混合并行驱动）",
  "halo.hops": "2 跳",
  "halo.direct": "直达",
  "halo.callout": "消息之间没有等待，所以整个交换进行时就能计算严格内部。下一节展示 <code>evolve()</code> 如何利用这一点。",

  // 03 overlap
  "ov.h2": "一代计算：把通信藏在计算后面",
  "ov.p": "距子块边缘两格及以上的单元不会读取 halo，所以在消息传输时就能更新，只有薄薄的边界层需要等待。逐步查看 <code>evolve()</code>。",
  "ov.lg1": "正在计算",
  "ov.lg2": "halo 传输中 / 已到达",
  "ov.lg3": "已完成",
  "ov.fig": "<code>evolve()</code> 的一次调用，逐阶段查看",

  // 04 kernels
  "k.h2": "无分支、可由编译器向量化的计算内核",
  "k.p": `每一行由沿连续 X 方向的循环更新，输入和输出缓冲区分开，也没有依赖数据的分支，所以
    <code>#pragma omp simd</code> 能把它编译成宽向量代码，而不需要针对特定架构的 intrinsics。
    使用 <code>uint8_t</code> 单元时，一个 512 位寄存器能装下 64 个单元。`,
  "k.knobs": "调优选项（CMake 缓存变量）",
  "k.width": "首选向量宽度：128、256、512",
  "k.tile": "可选的空间分块；3D 中每个 XY 块沿 Z 扫描，在缓存中复用相邻平面",
  "k.report": "在构建日志中输出 GCC 向量化报告",
  "k.dtype": "单元类型：<code>uint8_t</code>、<code>uint16_t</code>、<code>int</code>、<code>long</code>、<code>float</code>、<code>double</code>",
  "k.caption": `3D 使用 Carter Bays 的 4555 规则，统计全部 26 个邻居：活细胞在有 4 或 5 个活邻居时存活，死细胞在恰好有 5 个活邻居时诞生。
    <code>update_row_3d</code> 通过九个行指针读取这 26 个邻居。这个 24³ 的周期性世界和 <code>conway3D.cc</code> 一样，初始密度为 20%，
    并按 <code>MPI_Dims_create(p, 3)</code> 切分，各 rank 的块之间略微拉开显示。橙色细胞是块的边界层，每一代都要发送给 26 个邻居。
    每个 rank 拥有的单元数相同时，3D 块的表面积与体积之比远大于 2D 块，halo 在工作量中的占比也更大；
    读数给出最大子块的这一比例，与实验结果中 halo 图的度量相同。`,

  // 05 io
  "io.h2": "并行 I/O：两个 subarray，一次集体写入",
  "io.p": `每个 rank 把自己拥有的子块直接写进同一个全局二进制文件。内存数据类型跳过 halo，文件视图把子块放到它在全局中的偏移处，
    <code>MPI_File_write_all</code> 让 MPI 库合并各进程的写操作。`,
  "io.b1": "<b>memtype</b>：<code>MPI_Type_create_subarray(local dims, owned dims, starts = 1)</code> 去掉外圈 halo。",
  "io.b2": "<b>filetype</b>：<code>MPI_Type_create_subarray(global dims, owned dims, starts = block offset)</code> 作为文件视图。",
  "io.b3": "写入前先截断文件，因此规模较小的运行不会在旧的大快照后面留下残余数据。",
  "io.fig": "四个进程写同一个文件：每个子块不带 halo，写到它在全局中的偏移处。",
  "io.b4": "输出是不含 halo 的行主序原始二进制：用 <code>numpy.fromfile(path, dtype).reshape(shape)</code> 即可读回。",

  // 06 testing
  "t.h2": "与独立的参考实现逐格比对",
  "t.p": `<code>tests/conway_correctness.cc</code> 用一个标量参考实现（在全局坐标下枚举每个周期性邻居）演化棋盘，
    并在 12 代中的每一代之后比对各 rank 拥有的单元。`,
  "t.matrix": "CTest 测试矩阵",
  "t.matrix-p": "MPI 进程数与 OpenMP 线程数的每种组合都是一个独立的测试。",
  "t.r1": "1 个进程",
  "t.r2": "2 个进程",
  "t.r4": "4 个进程",
  "t.r8": "8 个进程",
  "t.t1": "1 个线程",
  "t.t2": "2 个线程",
  "t.b1": "2D 和 3D，覆盖全部六种单元类型，网格是进程网格的 1 倍、2 倍和 5 倍（最后一种不能整除）。",
  "t.b2": "测试图案：全空、全满、伪随机，以及一个同时跨越 rank 边界和周期边界的闪烁子（blinker）。",
  "t.b3": "额外的用例跨越多个空间分块，并以不完整的分块结尾。",
  "t.aurora": "在 Aurora 上，每个计时的进程数之前都先运行一次",
  "t.logs": "分析脚本还解析了全部 290 份运行日志：每个 rank 的子块和缓冲区大小都与模型一致，每个 rank 一个线程并绑定到独立核心，0 号和 52 号核心留给操作系统。",

  // 07 results
  "r.h2": "Aurora 上的扩展性",
  "r.intro": `纯 MPI，每节点 102 个进程，最多 <span data-stat="nodes-max">64</span> 个节点。共 <span data-stat="jobs">14</span> 个 PBS 作业、<span data-stat="runs">287</span> 次计时运行，
    每个点重复 <span data-stat="reps">3</span> 次（变异系数中位数 <span data-stat="cv">0.30</span>%）。
    时间取最慢 rank 的 <code>evolve()</code> 累计时间，不含初始化和输出。`,
  "r.strong": "强扩展",
  "r.strong-sub": "全局问题规模固定：2D 为 32,768²，3D 为 768³，各 100 代。",
  "r.m-speedup": "加速比",
  "r.m-eff": "效率",
  "r.m-time": "时间",
  "r.table": "数据表",
  "r.weak": "弱扩展",
  "r.weak-sub": "每个进程的工作量固定：2048² 个单元（2D）或 128³ 个单元（3D）。效率 = t<sub>1</sub> / t<sub>p</sub>。",
  "r.halo": "每代的 halo 通信量",
  "r.halo-sub": "halo 单元占拥有单元的比例，强扩展（取最大的子块），对数坐标。",
  "r.split": "效率损失在哪里",
  "r.split-p": `<span data-stat="nodes-max">64</span> 个节点时的效率可以拆成两部分相乘：填满一个节点（1 → 102 个进程），
    以及扩展到多个节点（每节点 102 个进程，1 → <span data-stat="nodes-max">64</span> 个节点）。`,

  // 08 build
  "b.h2": "构建、测试与运行",
  "b.p": "需要支持 C++20 的编译器、MPI 库、OpenMP（默认的混合并行构建需要）以及 CMake 3.15 或更新版本。",
  "b.c1": "配置、构建、测试",
  "b.c2": "运行（混合并行，2 个进程 × 4 个线程）",
  "b.c3": "Aurora 扩展性实验（PBS）",
  "b.c4": "数据分析与本网站",

  // 09 docs
  "d.h2": "API 文档",
  "d.p": "由 Doxygen 在每次部署时根据源码注释生成：命名空间与类的参考、include 与调用关系图，以及可以交叉跳转的完整源码。中文版的界面和注释都已翻译，源码浏览页显示原始代码；每一页的标题栏都可以切换中英文。",
  "d.main": "概览",
  "d.main-d": "以项目 README 为首页",
  "d.classes": "类列表",
  "d.classes-d": "array_cartesian、multi_array、Cartesian 等",
  "d.files": "文件列表",
  "d.files-d": "全部头文件与源文件，含 include 关系图",
  "d.cart-d": "分布式数组、halo 数据类型与三种交换",
  "d.conway": "conway 命名空间",
  "d.conway-d": "evolve() 重载、行内核与运行时辅助函数",
  "d.src": "evolve.hpp 源码",
  "d.src-d": "可交叉跳转的源码浏览",

  // footer
  "f.api": "API 文档",
  "f.report": "完整 Aurora 报告",
  "f.source": "源码",
};

const STR = {
  en: {
    title: "Conways Life Game: Parallel 2D / 3D Game of Life",
    langButton: "中文", langLabel: "Switch to Chinese",
    pause: "Pause", play: "Play", copy: "Copy", copied: "Copied", github: "GitHub ↗", apiDocs: "API ↗",
    loading: "Loading {file} …",
    noSource: "Source not available here. Build the site with `python3 site/build.py` and open it over HTTP.",
    noExcerpt: "Excerpt not found in {file} (the code may have moved).",
    noData: "Measurement data not available. Build the site with `python3 site/build.py`.",
    built: "Built {date} from ",
    readout2d: "gen {g} · {n} alive · {py}×{px} ranks · halo {h} % of owned",
    readout3d: "gen {g} · {n} alive · {dims} ranks · halo {h} % of owned",
    strongNote: "{t1} → {tn} on {np} ranks",
    checksNote: "passed, np = {a} … {b}",
    checksLong: "All {n} process counts passed: every owned cell matched the oracle after every generation.",
    checksSome: "{p} of {n} process counts passed.",
    // halo explorer
    N: "North", S: "South", W: "West", E: "East", NW: "North-west", NE: "North-east", SW: "South-west", SE: "South-east",
    face: "face", edge: "edge", corner: "corner",
    neighbour: "{name} neighbour · {kind}",
    tileLabel: "{name} neighbour, code {code}",
    offsetLine: "offset o = (dy, dx) = ({o}) · n = {n} · code(o) = {c}",
    sendStarts: "(owned layer facing o)", recvStarts: "(halo on side o)",
    sendTag: "send tag", recvTag: "recv tag",
    pairText: "The neighbour at ({o}) receives this {kind} into its own halo on side ({mo}), with tag 8 − code({mo}) = 8 − {opp} = {c}: the same tag, so the pair matches even if both are the same rank.",
    allTitle: "All 8 messages, posted together",
    allText: "begin_halo_exchange() posts the 8 receives first, then the 8 sends. finish_halo_exchange() waits for all 16 with one MPI_Waitall.",
    offset: "offset",
    blockLabel: "this rank: 6×6 owned + 1-cell halo",
    note3d: "3D code {c}: offset (dz, dy, dx) = ({o}), a {kind}. Sent with tag {c}, received from that neighbour with tag 26 − {c} = {p}.",
    self: "the rank itself",
    // walkthrough
    lanes: ["master", "thread 1", "thread 2", "thread 3"],
    segPost: "post", segInterior: "interior", segWait: "Waitall", segRing: "ring", segSwap: "swap", time: "time →",
    phases: [
      ["Post", "1 · Post every halo message", "The MPI thread posts 8 MPI_Irecv into the halo, then 8 MPI_Isend of the boundary layer, and returns at once. All 16 messages are now in flight."],
      ["Interior", "2 · Update the strict interior", "All OpenMP threads update cells 2 … n−1, which never read the halo, while the messages travel. nowait lets threads finish their rows without a barrier."],
      ["Wait", "3 · Wait for the halo", "Only the master thread (the one MPI was initialized for, MPI_THREAD_FUNNELED) calls MPI_Waitall. If the interior took longer than the exchange, the wait is free."],
      ["Boundary", "4 · Update the boundary layer", "After the barrier the halo is complete, and the threads update the remaining one-cell ring of owned cells: the first and last rows in full, the first and last column of the others."],
      ["Swap", "5 · Swap buffers", "current_data and next_data swap their storage in O(1). Writing to a separate buffer is what keeps the row loops free of dependences, and vectorizable."],
    ],
    // I/O picture
    ioMemory: "rank memory: owned block + halo", ioRank: "rank {n} ({r},{c})", ioCollective: "(collective)",
    ioFile: "one global file (row-major, no halos)", ioView: "each block placed by its file view",
    // charts and tables
    ideal: "Ideal", idealLinear: "Ideal (linear)", oneNode: "1 node",
    xRanks: "MPI ranks (102 per node)",
    ySpeedup: "Speedup over 1 rank", yEff: "Parallel efficiency", yTime: "Time for 100 generations",
    yWeak: "Weak-scaling efficiency", yHalo: "Halo / owned cells",
    head: "{x} ranks · {n} node{s}", grid: "process grid {d}",
    ariaStrong: "Strong scaling on Aurora", ariaWeak: "Weak scaling efficiency on Aurora", ariaHalo: "Halo cells as a share of owned cells",
    colDim: "Dim", colRanks: "Ranks", colNodes: "Nodes", colTime: "Time (s)", colCV: "CV %", colSpeedup: "Speedup",
    colEff: "Efficiency", colGcups: "Gcell/s", colGlobal: "Global grid", colGrid: "Process grid", colBlock: "Largest block",
    colHalo: "Halo %", colSeries: "Series", colIntra: "Fill one node (1 → 102 ranks)", colInter: "Across nodes (1 → {n} nodes)",
    colTotal: "Total at {np} ranks", strong: "Strong", weak: "Weak",
    splitNote: "Filling one node already costs {lo}–{hi} % of the efficiency: with all 102 cores busy, the ranks share the node's memory bandwidth. Across {n} nodes, weak scaling keeps {weak} % of what is left, because every rank keeps the same block and the same halo. Strong scaling keeps {strong} %: at {np} ranks the blocks are down to {b2} cells (2D) and {b3} (3D), but each rank still sends 8 or 26 halo messages every generation, so communication takes a growing share of the time.",
  },
  zh: {
    title: "Conways Life Game：并行 2D / 3D 生命游戏",
    langButton: "EN", langLabel: "切换到英文",
    pause: "暂停", play: "播放", copy: "复制", copied: "已复制", github: "GitHub ↗", apiDocs: "API ↗",
    loading: "正在加载 {file} …",
    noSource: "这里无法读取源码。请用 `python3 site/build.py` 构建网站，并通过 HTTP 打开。",
    noExcerpt: "在 {file} 中找不到这段代码（代码可能已经移动）。",
    noData: "没有测量数据。请用 `python3 site/build.py` 构建网站。",
    built: "构建于 {date}，commit ",
    readout2d: "第 {g} 代 · {n} 个活细胞 · {py}×{px} 个进程 · halo 为拥有单元的 {h}%",
    readout3d: "第 {g} 代 · {n} 个活细胞 · {dims} 个进程 · halo 为拥有单元的 {h}%",
    strongNote: "{np} 个进程：{t1} → {tn}",
    checksNote: "全部通过，np = {a} … {b}",
    checksLong: "全部 {n} 个进程数都通过：每一代之后，每个拥有的单元都与参考实现一致。",
    checksSome: "{n} 个进程数中有 {p} 个通过。",
    N: "北", S: "南", W: "西", E: "东", NW: "西北", NE: "东北", SW: "西南", SE: "东南",
    face: "面", edge: "棱", corner: "角",
    neighbour: "{name}邻居 · {kind}",
    tileLabel: "{name}邻居，编码 {code}",
    offsetLine: "偏移 o = (dy, dx) = ({o}) · n = {n} · code(o) = {c}",
    sendStarts: "（朝向 o 的拥有层）", recvStarts: "（o 侧的 halo）",
    sendTag: "发送 tag", recvTag: "接收 tag",
    pairText: "位于 ({o}) 的邻居把这个{kind}收进它自己 ({mo}) 侧的 halo，接收 tag 为 8 − code({mo}) = 8 − {opp} = {c}，与发送 tag 相同，所以即使两端是同一个 rank 也能正确配对。",
    allTitle: "8 条消息一次性全部发出",
    allText: "begin_halo_exchange() 先发起 8 个接收，再发起 8 个发送；finish_halo_exchange() 用一次 MPI_Waitall 等待全部 16 个请求。",
    offset: "偏移",
    blockLabel: "本 rank：6×6 拥有单元 + 1 层 halo",
    note3d: "3D 编码 {c}：偏移 (dz, dy, dx) = ({o})，是一个{kind}。发送的 tag 为 {c}，从该邻居接收的 tag 为 26 − {c} = {p}。",
    self: "rank 自身",
    lanes: ["主线程", "线程 1", "线程 2", "线程 3"],
    segPost: "发起", segInterior: "内部", segWait: "Waitall", segRing: "边界", segSwap: "交换", time: "时间 →",
    phases: [
      ["发起", "1 · 发起全部 halo 消息", "MPI 线程先发起 8 个 MPI_Irecv 接收到 halo，再发起 8 个 MPI_Isend 发送边界层，然后立即返回。此时 16 条消息都在传输中。"],
      ["内部", "2 · 更新严格内部", "消息传输期间，所有 OpenMP 线程更新第 2 … n−1 个单元，它们不会读取 halo。nowait 让线程算完自己的行后不必在屏障处等待。"],
      ["等待", "3 · 等待 halo", "只有主线程（以 MPI_THREAD_FUNNELED 初始化 MPI 的那个线程）调用 MPI_Waitall。如果内部计算比通信耗时更长，这次等待几乎不花时间。"],
      ["边界", "4 · 更新边界层", "屏障之后 halo 已经完整，各线程更新剩下的一圈拥有单元：首行和末行整行更新，其余各行只更新首列和末列。"],
      ["交换", "5 · 交换缓冲区", "current_data 与 next_data 以 O(1) 代价交换存储。写入独立的缓冲区让行循环没有数据依赖，因此可以向量化。"],
    ],
    ioMemory: "各 rank 的内存：拥有块 + halo", ioRank: "rank {n} ({r},{c})", ioCollective: "（集体操作）",
    ioFile: "一个全局文件（行主序，不含 halo）", ioView: "每块按各自的文件视图放置",
    ideal: "理想", idealLinear: "理想（线性）", oneNode: "1 个节点",
    xRanks: "MPI 进程数（每节点 102 个）",
    ySpeedup: "相对 1 个进程的加速比", yEff: "并行效率", yTime: "100 代耗时",
    yWeak: "弱扩展效率", yHalo: "halo / 拥有单元",
    head: "{x} 个进程 · {n} 个节点", grid: "进程网格 {d}",
    ariaStrong: "Aurora 上的强扩展", ariaWeak: "Aurora 上的弱扩展效率", ariaHalo: "halo 单元占拥有单元的比例",
    colDim: "维度", colRanks: "进程数", colNodes: "节点数", colTime: "时间 (s)", colCV: "CV %", colSpeedup: "加速比",
    colEff: "效率", colGcups: "Gcell/s", colGlobal: "全局网格", colGrid: "进程网格", colBlock: "最大子块",
    colHalo: "Halo %", colSeries: "序列", colIntra: "填满一个节点（1 → 102 个进程）", colInter: "跨节点（1 → {n} 个节点）",
    colTotal: "{np} 个进程时的总效率", strong: "强扩展", weak: "弱扩展",
    splitNote: "仅填满一个节点就损失了 {lo}–{hi}% 的效率：102 个核心同时工作时，各进程共享节点的内存带宽。扩展到 {n} 个节点时，弱扩展仍保留剩余效率的 {weak}%，因为每个进程的子块和 halo 大小都不变；强扩展保留 {strong}%：在 {np} 个进程时，子块缩小到 {b2} 个单元（2D）和 {b3} 个单元（3D），但每个进程每一代仍要发送 8 条或 26 条 halo 消息，通信在时间中所占的比重越来越大。",
  },
};

function initialLang() {
  const param = new URLSearchParams(location.search).get("lang");
  if (param === "zh" || param === "en") return param;
  try {
    const stored = localStorage.getItem("lang");
    if (stored === "zh" || stored === "en") return stored;
  } catch (e) { /* storage unavailable */ }
  return (navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en";
}

let lang = initialLang();
const english = new WeakMap();
const CJK = /[　-鿿＀-￯]/;

export const getLang = () => lang;

/** Run-time string: t("head", {x: 4}) fills {x}. Arrays are returned as is. */
export function t(key, vars = {}) {
  const value = STR[lang][key] ?? STR.en[key] ?? key;
  if (typeof value !== "string") return value;
  return value.replace(/\{(\w+)\}/g, (m, name) => (name in vars ? vars[name] : m));
}

/** Swap the static text of every [data-i18n] element. */
export function applyStatic() {
  document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
  document.title = t("title");
  for (const el of document.querySelectorAll("[data-i18n]")) {
    if (!english.has(el)) english.set(el, el.innerHTML);
    // A source line break renders as a space: drop it between two Chinese
    // characters, keep one space next to Latin text, code or numbers.
    const zh = ZH[el.dataset.i18n]?.replace(/(.)\s*\n\s*(.)/g,
      (m, a, b) => a + (CJK.test(a) && CJK.test(b) ? "" : " ") + b);
    // Translations are this file's own constants, never page or user data.
    el.innerHTML = lang === "zh" && zh !== undefined ? zh : english.get(el);
  }
  const button = document.getElementById("lang-toggle");
  if (button) {
    button.textContent = t("langButton");
    button.setAttribute("aria-label", t("langLabel"));
    button.setAttribute("lang", lang === "zh" ? "en" : "zh-CN");
  }
}

export function setLang(next) {
  if (next === lang) return;
  lang = next;
  try { localStorage.setItem("lang", lang); } catch (e) { /* storage unavailable */ }
  const url = new URL(location.href);
  if (url.searchParams.has("lang")) {
    url.searchParams.set("lang", lang);
    history.replaceState(null, "", url);
  }
  applyStatic();
  document.dispatchEvent(new Event("langchange"));
}
