# cocotb + Verilator. Run from the repo root with `make cocotb [ARCH=0|1]` (mx_dot, the default TOP),
# `make cocotb8 FMT=1|2` (TOP=mx_dot8), `make cocotb-add` (TOP=fp32_add).
ROOT := $(abspath $(CURDIR)/../..)
# appended, so the uv venv's python/cocotb come first and only verilator etc. come from the suite
export PATH := $(PATH):$(ROOT)/.tools/oss-cad-suite/bin

TOP ?= mx_dot
ARCH ?= 1
FMT ?= 1
export ARCH FMT
SIM ?= verilator
TOPLEVEL_LANG = verilog

ifeq ($(TOP),mx_dot)
VERILOG_SOURCES = $(ROOT)/rtl/mx_dot.sv $(ROOT)/rtl/mx_dot_props.sv
COCOTB_TEST_MODULES = test_mx_dot
OUTDIR = $(ROOT)/build/cocotb/arch$(ARCH)
EXTRA_ARGS += -GARCH=$(ARCH)
else ifeq ($(TOP),mx_dot8)
VERILOG_SOURCES = $(ROOT)/rtl/mx_dot8.sv
COCOTB_TEST_MODULES = test_mx_dot8
OUTDIR = $(ROOT)/build/cocotb/dot8_f$(FMT)
EXTRA_ARGS += -GFMT=$(FMT)
else ifeq ($(TOP),fp32_add)
VERILOG_SOURCES = $(ROOT)/rtl/fp32_add.sv
COCOTB_TEST_MODULES = test_fp32_add
OUTDIR = $(ROOT)/build/cocotb/fp32_add
else
$(error unknown TOP=$(TOP))
endif

COCOTB_TOPLEVEL = $(TOP)
SIM_BUILD = $(OUTDIR)/sim_build
COCOTB_RESULTS_FILE = $(OUTDIR)/results.xml
EXTRA_ARGS += -Wall -Wno-fatal --assert

include $(shell cocotb-config --makefiles)/Makefile.sim
