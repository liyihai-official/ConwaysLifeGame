cmake_minimum_required(VERSION 3.15)
project(ConwaysLifeGame LANGUAGES CXX)

set(PROJECT_AUTHOR "Yihai Li")
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)


if(NOT CMAKE_BUILD_TYPE)
  message(STATUS "No build type selected, defaulting to Release")
  set(CMAKE_BUILD_TYPE Release)
endif()

find_package(MPI REQUIRED)
option(CONWAY_ENABLE_OPENMP "Enable hybrid MPI + OpenMP/SIMD Conway kernels" ON)
if(CONWAY_ENABLE_OPENMP)
  find_package(OpenMP REQUIRED COMPONENTS CXX)
endif()

# 1. INTERFACE Library)
add_library(common_settings INTERFACE)
target_compile_features(common_settings INTERFACE cxx_std_20)


# Public include
target_include_directories(common_settings INTERFACE
  ${CMAKE_CURRENT_SOURCE_DIR}/include
)

# Warning error
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
  target_compile_options(common_settings INTERFACE
    -Wall
    -Wextra
    -Wpedantic
    -Werror 
  )
endif()

# Compile Optimization Flag
set(CMAKE_CXX_FLAGS "${CMAKE_CXX_FLAGS} -O3")

# Execs
add_executable(conways-game-2D conway2D.cc src/mpi/io_Cartesian.cc)
add_executable(conways-game-3D conway3D.cc src/mpi/io_Cartesian.cc)
add_executable(conways-game-2D-legacy conway2D_legacy.cc src/mpi/io_Cartesian.cc)
add_executable(conways-game-3D-legacy conway3D_legacy.cc src/mpi/io_Cartesian.cc)

# linkings
set(EXECUTABLES
  conways-game-2D
  conways-game-3D
  conways-game-2D-legacy
  conways-game-3D-legacy
)

# Compile definition macros
set(DIM_X 124 CACHE STRING "X dimension for Conway's Game")
set(DIM_Y 124 CACHE STRING "Y dimension for Conway's Game")
set(DIM_Z 124 CACHE STRING "Z dimension for Conway's Game")

set(DATA_TYPE "uint8_t" CACHE STRING "Datatype for elements in Conway's Game")

target_compile_definitions(common_settings INTERFACE
  DIM_X=${DIM_X}
  DIM_Y=${DIM_Y}
  DIM_Z=${DIM_Z}
  ELEMENT_TYPE_MACRO=${DATA_TYPE}
)

foreach(EXEC IN LISTS EXECUTABLES)
  target_link_libraries(${EXEC} PRIVATE common_settings MPI::MPI_CXX)
endforeach()

add_library(conway_settings INTERFACE)
target_link_libraries(conway_settings INTERFACE common_settings MPI::MPI_CXX)
set(CONWAY_CPU_TARGET "default" CACHE STRING "CPU target: default, generic, native, avx2, znver4")
set_property(CACHE CONWAY_CPU_TARGET PROPERTY STRINGS default generic native avx2 znver4)
set(CONWAY_VECTOR_WIDTH "0" CACHE STRING "Preferred x86 vector width: 0 (compiler default), 128, 256, 512")
set(CONWAY_TILE_X "0" CACHE STRING "Spatial tile columns; 0 disables tiling")
set(CONWAY_TILE_Y "0" CACHE STRING "Spatial tile rows; 0 disables tiling")
option(CONWAY_VECTOR_REPORT "Emit GCC vectorization diagnostics in the build log" OFF)
foreach(TILE CONWAY_TILE_X CONWAY_TILE_Y)
  if(NOT "${${TILE}}" MATCHES "^[0-9]+$")
    message(FATAL_ERROR "${TILE} must be a nonnegative integer")
  endif()
endforeach()
if((CONWAY_TILE_X EQUAL 0 AND NOT CONWAY_TILE_Y EQUAL 0) OR
   (CONWAY_TILE_Y EQUAL 0 AND NOT CONWAY_TILE_X EQUAL 0))
  message(FATAL_ERROR "Tile X and Y must both be zero or both be positive")
