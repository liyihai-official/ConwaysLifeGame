#!/bin/bash -l
#PBS -l place=scatter
#PBS -l filesystems=home:flare
#PBS -k doe
#PBS -j oe
#
# Conway 2D/3D scaling tests on ALCF Aurora (PBS Pro + PALS mpiexec), pure MPI
# (OMP_NUM_THREADS=1), 102 ranks per node (cores 0 and 52 are reserved for the OS).
#
# Run every command from the project root (the folder with CMakeLists.txt), inside
# your project directory on /lus/flare (ALCF asks not to submit from home).
#
#   bash benchmark_script/conway_aurora.sh build         # login node: build into build-aurora/
#   DRY=1 bash benchmark_script/conway_aurora.sh submit  # preview jobs, estimates, qsub lines
#   bash benchmark_script/conway_aurora.sh submit        # one PBS job per node count (1-4 nodes)
#   bash benchmark_script/conway_aurora.sh summary       # median times, speedup, efficiency
#
# Pilot first (sizes are uncertain): a short 1-node job on the debug queue, then use the
# ns/cell/gen that `summary` reports as NS_2D / NS_3D for the estimates of the full run:
#   NPS="1 102" REPS=1 QUEUE=debug bash benchmark_script/conway_aurora.sh submit
#
# np -> nodes = ceil(np / 102), ranks per node = ceil(np / nodes); e.g. 256 -> 3 nodes x 86.
# Inside an interactive allocation, `bash benchmark_script/conway_aurora.sh run` runs
# every np that fits, each on the first ceil(np/102) nodes.
#
# Settings (environment variables; shapes use "x", 2D is YxX, 3D is ZxYxX):
#   NPS          total MPI process counts     (1 2 4 8 16 32 64 102 128 204 256 306 408)
#   DIMS         "2D 3D"     SCALING  "strong weak"     REPS  repetitions per point (3)
#   strong: fixed global grid     SHAPE_2D=32768x32768 GENS_2D=100   SHAPE_3D=768x768x768 GENS_3D=50
#   weak:   fixed grid per rank   WEAK_LOCAL_2D=2048x2048 WEAK_GENS_2D=400
#                                 WEAK_LOCAL_3D=128x128x128 WEAK_GENS_3D=200
#   CHECK=1      run tests/conway_correctness once per np before timing it
#   BUILD_DIR=build-aurora  RESULTS=results/Aurora/conway  NOGPU=1 (MPIR_CVAR_ENABLE_GPU=0)
# Submit only:
#   ACCOUNT=dist_relational_alg  QUEUE=capacity  WALLTIME=H:MM:SS (default: from estimate)
#   GROUP=tier0|none (keep a job's nodes in one rack)  MAIL=address (mail on abort/end)
#   NS_2D=0.5 NS_3D=2.0 INIT_NS=5 LAUNCH_SEC=5 (estimate inputs: ns per cell-generation per
#   core, ns per global cell for initialization, seconds per mpiexec launch)
# Build only:  CXX=icpx  AURORA_CXXFLAGS=-march=sapphirerapids  BUILD_JOBS=16
#
# Results: $RESULTS/runs_<job>_n<nodes>.csv (one row per run), checks_<job>_n<nodes>.csv,
# logs/<job>/ (full output, with each rank's CPU affinity), meta_<job>.txt.
# A run whose key is already in any runs_*.csv is skipped, so resubmitting resumes.

set -u -o pipefail

NPS=${NPS:-"1 2 4 8 16 32 64 102 128 204 256 306 408"}
PPN_MAX=${PPN_MAX:-102}
DIMS=${DIMS:-"2D 3D"}
SCALING=${SCALING:-"strong weak"}
REPS=${REPS:-3}
SHAPE_2D=${SHAPE_2D:-32768x32768};           GENS_2D=${GENS_2D:-100}
SHAPE_3D=${SHAPE_3D:-768x768x768};           GENS_3D=${GENS_3D:-50}
WEAK_LOCAL_2D=${WEAK_LOCAL_2D:-2048x2048};   WEAK_GENS_2D=${WEAK_GENS_2D:-400}
WEAK_LOCAL_3D=${WEAK_LOCAL_3D:-128x128x128}; WEAK_GENS_3D=${WEAK_GENS_3D:-200}
CHECK=${CHECK:-1}
BUILD_DIR=${BUILD_DIR:-build-aurora}
RESULTS=${RESULTS:-results/Aurora/conway}
NOGPU=${NOGPU:-1}
MPIEXEC=${MPIEXEC:-mpiexec}

