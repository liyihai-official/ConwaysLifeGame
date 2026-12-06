///
/// @file conway3D.cc
/// @brief Hybrid MPI + OpenMP/SIMD Parallel Conway's Game of Life using custom
///         Cartesian topology.
/// @author Yihai Li
/// @date Sept. 4 2026
///
/// @note Any live cell with fewer than 4 live neighbours dies, as if by
///       underpopulation (Bays-Durham Rule 4555).
///         1. Any live cell with fewer than 4 live neighbours dies, as if by underpopulation.
///         2. Any live cell with 4 or 5 live neighbours lives on to the next generation.
///         3. Any live cell with more than 5 live neighbours dies, as if by overpopulation.
///         4. Any dead cell with exactly 5 live neighbours becomes a live cell, as if by reproduction.
///

/// includes
#include <mpi.h>

#include <cstdint>
#include <iostream>

#include "conway/evolve.hpp"
#include "conway/runtime.hpp"
#include "mpi/io_Cartesian.hpp"
#include "mpi/topology_Cartesian.hpp"
#include "mpi/type.hpp"
#include "multiarray.hpp"
#include "randin.hpp"  // Integrated randomizer class

constexpr int SEED{2027}, NUM_GENERATION{100};
constexpr size_t DIMENSIONS{3};

/// Problem Size
#if !defined(DIM_X) || !defined(DIM_Y) || !defined(DIM_Z)
#define DIM_X 124
#define DIM_Y 124
#define DIM_Z 124
#endif

#if !defined(ELEMENT_TYPE_MACRO)
#define ELEMENT_TYPE_MACRO uint8_t
#endif

using ELEMENT_TYPE = ELEMENT_TYPE_MACRO;

int main(int argc, char** argv)
{
  if (!conway::initialize_mpi(argc, argv)) return EXIT_FAILURE;
  conway::run_options options;
  multi_array::multi_array_shape<DIMENSIONS> global_shape(DIM_Z, DIM_Y, DIM_X);
  try
  {
    options = conway::parse_options(argc, argv, NUM_GENERATION);
    if (options.help)
    {
      conway::print_help();
      MPI_Finalize();
      return EXIT_SUCCESS;
    }
    conway::apply_shape(options, global_shape);
    conway::prepare_output(options);
  }
  catch (const std::exception& error)
  {
    int rank = 0;
    MPI_Comm_rank(MPI_COMM_WORLD, &rank);
    if (rank == 0) std::cerr << error.what() << "\n";
    MPI_Abort(MPI_COMM_WORLD, EXIT_FAILURE);
    return EXIT_FAILURE;
  }

  {
    mpi_array::array_cartesian<ELEMENT_TYPE, DIMENSIONS>
      grid(global_shape, MPI_COMM_WORLD);  // shape of entire board.

    if (grid.topology.comm_cart != MPI_COMM_NULL)
    {
      grid.commit_halo_mpi_datatypes();
      conway::report_configuration(grid.topology.comm_cart, global_shape, grid.topology.local_shape,
                                    2 * grid.current_data.size() * sizeof(ELEMENT_TYPE));

      // initialize entire board.
      array_randomizer<int> rng(SEED, 0, 99);

      for (size_t gi = 0; gi < global_shape.dims[0]; ++gi)
      {
        for (size_t gj = 0; gj < global_shape.dims[1]; ++gj)
        {
          for (size_t gk = 0; gk < global_shape.dims[2]; ++gk)
          {
            ELEMENT_TYPE val{static_cast<ELEMENT_TYPE>((rng() < 20) ? 1 : 0)};

            size_t start_i = grid.topology.starts[0] - 1;
            size_t end_i = grid.topology.ends[0] - 1;
            size_t start_j = grid.topology.starts[1] - 1;
            size_t end_j = grid.topology.ends[1] - 1;
            size_t start_k = grid.topology.starts[2] - 1;
            size_t end_k = grid.topology.ends[2] - 1;

            if (gi >= start_i && gi <= end_i &&
                gj >= start_j && gj <= end_j &&
                gk >= start_k && gk <= end_k)
            {  // exclude halos
              size_t local_i = gi - start_i + 1;
              size_t local_j = gj - start_j + 1;
              size_t local_k = gk - start_k + 1;
              grid.current_data(local_i, local_j, local_k) = val;
            }
          }
        }
      }

      // Run the simulation
      MPI_Barrier(grid.topology.comm_cart);
      double begin_time{MPI_Wtime()};
      double evolving_time = 0.0;
      for (int generation = 0; generation < options.generations; ++generation)
      {
        const double step_begin = MPI_Wtime();
        conway::evolve(grid);
        evolving_time += MPI_Wtime() - step_begin;

        if (options.write_output)
        {
          const auto filename = options.output_directory /
                                ("output_step_" + std::to_string(generation) + ".bin");
          mpi_io::write_array_Cartesian_io_binary(grid, filename.string());
        }
      }

      MPI_Barrier(grid.topology.comm_cart);
      double total_time{MPI_Wtime() - begin_time};

      conway::report_times(grid.topology.comm_cart, evolving_time, total_time, options.generations);
    }
  }

  MPI_Finalize();
  return EXIT_SUCCESS;
}
