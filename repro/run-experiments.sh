#!/usr/bin/env bash
set -Eeuo pipefail
export LC_ALL=C
umask 077

test "$(id -u)" -ne 0
test "$#" -eq 1

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WORK="$(realpath -- "$1")"
TC="$WORK/toolchain"
SIM="$WORK/build-src/simulation"
MM="$TC/bin/micromamba"
PREFIX="$TC/legacy"
RUNS="$WORK/runs"

export REPO WORK TC SIM MM PREFIX RUNS
export HOME="$TC/home"
export TMPDIR="$TC/tmp"
export XDG_CACHE_HOME="$TC/cache"
export XDG_CONFIG_HOME="$TC/config"
export XDG_DATA_HOME="$TC/data"
export MAMBA_ROOT_PREFIX="$TC/mamba"
export CONDA_PKGS_DIRS="$TC/mamba/pkgs"
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1

test -x "$SIM/build/scratch/third"

CPUS="$(python3 -c 'import os; print(",".join(map(str,sorted(os.sched_getaffinity(0))[:2])))')"

limited() {
    taskset -c "$CPUS" nice -n 15 ionice -c 3 "$@"
}

echo "Reproducing 18 pilot experiments"

limited timeout --kill-after=20s 40m \
    python3 -u -B "$REPO/scripts/pilot.py" "$RUNS/pilot-v1"

echo "Reproducing complete parameter sweep"

limited timeout --kill-after=20s 90m \
    python3 -u -B "$REPO/scripts/sweep.py"

echo "Reproducing smoke tests and comparing raw measurements"

limited timeout --kill-after=20s 15m \
    python3 -u -B "$REPO/repro/replay.py" "$WORK"

echo "FULL EXPERIMENT REPRODUCTION PASSED"
