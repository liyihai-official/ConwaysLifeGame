
#include <mpi.h>

#include <cstdint>
#include <iostream>

#include "mpi/topology_Cartesian.hpp"
#include "mpi/type.hpp"
#include "multiarray.hpp"
#include "randin.hpp"  // Integrated randomizer class

constexpr size_t DIMENSIONS = 2;

/// @brief Evolves the game grid by one generation.
void evolve(mpi_array::array_cartesian<uint16_t, DIMENSIONS>& grid)
{
  auto& current = grid.current_data;
  auto& next = grid.next_data;
  const auto& shape = grid.topology.local_shape;

  // 1. Exchange boundary layers (halos) with adjacent MPI processes
  grid.exchange_halos_noneblocking();

  // 2. Apply Conway's rules to the local domain (excluding the 1-cell halo padding)
  for (size_t i = 1; i < shape.dims[0] - 1; ++i)
  {
    for (size_t j = 1; j < shape.dims[1] - 1; ++j)
    {
      // Count the 8 surrounding neighbors
      uint16_t alive_neighbors =
        current(i - 1, j - 1) + current(i - 1, j) + current(i - 1, j + 1) +
        current(i, j - 1) + current(i, j + 1) +
        current(i + 1, j - 1) + current(i + 1, j) + current(i + 1, j + 1);

      // Rule 1 & 2: Any live cell with 2 or 3 live neighbors survives.
      if (current(i, j) == 1)
      {
        next(i, j) = (alive_neighbors == 2 || alive_neighbors == 3) ? 1 : 0;
      }
      // Rule 3 & 4: Any dead cell with exactly 3 live neighbors becomes a live cell.
      else
      {
        next(i, j) = (alive_neighbors == 3) ? 1 : 0;
      }
    }
  }

  // 3. Swap the current and next arrays for the upcoming generation
  current.swap(next);
}

int main(int argc, char** argv)
{
  // Initialize MPI Environment
  MPI_Init(&argc, &argv);

  // Set a global shape for the Game of Life grid
  multi_array::multi_array_shape<DIMENSIONS> global_shape(32, 32);

  {
    // Initialize the Cartesian grid array wrapper
    mpi_array::array_cartesian<uint16_t, DIMENSIONS> grid(global_shape, MPI_COMM_WORLD);

    // Only proceed if this process is part of the Cartesian topology
    if (grid.topology.comm_cart != MPI_COMM_NULL)
    {
      // Commit MPI custom datatypes for the 2D array slices (halos)
      grid.commit_halo_mpi_datatypes();

      // Initialize the randomizer with a unique seed per rank for local data variance
      array_randomizer<uint16_t> rng(grid.topology.rank + 2026, 0, 1);

      // Populate the initial state randomly (inner domain only).
      // By utilizing operator()(), we draw random numbers iteratively so we bypass halo coordinates.
      for (size_t i = 1; i < grid.topology.local_shape.dims[0] - 1; ++i)
      {
        for (size_t j = 1; j < grid.topology.local_shape.dims[1] - 1; ++j)
        {
          grid.current_data(i, j) = rng();
        }
      }

      // Run the simulation
      const int num_generations = 2;
      for (int step = 0; step < num_generations; ++step)
      {
        evolve(grid);

        // Print the grid state at specific intervals (uncomment to trace output).
        // if (step % 50 == 0)
        {
          if (grid.topology.rank == 0) std::cout << "\n--- Generation " << step << " ---\n";
          std::cout << grid;
        }
      }
    }
  }

  MPI_Finalize();
  return 0;
}