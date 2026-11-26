# mxcore top-level targets. Tools: scripts/setup-tools.sh; Python env: uv sync.
ARCH ?= 1
TEST ?= directed_test
SEED ?= 1
UVM_TESTS := $(shell cat uvm/tests.list)
.PHONY: test cocotb cocotb8 cocotb-add cocotb-tile cocotb-axi vectors uvm uvm-all uvm-tile uvm-tile-all coverage coverage-p3 formal mutants mutation mutants-p3 mutation-p3 regress lint

test:
	uv run pytest -q tests

vectors:
	uv run python -m model.gen_vectors --out vectors/ --seed 1 --random 100000
	uv run python -m model.gen_vectors --out vectors/ --seed 1 --set mx8 --random 20000
	uv run python -m model.gen_vectors --out vectors/ --seed 1 --set fp32add --random 50000
	uv run python -m model.gen_vectors --out vectors/ --seed 1 --set tile --jobs 300

cocotb:
	mkdir -p build/cocotb/arch$(ARCH)
	uv run $(MAKE) -C tests/cocotb ARCH=$(ARCH)
	uv run python scripts/check_results.py build/cocotb/arch$(ARCH)/results.xml 4

FMT ?= 1
cocotb8:
	mkdir -p build/cocotb/dot8_f$(FMT)
	rm -f build/cocotb/dot8_f$(FMT)/results.xml
	uv run $(MAKE) -C tests/cocotb TOP=mx_dot8 FMT=$(FMT)
	uv run python scripts/check_results.py build/cocotb/dot8_f$(FMT)/results.xml 4

cocotb-add:
	mkdir -p build/cocotb/fp32_add
	rm -f build/cocotb/fp32_add/results.xml
	uv run $(MAKE) -C tests/cocotb TOP=fp32_add
	uv run python scripts/check_results.py build/cocotb/fp32_add/results.xml 2

cocotb-tile:
	mkdir -p build/cocotb/tile_f$(FMT)
	rm -f build/cocotb/tile_f$(FMT)/results.xml
	uv run $(MAKE) -C tests/cocotb TOP=mx_tile FMT=$(FMT)
	uv run python scripts/check_results.py build/cocotb/tile_f$(FMT)/results.xml 6

cocotb-axi:
	mkdir -p build/cocotb/axi_f$(FMT)
	rm -f build/cocotb/axi_f$(FMT)/results.xml
	uv run $(MAKE) -C tests/cocotb TOP=mx_tile_axi FMT=$(FMT)
	uv run python scripts/check_results.py build/cocotb/axi_f$(FMT)/results.xml 19

uvm:
	bash scripts/run-uvm.sh $(TEST) $(ARCH) $(SEED)

uvm-all:
	set -e; for t in $(UVM_TESTS); do bash scripts/run-uvm.sh $$t $(ARCH) $(SEED); done

TILE_TESTS := $(shell cat uvm/tile/tests.list)
uvm-tile:
	bash scripts/run-uvm-tile.sh $(TEST) $(FMT) $(SEED)

uvm-tile-all:
	set -e; for t in $(TILE_TESTS); do bash scripts/run-uvm-tile.sh $$t $(FMT) $(SEED); done

coverage:
	uv run python tools/coverage_report.py --arch $(ARCH) --out build/uvm/coverage_arch$(ARCH).md $(foreach t,$(UVM_TESTS),build/uvm/arch$(ARCH)/$(t)_s$(SEED).dat)

# FMT 0, 1 and 2, seed 1, then the tile report. Non-zero if a bin is unhit, a log is missing or failed,
# or a bin's hit/unhit status differs from docs/results/coverage_p3.md.
coverage-p3:
	set -e; for f in 0 1 2; do $(MAKE) uvm-tile-all FMT=$$f SEED=1; done
	uv run python tools/coverage_report_tile.py --seed 1 --out build/coverage_p3.md --check docs/results/coverage_p3.md

formal:
	bash scripts/formal.sh prove_a$(ARCH) bmc_a$(ARCH) cover_a$(ARCH)

lint:
	bash lint/lint.sh

mutants:
	bash tools/gen_mutants.sh

mutation:
	bash tools/mutation.sh $(if $(NOPROPS),--noprops) $(ARCH) $(PATCHES)

mutants-p3:
	bash tools/gen_mutants_p3.sh $(OUTDIR)

mutation-p3:
	bash tools/mutation_p3.sh $(FMT) $(PATCHES)

regress:
	bash scripts/regress.sh $(if $(MUTATION),--mutation)
