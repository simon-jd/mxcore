# mxcore top-level targets. Tools: scripts/setup-tools.sh; Python env: uv sync.
ARCH ?= 1
TEST ?= directed_test
SEED ?= 1
UVM_TESTS := directed_test random_test backpressure_test reset_inflight_test
.PHONY: test cocotb vectors uvm uvm-all

test:
	uv run pytest -q tests

vectors:
	uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000

cocotb:
	mkdir -p build/cocotb/arch$(ARCH)
	uv run $(MAKE) -C tests/cocotb ARCH=$(ARCH)
	uv run python scripts/check_results.py build/cocotb/arch$(ARCH)/results.xml 4

uvm:
	bash scripts/run-uvm.sh $(TEST) $(ARCH) $(SEED)

uvm-all:
	set -e; for t in $(UVM_TESTS); do bash scripts/run-uvm.sh $$t $(ARCH) $(SEED); done
