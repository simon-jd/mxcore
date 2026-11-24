# cocotb + Verilator for rtl/mx_dot.sv.  Run from the repo root with `make cocotb [ARCH=0|1]`.
ROOT := $(abspath $(CURDIR)/../..)
# appended, so the uv venv's python/cocotb come first and only verilator etc. come from the suite
export PATH := $(PATH):$(ROOT)/.tools/oss-cad-suite/bin

ARCH ?= 1
export ARCH
SIM ?= verilator
TOPLEVEL_LANG = verilog
VERILOG_SOURCES = $(ROOT)/rtl/mx_dot.sv $(ROOT)/rtl/mx_dot_props.sv
COCOTB_TOPLEVEL = mx_dot
COCOTB_TEST_MODULES = test_mx_dot
SIM_BUILD = $(ROOT)/build/cocotb/arch$(ARCH)/sim_build
COCOTB_RESULTS_FILE = $(ROOT)/build/cocotb/arch$(ARCH)/results.xml
EXTRA_ARGS += -GARCH=$(ARCH) -Wall -Wno-fatal --assert

include $(shell cocotb-config --makefiles)/Makefile.sim