# Variables forwarded to the PBS job (values must not contain commas).
FORWARD=(NPS PPN_MAX DIMS SCALING REPS SHAPE_2D GENS_2D SHAPE_3D GENS_3D WEAK_LOCAL_2D
         WEAK_GENS_2D WEAK_LOCAL_3D WEAK_GENS_3D CHECK BUILD_DIR RESULTS NOGPU)

die() { echo "conway_aurora: $*" >&2; exit 1; }

nodes_for() { echo $(( ($1 + PPN_MAX - 1) / PPN_MAX )); }
ppn_for()   { local n; n=$(nodes_for "$1"); echo $(( ($1 + n - 1) / n )); }

# Half the ranks on socket 0 (cores 1..51), half on socket 1 (cores 53..103).
cpu_list() {
  local s0=$(( ($1 + 1) / 2 )) s1=$(( $1 / 2 ))
  # paste, not seq -s: (BSD seq leaves a trailing separator)
  echo "list:$( { seq 1 "$s0"; (( s1 > 0 )) && seq 53 $(( 52 + s1 )); } | paste -sd: - )"
}
bind_desc() {  # human-readable form of cpu_list
  local s0=$(( ($1 + 1) / 2 )) s1=$(( $1 / 2 )) out
  out=$( (( s0 == 1 )) && echo 1 || echo "1-$s0")
  (( s1 == 1 )) && out+=",53"
  (( s1 > 1 )) && out+=",53-$(( 52 + s1 ))"
  echo "$out"
}
now() { date +%Y-%m-%dT%H:%M:%S%z; }

cells() { local IFS=x n=1 e; for e in $1; do n=$(( n * e )); done; echo "$n"; }

# Global shape for one run. Weak scaling multiplies the per-rank shape by a balanced
# process grid (largest factor first, the order MPI_Dims_create uses).
global_shape() {  # scaling dim np
  local scaling=$1 dim=$2 np=$3
  if [[ $scaling == strong ]]; then
    [[ $dim == 2D ]] && echo "$SHAPE_2D" || echo "$SHAPE_3D"; return
  fi
  local local_shape=$WEAK_LOCAL_3D; [[ $dim == 2D ]] && local_shape=$WEAK_LOCAL_2D
  python3 - "$np" "$local_shape" <<'EOF'
import sys
def splits(n, d):
    if d == 1:
        yield (n,)
        return
    for f in range(1, n + 1):
        if n % f == 0:
            for rest in splits(n // f, d - 1):
                yield (f,) + rest
np, local = int(sys.argv[1]), [int(x) for x in sys.argv[2].split("x")]
best = min(splits(np, len(local)), key=lambda t: (max(t), sum(x * x for x in t)))
print("x".join(str(a * b) for a, b in zip(sorted(best, reverse=True), local)))
EOF
}

generations() {  # scaling dim
  case $1:$2 in
    strong:2D) echo "$GENS_2D" ;;      strong:3D) echo "$GENS_3D" ;;
    weak:2D)   echo "$WEAK_GENS_2D" ;; weak:3D)   echo "$WEAK_GENS_3D" ;;
  esac
}

size_label() {  # what stays fixed in a series: the global grid (strong) or the per-rank grid (weak)
  case $1:$2 in
    strong:2D) echo "$SHAPE_2D" ;;      strong:3D) echo "$SHAPE_3D" ;;
    weak:2D)   echo "$WEAK_LOCAL_2D" ;; weak:3D)   echo "$WEAK_LOCAL_3D" ;;
  esac
}

