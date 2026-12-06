#include <algorithm>
#include <array>
#include <cstdint>
#include <utility>
#include <vector>

#include "conway/evolve.hpp"
#include "conway/runtime.hpp"

// Independent scalar reference: enumerate every periodic Moore neighbor in
// global coordinates, then compare each rank's owned cells after every step.
template <typename T, size_t N>
int check_case(const multi_array::multi_array_shape<N>& shape, int pattern)
{
  mpi_array::array_cartesian<T, N> grid(shape, MPI_COMM_WORLD);
  grid.commit_halo_mpi_datatypes();
  size_t total = shape.dims[0] * shape.strides[0];
  std::vector<int> reference(total), next(total);
  for (size_t id = 0; id < total; ++id)
  {
    reference[id] = pattern == 0 ? 0 : pattern == 1 ? 1
                                                    : static_cast<int>(((id * 6364136223846793005ULL + 2027) >> 60) < (N == 2 ? 8 : 4));
  }

  // A blinker straddling both periodic and rank boundaries.
  if constexpr (N == 2)
  {
    if (pattern == 3)
    {
      std::fill(reference.begin(), reference.end(), 0);
      reference[0] = reference[1 % shape.dims[1]] = reference[shape.dims[1] - 1] = 1;
    }
  }

  const auto& local = grid.topology.local_shape;
  auto global_index = [&](size_t local_id)
  {
    size_t global_id = 0;
    for (size_t d = 0; d < N; ++d)
    {
      const auto coordinate = (local_id / local.strides[d]) % local.dims[d];
      if (coordinate == 0 || coordinate == local.dims[d] - 1) return total;
      global_id += (grid.topology.starts[d] - 1 + coordinate - 1) * shape.strides[d];
    }
    return global_id;
  };
  for (size_t id = 0; id < grid.current_data.size(); ++id)
  {
    const auto global_id = global_index(id);
    if (global_id != total) grid.current_data[id] = static_cast<T>(reference[global_id]);
  }

  int mismatches = 0;
  for (int generation = 0; generation < 12; ++generation)
  {
    for (size_t id = 0; id < total; ++id)
    {
      int neighbors = 0;
      const int combinations = N == 2 ? 9 : 27;
      for (int code = 0; code < combinations; ++code)
      {
        int digits = code;
        bool center = true;
        size_t neighbor_id = 0;
        for (size_t d = 0; d < N; ++d)
        {
          const int delta = digits % 3 - 1;
          digits /= 3;
          center = center && delta == 0;
          const auto coordinate = static_cast<int>((id / shape.strides[d]) % shape.dims[d]);
          const auto extent = static_cast<int>(shape.dims[d]);
          neighbor_id += static_cast<size_t>((coordinate + delta + extent) % extent) * shape.strides[d];
        }
        if (!center) neighbors += reference[neighbor_id];
      }
      const int birth = N == 2 ? 3 : 5, survival = N == 2 ? 2 : 4;
      next[id] = neighbors == birth || (reference[id] == 1 && neighbors == survival);
    }
    reference.swap(next);
    conway::evolve(grid);
    for (size_t id = 0; id < grid.current_data.size(); ++id)
    {
      const auto global_id = global_index(id);
      if (global_id != total && grid.current_data[id] != static_cast<T>(reference[global_id]))
        ++mismatches;
    }
  }
  return mismatches;
}

template <typename T, size_t N>
int check_dimension(int ranks)
{
  std::array<int, N> dims{};
  MPI_Dims_create(ranks, N, dims.data());
  int mismatches = 0;
  for (int scale : {1, 2, 5})
  {
    multi_array::multi_array_shape<N> shape;
    for (size_t d = 0; d < N; ++d)
      shape.dims[d] = static_cast<size_t>(dims[d] * scale + (scale == 5 ? d + 1 : 0));
    shape.compute_strides();
    for (int pattern = 0; pattern < 4; ++pattern)
      mismatches += check_case<T>(shape, pattern);
  }
  return mismatches;
}

template <typename T>
int check_type(int ranks)
{
  return check_dimension<T, 2>(ranks) + check_dimension<T, 3>(ranks);
}

int check_tile_edges(int ranks)
{
  // Cross multiple tiles and exercise incomplete trailing tiles. Use byte cells
  // for these larger oracle worlds; the small cases still cover all six types.
  const size_t x = CONWAY_TILE_X > 0 ? CONWAY_TILE_X + 9 : 139;
  const size_t y = CONWAY_TILE_Y > 0 ? CONWAY_TILE_Y + 5 : 35;
  // Each extent must be at least the number of ranks along that axis, or the
  // Cartesian decomposition aborts (102 ranks put 17 along Z in 3D, 128 put 8).
  std::array<int, 2> dims2{};
  std::array<int, 3> dims3{};
  MPI_Dims_create(ranks, 2, dims2.data());
  MPI_Dims_create(ranks, 3, dims3.data());
  const auto fit = [](size_t extent, int axis_ranks)
  { return std::max(extent, static_cast<size_t>(axis_ranks)); };
  return check_case<uint8_t, 2>(multi_array::multi_array_shape<2>(
                                  fit(y, dims2[0]), fit(x, dims2[1])), 2) +
         check_case<uint8_t, 3>(multi_array::multi_array_shape<3>(
                                  fit(7, dims3[0]), fit(y, dims3[1]), fit(x, dims3[2])), 2);
}

