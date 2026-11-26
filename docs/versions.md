# Tool versions

Installed by `scripts/setup-tools.sh` (into `.tools/`, git-ignored) on 2026-11-24, host `home-ubuntu`
(Linux 7.0.0-42, x86-64). Checked by `scripts/check-tools.sh all` (logs in `build/`).

Every pin below (OSS CAD Suite release and sha256, the Verilator and Yosys version strings, the UVM commits, the ORFS
digest) is defined once, in `scripts/env.sh`; `tests/test_scripts.py` checks that this file records the same values.
`setup-tools.sh` checks the tarball against the sha256 before extracting it and keeps an existing
`.tools/oss-cad-suite` only if its `VERSION` file names the pinned release. `check-tools.sh versions` compares what
`verilator --version` and `yosys -V` print with the pins.

**Host prerequisites** (not in `.tools/`; `setup-tools.sh` installs none of them): perl (`bin/verilator` is a Perl
script); make (GNU Make 4.4.1 here); g++, because Verilator's `verilated.mk` compiles the generated C++ with `g++`:
g++ 15.2.0 (Ubuntu 15.2.0-16ubuntu1) was used, and the UVM builds (`--binary`, `--timing`) need C++20 coroutines
(`-fcoroutines`, GCC 10 or newer); git and curl (for `setup-tools.sh`); uv 0.13.5 (from `.venv/pyvenv.cfg`) for the
Python environment; Docker only for synthesis (`scripts/synth.sh`, `check-tools.sh orfs`). `SKIP_ORFS=1
scripts/setup-tools.sh` skips the ORFS image; without docker on PATH the pull is skipped with a warning.

| Tool | Version / pin | Source |
|---|---|---|
| OSS CAD Suite | release `2026-11-24`, `oss-cad-suite-linux-x64-20261124.tgz`, sha256 `b19b923934ff1625c8d8057d1f652e37f4272bcb6a5e391df5b090d06ff51efb` | https://github.com/YosysHQ/oss-cad-suite-build/releases/download/2026-11-24/oss-cad-suite-linux-x64-20261124.tgz |
| ↳ Verilator | `5.055 devel rev v5.054-374-gb3a6da96b (mod)` (bundled; ≥ 5.040, no separate build needed; a development build, see the notes) | OSS CAD Suite |
| ↳ Yosys | `0.71+101 (git sha1 c20ecc62a)` with `slang.so` plugin (yosys-slang) | OSS CAD Suite |
| ↳ SymbiYosys / solvers | `sby` from the suite; Yices 2.8.0 (the solver `formal/mx_dot.sby` uses); Z3 4.15.5 and Boolector 3.2.4 are bundled but unused | OSS CAD Suite |
| UVM | IEEE 1800.2-2017 1.0 kit (upstream git state 60b56b09), commit `795b5f263c5d440c26e6d3598b406d44dd23fbd9` | https://github.com/antmicro/uvm-verilator (`master`) |
| Verilator-UVM example | commit `e2c9b49ab9a99298190dd1fb580bd59e2c0a7dd8` (2026-04-20) | https://github.com/antmicro/verilator-uvm-example |
| OpenROAD-flow-scripts | image `openroad/orfs@sha256:232178156fe8d320b2f025fd01c9a43d69e61ae9ff4ee98b45e77d4ffbd1b124` (Jenkins `OpenROAD-flow-scripts-Public/master` build 1825; image created 2026-11-24); Yosys 0.68+post inside | Docker Hub; pinned by digest in `scripts/env.sh` (`ORFS_IMAGE`), used by `scripts/synth.sh` and `scripts/check-tools.sh` |
| Python | CPython 3.12.15 via `uv` | `uv sync` (see `uv.lock`) |
| cocotb | 2.1.0 | PyPI |
| ml_dtypes | 0.7.0 | PyPI |
| numpy / pytest | 2.5.5 / 9.2.0 | PyPI |

Notes:
- The suite's Verilator reports itself as a development build, `Verilator 5.055 devel rev v5.054-374-gb3a6da96b
  (mod)`. The OSS CAD Suite builds Verilator from its development branch (hence `devel` and a `git describe`
  revision), and `(mod)` is Verilator's mark for a build from a source tree with local changes, made by the suite's
  build, not on this host. This is the binary exactly as shipped in the dated 2026-11-24 release; nothing was rebuilt
  or patched locally. Checked on 2026-11-25: all 15 629 files under `.tools/oss-cad-suite` outside `__pycache__` were
  created by the one extraction of the tarball (ctime 2026-11-24 11:28 PST) and none was modified after the release;
  `bin/verilator` and `libexec/verilator_bin` keep the release's own timestamps (2026-11-24 02:25 PST). The only newer
  files are Python `__pycache__` entries. The release is pinned by sha256, so the `(mod)` build is reproducible even
  though it is not a tagged Verilator release (independent review M4).
- The Antmicro example's README fetches UVM 1800.2-2020.3.1 from accellera.org; this project follows the plan and uses
  upstream UVM 2017-1.0 from Antmicro's GitHub mirror. The example passes with it: `UVM_ERROR : 0`, `UVM_FATAL : 0`
  (`build/uvm-example/run.log`), compiled with `+define+UVM_NO_DPI`.
- ORFS check: `make DESIGN_CONFIG=./designs/asap7/gcd/config.mk` inside the image runs to `6_final.gds`
  (`build/orfs-gcd/flow.log`).