endif()
if(NOT CONWAY_CPU_TARGET MATCHES "^(default|generic|native|avx2|znver4)$")
  message(FATAL_ERROR "Unsupported CONWAY_CPU_TARGET")
endif()
if(NOT CONWAY_VECTOR_WIDTH MATCHES "^(0|128|256|512)$")
  message(FATAL_ERROR "Unsupported CONWAY_VECTOR_WIDTH")
endif()
if(NOT CONWAY_CPU_TARGET STREQUAL "default" OR NOT CONWAY_VECTOR_WIDTH STREQUAL "0")
  if(NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
    message(FATAL_ERROR "The CPU tuning options currently require GCC")
  endif()
  if(CONWAY_CPU_TARGET STREQUAL "native")
    target_compile_options(conway_settings INTERFACE -march=native -mtune=native)
  elseif(CONWAY_CPU_TARGET STREQUAL "generic")
    target_compile_options(conway_settings INTERFACE -march=x86-64 -mtune=generic)
  elseif(CONWAY_CPU_TARGET STREQUAL "avx2")
    target_compile_options(conway_settings INTERFACE -march=x86-64-v3 -mtune=znver4)
  elseif(CONWAY_CPU_TARGET STREQUAL "znver4")
    target_compile_options(conway_settings INTERFACE -march=znver4 -mtune=znver4)
  endif()
  if((NOT CONWAY_CPU_TARGET MATCHES "^(default|native)$" OR
      NOT CONWAY_VECTOR_WIDTH STREQUAL "0") AND
      NOT CMAKE_SYSTEM_PROCESSOR MATCHES "^(x86_64|AMD64|amd64)$")
    message(FATAL_ERROR "This CPU profile requires x86_64")
  endif()
  if(NOT CONWAY_VECTOR_WIDTH STREQUAL "0")
    target_compile_options(conway_settings INTERFACE -mprefer-vector-width=${CONWAY_VECTOR_WIDTH})
  endif()
endif()
if(CONWAY_VECTOR_REPORT)
  if(NOT CMAKE_CXX_COMPILER_ID STREQUAL "GNU")
    message(FATAL_ERROR "Vector reports currently require GCC")
  endif()
  target_compile_options(conway_settings INTERFACE -fopt-info-vec-optimized-missed)
endif()
target_compile_definitions(conway_settings INTERFACE
  CONWAY_CPU_TARGET_NAME="${CONWAY_CPU_TARGET}"
  CONWAY_VECTOR_WIDTH=${CONWAY_VECTOR_WIDTH}
  CONWAY_TILE_X=${CONWAY_TILE_X} CONWAY_TILE_Y=${CONWAY_TILE_Y})
if(CONWAY_ENABLE_OPENMP)
  target_link_libraries(conway_settings INTERFACE OpenMP::OpenMP_CXX)
endif()
foreach(EXEC conways-game-2D conways-game-3D)
  target_link_libraries(${EXEC} PRIVATE conway_settings)
endforeach()

include(CTest)
if(BUILD_TESTING)
  add_executable(conway_correctness tests/conway_correctness.cc)
  target_link_libraries(conway_correctness PRIVATE conway_settings)
  foreach(RANKS 1 2 4 8)
    foreach(THREADS 1 2)
      math(EXPR TEST_PROCESSORS "${RANKS} * ${THREADS}")
      add_test(NAME conway_${RANKS}r_${THREADS}t
        COMMAND ${MPIEXEC_EXECUTABLE} ${MPIEXEC_NUMPROC_FLAG} ${RANKS}
          ${MPIEXEC_PREFLAGS} $<TARGET_FILE:conway_correctness> ${MPIEXEC_POSTFLAGS})
      set_tests_properties(conway_${RANKS}r_${THREADS}t PROPERTIES
        ENVIRONMENT "OMP_NUM_THREADS=${THREADS};OMP_DYNAMIC=FALSE"
        PROCESSORS ${TEST_PROCESSORS} TIMEOUT 60)
    endforeach()
  endforeach()
endif()
