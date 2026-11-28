#!/usr/bin/env python3
"""Build the Wokwi diagram (and the Verilog that Wokwi will generate from it) for the ring-oscillator
aging/PVT monitor.

  * control, selection, counter and readout: gen/ctrl.json (Yosys, Wokwi primitives only)
  * rings: drawn part by part here. Every ring part id starts with "ro_" so that the resizer can be
    told not to touch them (RSZ_DONT_TOUCH_RX), and src/cells.v maps the parts to fixed GF180 cells:
        NOT -> inv_1, NAND -> nand2_1, BUFFER -> dlyb_1, XOR with B = VCC -> nor3_1 (inputs tied)
    The control logic uses no XOR and no BUFFER, so those two parts appear only in rings R and D.

Outputs: gen/diagram.json and gen/tt_um_wokwi.v (module name set with --id).
"""
import json, sys, collections, argparse

ap = argparse.ArgumentParser()
ap.add_argument("--id", default="0")
args = ap.parse_args()

PIN_OUT = {"OUT", "Q", "NOTQ"}            # part outputs
WTYPE = {"and": "wokwi-gate-and-2", "nand": "wokwi-gate-nand-2", "or": "wokwi-gate-or-2",
         "xor": "wokwi-gate-xor-2", "not": "wokwi-gate-not", "buf": "wokwi-gate-buffer",
         "mux": "wokwi-mux-2", "dff": "wokwi-flip-flop-d", "dffr": "wokwi-flip-flop-dr"}
CELL = {"and": "and_cell", "nand": "nand_cell", "or": "or_cell", "xor": "xor_cell", "not": "not_cell",
        "buf": "buffer_cell", "mux": "mux_cell", "dff": "dff_cell", "dffr": "dffr_cell"}
PORTS = {"and": {"A": "a", "B": "b", "OUT": "out"}, "nand": {"A": "a", "B": "b", "OUT": "out"},
         "or": {"A": "a", "B": "b", "OUT": "out"}, "xor": {"A": "a", "B": "b", "OUT": "out"},
         "not": {"IN": "in", "OUT": "out"}, "buf": {"IN": "in", "OUT": "out"},
         "mux": {"A": "a", "B": "b", "SEL": "sel", "OUT": "out"},
         "dff": {"D": "d", "CLK": "clk", "Q": "q", "NOTQ": "notq"},
         "dffr": {"D": "d", "CLK": "clk", "R": "r", "Q": "q", "NOTQ": "notq"}}

parts = {}                                # id -> dict(kind, pins{pin: net}, x, y)
order = []

def part(pid, kind, x, y, **pins):
    assert pid not in parts, pid
    parts[pid] = {"kind": kind, "pins": dict(pins), "x": x, "y": y}
    order.append(pid)
    return pid

# ------------------------------------------------------------------ control logic from Yosys
Y = json.load(open("tools/ctrl.json"))["modules"]["opl_ctrl"]
bitname = {}
port_bits = {}
for pname, p in Y["ports"].items():
    for i, b in enumerate(p["bits"]):
        port_bits[(pname, i)] = b

def net_of(b):
    if b == "0": return "GND"
    if b == "1": return "VCC"
    return f"n{b}"

# port nets: the boundary of the control block
IN_SRC = {}                                # net -> source pin (outside the control block)
for i in range(8):
    IN_SRC[net_of(port_bits[("ui_in", i)])] = f"ttin:IN{i}"
    IN_SRC[net_of(port_bits[("uio_in", i)])] = f"ttio{i}:IN"
IN_SRC[net_of(port_bits[("clk", 0)])] = "ttin:CLK"
IN_SRC[net_of(port_bits[("rst_n", 0)])] = "ttin:RST_N"

ycells = Y["cells"]
# a NOT whose input is the Q of a flip-flop is replaced by that flip-flop's NOTQ
q_of = {}
for cn, c in ycells.items():
    if c["type"] in ("$_DFF_P_", "$_DFF_PP0_"):
        q_of[c["connections"]["Q"][0]] = cn
