`default_nettype none
// Control, selection, counter and readout of the ring-oscillator monitor, without the rings.
// This module is synthesized by Yosys into Wokwi primitives (AND/OR/NAND/NOT/MUX/DFF) and drawn
// in the Wokwi diagram next to the rings, which are drawn part by part by the generator.
module opl_ctrl (
    input  wire [7:0]  ui_in,
    output wire [7:0]  uo_out,
    input  wire [7:0]  uio_in,
    output wire [7:0]  uio_out,
    output wire [7:0]  uio_oe,
    input  wire        ena,
    input  wire        clk,
    input  wire        rst_n,
    input  wire [11:0] osc_ref,     // taps of the 24 aging rings
    input  wire [11:0] osc_str,
    input  wire        osc_n, osc_r, osc_d,
    output wire [11:0] en_ref,      // ring enables (phase A for the gated rings)
    output wire [11:0] en_str,
    output wire [11:4] en_ref_b,    // phase B of the gated rings, one clock cycle after phase A
    output wire [11:4] en_str_b,
    output wire        en_n, en_r, en_d
);
  // ------------------------------------------------------------------ inputs
  localparam integer NPAIRS = 12;     // 4 inverter + 4 gated short + 4 gated long

  wire       start_in  = ui_in[0];                // rising edge starts a measurement
  wire [5:0] addr_in   = {uio_in[2:0], ui_in[3:1]};
  wire [1:0] win_in    = ui_in[5:4];              // window = 2^(8+2*win) cycles / stress opcode
  wire       stress_in = ui_in[6];                // rising edge executes a stress command
  wire       ext_in    = ui_in[7];                // external clock (A = 51)
  wire [1:0] nib_sel   = uio_in[1:0];             // nibble on the display / byte in raw mode
  wire       raw_mode  = uio_in[2];               // 1: uo_out shows a raw count byte

  // ------------------------------------------------------------------ control (clk domain)
  localparam [1:0] S_IDLE = 2'd0, S_CLR = 2'd1, S_RUN = 2'd2, S_STOP = 2'd3;

  reg  [1:0]  state;
  reg  [2:0]  start_sync;               // [1:0] synchronizer, [2] previous value
  reg  [5:0]  sel;                      // address latched at start
  reg  [1:0]  win;                      // window latched at start
  reg         ren;                      // ring enable: from the clear phase to the end of the window
  reg         run;                      // measurement window (gates the counter)
  reg         clr_n;                    // asynchronous clear of the ripple counter
  reg         done;
  reg  [13:0] wcnt;                     // window / sequencing counter
  reg  [13:0] wlast;
  reg  [2:0]  stress_sync;              // [1:0] synchronizer, [2] previous value
  reg         cmd_pend;                 // a stress command was latched into sel / win

  wire start_rise  = start_sync[1] & ~start_sync[2];
  wire stress_rise = stress_sync[1] & ~stress_sync[2];

  always @(*) begin
    case (win)
      2'd0:    wlast = 14'd255;
      2'd1:    wlast = 14'd1023;
      2'd2:    wlast = 14'd4095;
      default: wlast = 14'd16383;
    endcase
  end

  always @(posedge clk) begin
    if (!rst_n) begin
      state      <= S_IDLE;
      start_sync <= 3'b000;
      sel        <= 6'd0;
      win        <= 2'd0;
      ren        <= 1'b0;
      run        <= 1'b0;
      clr_n      <= 1'b0;
      done       <= 1'b0;
      wcnt       <= 14'd0;
      stress_sync <= 3'b000;
      cmd_pend   <= 1'b0;
    end else begin
      start_sync  <= {start_sync[1:0], start_in};
      stress_sync <= {stress_sync[1:0], stress_in};
      cmd_pend    <= 1'b0;
      case (state)
        S_IDLE: begin
          if (start_rise) begin
            sel   <= addr_in;
            win   <= win_in;
            done  <= 1'b0;
            clr_n <= 1'b0;              // clear the counter
            ren   <= 1'b1;              // start the ring now: it settles before the window opens
            wcnt  <= 14'd0;
            state <= S_CLR;
          end else if (stress_rise) begin
            sel      <= addr_in;        // the command runs on the next cycle from registers
            win      <= win_in;
            cmd_pend <= 1'b1;
          end
        end
        S_CLR: begin                    // 2 cycles of clear, 1 cycle of recovery
          wcnt <= wcnt + 14'd1;
          if (wcnt == 14'd1) clr_n <= 1'b1;
          if (wcnt == 14'd2) begin
            run   <= 1'b1;
            wcnt  <= 14'd0;
            state <= S_RUN;
          end
        end
        S_RUN: begin                    // run is high for exactly wlast + 1 cycles
          wcnt <= wcnt + 14'd1;
          if (wcnt == wlast) begin
            run   <= 1'b0;
            ren   <= 1'b0;
            wcnt  <= 14'd0;
            state <= S_STOP;
          end
        end
        default: begin                  // S_STOP: let the ring stop and the ripple settle
          wcnt <= wcnt + 14'd1;
          if (wcnt == 14'd15) begin
            done  <= 1'b1;
            wcnt  <= 14'd0;
            state <= S_IDLE;
          end
        end
      endcase
    end
  end

  wire busy = (state != S_IDLE);

  // ------------------------------------------------------------------ stress commands
  reg  [NPAIRS-1:0] stress;             // one bit per aging pair
  wire [4:0]        pair_sel = sel[5:1];
  wire              pair_ok  = (pair_sel < 5'd12);   // NPAIRS

  always @(posedge clk) begin
    if (!rst_n) begin
      stress <= {NPAIRS{1'b0}};
    end else if (cmd_pend) begin
      case (win)
        2'b01:   if (pair_ok) stress[pair_sel[3:0]] <= 1'b1;
        2'b10:   if (pair_ok) stress[pair_sel[3:0]] <= 1'b0;
        2'b11:   stress <= {NPAIRS{1'b0}};
        default: ;
      endcase
    end
  end

  wire any_stress  = |stress;
  wire addr_stress = pair_ok & stress[pair_sel[3:0]];   // pair addressed by the last START / STRESS

  // ------------------------------------------------------------------ oscillators
  wire sel_n = (sel == 6'd48);
  wire sel_r = (sel == 6'd49);
  wire sel_d = (sel == 6'd50);
  wire sel_e = (sel == 6'd51);

  // Phase B of the gated rings: one cycle after phase A. ren_d delays the measurement enable;
  // set_pulse marks the cycle in which a stress bit has just been set (it was 0 before).
  reg ren_d, set_pulse;
  always @(posedge clk) begin
    if (!rst_n) begin
      ren_d     <= 1'b0;
      set_pulse <= 1'b0;
    end else begin
      ren_d     <= ren;
      set_pulse <= cmd_pend & (win == 2'b01) & pair_ok & ~stress[pair_sel[3:0]];
    end
  end

  wire [NPAIRS-1:0] pair_out;
  genvar gp;
  generate
    for (gp = 0; gp < NPAIRS; gp = gp + 1) begin : g_pair
      wire sel_ref = (sel[5:1] == gp) & ~sel[0];
      wire sel_str = (sel[5:1] == gp) &  sel[0];
      assign en_ref[gp] = ren & sel_ref;
      assign en_str[gp] = (ren & sel_str) | stress[gp];
      if (gp >= 4) begin : g_b
        wire just_set = set_pulse & (pair_sel[3:0] == gp);
        assign en_ref_b[gp] = ren_d & sel_ref;
        assign en_str_b[gp] = (ren_d & sel_str) | (stress[gp] & ~just_set);
      end
      assign pair_out[gp] = (osc_ref[gp] & sel_ref) | (osc_str[gp] & sel_str);
    end
  endgenerate

  assign en_n = ren & sel_n;
  assign en_r = ren & sel_r;
  assign en_d = ren & sel_d;

  // Counted signal: only the selected source, only inside the window.
  wire cnt_src = run & ((|pair_out) | (osc_n & sel_n) | (osc_r & sel_r) |
                        (osc_d & sel_d) | (ext_in & sel_e));

  // ------------------------------------------------------------------ 16-bit ripple counter
  // Bit 0 toggles on every rising edge of cnt_src, bit i on every falling edge of bit i-1.
  reg  [15:0] cnt;
  reg         ovf;
  always @(posedge cnt_src or negedge clr_n)
    if (!clr_n) cnt[0] <= 1'b0; else cnt[0] <= ~cnt[0];
  genvar gi;
  generate
    for (gi = 1; gi < 16; gi = gi + 1) begin : g_cnt
      always @(negedge cnt[gi-1] or negedge clr_n)
        if (!clr_n) cnt[gi] <= 1'b0; else cnt[gi] <= ~cnt[gi];
    end
  endgenerate
  always @(negedge cnt[15] or negedge clr_n)
    if (!clr_n) ovf <= 1'b0; else ovf <= 1'b1;

  // ------------------------------------------------------------------ outputs
  reg  [3:0] nib;
  reg  [6:0] seg;

  always @(*) begin
    case (nib_sel)
      2'd0:    nib = cnt[3:0];
      2'd1:    nib = cnt[7:4];
      2'd2:    nib = cnt[11:8];
      default: nib = cnt[15:12];
    endcase
  end

  always @(*) begin                     // {g,f,e,d,c,b,a}, active high
    case (nib)
      4'h0:    seg = 7'h3F;
      4'h1:    seg = 7'h06;
      4'h2:    seg = 7'h5B;
      4'h3:    seg = 7'h4F;
      4'h4:    seg = 7'h66;
      4'h5:    seg = 7'h6D;
      4'h6:    seg = 7'h7D;
      4'h7:    seg = 7'h07;
      4'h8:    seg = 7'h7F;
      4'h9:    seg = 7'h6F;
      4'hA:    seg = 7'h77;
      4'hB:    seg = 7'h7C;
      4'hC:    seg = 7'h39;
      4'hD:    seg = 7'h5E;
      4'hE:    seg = 7'h79;
      default: seg = 7'h71;
    endcase
  end

  // Registered outputs: no combinational path from an input or a register reaches a pad, so the
  // readout logic is timed register to register (the display follows the controls one cycle later).
  reg [7:0] uo_q;
  reg       addr_stress_q;

  always @(posedge clk) begin
    if (!rst_n) begin
      uo_q          <= 8'h00;
      addr_stress_q <= 1'b0;
    end else begin
      uo_q          <= raw_mode ? (nib_sel[0] ? cnt[15:8] : cnt[7:0]) : {done, seg};
      addr_stress_q <= addr_stress;
    end
  end

  assign uo_out  = uo_q;
  assign uio_out = {addr_stress_q, any_stress, ovf, busy, done, 3'b000};
  assign uio_oe  = 8'b1111_1000;        // uio[2:0] inputs, uio[7:3] outputs

  // List all unused inputs to prevent warnings
  wire _unused = &{ena, uio_in[7:3], 1'b0};

endmodule
