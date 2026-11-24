# Source me: puts the pinned tools on PATH.
MXROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MXROOT
export PATH="$MXROOT/.tools/oss-cad-suite/bin:$PATH"
export UVM_HOME="$MXROOT/.tools/uvm/src"
