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
}

///
/// @brief Exchange halos using none-blocking methods by using
///         @c MPI_Isend & @c MPI_Irecv .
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
  halo_request_count_ = 0;

  MPI_Irecv(current_data.data() + (extent - 1) * stride,
            1,
            topology.halos[d],
            right,
            0,
            topology.comm_cart,
            &halo_requests_[halo_request_count_++]);
  MPI_Irecv(current_data.data(),
            1,
            topology.halos[d],
            left,
            1,
            topology.comm_cart,
            &halo_requests_[halo_request_count_++]);
  MPI_Isend(current_data.data() + stride,
            1,
            topology.halos[d],
            left,
            0,
            topology.comm_cart,
            &halo_requests_[halo_request_count_++]);
  MPI_Isend(current_data.data() + (extent - 2) * stride,
            1,
            topology.halos[d],
            right,
            1,
            topology.comm_cart,
            &halo_requests_[halo_request_count_++]);
}

template <typename T, size_t NumD>
void array_cartesian<T, NumD>::begin_halo_exchange()
{
  assert(!halo_exchange_active_);
  halo_exchange_active_ = true;
  start_halo_direction(0);
}

template <typename T, size_t NumD>
void array_cartesian<T, NumD>::finish_halo_exchange()
{
  assert(halo_exchange_active_);
  for (size_t d = 0; d < NumD; ++d)
  {
    if (d != 0) start_halo_direction(d);
    MPI_Waitall(halo_request_count_, halo_requests_.data(), MPI_STATUSES_IGNORE);
  }
  halo_exchange_active_ = false;
}

template <typename T, size_t NumD>
void array_cartesian<T, NumD>::exchange_halos_noneblocking()
{
  begin_halo_exchange();
  finish_halo_exchange();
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