validate_settings() {
  local s d np
  [[ $REPS =~ ^[1-9][0-9]*$ && $PPN_MAX =~ ^[1-9][0-9]*$ ]] || die "REPS and PPN_MAX must be positive integers"
  (( PPN_MAX <= 102 )) || die "PPN_MAX > 102 would use the reserved cores 0 and 52"
  for np in $NPS; do [[ $np =~ ^[1-9][0-9]*$ ]] || die "bad process count in NPS: $np"; done
  for s in $SCALING; do [[ $s == strong || $s == weak ]] || die "SCALING takes strong and/or weak"; done
  for d in $DIMS; do [[ $d == 2D || $d == 3D ]] || die "DIMS takes 2D and/or 3D"; done
  [[ $SHAPE_2D =~ ^[1-9][0-9]*x[1-9][0-9]*$ && $WEAK_LOCAL_2D =~ ^[1-9][0-9]*x[1-9][0-9]*$ ]] \
    || die "2D shapes must look like 1024x1024"
  [[ $SHAPE_3D =~ ^[1-9][0-9]*x[1-9][0-9]*x[1-9][0-9]*$ && $WEAK_LOCAL_3D =~ ^[1-9][0-9]*x[1-9][0-9]*x[1-9][0-9]*$ ]] \
    || die "3D shapes must look like 256x256x256"
  for s in GENS_2D GENS_3D WEAK_GENS_2D WEAK_GENS_3D; do
    [[ ${!s} =~ ^[1-9][0-9]*$ ]] || die "$s must be a positive integer"
  done
}

in_project_root() { [[ -f CMakeLists.txt ]] && grep -q 'project(ConwayExtreme' CMakeLists.txt; }

# ---------------------------------------------------------------- build (login node)
do_build() {
  in_project_root || die "run from the project root (the folder with CMakeLists.txt)"
  command -v cmake > /dev/null || module load cmake || die "cmake not found"
  cmake -S . -B "$BUILD_DIR" -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_CXX_COMPILER="${CXX:-icpx}" \
    -DCMAKE_CXX_FLAGS="${AURORA_CXXFLAGS:--march=sapphirerapids}" || exit 1
  cmake --build "$BUILD_DIR" -j "${BUILD_JOBS:-16}" || exit 1
  ls -l "$BUILD_DIR"/conways-game-2D "$BUILD_DIR"/conways-game-3D "$BUILD_DIR"/conway_correctness
}

# ---------------------------------------------------------------- submit (login node)
estimate_seconds() {  # space-separated np list -> estimated seconds for one job
  local np s d shape g total=0 run
  for np in $1; do
    (( CHECK )) && total=$(( total + 15 ))
    for s in $SCALING; do
      for d in $DIMS; do
        shape=$(global_shape "$s" "$d" "$np"); g=$(generations "$s" "$d")
        run=$(awk -v c="$(cells "$shape")" -v np="$np" -v g="$g" -v r="$REPS" \
                  -v ns="$([[ $d == 2D ]] && echo "${NS_2D:-0.5}" || echo "${NS_3D:-2.0}")" \
                  -v init="${INIT_NS:-5}" -v launch="${LAUNCH_SEC:-5}" \
                  'BEGIN { printf "%d", r * (c / np * g * ns * 1e-9 + c * init * 1e-9 + launch) + 0.5 }')
        total=$(( total + run ))
      done
    done
  done
  echo "$total"
}

hms() { printf '%d:%02d:%02d' $(( $1 / 3600 )) $(( $1 % 3600 / 60 )) $(( $1 % 60 )); }