alias = {}                                 # yosys bit of a removed NOT output -> (ff cell, "NOTQ")
for cn, c in ycells.items():
    if c["type"] == "$_NOT_" and c["connections"]["A"][0] in q_of:
        alias[c["connections"]["Y"][0]] = q_of[c["connections"]["A"][0]]

KIND = {"$_AND_": "and", "$_NAND_": "nand", "$_OR_": "or", "$_NOT_": "not", "$_MUX_": "mux",
        "$_DFF_P_": "dff", "$_DFF_PP0_": "dffr"}
PINMAP = {"and": {"A": "A", "B": "B", "Y": "OUT"}, "nand": {"A": "A", "B": "B", "Y": "OUT"},
          "or": {"A": "A", "B": "B", "Y": "OUT"}, "not": {"A": "IN", "Y": "OUT"},
          "mux": {"A": "A", "B": "B", "S": "SEL", "Y": "OUT"},
          "dff": {"D": "D", "C": "CLK", "Q": "Q"}, "dffr": {"D": "D", "C": "CLK", "R": "R", "Q": "Q"}}

def cnet(b):
    if b in alias: return f"nq_{alias[b]}"
    return net_of(b)

names = {}
cnt = collections.Counter()
for cn in sorted(ycells, key=lambda k: (KIND[ycells[k]["type"]], k)):
    c = ycells[cn]; k = KIND[c["type"]]
    if k == "not" and c["connections"]["Y"][0] in alias: continue
    cnt[k] += 1
    pid = {"dff": "flop", "dffr": "flopr"}.get(k, k) + str(cnt[k])
    names[cn] = pid
for cn, pid in names.items():
    c = ycells[cn]; k = KIND[c["type"]]
    pins = {PINMAP[k][p]: cnet(v[0]) for p, v in c["connections"].items()}
    if k in ("dff", "dffr"):
        pins["NOTQ"] = f"nq_{cn}"
    part(pid, k, 0, 0, **pins)

# ------------------------------------------------------------------ rings
def ctrl_out(port, i=0):
    return cnet(port_bits[(port, i)])

def ctrl_in(port, i=0):
    return net_of(port_bits[(port, i)])

ring_rows = []                             # (label, [part ids]) for placement

def tap(prefix, src_net, out_net, ids):
    ids.append(part(f"{prefix}_tap", "not", 0, 0, IN=src_net, OUT=out_net))

def ring_inv(prefix, en_net, osc_net, n_st=34):
    ids = []
    n = [f"{prefix}_n{i}" for i in range(n_st + 1)]
    ids.append(part(f"{prefix}_en", "nand", 0, 0, A=en_net, B=n[n_st], OUT=n[0]))
    for i in range(n_st):
        ids.append(part(f"{prefix}_s{i}", "not", 0, 0, IN=n[i], OUT=n[i + 1]))
    tap(prefix, n[2], osc_net, ids)
    ring_rows.append((prefix, ids))

def en_tree(prefix, tag, src_net, loads, per=9):
    """Two inverters deep: one entry inverter (single load on the control net), then one driver
    inverter per group of at most `per` stage inputs. Returns the list of nets, one per load."""
    ids = []
    mid = f"{prefix}_{tag}m"
    ids.append(part(f"{prefix}_{tag}e", "not", 0, 0, IN=src_net, OUT=mid))
    groups = [loads[i:i + per] for i in range(0, len(loads), per)]
    out = {}
    for g, grp in enumerate(groups):
        drv = f"{prefix}_{tag}{g}"
        ids.append(part(f"{prefix}_{tag}d{g}", "not", 0, 0, IN=mid, OUT=drv))
        for l in grp: out[l] = drv
    return ids, out

