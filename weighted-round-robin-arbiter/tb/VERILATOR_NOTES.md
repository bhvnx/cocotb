# Verilator Limitation: Intra-Assignment Delays and VPI

## What happened

The RTL used intra-assignment delays on the sequential block:

```systemverilog
credit_r[i] <= #2 credit_n[i];
pointer_r   <= #2 pointer_n;
```

With Verilator `--timing`, these delays compile to C++ coroutines that schedule
the register update 2 ns after the clock edge. The combinational block correctly
re-fired at t+2 ns (visible in `$display` output), confirming the update was
scheduled. However, **VPI signal reads from cocotb always returned the
pre-delay value**, regardless of how long after the clock edge the read was
issued (1 ns, 3 ns — both wrong).

## Root cause

Verilator's VPI layer does not expose intermediate signal state from
intra-assignment delay events to external readers. The compiled C++ variable
backing the signal is updated, but the VPI accessor returns a stale snapshot.
This is a known Verilator limitation: intra-assignment delays (`<= #N`) are
legal in simulation but are **not synthesisable**, and Verilator's VPI bridge
does not guarantee visibility of their intermediate states.

## Fixes applied

1. Removed `#2` from `credit_r` and `pointer_r` assignments — standard
   non-blocking assignments are visible to VPI immediately after the NBA region
   settles (1 ns settle wait in the monitor is sufficient).

2. Changed `always_ff @(posedge clk or posedge rst)` to
   `always_ff @(posedge clk)` — the original sensitivity list implemented
   asynchronous reset, which contradicts §10.2 (synchronous reset). The
   `posedge rst` caused registers to clear the moment `rst=1` was driven
   between clock edges, corrupting monitor samples mid-settle-window.
