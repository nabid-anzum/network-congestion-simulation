#!/usr/bin/env bash
set -Eeuo pipefail
export LC_ALL=C

PKG="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(realpath "$1")"
TC="$(realpath "$2")"
DEST="$3"

test ! -e "$DEST"

python3 -I -B - "$PKG" "$REPO" "$DEST" <<'PYTHON'
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

pkg, repo, dest = map(Path, sys.argv[1:])

catalog = json.loads((pkg / "catalog.json").read_text())

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

archive = repo / "repro/upstream-source.tar.gz"

assert sha(archive) == catalog["upstream_archive_sha256"]

dest.mkdir(parents=True)

extract = dest / "extract"
extract.mkdir()

with tarfile.open(archive, "r:gz") as tar:
    tar.extractall(extract, filter="data")

matches = [
    p.parent.parent
    for p in extract.rglob("third.cc")
    if p.parent.name == "scratch"
    and (p.parent.parent / "wscript").is_file()
]

assert len(matches) == 1
assert not (matches[0] / "build").exists()

matches[0].rename(dest / "simulation")

target = dest / "simulation/scratch/third.cc"
modified = pkg / "source/third.cc"

assert sha(target) == catalog["original_source_sha256"]
assert sha(modified) == catalog["modified_source_sha256"]

shutil.copyfile(modified, target)

assert sha(target) == catalog["modified_source_sha256"]

print("Pinned source restoration: PASSED")
print("Collective-aware source identity: PASSED")
PYTHON

MM="$TC/bin/micromamba"
PREFIX="$TC/legacy"

GCC="$(python3 -I -B - "$PREFIX" <<'PYTHON'
import sys
from pathlib import Path

root = Path(sys.argv[1]) / "bin"
preferred = root / "x86_64-conda_cos6-linux-gnu-gcc"

if preferred.is_file():
    print(preferred)
else:
    matches = sorted(
        p for p in root.glob("*-gcc")
        if Path(str(p)[:-3] + "g++").is_file()
    )

    assert len(matches) == 1
    print(matches[0])
PYTHON
)"

GXX="${GCC%gcc}g++"

test -x "$GCC"
test -x "$GXX"
test -x "$MM"

cd "$DEST/simulation"

timeout --kill-after=15s 10m \
    "$MM" --no-rc run --prefix "$PREFIX" \
    env CC="$GCC" CXX="$GXX" \
    CXXFLAGS="-std=gnu++11 -O2 -Wno-error" \
    CFLAGS="-O2 -Wno-error" \
    python waf configure \
    --build-profile=optimized \
    --disable-python \
    --disable-tests \
    --enable-modules=core,network,internet,point-to-point,applications,mpi,config-store,tools

timeout --kill-after=15s 25m \
    "$MM" --no-rc run --prefix "$PREFIX" \
    env CC="$GCC" CXX="$GXX" \
    CXXFLAGS="-std=gnu++11 -O2 -Wno-error" \
    CFLAGS="-O2 -Wno-error" \
    python waf build -j2

test -x build/scratch/third

sha256sum build/scratch/third

echo "CLEAN REFINED BUILD PASSED"
