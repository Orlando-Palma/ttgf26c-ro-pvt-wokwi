# Generator of the Wokwi diagram

The Wokwi diagram of this project (about 2,040 parts) is generated, not drawn by hand.

1. `tools/ctrl.v` is the control, selection, counter and readout logic in Verilog (no rings).
2. Yosys synthesizes it into Wokwi primitives only (AND, OR, NAND, NOT, MUX, D flip-flops with and
   without reset), from the repository root:

       yosys -s tools/syn_ctrl.ys

3. `tools/build.py` adds the rings stage by stage (part ids `ro_*`), the Tiny Tapeout pin blocks and
   the simulation fixtures, and writes `tools/diagram.json` (paste it into the Wokwi project) and
   `tools/tt_um_wokwi.v` (the same structure as the Verilog that Wokwi generates, for local tests):

       python3 tools/build.py --id 481896762745027585

4. Local tests: `cd test && make`.

`src/cells.v` maps NOT, NAND, BUFFER and XOR (with B tied to VCC) to fixed GF180 cells for synthesis;
see the comment at the top of that file and the datasheet (docs/info.md).

5. `tools/cmpv.py a.v b.v` compares two netlists structurally (net names ignored). Use it to check that
   the Verilog Wokwi serves at `https://wokwi.com/api/projects/481896762745027585/verilog` matches
   `tools/tt_um_wokwi.v`.
