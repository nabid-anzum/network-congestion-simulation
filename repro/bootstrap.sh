#!/usr/bin/env bash
set -Eeuo pipefail
export LC_ALL=C
umask 077

test "$(id -u)" -ne 0
test "$#" -eq 1
test "$(uname -m)" = x86_64

python3 -c 'import sys; assert sys.version_info >= (3,12)'

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORK="$(realpath -m -- "$1")"

test ! -e "$WORK"
test ! -L "$1"

if [[ "$WORK" =~ [[:space:]] ]]; then
    echo "Workspace path must not contain whitespace."
    exit 1
fi

(
    cd "$HERE"
    sha256sum -c upstream-source.sha256
)

mkdir -m 700 "$WORK"

TC="$WORK/toolchain"
SRC="$WORK/build-src"
PREFIX="$TC/legacy"
MM="$TC/bin/micromamba"

mkdir -p "$TC/bin" "$TC/downloads" "$TC/home" \
    "$TC/tmp" "$TC/cache" "$TC/config" "$TC/data" \
    "$TC/mamba/pkgs" "$SRC" "$WORK/runs" "$WORK/validation"

export WORK TC SRC PREFIX MM
export HOME="$TC/home"
export TMPDIR="$TC/tmp"
export XDG_CACHE_HOME="$TC/cache"
export XDG_CONFIG_HOME="$TC/config"
export XDG_DATA_HOME="$TC/data"
export MAMBA_ROOT_PREFIX="$TC/mamba"
export CONDA_PKGS_DIRS="$TC/mamba/pkgs"
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1

ARCHIVE="$TC/downloads/micromamba.tar.bz2"

if [ -n "${MSC_MICROMAMBA_ARCHIVE:-}" ]; then
    cp -- "$MSC_MICROMAMBA_ARCHIVE" "$ARCHIVE"
else
    curl --fail --location --show-error \
        --proto '=https' --proto-redir '=https' \
        --retry 3 --connect-timeout 30 --max-time 300 \
        https://micro.mamba.pm/api/micromamba/linux-64/2.10.0 \
        -o "$ARCHIVE"
fi

printf '%s  %s\n' \
    "9a97976244929bbae28fb1fae504e74a3e7e6d1932870e3a03321f01b7fbd07b" \
    "$ARCHIVE" | sha256sum -c -

python3 - "$ARCHIVE" "$MM" "$HERE/upstream-source.tar.gz" "$SRC" <<'PYTHON'
import shutil
import sys
import tarfile
from pathlib import Path

archive, binary, source, target = map(Path, sys.argv[1:])

with tarfile.open(archive, "r:bz2") as tar:
    member = tar.getmember("bin/micromamba")
    assert member.isfile()

    with tar.extractfile(member) as src, binary.open("xb") as out:
        shutil.copyfileobj(src, out)

binary.chmod(0o700)

with tarfile.open(source, "r:gz") as tar:
    tar.extractall(target, filter="data")

print("Pinned source extraction: PASSED")
PYTHON

printf '%s  %s\n' \
    "701f39c06f8e6a670a0e186c8479b9e5c0502a2f0cda6cef65d83bdd2875e8bd" \
    "$MM" | sha256sum -c -

"$MM" --version

CPUS="$(python3 -c 'import os; print(",".join(map(str,sorted(os.sched_getaffinity(0))[:2])))')"

limited() {
    taskset -c "$CPUS" nice -n 15 ionice -c 3 "$@"
}

echo "Installing exact pinned dependency versions"

if [ -n "${MSC_PACKAGE_CACHE:-}" ]; then
    echo "Copying existing project-local package cache"

    cp -a --reflink=auto \
        "$MSC_PACKAGE_CACHE/." "$TC/mamba/pkgs/"

    if limited timeout --kill-after=15s 15m \
        "$MM" --no-rc create \
        --offline --yes --prefix "$PREFIX" \
        --file "$HERE/locked-explicit.txt"
    then
        echo "Dependency installation mode: offline cache"
        printf '%s\n' "offline cache" > "$WORK/validation/install-mode.txt"
    else
        echo "Offline attempt failed; preserving partial environment"

        if [ -e "$PREFIX" ]; then
            mv -T "$PREFIX" "$TC/legacy.offline-attempt"
        fi

        limited timeout --kill-after=15s 30m \
            "$MM" --no-rc create --yes --prefix "$PREFIX" \
            --file "$HERE/locked-explicit.txt"

        printf '%s\n' "online fallback" > "$WORK/validation/install-mode.txt"
    fi
else
    limited timeout --kill-after=15s 30m \
        "$MM" --no-rc create --yes --prefix "$PREFIX" \
        --file "$HERE/locked-explicit.txt"

    printf '%s\n' "online explicit manifest" > "$WORK/validation/install-mode.txt"
fi

python3 -B "$HERE/package-check.py" verify \
    "$HERE/package-manifest.json" "$PREFIX" \
    | tee "$WORK/validation/package-validation.json"

echo "Configuring fresh simulator"

limited timeout --kill-after=15s 10m \
    "$MM" --no-rc run --prefix "$PREFIX" \
    bash --noprofile --norc "$HERE/configure-hpcc.sh"

echo "Compiling fresh simulator"

limited timeout --kill-after=20s 45m \
    "$MM" --no-rc run --prefix "$PREFIX" \
    bash --noprofile --norc "$HERE/build-hpcc.sh"

test -x "$SRC/simulation/build/scratch/third"

sha256sum "$SRC/simulation/build/scratch/third" \
    > "$WORK/validation/reproduced-binary-sha256.txt"

echo "CLEAN SIMULATOR BUILD PASSED"