do_submit() {
  validate_settings
  in_project_root || die "run from the project root (the folder with CMakeLists.txt)"
  local dry=${DRY:-0} account=${ACCOUNT:-dist_relational_alg} queue=${QUEUE:-capacity}
  local group=${GROUP:-tier0} script
  script=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)/$(basename -- "${BASH_SOURCE[0]}")
  if (( ! dry )); then
    local exe
    for exe in conways-game-2D conways-game-3D conway_correctness; do
      [[ -x $BUILD_DIR/$exe ]] || die "missing $BUILD_DIR/$exe; run: bash benchmark_script/conway_aurora.sh build"
    done
    command -v qsub > /dev/null || die "qsub not found (run on an Aurora login node)"
  fi

  local -A by_nodes=()
  local np n
  for np in $NPS; do n=$(nodes_for "$np"); by_nodes[$n]+="${by_nodes[$n]:+ }$np"; done

  echo "account=$account queue=$queue scaling=($SCALING) dims=($DIMS) reps=$REPS check=$CHECK"
  echo "strong: 2D $SHAPE_2D x $GENS_2D gen, 3D $SHAPE_3D x $GENS_3D gen"
  echo "weak (per rank): 2D $WEAK_LOCAL_2D x $WEAK_GENS_2D gen, 3D $WEAK_LOCAL_3D x $WEAK_GENS_3D gen"
  echo "estimate inputs: NS_2D=${NS_2D:-0.5} NS_3D=${NS_3D:-2.0} ns/cell/gen/core, INIT_NS=${INIT_NS:-5}, LAUNCH_SEC=${LAUNCH_SEC:-5}"
  for n in $(printf '%s\n' "${!by_nodes[@]}" | sort -n); do
    local est wall place
    est=$(estimate_seconds "${by_nodes[$n]}")
    if [[ -n ${WALLTIME:-} ]]; then wall=$WALLTIME
    else  # twice the estimate plus 10 minutes, at least 15 minutes, in 5-minute steps
      local sec=$(( est * 2 + 600 )); (( sec < 900 )) && sec=900
      wall=$(hms $(( (sec + 299) / 300 * 300 )))
    fi
    place=scatter; [[ $group == tier0 ]] && place=scatter:group=tier0
    local fwd="" v  # this job runs only its own process counts
    for v in "${FORWARD[@]}"; do
      if [[ $v == NPS ]]; then fwd+="${fwd:+,}NPS=${by_nodes[$n]}"; else fwd+="${fwd:+,}$v=${!v}"; fi
    done
    local cmd=(qsub -A "$account" -q "$queue" -l "select=$n" -l "walltime=$wall" -l "place=$place"
               -N "conway_n$n" -v "$fwd")
    [[ -n ${MAIL:-} ]] && cmd+=(-M "$MAIL" -m ae)
    cmd+=("$script")
    printf '\nnodes=%s  np: %s  estimate ~%s  walltime %s\n' "$n" "${by_nodes[$n]}" "$(hms "$est")" "$wall"
    for np in ${by_nodes[$n]}; do
      local p; p=$(ppn_for "$np")
      printf '  np=%-4s %3d ranks/node  cores %s\n' "$np" "$p" "$(bind_desc "$p")"
    done
    if (( dry )); then
      printf '  DRY:'; printf ' %q' "${cmd[@]}"; echo
    else
      "${cmd[@]}" || die "qsub failed for nodes=$n"
    fi
  done
}

# ---------------------------------------------------------------- run (inside PBS)
append_csv() { echo "$2" >> "$1"; }