def ring_gated(prefix, ena_net, enb_net, osc_net, n_st):
    assert n_st % 2 == 1
    n = [f"{prefix}_n{i}" for i in range(n_st)]
    even = [i for i in range(n_st) if i % 2 == 0]
    odd = [i for i in range(n_st) if i % 2 == 1]
    ids_a, ea = en_tree(prefix, "a", ena_net, even)
    ids_b, eb = en_tree(prefix, "b", enb_net, odd)
    ids = ids_a + ids_b
    for i in range(n_st):
        en = ea[i] if i % 2 == 0 else eb[i]
        ids.append(part(f"{prefix}_s{i}", "nand", 0, 0, A=n[i], B=en, OUT=n[(i + 1) % n_st]))
    tap(prefix, n[2], osc_net, ids)
    ring_rows.append((prefix, ids))

def ring_simple(prefix, kind, en_net, osc_net, n_st, tap_from):
    ids = []
    n = [f"{prefix}_n{i}" for i in range(n_st + 1)]
    ids.append(part(f"{prefix}_en", "nand", 0, 0, A=en_net, B=n[n_st], OUT=n[0]))
    for i in range(n_st):
        if kind == "nand":
            ids.append(part(f"{prefix}_s{i}", "nand", 0, 0, A=n[i], B=n[i], OUT=n[i + 1]))
        elif kind == "xor":                # XOR with B = 1 is an inverter; cells.v makes it nor3_1
            ids.append(part(f"{prefix}_s{i}", "xor", 0, 0, A=n[i], B="VCC", OUT=n[i + 1]))
        elif kind == "buf":                # BUFFER -> dlyb_1
            ids.append(part(f"{prefix}_s{i}", "buf", 0, 0, IN=n[i], OUT=n[i + 1]))
    tap(prefix, n[tap_from], osc_net, ids)
    ring_rows.append((prefix, ids))

for p in range(12):
    for side in ("ref", "str"):
        pre = f"ro_p{p}{side[0]}"
        ena = ctrl_out(f"en_{side}", p)
        osc = ctrl_in(f"osc_{side}", p)
        if p < 4:
            ring_inv(pre, ena, osc)
        else:
            enb = ctrl_out(f"en_{side}_b", p - 4)
            ring_gated(pre, ena, enb, osc, 35 if p < 8 else 71)
ring_simple("ro_n", "nand", ctrl_out("en_n"), ctrl_in("osc_n"), 26, 2)
ring_simple("ro_r", "xor", ctrl_out("en_r"), ctrl_in("osc_r"), 14, 2)
ring_simple("ro_d", "buf", ctrl_out("en_d"), ctrl_in("osc_d"), 6, 1)

# ------------------------------------------------------------------ outputs of the block
OUT_SINK = {}                              # sink pin -> net
for i in range(8):
    OUT_SINK[f"ttout:OUT{i}"] = cnet(port_bits[("uo_out", i)])
    OUT_SINK[f"ttio{i}:OUT"] = cnet(port_bits[("uio_out", i)])
    OUT_SINK[f"ttio{i}:OE"] = cnet(port_bits[("uio_oe", i)])

# ------------------------------------------------------------------ nets, drivers, checks
drivers = collections.defaultdict(list)
loads = collections.defaultdict(list)
for pid, p in parts.items():
    for pin, net in p["pins"].items():
        (drivers if pin in PIN_OUT else loads)[net].append(f"{pid}:{pin}")
for net, src in IN_SRC.items(): drivers[net].append(src)
drivers["VCC"].append("vcc1:VCC"); drivers["GND"].append("gnd1:GND")
for sink, net in OUT_SINK.items(): loads[net].append(sink)
bad = [n for n in set(loads) | set(drivers) if len(drivers[n]) != 1]
undriven = [n for n in bad if not drivers[n]]
multi = [n for n in bad if len(drivers[n]) > 1]
assert not multi, ("multiple drivers", multi[:5])
# unused control inputs (ena) and undriven nets other than unused ports are errors
undriven = [n for n in undriven if loads[n]]
assert not undriven, ("undriven", undriven[:10], [loads[n][:3] for n in undriven[:3]])
dangling = [n for n in drivers if not loads[n] and drivers[n] and not drivers[n][0].endswith(":NOTQ")
            and n not in ("VCC", "GND")]

