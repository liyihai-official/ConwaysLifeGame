///
/// @file topology_Cartesian.hpp
/// @brief This file is header file of Cartesian structure
///   in mpi_topology
///
/// @author Yihai Li
/// @date Sept. 2 2026
/// @version 1.0
/// @note This file is part of the Conway's Life Game project.
///
///
#ifndef TOPOLOGY_CARTESIAN_HPP_YIHAI
#define TOPOLOGY_CARTESIAN_HPP_YIHAI

#pragma once
#include <mpi.h>

#include <array>
#include <cstdlib>
#include <iostream>

#include "mpi/type.hpp"
#include "multiarray.hpp"

/*
 *
 *
 * namespace of mpi topology, which contains types of MPI_Topology
 * structures and provides various features for distributed communication.
 *
 */

namespace mpi_topology
{

///
/// @brief This strucure provides a MPI Topology Cartesian
///         strucure, combining with resource management.
///
/// @tparam T Value type of array
/// @tparam NumD Number of dimensions.
///
template <typename T, size_t NumD>
struct Cartesian
{
  typedef multi_array::multi_array_shape<NumD> array_shape;
  typedef std::array<int, NumD> array_idx;
  typedef std::array<MPI_Datatype, NumD> array_halos;

 public:
  array_shape global_shape, local_shape;
  array_idx starts{}, ends{}, dims{}, periods{};
  array_idx nbr_src{}, nbr_dest{}, coordinates{};
  array_halos halos{};
  int rank{-1}, size{-1};

 public:
  MPI_Comm comm_cart{MPI_COMM_NULL};

 public:
  Cartesian() noexcept = default;

  // MPI Can not be copy (shallow)
  Cartesian(const Cartesian&) = delete;
  Cartesian& operator=(const Cartesian&) = delete;

  // MPI Can be move safely
  Cartesian(Cartesian&&) noexcept;
  Cartesian& operator=(Cartesian&&) noexcept;

  // Customized for MPI resource management
  ~Cartesian();

  // Constructor
  explicit Cartesian(const array_shape&, MPI_Comm);

};  // end of struct Cartesian
}  // end of namespace mpi_topology

/*
 *
 *
 *
 *
 *
 */

#include <unistd.h>

#include <iomanip>
/// @brief
namespace mpi_array
{

///
/// @brief Prividing an array on MPI_Cartesian topological layout.
/// @tparam T Value type of array.
/// @tparam NumD Number of dimensions.
///
template <typename T, size_t NumD>
class array_cartesian
{
  // Private member variables
 public:
  /// Number of Moore neighbors: 3^NumD - 1 (8 in 2D, 26 in 3D).
  static constexpr size_t num_neighbors = []
  {
    size_t count = 1;
    for (size_t d = 0; d < NumD; ++d) count *= 3;
    return count - 1;
  }();

  mpi_topology::Cartesian<T, NumD> topology{};
  multi_array::array<T, NumD> current_data{}, next_data{};

  // Cons & Decons
 public:
  array_cartesian(
    const multi_array::multi_array_shape<NumD>& global_shape,
    MPI_Comm comm) : topology(global_shape,
                              comm),
                     current_data(topology.local_shape),
                     next_data(topology.local_shape)
  {
    neighbor_ranks_.fill(MPI_PROC_NULL);
    send_types_.fill(MPI_DATATYPE_NULL);
    recv_types_.fill(MPI_DATATYPE_NULL);
  }
  ~array_cartesian();

 public:
  /// delete cons and assignment operator.
  array_cartesian(const array_cartesian&) = delete;
  array_cartesian(array_cartesian&&) = delete;

  array_cartesian& operator=(const array_cartesian&) = delete;
  array_cartesian& operator=(array_cartesian&&) = delete;

  // Communication Methods
 public:
  /// Commits the face datatypes (staged exchanges) and the Moore-neighborhood
  /// datatypes (begin/finish_halo_exchange). Call once before exchanging.
  void commit_halo_mpi_datatypes();
  // begin_halo_exchange() posts the messages for every face, edge and corner at
  // once; finish_halo_exchange() waits for all of them. The strict interior can
  // therefore be computed while the whole exchange is in flight. Only the
  // initializing MPI thread may call these; do not swap buffers in between.
  void begin_halo_exchange();
  void finish_halo_exchange();
  // Staged exchanges: one dimension after another, each carrying the halos the
  // previous dimensions received, so corners arrive in two hops.
  void exchange_halos_noneblocking();
  void exchange_halos_blocking();

 private:
  // Staged face exchange (exchange_halos_noneblocking).
  std::array<MPI_Request, 4> face_requests_{};
  void start_halo_direction(size_t);

  // Moore-neighborhood exchange (begin/finish_halo_exchange). Entry n is the
  // n-th nonzero offset vector in base-3 order, dimension 0 least significant.
  std::array<int, num_neighbors> neighbor_ranks_{};
  std::array<MPI_Datatype, num_neighbors> send_types_{}, recv_types_{};
  std::array<MPI_Request, 2 * num_neighbors> halo_requests_{};
  bool halo_exchange_active_{false};
  void commit_neighborhood_mpi_datatypes();
  void free_halo_mpi_datatypes();
  static constexpr int direction_code(size_t n)
  {  // skip the all-zero offset (the cell itself) in the middle of the codes
    return static_cast<int>(n < num_neighbors / 2 ? n : n + 1);
  }

  // friend function
 public:
  template <class _T, size_t _NumD>
  friend std::ostream& operator<<(std::ostream&, const array_cartesian<_T, _NumD>&);

};  // end of class array_cartesian
}  // end of namespace mpi_array

#include "topology_Cartesian.inl"
#include "topology_Cartesian_exhange.inl"

#endif  // end if TOPOLOGY_CARTESIAN_HPP_YIHAI
