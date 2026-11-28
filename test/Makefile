# Local tests of the Wokwi design (Tiny Tapeout runs no cocotb test for Wokwi projects).
# tools/tt_um_wokwi.v is the Verilog that Wokwi generates from the diagram, regenerated with
#   python3 tools/build.py --id 481896762745027585      (from the repository root)
# OPL_SIM_DELAYS gives the ring parts a delay in src/cells.v so that the rings oscillate in Icarus.
SIM ?= icarus
TOPLEVEL_LANG ?= verilog
SIM_BUILD = sim_build/rtl
COMPILE_ARGS += -DOPL_SIM_DELAYS
VERILOG_SOURCES += $(PWD)/../src/cells.v $(PWD)/../tools/tt_um_wokwi.v $(PWD)/tb.v
TOPLEVEL = tb
COCOTB_TEST_MODULES = test
include $(shell cocotb-config --makefiles)/Makefile.sim
