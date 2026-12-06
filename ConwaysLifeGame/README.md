# Conways Life Game: Parallel 2D / 3D Game of Life

**[English](#english-version)** | **[中文](#chinese-version)**

**Website: <https://conway.liyihai.com>** — live 2D/3D demos, an interactive walkthrough of the
halo exchange and `evolve()`, the Aurora scaling results, and the Doxygen API reference.

---

<a id="english-version"></a>

## Documentation

### Project Overview

This project implements parallel 2D and 3D Conway simulations using C++20
and MPI Cartesian domain decomposition. The modern versions combine MPI halo
communication with OpenMP shared-memory computation and SIMD cell updates.
Original MPI implementations are also available as separate legacy executables.

### Core Features

- **Parallel Game of Life**:
  - **2D Evolution**: `conway2D.cc` Utilizes standard Game of Life rules
    (Survival: 2-3 neighbors, Reproduction: exactly 3 neighbors) over a
    distributed 2D grid.
  - **3D Evolution**: `conway3D.cc` Extends to 3D space applying the Carter Bays
    4555 rule (Survival: 4-5 neighbors, Reproduction: exactly 5 neighbors).

- **High-Performance Topology & Halo Exchange**:
  Features an advanced `mpi_array::array_cartesian` container.
  It manages local/global array shapes `multi_array::multi_array_shape` and
  supports automated MPI datatype creation for blocking (`MPI_Sendrecv`)
  and non-blocking halo exchanges: staged face exchanges, and a full
  Moore-neighborhood exchange (faces, edges and corners posted at once).
- **Parallel Binary I/O**:
  Implements highly efficient distributed file writing using `MPI_File_write_all`
  via MPI-IO and custom subarrays, enabling fast dumps of Cartesian data
  grids to disk.
- **Modern C++ Utilities**:
  Includes a lightweight N-dimensional array container (`multi_array::array`)
  with multi-index access, compile-time C++ to MPI datatype deduction mapping,
  and a C++20 span-compatible random number generator `array_randomizer`.

### Hybrid MPI + OpenMP / SIMD Conway

The modern Conway targets enable OpenMP by default. MPI exchanges periodic Cartesian
halos while OpenMP distributes rows (2D) or Z/Y rows (3D), and SIMD updates the
contiguous X direction. All face, edge and corner halo messages (8 in 2D, 26
in 3D) are posted at once, so the strict interior overlaps the whole exchange.
Use `--no-output` for computation benchmarks, `--generations N` to select the
number of steps, and `--output-dir PATH` for snapshots. Set
`-DCONWAY_ENABLE_OPENMP=OFF` for an MPI-only build.

Four Conway executables are built together:

| Source | Executable | Implementation |
|---|---|---|
| `conway2D.cc` | `conways-game-2D` | MPI + OpenMP/SIMD |
| `conway3D.cc` | `conways-game-3D` | MPI + OpenMP/SIMD |
| `conway2D_legacy.cc` | `conways-game-2D-legacy` | Original MPI implementation |
| `conway3D_legacy.cc` | `conways-game-3D-legacy` | Original MPI implementation |

Legacy sources are exact copies from commit `3fad682` and retain their local
`evolve()` functions, fixed generation counts, and per-generation binary output.
They share the current Cartesian/MPI-IO utilities and do not link OpenMP.
Create an `output` directory in their working directory before running them.
Their reported time includes I/O, so compare it with the modern version's
`Total simulation time (including I/O)` using the same output settings.

See the [website](https://conway.liyihai.com) for a walkthrough of the implementation, the
correctness tests and the measured results.

### Prerequisites

- A C++ compiler fully supporting C++20 standards (GCC, Clang, etc.).
- An MPI library implementation (e.g., OpenMPI, MPICH).
- An OpenMP-capable compiler/runtime for the default hybrid build.
- CMake (Minimum version 3.15).
- _(Optional)_ Doxygen and Graphviz for API documentation generation.

### Build Instructions

The project uses CMake as its build system. Compilation definitions such as
grid dimensions and data types can be overridden via CMake cache variables:

```bash
cmake -S . -B build-hybrid -DCMAKE_BUILD_TYPE=Release \
  -DCONWAY_ENABLE_OPENMP=ON \
  -DDIM_X=124 -DDIM_Y=124 -DDIM_Z=124 -DDATA_TYPE=uint8_t
cmake --build build-hybrid -j 4
ctest --test-dir build-hybrid --output-on-failure
```

On this macOS machine, add `-DCMAKE_CXX_COMPILER=/opt/homebrew/bin/g++-13`
to the configure command to use the installed OpenMP-capable GCC.

_Note: Valid `DATA_TYPE` options include `uint8_t`, `uint16_t`, `int`, `float`, `double`, and `long` as explicitly instantiated in the MPI-IO module._

### Running the Executables

From the project root, run the modern versions with separate output directories:

```bash
OMP_NUM_THREADS=4 OMP_DYNAMIC=FALSE \
  mpiexec --bind-to none -np 2 ./build-hybrid/conways-game-2D \
  --generations 50 --output-dir runs/new-2d/frames

OMP_NUM_THREADS=4 OMP_DYNAMIC=FALSE \
  mpiexec --bind-to none -np 2 ./build-hybrid/conways-game-3D \
  --generations 30 --output-dir runs/new-3d/frames
```

These examples use Open MPI's binding options. The modern versions default to
200 generations in 2D and 100 in 3D; `--generations` overrides those values.
Use `--no-output` for computation benchmarks.

Legacy versions keep their original fixed generation counts and output behavior:

```bash
mkdir -p runs/legacy-2d/output runs/legacy-3d/output
(cd runs/legacy-2d && mpiexec -np 2 ../../build-hybrid/conways-game-2D-legacy)
(cd runs/legacy-3d && mpiexec -np 2 ../../build-hybrid/conways-game-3D-legacy)
```

### Benchmarks and Analysis

- `benchmark_script/conway_aurora.sh` builds on ALCF Aurora and submits one PBS
  job per node count for strong and weak scaling in 2D and 3D, running the
  correctness test before timing each process count.
- `analysis/analyze.py` turns the run CSVs and logs in `results/Aurora/conway`
  into tables, figures and `results/Aurora/analysis/report.md`
  (see [analysis/README.md](analysis/README.md)).
- Snapshots written with `--output-dir` are raw row-major binary of the global
  grid without halos, readable with `numpy.fromfile(path, dtype).reshape(shape)`.

![Strong scaling on Aurora](results/Aurora/analysis/figures/strong_scaling.png)

### Getting Documentation

Execute Doxygen in this directory to generate HTML and LaTeX documentation:

```bash
doxygen Doxyfile
```

The website and its API reference are built from the repository root with
`python3 site/build.py --doxygen` (output in `_site/`), and deployed to GitHub
Pages by `.github/workflows/pages.yml` on every push to `master`.

---

<a id="chinese-version"></a>

## 描述

Conway 2D/3D 已支持 MPI + OpenMP/SIMD 混合并行。所有面、棱、角的 halo 消息（2D 8 条，3D 26 条）一次性发起，内部计算与整个 halo 通信重叠。
项目网站：<https://conway.liyihai.com>（在线演示、halo 交换与 `evolve()` 的交互讲解、Aurora 扩展性结果、API 文档）。
