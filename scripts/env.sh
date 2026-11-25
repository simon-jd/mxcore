# Source me: puts the pinned tools on PATH.
MXROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export MXROOT
export PATH="$MXROOT/.tools/oss-cad-suite/bin:$PATH"
export UVM_HOME="$MXROOT/.tools/uvm/src"
# The one place the ORFS image is pinned (docs/versions.md records the same digest; tests/test_scripts.py checks).
ORFS_IMAGE="openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124"
export ORFS_IMAGE
