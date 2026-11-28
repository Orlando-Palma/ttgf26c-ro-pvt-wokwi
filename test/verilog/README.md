# Verilog testbench

`tb_opl.v` is a self-checking testbench in plain Verilog-2005 (Icarus Verilog), with the same checks
as the cocotb tests in `test/test.py`. It prints one line per test and ends with
`RESULT: PASS (n checks)` or `RESULT: FAIL (...)`.

| Target | Netlist | What is checked |
|---|---|---|
| `make rtl` | `tools/tt_um_wokwi.v` + `src/cells.v` with ring delays (`OPL_SIM_DELAYS`) | 234 checks: reset state, external-clock count and display, empty addresses, overflow, each of the 27 rings runs alone and gives its count, independent stress of the 12 pairs, two-phase release of the gated rings |
| `make fpga` | the same sources synthesized for iCE40 (`synth_ice40`, as in the Tiny Tapeout FPGA flow), simulated with the iCE40 cell models | 57 checks: everything that does not start a ring (the rings are zero-delay loops in that netlist) |
| `make` | both | |

Requirements: `iverilog` and `yosys` (OSS CAD Suite has both). `make rtl` takes about 2 s.

Optional: `make rtl WOKWI_V=<file>` runs on the Verilog downloaded from
`https://wokwi.com/api/projects/481896762745027585/verilog` (identical netlist, see `tools/cmpv.py`);
`iverilog ... -DDUMP` writes `tb_opl.vcd`.
