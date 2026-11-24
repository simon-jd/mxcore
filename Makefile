# mxcore top-level targets. Tools: scripts/setup-tools.sh; Python env: uv sync.
ARCH ?= 1
.PHONY: test cocotb vectors

test:
	uv run pytest -q tests

vectors:
	uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000

cocotb:
	mkdir -p build/cocotb/arch$(ARCH)
	uv run $(MAKE) -C tests/cocotb ARCH=$(ARCH)
	uv run python scripts/check_results.py build/cocotb/arch$(ARCH)/results.xml 4
