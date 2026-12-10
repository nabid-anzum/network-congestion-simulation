
set -euo pipefail
cd "$SRC/simulation"

test -n "${CC:-}"
test -n "${CXX:-}"

export CXXFLAGS="${CXXFLAGS:-} -std=gnu++11 -O2 -Wno-error"
export CFLAGS="${CFLAGS:-} -O2 -Wno-error"

python waf configure \
    --build-profile=optimized \
    --disable-python \
    --disable-tests \
    --enable-modules=core,network,internet,point-to-point,applications,mpi,config-store,tools