// Fill the owned cells with their global ids and poison the halos, run one
// exchange, then require every local cell, halos and corners included, to hold
// the id of the periodic global cell it mirrors.
template <size_t N, class Exchange>
int check_exchange(const multi_array::multi_array_shape<N>& shape, Exchange exchange)
{
  mpi_array::array_cartesian<long, N> grid(shape, MPI_COMM_WORLD);
  grid.commit_halo_mpi_datatypes();
  const auto& local = grid.topology.local_shape;
  auto mirrored = [&](size_t local_id, bool& owned)
  {
    long global_id = 0;
    owned = true;
    for (size_t d = 0; d < N; ++d)
    {
      const auto coordinate = static_cast<long>((local_id / local.strides[d]) % local.dims[d]);
      const auto extent = static_cast<long>(shape.dims[d]);
      owned = owned && coordinate != 0 && coordinate != static_cast<long>(local.dims[d]) - 1;
      const long global = (grid.topology.starts[d] - 2 + coordinate + extent) % extent;
      global_id += global * static_cast<long>(shape.strides[d]);
    }
    return global_id;
  };

  bool owned = false;
  for (size_t id = 0; id < grid.current_data.size(); ++id)
  {
    const long value = mirrored(id, owned);
    grid.current_data[id] = owned ? value : -1;
  }
  exchange(grid);
  int mismatches = 0;
  for (size_t id = 0; id < grid.current_data.size(); ++id)
    if (grid.current_data[id] != mirrored(id, owned)) ++mismatches;
  return mismatches;
}

template <size_t N>
int check_exchanges(int ranks)
{
  std::array<int, N> dims{};
  MPI_Dims_create(ranks, N, dims.data());
  int mismatches = 0;
  for (int scale : {1, 2, 5})
  {
    multi_array::multi_array_shape<N> shape;
    for (size_t d = 0; d < N; ++d)
      shape.dims[d] = static_cast<size_t>(dims[d] * scale + (scale == 5 ? d + 1 : 0));
    shape.compute_strides();
    mismatches += check_exchange(shape, [](auto& grid)
                                 { grid.begin_halo_exchange(); grid.finish_halo_exchange(); });
    mismatches += check_exchange(shape, [](auto& grid)
                                 { grid.exchange_halos_noneblocking(); });
    mismatches += check_exchange(shape, [](auto& grid)
                                 { grid.exchange_halos_blocking(); });
  }
  return mismatches;
}

// Copies must be deep and independent; moves must carry the size along and
// leave the source empty.
int check_multiarray()
{
  int failures = 0;
  multi_array::array<int, 2> source(3, 4);
  for (size_t i = 0; i < source.size(); ++i) source[i] = static_cast<int>(i);

  multi_array::array<int, 2> copy;
  copy = source;
  if (copy.size() != source.size() || copy.shape() != source.shape() ||
      copy.data() == source.data() ||
      !std::equal(source.begin(), source.end(), copy.begin()))
    ++failures;
  copy(0, 0) = -1;
  if (source(0, 0) != 0) ++failures;

  multi_array::array<int, 2> moved;
  moved = std::move(copy);
  if (moved.size() != source.size() || moved.shape() != source.shape() || moved(0, 0) != -1 ||
      moved(2, 3) != 11)
    ++failures;
  if (copy.size() != 0 || copy.data() != nullptr) ++failures;  // NOLINT(bugprone-use-after-move)

  multi_array::array<int, 2> constructed(std::move(moved));
  if (constructed.size() != source.size() || moved.size() != 0 || moved.data() != nullptr)
    ++failures;
  return failures;
}

int main(int argc, char** argv)
{
  if (!conway::initialize_mpi(argc, argv)) return EXIT_FAILURE;
  int ranks = 0, rank = 0;

  MPI_Comm_size(MPI_COMM_WORLD, &ranks);
  MPI_Comm_rank(MPI_COMM_WORLD, &rank);

  const int local[3] = {
    check_type<uint8_t>(ranks) +
      check_type<uint16_t>(ranks) +
      check_type<int>(ranks) +
      check_type<long>(ranks) +
      check_type<float>(ranks) +
      check_type<double>(ranks) + check_tile_edges(ranks),
    check_exchanges<2>(ranks) + check_exchanges<3>(ranks),
    check_multiarray()};

  int global[3] = {};
  MPI_Allreduce(local,
                global,
                3,
                MPI_INT,
                MPI_SUM,
                MPI_COMM_WORLD);
  if (rank == 0)
    std::cout << "Scalar reference mismatches: " << global[0] << "\n"
              << "Halo exchange mismatches: " << global[1] << "\n"
              << "multi_array assignment failures: " << global[2] << "\n";
  MPI_Finalize();
  return global[0] == 0 && global[1] == 0 && global[2] == 0 ? EXIT_SUCCESS : EXIT_FAILURE;
}
