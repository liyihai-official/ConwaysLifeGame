///
/// @file topology_Cartesian_exchange.inl
/// @brief Provides exchange halos methods for Cartesian array,
///        and other required method including MPI_Datatype.
/// @date Sept 4. 2026
/// @author Yihai Li
///

namespace mpi_array
{

///
/// @brief Create & Commit MPI_Datatypes for halo exchanges.
/// @tparam T element datatype
/// @tparam NumD Number of dimension of array.
/// @note This function uses @c MPI_Type_create_subarray to
///       create datatype for halo exchanges.
///
template <typename T, size_t NumD>
inline void array_cartesian<T, NumD>::commit_halo_mpi_datatypes()
{
  assert(!halo_exchange_active_);
  free_halo_mpi_datatypes();  // committing twice must not leak handles

  // Prepare for MPI_Type_create_subarray usage.
  std::array<int, NumD>
    array_size{},
    array_subsize{},
    array_starts{};

  for (size_t i = 0; i < NumD; ++i)
  {
    array_size[i] = topology.local_shape.dims[i];
    array_starts[i] = 0;
  }

  for (size_t i = 0; i < NumD; ++i)
  {
    for (size_t j = 0; j < NumD; ++j)
      array_subsize[j] = topology.local_shape.dims[j];

    array_subsize[i] = 1;

    MPI_Type_create_subarray(
      NumD,
      array_size.data(),     // number of elements of the full array
      array_subsize.data(),  // number of elements of the subarray
      array_starts.data(),   // starting coordinates in each dimension
      MPI_ORDER_C,
      mpi_type::mpi_type_traits<T>::get(),  // element datatype
      &topology.halos[i]);

    MPI_Type_commit(&topology.halos[i]);
  }

  commit_neighborhood_mpi_datatypes();
}

///
/// @brief Create the send/receive datatypes and neighbor ranks for the
///         Moore-neighborhood exchange.
///
/// For the offset vector o in {-1, 0, 1}^NumD (o != 0), the send region is
/// the owned layer facing o, and the receive region is the halo layer on
/// side o. Along a dimension with o_d = 0 both regions cover only the owned
/// cells, so no message depends on another and all of them can be in flight
/// together. Faces, edges and corners are separate messages.
///
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::commit_neighborhood_mpi_datatypes()
{
  std::array<int, NumD> sizes{}, subsizes{}, send_starts{}, recv_starts{}, coords{};
  for (size_t d = 0; d < NumD; ++d)
    sizes[d] = static_cast<int>(topology.local_shape.dims[d]);

  for (size_t n = 0; n < num_neighbors; ++n)
  {
    int digits = direction_code(n);
    for (size_t d = 0; d < NumD; ++d)
    {
      const int offset = digits % 3 - 1;
      digits /= 3;
      const int owned = sizes[d] - 2;

      subsizes[d] = offset == 0 ? owned : 1;
      send_starts[d] = offset > 0 ? owned : 1;
      recv_starts[d] = offset < 0 ? 0 : offset > 0 ? owned + 1 : 1;
      // Every dimension is periodic: wrap the neighbor's coordinates.
      coords[d] = (topology.coordinates[d] + offset + topology.dims[d]) % topology.dims[d];
    }

    MPI_Cart_rank(topology.comm_cart, coords.data(), &neighbor_ranks_[n]);

    MPI_Type_create_subarray(NumD, sizes.data(), subsizes.data(), send_starts.data(),
                             MPI_ORDER_C, mpi_type::mpi_type_traits<T>::get(), &send_types_[n]);
    MPI_Type_commit(&send_types_[n]);

    MPI_Type_create_subarray(NumD, sizes.data(), subsizes.data(), recv_starts.data(),
                             MPI_ORDER_C, mpi_type::mpi_type_traits<T>::get(), &recv_types_[n]);
    MPI_Type_commit(&recv_types_[n]);
  }
}

/// @brief Free every committed halo datatype (faces and neighborhood).
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::free_halo_mpi_datatypes()
{
  auto release = [](auto& types)
  {
    for (auto& type : types)
      if (type != MPI_DATATYPE_NULL) MPI_Type_free(&type);
  };
  release(topology.halos);
  release(send_types_);
  release(recv_types_);
}

///
/// @brief Post the four face messages of dimension @p d (staged exchange)
///         with @c MPI_Isend & @c MPI_Irecv .
///
/// @tparam T element datatype
/// @tparam NumD number of array dimensions.
///
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::start_halo_direction(size_t d)
{
  const auto stride = topology.local_shape.strides[d];
  const auto extent = topology.local_shape.dims[d];
  const int left = topology.nbr_src[d], right = topology.nbr_dest[d];

  MPI_Irecv(current_data.data() + (extent - 1) * stride,
            1,
            topology.halos[d],
            right,
            0,
            topology.comm_cart,
            &face_requests_[0]);
  MPI_Irecv(current_data.data(),
            1,
            topology.halos[d],
            left,
            1,
            topology.comm_cart,
            &face_requests_[1]);
  MPI_Isend(current_data.data() + stride,
            1,
            topology.halos[d],
            left,
            0,
            topology.comm_cart,
            &face_requests_[2]);
  MPI_Isend(current_data.data() + (extent - 2) * stride,
            1,
            topology.halos[d],
            right,
            1,
            topology.comm_cart,
            &face_requests_[3]);
}

///
/// @brief Post the whole Moore-neighborhood exchange: 3^NumD - 1 receives
///         first, then 3^NumD - 1 sends, all with @c MPI_Irecv / @c MPI_Isend .
///
/// The tag is the base-3 code of the direction the message travels in. A
/// halo on side o is filled by the neighbor at offset o, which sends in
/// direction -o, whose code is (3^NumD - 1) - code(o). Distinct tags keep the
/// directions apart when one rank is the neighbor on several sides (fewer than
/// three ranks along a dimension, including itself).
///
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::begin_halo_exchange()
{
  assert(!halo_exchange_active_);
  T* base = current_data.data();
  constexpr int last_code = static_cast<int>(num_neighbors);  // 3^NumD - 1

  for (size_t n = 0; n < num_neighbors; ++n)
    MPI_Irecv(base, 1, recv_types_[n], neighbor_ranks_[n], last_code - direction_code(n),
              topology.comm_cart, &halo_requests_[n]);
  for (size_t n = 0; n < num_neighbors; ++n)
    MPI_Isend(base, 1, send_types_[n], neighbor_ranks_[n], direction_code(n),
              topology.comm_cart, &halo_requests_[num_neighbors + n]);

  halo_exchange_active_ = true;
}

/// @brief Wait for every message posted by begin_halo_exchange().
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::finish_halo_exchange()
{
  assert(halo_exchange_active_);
  MPI_Waitall(static_cast<int>(halo_requests_.size()), halo_requests_.data(), MPI_STATUSES_IGNORE);
  halo_exchange_active_ = false;
}

///
/// @brief Staged non-blocking exchange: for each dimension in turn, post the
///         four face messages and wait for them before the next dimension.
///
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::exchange_halos_noneblocking()
{
  assert(!halo_exchange_active_);
  for (size_t d = 0; d < NumD; ++d)
  {
    start_halo_direction(d);
    MPI_Waitall(static_cast<int>(face_requests_.size()), face_requests_.data(), MPI_STATUSES_IGNORE);
  }
}

///
/// @brief Exchange halos using blocking method by using
///         @c MPI_Sendrecv .
///
/// @tparam T element datatype
/// @tparam NumD number of array dimensions.
///
template <typename T, size_t NumD>
void array_cartesian<T, NumD>::exchange_halos_blocking()
{
  assert(!halo_exchange_active_);
  for (size_t d = 0; d < NumD; ++d)
  {
    int  // left (src) and recv (dest)
      left_rank{topology.nbr_src[d]},
      right_rank{topology.nbr_dest[d]};

    size_t
      stride{topology.local_shape.strides[d]},
      dim_size{topology.local_shape.dims[d]};

    size_t
      send_left_idx{1 * stride},
      recv_right_idx{(dim_size - 1) * stride};
    size_t
      send_right_idx{(dim_size - 2) * stride},
      recv_left_idx{0 * stride};

    // Send to left (src) and recv (dest) from right
    //  in each dimension.
    MPI_Sendrecv(
      &current_data[send_left_idx],
      1,
      topology.halos[d],
      left_rank,
      0,
      &current_data[recv_right_idx],
      1,
      topology.halos[d],
      right_rank,
      0,
      topology.comm_cart,
      MPI_STATUS_IGNORE);

    // Send to right (src) and recv (dest) from left
    //  in each dimension.
    MPI_Sendrecv(
      &current_data[send_right_idx],
      1,
      topology.halos[d],
      right_rank,
      0,
      &current_data[recv_left_idx],
      1,
      topology.halos[d],
      left_rank,
      0,
      topology.comm_cart,
      MPI_STATUS_IGNORE);
  }
}

}  // namespace mpi_array