do_run() {
  validate_settings
  cd -- "${PBS_O_WORKDIR:?run this inside a PBS job (qsub) or an interactive allocation}" || exit 1
  local job=${PBS_JOBID%%.*} nodefile=${PBS_NODEFILE:?}
  local -a hosts
  mapfile -t hosts < <(awk 'NF && !seen[$1]++ { print $1 }' "$nodefile")
  local nnodes=${#hosts[@]} exe
  for exe in conways-game-2D conways-game-3D conway_correctness; do
    [[ -x $BUILD_DIR/$exe ]] || die "missing $BUILD_DIR/$exe; build it first"
  done
  local logdir=$RESULTS/logs/$job
  mkdir -p -- "$logdir" || exit 1
  local csv=$RESULTS/runs_${job}_n${nnodes}.csv chk=$RESULTS/checks_${job}_n${nnodes}.csv
  [[ -f $csv ]] || echo "key,scaling,dim,np,nodes,ppn,size,shape,generations,rep,evolve_s,total_s,owned_rank0,job,date" > "$csv"
  [[ -f $chk ]] || echo "np,nodes,ppn,status,mismatches,job,date" > "$chk"
  (( NOGPU )) && export MPIR_CVAR_ENABLE_GPU=0

  {
    echo "date: $(now)"; echo "job: ${PBS_JOBID:-} queue: ${PBS_QUEUE:-} nodes: $nnodes"
    echo "git: $(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
    echo "--- settings:"; for v in "${FORWARD[@]}"; do echo "$v=${!v}"; done
    echo "--- build:"; grep -E '^(CMAKE_CXX_COMPILER|CMAKE_CXX_FLAGS|CMAKE_BUILD_TYPE|CONWAY_|DIM_|DATA_TYPE)[A-Z_]*:' \
      "$BUILD_DIR/CMakeCache.txt" 2>/dev/null
    echo "--- mpich:"; mpichversion 2>/dev/null | head -5
    echo "--- modules:"; module list 2>&1
    echo "--- env:"; env | grep -E '^(MPICH_|MPIR_CVAR_|FI_|PALS_|OMP_)' | sort
    echo "--- racks (nodes per rack):"; printf '%s\n' "${hosts[@]}" | sed -E 's/c[0-9]+s.*//' | sort | uniq -c | paste -sd' ' -
    echo "--- nodes:"; printf '%s\n' "${hosts[@]}"
  } > "$RESULTS/meta_${job}.txt" 2>&1

  local failures=0 np need ppn bind hostfile s d rep shape g key log rc
  for np in $NPS; do
    need=$(nodes_for "$np")
    if (( need > nnodes )); then echo "SKIP np=$np: needs $need nodes, this job has $nnodes"; continue; fi
    ppn=$(ppn_for "$np"); bind=$(cpu_list "$ppn")
    hostfile=$logdir/hosts_$need
    printf '%s\n' "${hosts[@]:0:need}" > "$hostfile"
    local launch=("$MPIEXEC" -n "$np" -ppn "$ppn" --cpu-bind "$bind" --hostfile "$hostfile"
                  --env OMP_NUM_THREADS=1 --env OMP_DYNAMIC=FALSE)

    if (( CHECK )) && ! grep -qs "^$np,.*,pass," "$RESULTS"/checks_*.csv; then
      log=$logdir/check_np${np}.log
      echo "CHECK np=$np ($need nodes x $ppn)"
      "${launch[@]}" "$BUILD_DIR/conway_correctness" < /dev/null > "$log" 2>&1; rc=$?
      local mism; mism=$(awk -F': ' '/^Scalar reference mismatches/ { print $2 }' "$log")
      if (( rc == 0 )) && [[ $mism == 0 ]]; then
        append_csv "$chk" "$np,$need,$ppn,pass,0,$job,$(now)"
      else
        append_csv "$chk" "$np,$need,$ppn,FAIL,${mism:-NA},$job,$(now)"
        echo "  FAILED (exit $rc, mismatches ${mism:-none reported}); skipping np=$np, see $log"
        failures=$(( failures + 1 )); continue
      fi
    fi

    for s in $SCALING; do
      for d in $DIMS; do
        shape=$(global_shape "$s" "$d" "$np"); g=$(generations "$s" "$d")
        for (( rep = 1; rep <= REPS; rep++ )); do
          key="$s:$d:$np:$shape:$g:$rep"
          if grep -qs "^$key," "$RESULTS"/runs_*.csv; then echo "DONE already: $key"; continue; fi
          log=$logdir/${s}_${d}_np${np}_rep${rep}.log
          echo "RUN $s $d np=$np ($need nodes x $ppn) shape=$shape gens=$g rep=$rep"
          { echo "+ ${launch[*]} $BUILD_DIR/conways-game-$d --shape ${shape//x/ } --generations $g --no-output"
          } > "$log"
          "${launch[@]}" "$BUILD_DIR/conways-game-$d" --shape ${shape//x/ } --generations "$g" --no-output \
            < /dev/null >> "$log" 2>&1; rc=$?
          local evolve total owned world ranks
          evolve=$(awk -F': ' '/^Total evolving time/ { print $2 }' "$log")
          total=$(awk -F': ' '/^Total simulation time/ { print $2 }' "$log")
          owned=$(awk -F': ' '/^Owned shape rank 0:/ { gsub(/ /, "x", $2); print $2 }' "$log")
          world=$(awk -F': ' '/^World shape:/ { gsub(/ /, "x", $2); print $2 }' "$log")
          ranks=$(awk -F': ' '/^MPI ranks:/ { print $2 }' "$log")
          if (( rc != 0 )) || [[ -z $evolve || $world != "$shape" || $ranks != "$np" ]]; then
            echo "  FAILED (exit $rc, world=${world:-?}, ranks=${ranks:-?}); see $log"
            failures=$(( failures + 1 )); continue
          fi
          append_csv "$csv" "$key,$s,$d,$np,$need,$ppn,$(size_label "$s" "$d"),$shape,$g,$rep,$evolve,$total,$owned,$job,$(now)"
        done
      done
    done
  done
  echo "FINISHED job=$job nodes=$nnodes failures=$failures"
  (( failures == 0 ))
}

# ---------------------------------------------------------------- summary
do_summary() {
  python3 - "$RESULTS" <<'EOF'
import csv, glob, math, os, statistics, sys
root = sys.argv[1]
rows, seen = [], set()
for path in sorted(glob.glob(os.path.join(root, "runs_*.csv"))):
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            if r["key"] not in seen:
                seen.add(r["key"]); rows.append(r)
if not rows:
    sys.exit(f"no results in {root}/runs_*.csv")
series = {}
for r in rows:
    series.setdefault((r["scaling"], r["dim"], r["size"], r["generations"]), {}).setdefault(int(r["np"]), []).append(r)
out, calib = [], {}
for (scaling, dim, size, gens), points in sorted(series.items()):
    gens = int(gens)
    label = "global" if scaling == "strong" else "per rank"
    print(f"\n{scaling} scaling, {dim}, {label} {size}, {gens} generations")
    print(f"{'np':>5} {'nodes':>5} {'reps':>4} {'evolve_s':>10} {'speedup':>8} {'eff':>6} {'ns/cell/gen/core':>17}")
    base_np = min(points)
    base_t = statistics.median(float(r["evolve_s"]) for r in points[base_np])
    for np_ in sorted(points):
        rs = points[np_]
        t = statistics.median(float(r["evolve_s"]) for r in rs)
        c = math.prod(int(x) for x in rs[0]["shape"].split("x"))
        per_core = t * np_ / (c * gens) * 1e9
        if scaling == "strong":
            speedup = base_t * base_np / t
            eff = speedup / np_
        else:
            speedup = base_t / t * np_ / base_np
            eff = base_t / t
        if np_ == 1:
            calib.setdefault(dim, []).append(per_core)
        print(f"{np_:>5} {rs[0]['nodes']:>5} {len(rs):>4} {t:>10.4f} {speedup:>8.2f} {eff:>6.2f} {per_core:>17.3f}")
        out.append(dict(scaling=scaling, dim=dim, size=size, generations=gens, np=np_, nodes=rs[0]["nodes"],
                        reps=len(rs), evolve_s_median=f"{t:.6f}", speedup=f"{speedup:.4f}",
                        efficiency=f"{eff:.4f}", ns_per_cell_gen_core=f"{per_core:.4f}"))
    if base_np != 1:
        print(f"(speedup and efficiency relative to np={base_np})")
with open(os.path.join(root, "summary.csv"), "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0]))
    w.writeheader(); w.writerows(out)
print(f"\nwrote {os.path.join(root, 'summary.csv')}")
if calib:
    print("estimate inputs from np=1:", " ".join(f"NS_{d}={statistics.median(v):.3f}" for d, v in sorted(calib.items())))
EOF
}

# ---------------------------------------------------------------- dispatch
cmd=${1:-}
if [[ -z $cmd && ${PBS_ENVIRONMENT:-} == PBS_BATCH ]]; then cmd=run; fi
case $cmd in
  build)   do_build ;;
  submit)  do_submit ;;
  run)     do_run ;;
  summary) do_summary ;;
  *) sed -n '2,/^set -u/p' "${BASH_SOURCE[0]}" | grep -E '^#( |$)' | sed -E 's/^# ?//'; exit 1 ;;
esac
