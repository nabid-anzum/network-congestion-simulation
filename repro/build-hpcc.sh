
set -euo pipefail
cd "$SRC/simulation"

python waf build -j2