# ------------------------------------------------------------------ placement
W, H = 58, 48
y = 0
pos = {}
for label, ids in ring_rows:
    per = 72
    for k, pid in enumerate(ids):
        pos[pid] = (1400 + (k % per) * W, y + (k // per) * H)
    y += H * (1 + (len(ids) - 1) // per) + 24
ctrl_ids = [pid for pid in order if not pid.startswith("ro_")]
cols = 40
for k, pid in enumerate(ctrl_ids):
    pos[pid] = (-cols * W + (k % cols) * W - 200, (k // cols) * (H + 16))

# ------------------------------------------------------------------ diagram.json
D = {"version": 1, "author": "Orlando Arturo Palma Leon", "editor": "wokwi", "parts": [], "connections": [],
     "dependencies": {}}
Dp, Dc = D["parts"], D["connections"]
Dp.append({"type": "board-tt-block-input", "id": "ttin", "top": -400, "left": -2900, "attrs": {"verilogRole": "input"}})
Dp.append({"type": "board-tt-block-output", "id": "ttout", "top": -400, "left": 400, "attrs": {"verilogRole": "output"}})
for i in range(8):
    Dp.append({"type": "board-tt-block-bidirectional-io", "id": f"ttio{i}", "top": -700 + 0 * i,
               "left": -2900 + 260 * i, "attrs": {"verilogRole": "bidirectional", "verilogBit": str(i)}})
Dp.append({"type": "wokwi-vcc", "id": "vcc1", "top": -520, "left": -2700, "attrs": {}})
Dp.append({"type": "wokwi-gnd", "id": "gnd1", "top": -520, "left": -2600, "attrs": {}})
for pid in order:
    x, yy = pos[pid]
    Dp.append({"type": WTYPE[parts[pid]["kind"]], "id": pid, "top": yy, "left": x, "attrs": {}})
# simulation fixtures (outside the chip): switches, clock, reset, display, LEDs
Dp += [{"type": "wokwi-dip-switch-8", "id": "sw_ui", "top": -380, "left": -3200, "rotate": 90, "attrs": {}},
       {"type": "wokwi-dip-switch-8", "id": "sw_uio", "top": -900, "left": -3200, "rotate": 90, "attrs": {}},
       {"type": "wokwi-vcc", "id": "vcc_sw", "top": -460, "left": -3300, "attrs": {}},
       {"type": "wokwi-clock-generator", "id": "clkgen", "top": -470, "left": -3050, "attrs": {"frequency": "1000"}},
       {"type": "wokwi-pushbutton", "id": "btn_rst", "top": -560, "left": -3300,
        "attrs": {"color": "grey", "label": "RESET", "bounce": "0", "key": "r"}},
       {"type": "wokwi-resistor", "id": "r_rst", "top": -600, "left": -3400, "attrs": {"value": "1000"}},
       {"type": "wokwi-vcc", "id": "vcc_rst", "top": -650, "left": -3420, "attrs": {}},
       {"type": "wokwi-gnd", "id": "gnd_rst", "top": -520, "left": -3420, "attrs": {}},
       {"type": "wokwi-7segment", "id": "disp", "top": -420, "left": 650, "attrs": {"common": "cathode"}},
       {"type": "wokwi-gnd", "id": "gnd_disp", "top": -330, "left": 700, "attrs": {}}]
for i in range(8):
    Dc.append(["vcc_sw:VCC", f"sw_ui:{i + 1}a", "red", []])
    Dc.append([f"sw_ui:{i + 1}b", f"ttin:EXTIN{i}", "blue", []])
for i in range(3):
    Dc.append(["vcc_sw:VCC", f"sw_uio:{i + 1}a", "red", []])
    Dc.append([f"sw_uio:{i + 1}b", f"ttio{i}:UIO", "blue", []])
Dc += [["clkgen:CLK", "ttin:EXTCLK", "green", []], ["vcc_rst:VCC", "r_rst:1", "red", []],
       ["r_rst:2", "btn_rst:1.l", "green", []], ["btn_rst:1.r", "ttin:EXTRST_N", "orange", []],
       ["btn_rst:2.l", "gnd_rst:GND", "black", []], ["disp:COM.1", "gnd_disp:GND", "black", []]]
for i, s in enumerate("ABCDEFG"):
    Dc.append([f"ttout:EXTOUT{i}", f"disp:{s}", "purple", []])
Dc.append(["ttout:EXTOUT7", "disp:DP", "purple", []])
for i in range(3, 8):
    Dp.append({"type": "wokwi-led", "id": f"led{i}", "top": -820, "left": -2900 + 260 * i, "attrs": {"color": "red"}})
    Dp.append({"type": "wokwi-gnd", "id": f"gnd_led{i}", "top": -760, "left": -2860 + 260 * i, "attrs": {}})
    Dc.append([f"ttio{i}:UIO", f"led{i}:A", "red", []])
    Dc.append([f"led{i}:C", f"gnd_led{i}:GND", "black", []])
# the circuit itself: a star from every driver to each of its loads
nconn = 0
for net in sorted(loads):
    if not loads[net]: continue
    src = drivers[net][0]
    color = "black" if net == "GND" else "red" if net == "VCC" else ("gold" if src.startswith("ro_") else "green")
    for l in loads[net]:
        Dc.append([src, l, color, []]); nconn += 1
json.dump(D, open("tools/diagram.json", "w"), indent=1)

# ------------------------------------------------------------------ Verilog as Wokwi generates it
mod = f"tt_um_wokwi_{args.id}"
V = [f"/* Generated from the Wokwi diagram (same structure as wokwi.com/api/projects/{args.id}/verilog) */",
     "`default_nettype none", "", f"module {mod}(", "  input wire [7:0] ui_in,", "  output wire [7:0] uo_out,",
     "  input wire [7:0] uio_in,", "  output wire [7:0] uio_out,", "  output wire [7:0] uio_oe,",
     "  input ena,", "  input clk,", "  input rst_n", ");"]
allnets = sorted((set(drivers) | set(loads)) - {"VCC", "GND"})
vn = {n: f"net{k + 1}" for k, n in enumerate(allnets)}
vn["VCC"], vn["GND"] = "1'b1", "1'b0"
for n in allnets: V.append(f"  wire {vn[n]};")
for net, src in IN_SRC.items():
    if net in vn:
        pin = src.split(":")[1]; pid = src.split(":")[0]
        if pid == "ttin":
            rhs = {"CLK": "clk", "RST_N": "rst_n"}.get(pin, f"ui_in[{pin[2:]}]" if pin.startswith("IN") else None)
        else:
            rhs = f"uio_in[{pid[4:]}]"
        V.append(f"  assign {vn[net]} = {rhs};")
for sink, net in OUT_SINK.items():
    pid, pin = sink.split(":")
    lhs = f"uo_out[{pin[3:]}]" if pid == "ttout" else (f"uio_out[{pid[4:]}]" if pin == "OUT" else f"uio_oe[{pid[4:]}]")
    V.append(f"  assign {lhs} = {vn[net]};")
for pid in order:
    p = parts[pid]; k = p["kind"]
    conns = ", ".join(f".{PORTS[k][pin]} ({vn[net]})" for pin, net in p["pins"].items())
    V.append(f"  {CELL[k]} {pid} ({conns});")
V.append("endmodule")
open("tools/tt_um_wokwi.v", "w").write("\n".join(V) + "\n")

kinds = collections.Counter(p["kind"] for p in parts.values())
rings = sum(1 for p in parts if p.startswith("ro_"))
print(f"parts {len(parts)} (rings {rings}, control {len(parts) - rings}) kinds {dict(kinds)}")
print(f"connections {len(Dc)} (circuit {nconn}); nets {len(allnets)}; dangling outputs {len(dangling)}")
print("ff:", kinds["dff"] + kinds["dffr"])
