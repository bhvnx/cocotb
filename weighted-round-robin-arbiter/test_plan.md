# Test Plan: Weighted Round Robin (WRR) Arbiter
**Document Reference:** WRR-MAS-001 v1.2  
**Date:** 2026-12-06

---

## 1. Tools & Verification Framework

### 1.1 Simulation Framework

| Tool | Version / Role |
|------|---------------|
| **cocotb** | Python co-simulation framework; drives and samples DUT signals via its handle API over a standard HDL simulator |
| **pyUVM** | Python UVM implementation built on top of cocotb; provides UVM-standard components (sequence, driver, monitor, scoreboard, agent, env, test) |
| **HDL Simulator** | Any cocotb-compatible simulator (e.g., Icarus Verilog, Verilator, Questa, VCS) |

### 1.2 DUT Interface Under Test

The design is a single flat module. The testbench interacts exclusively through the following ports:

```systemverilog
module weighted_round_robin #(
    parameter int N          = 32,
    parameter int PRIORITY_W = 4,
    parameter int ID_BITS    = $clog2(N),
    parameter int CREDIT_W   = 8
) (
    input  wire                   clk,
    input  wire                   rst,
    input  wire  [N-1:0]          req,
    input  wire                   ack,
    output logic [N-1:0]          gnt_w,
    output logic [ID_BITS-1:0]    gnt_id,
    input  wire  [PRIORITY_W-1:0] prio,
    input  wire  [ID_BITS-1:0]    prio_id,
    input  wire                   prio_upt
);
```

No sub-module ports are driven directly. Internal state signals (`credit_r`, `prio_reg`, `pointer_r`) are accessed read-only via cocotb hierarchical handles (e.g., `dut.credit_r`) solely for scoreboard checking where the spec requires verifying internal state (§8.1, §14.1).

### 1.3 pyUVM Component Architecture

| pyUVM Component | Responsibility |
|----------------|----------------|
| `WRRSeqItem` | Transaction object: holds one cycle of `{req, ack, prio, prio_id, prio_upt}` stimulus and expected `{gnt_w, gnt_id}` |
| `WRRDriver` | Applies `WRRSeqItem` fields to DUT inputs each rising clock edge via cocotb handles |
| `WRRMonitor` | Samples DUT outputs (`gnt_w`, `gnt_id`) and internal probes (`credit_r`, `prio_reg`, `pointer_r`) after each rising edge; constructs observed transactions |
| `WRRScoreboard` | Implements the reference model derived from the spec; compares observed outputs against predicted values and flags mismatches |
| `WRRAgent` | Bundles `WRRDriver` and `WRRMonitor`; active mode for stimulus tests, passive mode for snooping |
| `WRREnv` | Contains agent and scoreboard; wires monitor output port to scoreboard analysis port |
| `WRRBaseTest` | Base `uvm_test` class; starts clock via `cocotb.start_soon(Clock(...))`, asserts reset for ≥2 cycles, calls `run_phase` |
| Per-feature Test Classes | One `uvm_test` subclass per test group (e.g., `RstTest`, `CrdTest`, `WRRFairnessTest`, `ScenarioATest`); each runs a dedicated sequence |

### 1.4 Clock & Reset Conventions

- Clock is generated inside the cocotb testbench:  
  `cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())`
- Reset is applied by `WRRBaseTest` for a minimum of 2 rising clock edges before any test sequence starts.
- Stimulus is applied combinationally before the rising edge; outputs are sampled after the rising edge, per spec §5 timing requirements.

### 1.5 Internal Signal Probing

The spec (§8.1, §14.1) explicitly lists these signals as debug-observable. The testbench accesses them read-only via cocotb hierarchical handles for scoreboard checks:

| cocotb Handle | Spec Reference | Purpose in Testbench |
|---------------|---------------|----------------------|
| `dut.credit_r` | §8.1, §14.1 | Verify credit decrement, replenish value, starvation checks |
| `dut.prio_reg` | §8.1, §14.1 | Verify priority writes and isolation between entries |
| `dut.pointer_r` | §8.1, §14.1 | Verify pointer advance, wrap, and scan-start position |

### 1.6 Test Naming Convention

Each test class in pyUVM is named `<TestID>Test`, e.g., `RST01Test`, `CRD03Test`, `SCNATest`. The test ID in the class name maps directly to a row in the Traceability Index below.

---

## 2. Traceability Index

| Test ID | Spec Section | Spec Clause |
|---------|-------------|-------------|
| RST-01 | 10.3 | Priority registers cleared to 0 on rst=1 |
| RST-02 | 10.3 | Credit registers initialized to 1 on rst=1 |
| RST-03 | 10.3 | Pointer reset to 0 on rst=1 |
| RST-04 | 10.2 | Synchronous reset — reset only takes effect on rising clk edge |
| RST-05 | 10.3 | Ready for arbitration on cycle after rst de-asserts |
| PRT-01 | 6.1 | Priority update: prio_reg[prio_id] written to prio value when prio_upt=1 |
| PRT-02 | 6.1 | Priority update selects correct entry via prio_id |
| PRT-03 | 6.1, 5 | prio_upt and ack simultaneous — both apply without hazard |
| PRT-04 | 11.1 | Priority updates at any time do not stall or corrupt arbitration |
| PRT-05 | 14.2 | Requestor with priority=0 does not receive credit replenishment |
| CRD-01 | 6.2 | Credit decremented by 1 only for the granted requestor when ack=1 |
| CRD-02 | 6.2 | Credit not decremented when ack=0 (grant present but not acknowledged) |
| CRD-03 | 6.2, 8.2 | All credits replenished to prio+1 when no eligible requestor exists |
| CRD-04 | 14.2 | Each requestor gets prio+1 credits upon replenishment |
| CRD-05 | 7.1 | No grant issued during the replenish cycle |
| ARB-01 | 6.3 | Grant issued only to requestor with req=1 AND credit>0 |
| ARB-02 | 5, 7.2 | gnt_w output is one-hot for every grant cycle |
| ARB-03 | 5, 7.2 | gnt_id is the binary-encoded index of the asserted bit in gnt_w |
| ARB-04 | 16.1 | gnt_w[gnt_id] == 1 always when grant is active |
| ARB-05 | 7.1 | No grant when req is all-zeros |
| ARB-06 | 6.3, 7.1 | No grant when all requesting requestors have credit=0 (triggers replenish) |
| PTR-01 | 6.3 | Pointer advances to (granted_index + 1) % N after each grant |
| PTR-02 | 6.3, 3 | Arbitration scan starts from current pointer position (wrap-around search) |
| PTR-03 | 16.1 | Pointer never exceeds N-1 (wraps modulo N) |
| FSM-01 | 8.2 | FSM stays in ARBITRATION when at least one (req[i] && credit[i]>0) exists |
| FSM-02 | 8.2 | FSM transitions from ARBITRATION to REPLENISH when no eligible requestor |
| FSM-03 | 8.2 | FSM returns to ARBITRATION after replenish completes |
| LAT-01 | 9.2, 12.2 | Grant appears within 1 cycle of request under normal operation |
| LAT-02 | 9.2, 12.2 | Grant appears within 2 cycles when credit refill is required |
| WRR-01 | 14.2, 17-D | Higher-weight requestors receive proportionally more grants |
| WRR-02 | 14.2, 6.2 | Requestor grant counts over one epoch equal their prio+1 values |
| WRR-03 | 4.1, 3 | Zero starvation: all active requestors eventually receive a grant |
| WRR-04 | 14.2 | Round-robin pointer prevents high-weight requestors from monopolizing bus |
| SCN-A | 17-A | Basic arbitration: multiple active requestors cycle through per round-robin |
| SCN-B | 17-B | Mid-stream priority update takes effect and shifts grant distribution |
| SCN-C | 17-C | Priority update concurrent with ack applies correctly |
| SCN-D | 17-D | WRR proportional allocation matches weights #0=2, #1=8, #2=1 |
| SCN-E | 17-E | Dynamic weight update under sustained load shifts grant winner |
| PRM-01 | 15, 12.4 | N=4 (minimum power-of-2): arbiter operates correctly |
| PRM-02 | 15, 12.4 | N=64 (maximum efficient): arbiter operates correctly |
| PRM-03 | 15, 7.2 | gnt_id width equals ID_BITS = ceil(log2(N)) |
| PRM-04 | 15, 7.2 | CREDIT_W=8 sustains prio up to 2^8-1=255 without overflow |

---

## 3. Test Descriptions

### 3.1 Reset Tests

#### RST-01 — Priority registers cleared on reset
**Spec ref:** Section 10.3, Reset/Startup Sequence, Cycle 0  
**pyUVM class:** `RST01Test`  
**Objective:** Verify that all prio_reg entries become 0 when rst=1 is applied.  
**Stimulus:** Assert rst=1 for one clock cycle with any prior priority values loaded.  
**Check:** At the rising edge where rst=1, `dut.prio_reg[i]` == 0 for all i in [0, N-1].

#### RST-02 — Credit registers initialized to 1 on reset
**Spec ref:** Section 10.3, Reset/Startup Sequence, Cycle 0  
**pyUVM class:** `RST02Test`  
**Objective:** Verify that all credit_r entries become 1 when rst=1 is applied.  
**Stimulus:** Assert rst=1 for one clock cycle with any prior credit values.  
**Check:** At the rising edge where rst=1, `dut.credit_r[i]` == 1 for all i in [0, N-1].

#### RST-03 — Pointer reset to 0 on reset
**Spec ref:** Section 10.3, Reset/Startup Sequence, Cycle 0  
**pyUVM class:** `RST03Test`  
**Objective:** Verify that pointer_r becomes 0 when rst=1 is applied.  
**Stimulus:** Assert rst=1 after pointer has advanced to a non-zero value.  
**Check:** `dut.pointer_r` == 0 after the rising edge with rst=1.

#### RST-04 — Reset is synchronous, not asynchronous
**Spec ref:** Section 10.2 — "Synchronous reset (rst) active high"  
**pyUVM class:** `RST04Test`  
**Objective:** Confirm that rst changing between clock edges has no immediate effect; state changes only on the next rising clk edge.  
**Stimulus:** Assert rst=1 mid-cycle (after a rising edge). Sample all state signals before the next rising edge.  
**Check:** State (prio_reg, credit_r, pointer_r) does not change until the following rising clk edge.

#### RST-05 — Ready for arbitration one cycle after reset release
**Spec ref:** Section 10.3, Cycle 1 — "rst=0 → Ready to begin arbitration cycle"  
**pyUVM class:** `RST05Test`  
**Objective:** Verify that a request asserted on the cycle rst de-asserts produces a valid grant that cycle.  
**Stimulus:** Deassert rst=0 and simultaneously assert req[0]=1.  
**Check:** `dut.gnt_w` is non-zero and `dut.gnt_id` is valid within the same cycle.

---

### 3.2 Priority Register Tests

#### PRT-01 — Priority value written on prio_upt strobe
**Spec ref:** Section 6.1 — "Triggered by prio_upt; updated entry determined by prio_id"  
**pyUVM class:** `PRT01Test`  
**Objective:** Verify that prio_reg[prio_id] captures the value on prio when prio_upt=1.  
**Stimulus:** Assert prio_upt=1 with prio_id=X and prio=V for one cycle.  
**Check:** `dut.prio_reg[X]` == V on the next cycle.

#### PRT-02 — prio_id selects the correct register entry
**Spec ref:** Section 6.1 — "Updated entry determined by prio_id"  
**pyUVM class:** `PRT02Test`  
**Objective:** Confirm only prio_reg[prio_id] changes; all other entries are unmodified.  
**Stimulus:** Write priority to prio_id=3 while N requestors exist.  
**Check:** `dut.prio_reg[3]` is updated; `dut.prio_reg[i]` for all i ≠ 3 is unchanged.

#### PRT-03 — Simultaneous prio_upt and ack is allowed
**Spec ref:** Section 6.1 — "Simultaneous prio_upt and ack is allowed"; Section 5 Timing  
**pyUVM class:** `PRT03Test`  
**Objective:** Verify that prio_upt=1 and ack=1 in the same cycle correctly applies both the credit decrement and the priority write without corruption.  
**Stimulus:** Assert prio_upt=1 (updating requestor Y's priority) and ack=1 (acknowledging grant for requestor X) simultaneously.  
**Check:** `dut.prio_reg[Y]` updated to new value AND `dut.credit_r[X]` decremented by 1.

#### PRT-04 — Priority update does not stall or corrupt arbitration
**Spec ref:** Section 11.1 — "Priority updates can happen at any time and do not interfere with arbitration"  
**pyUVM class:** `PRT04Test`  
**Objective:** Verify that applying a priority update mid-arbitration does not cause a lost grant, duplicate grant, or corrupt gnt_w/gnt_id output.  
**Stimulus:** Assert prio_upt=1 on consecutive cycles while multiple requestors are active and being serviced.  
**Check:** `gnt_w` remains one-hot or zero every cycle; no cycle produces two asserted bits; no grant is issued to a requestor that did not request.

#### PRT-05 — Requestor with priority=0 does not get replenished
**Spec ref:** Section 14.2 — "Requestors with priority=0 do not get replenished (unless explicitly updated)"  
**pyUVM class:** `PRT05Test`  
**Objective:** Verify that a requestor whose prio_reg entry is 0 stays at credit=0 after a global replenish event.  
**Stimulus:** Set one requestor's priority to 0, let its credits drain to 0, trigger REPLENISH state.  
**Check:** `dut.credit_r[i]` for the priority-0 requestor remains 0 after replenish; that requestor never receives a grant while others with non-zero priority are requesting.

---

### 3.3 Credit Manager Tests

#### CRD-01 — Credit decremented by 1 on ack=1
**Spec ref:** Section 6.2 — "Credit decremented only for the granted requestor upon ack=1"  
**pyUVM class:** `CRD01Test`  
**Objective:** Verify credit_r[granted_id] decrements by exactly 1 when ack=1 is asserted on the grant cycle.  
**Stimulus:** Issue a grant to requestor X (record `credit_before`) and assert ack=1 that cycle.  
**Check:** `dut.credit_r[X]` after the clock edge == `credit_before` - 1.

#### CRD-02 — Credit not decremented when ack=0
**Spec ref:** Section 6.2 — "Credit decremented only for the granted requestor upon ack=1"  
**pyUVM class:** `CRD02Test`  
**Objective:** Verify that if ack=0, the credit of the currently granted requestor is not decremented.  
**Stimulus:** Issue a grant cycle with ack=0.  
**Check:** `dut.credit_r[granted_id]` is unchanged after the clock edge.

#### CRD-03 — Credits replenished when no eligible requestor exists
**Spec ref:** Section 6.2 — "Credits are replenished when no eligible requestor is found"; Section 8.2  
**pyUVM class:** `CRD03Test`  
**Objective:** Verify that all credits are refilled when every requesting requestor has credit=0.  
**Stimulus:** Exhaust credits for all requesting requestors via repeated grants+acks. Assert req with all credits at 0.  
**Check:** On the next cycle, `dut.credit_r[i]` == `dut.prio_reg[i]` + 1 for all i where `dut.prio_reg[i]` > 0.

#### CRD-04 — Replenish value is exactly prio+1
**Spec ref:** Section 14.2 — "Each requestor is credited with prio+1 tokens when its credit reaches 0"  
**pyUVM class:** `CRD04Test`  
**Objective:** Verify the mathematical relationship between priority register value and the replenished credit.  
**Stimulus:** Set prio_reg[i] = P for various P values (1, 4, 8, 15). Trigger a replenish.  
**Check:** `dut.credit_r[i]` == P + 1 after replenish for each requestor.

#### CRD-05 — No grant issued during replenish cycle
**Spec ref:** Section 7.1 step 4 — "If no match: Refill credit with prio+1, no grant"  
**pyUVM class:** `CRD05Test`  
**Objective:** Confirm that gnt_w is all-zeros on the cycle the REPLENISH state is active.  
**Stimulus:** Exhaust all credits to trigger REPLENISH while req lines remain asserted.  
**Check:** `dut.gnt_w` == 0 and `dut.gnt_id` == 0 during the replenish cycle.

---

### 3.4 Arbiter Logic Tests

#### ARB-01 — Grant only to requestor with req=1 AND credit>0
**Spec ref:** Section 6.3 — "Rotating pointer scanned for (req[i]==1 && credit[i]>0)"  
**pyUVM class:** `ARB01Test`  
**Objective:** Confirm the arbiter never grants to a requestor that has req=0 or credit=0.  
**Stimulus:** Set up a mix: some requestors have req=1 with credit=0, others have req=0 with credit>0, and one has req=1 with credit>0.  
**Check:** Grant goes only to the requestor meeting both conditions; scoreboard verifies no other requestor index appears in gnt_id.

#### ARB-02 — gnt_w is one-hot on every grant cycle
**Spec ref:** Section 5 — "gnt_w: One-hot vector indicating which requestor is granted"; Section 7.2  
**pyUVM class:** `ARB02Test`  
**Objective:** Verify that exactly one bit in gnt_w is asserted when a grant is issued; all bits are zero when no grant.  
**Stimulus:** Run arbitration for 200 cycles with varying req patterns.  
**Check:** `bin(int(dut.gnt_w.value)).count('1')` == 1 on every grant cycle; == 0 on no-grant cycles.

#### ARB-03 — gnt_id is binary encoding of gnt_w
**Spec ref:** Section 5 — "gnt_id: Encoded ID of the requestor granted this cycle"; Section 7.2  
**pyUVM class:** `ARB03Test`  
**Objective:** Verify gnt_id equals the index of the single asserted bit in gnt_w.  
**Stimulus:** Run arbitration cycles and observe both gnt_w and gnt_id.  
**Check:** For every cycle with a grant: `int(dut.gnt_id)` == the bit position that is 1 in `dut.gnt_w`.

#### ARB-04 — gnt_w[gnt_id] == 1 always when grant is active
**Spec ref:** Section 16.1 — `assert(gnt_w[gnt_id] == 1)`  
**pyUVM class:** `ARB04Test`  
**Objective:** Consistency check between one-hot and encoded outputs.  
**Stimulus:** Sustained random request traffic over 1000 cycles.  
**Check:** Whenever `dut.gnt_w != 0`, the bit `dut.gnt_w[int(dut.gnt_id)]` is always 1.

#### ARB-05 — No grant when all req bits are 0
**Spec ref:** Section 7.1 step 1; Section 6.3  
**pyUVM class:** `ARB05Test`  
**Objective:** Confirm gnt_w == 0 when no requestor is active.  
**Stimulus:** Assert req=0 for 10 consecutive cycles.  
**Check:** `dut.gnt_w` == 0 on every such cycle.

#### ARB-06 — No grant when all requesting requestors have credit=0
**Spec ref:** Section 6.3; Section 8.2 REPLENISH trigger  
**pyUVM class:** `ARB06Test`  
**Objective:** Distinguish the case of active requests with zero credits from no requests.  
**Stimulus:** Have req[0..2]=1 but exhaust credit_r[0..2] to 0 (all others req=0).  
**Check:** `dut.gnt_w` == 0 that cycle; credits are refilled on the next cycle.

---

### 3.5 Pointer Tests

#### PTR-01 — Pointer advances to (granted_index + 1) % N
**Spec ref:** Section 6.3 — "Pointer moves to (i+1)%N for next cycle"  
**pyUVM class:** `PTR01Test`  
**Objective:** Verify that after granting requestor i, pointer_r becomes (i+1) mod N on the next cycle.  
**Stimulus:** Arrange stimulus so a grant to a known requestor i is produced; observe pointer_r the following cycle.  
**Check:** `int(dut.pointer_r)` == (i + 1) % N.

#### PTR-02 — Arbitration scan begins from pointer position
**Spec ref:** Section 6.3 — "Rotating pointer scanned"; Section 3  
**pyUVM class:** `PTR02Test`  
**Objective:** Verify that the first candidate checked each cycle starts at the current pointer position, not always at index 0.  
**Stimulus:** Advance pointer to position P via prior grants; then present requests at all positions with equal credit.  
**Check:** Grant goes to requestor P (or first valid one at or after P in round-robin order), not necessarily requestor 0.

#### PTR-03 — Pointer never exceeds N-1
**Spec ref:** Section 16.1 — `assert(pointer_r < N)`  
**pyUVM class:** `PTR03Test`  
**Objective:** Verify that the pointer always wraps within [0, N-1].  
**Stimulus:** Run arbitration for 500 cycles including wrap-around at pointer = N-1.  
**Check:** `int(dut.pointer_r)` < N at every clock edge; scoreboard checks this continuously.

---

### 3.6 FSM Tests

#### FSM-01 — FSM stays in ARBITRATION when eligible requestor exists
**Spec ref:** Section 8.2 — "If at least one (req[i] && credit[i]>0) is found → remain in ARBITRATION"  
**pyUVM class:** `FSM01Test`  
**Objective:** Verify that as long as at least one requestor has req=1 and credit>0, no replenish occurs.  
**Stimulus:** Sustain at least one requestor with req=1 and credit>0 for 20 consecutive cycles.  
**Check:** `dut.gnt_w` is non-zero every cycle (grant issued = ARBITRATION mode); credits of non-granted requestors are unchanged.

#### FSM-02 — FSM transitions to REPLENISH when no eligible requestor
**Spec ref:** Section 8.2 — "Else → enter REPLENISH"  
**pyUVM class:** `FSM02Test`  
**Objective:** Verify REPLENISH state is entered exactly when every (req[i] && credit[i]>0) is false.  
**Stimulus:** Exhaust credits for all requesting requestors; on the next cycle keep req asserted.  
**Check:** `dut.gnt_w` == 0 that cycle; on the next cycle credits are refilled to prio+1.

#### FSM-03 — FSM returns to ARBITRATION after replenish
**Spec ref:** Section 8.2 — "FSM resets to ARBITRATION after refill"  
**pyUVM class:** `FSM03Test`  
**Objective:** Verify that after credit replenishment, the FSM returns to ARBITRATION without external intervention.  
**Stimulus:** Trigger REPLENISH state; keep req asserted; observe next cycle.  
**Check:** A grant is issued the cycle after REPLENISH with no additional stimulus; credits decrease from replenished value.

---

### 3.7 Latency Tests

#### LAT-01 — 1-cycle grant latency under normal operation
**Spec ref:** Section 9.2 — "Best-case latency: 1 cycle from req to gnt"; Section 12.2  
**pyUVM class:** `LAT01Test`  
**Objective:** Verify that a request with available credit receives a grant on the same cycle it is first sampled.  
**Stimulus:** Assert req[i]=1 when credit_r[i]>0 and no other requestor precedes it in pointer order.  
**Check:** `dut.gnt_w[i]` == 1 is asserted the same clock cycle as req[i] is first seen (combinational output, §9.1 Stage 0).

#### LAT-02 — 2-cycle grant latency when credit refill is required
**Spec ref:** Section 9.2 — "Worst-case latency: 2 cycles if credit refill is needed"; Section 12.2  
**pyUVM class:** `LAT02Test`  
**Objective:** Verify that a request arriving when all credits are exhausted gets its grant exactly 2 cycles later.  
**Stimulus:** Exhaust credit for all requestors; then assert req[i]=1 on the following cycle.  
**Check:** `dut.gnt_w` == 0 on the first cycle (REPLENISH); `dut.gnt_w[i]` == 1 on the second cycle (post-refill ARBITRATION).

---

### 3.8 Weighted Round-Robin Fairness Tests

#### WRR-01 — Higher-weight requestors receive proportionally more grants
**Spec ref:** Section 14.2 — "Each requestor receives a number of grants proportional to its priority weight"; Section 17-D  
**pyUVM class:** `WRR01Test`  
**Objective:** Verify grant ratio across a full WRR epoch matches the ratio of (prio+1) values.  
**Stimulus:** Set prio[0]=2, prio[1]=8, prio[2]=1 (Scenario D weights). Assert all three requests continuously until one epoch completes (REPLENISH triggered).  
**Check:** `grant_count[0] : grant_count[1] : grant_count[2]` == 3 : 9 : 2.

#### WRR-02 — Grant counts equal prio+1 over one full replenish epoch
**Spec ref:** Section 14.2 — "Requestors consume 1 credit per grant"; Section 6.2 replenishment = prio+1  
**pyUVM class:** `WRR02Test`  
**Objective:** Verify that over one complete credit epoch each requestor is granted exactly prio+1 times.  
**Stimulus:** Set distinct priorities for all requestors; run until REPLENISH state is triggered; scoreboard counts grants per requestor.  
**Check:** `grant_count[i]` == `prio_reg[i]` + 1 for every i that had req=1 throughout the epoch.

#### WRR-03 — Zero starvation: all active requestors eventually granted
**Spec ref:** Section 4.1 — "Zero-Starvation: round-robin pointer ensures all requestors will eventually be granted"; Section 3  
**pyUVM class:** `WRR03Test`  
**Objective:** Verify that no active requestor is permanently denied a grant.  
**Stimulus:** Assert all N requestors simultaneously with equal priorities for 500 cycles.  
**Check:** Every requestor receives at least one grant; maximum gap between consecutive grants for any requestor is bounded within one epoch length.

#### WRR-04 — Round-robin pointer prevents high-weight monopolization
**Spec ref:** Section 14.2 — "Round-robin pointer ensures even high-weight requestors don't monopolize bandwidth"  
**pyUVM class:** `WRR04Test`  
**Objective:** Verify that even when one requestor has maximum weight, lower-weight requestors still receive their proportional share.  
**Stimulus:** Set prio[0]=15, prio[1]=1. Assert both continuously for 100 cycles.  
**Check:** Requestor 1 receives at least 2 grants out of every ~18 (ratio 2:16); it is never completely shut out across any epoch.

---

### 3.9 Scenario Verification Tests (from Section 17)

#### SCN-A — Basic arbitration with multiple requests
**Spec ref:** Section 17, Scenario A  
**pyUVM class:** `SCNATest`  
**Objective:** Reproduce the cycle-by-cycle waveform from Scenario A exactly.  
**Initial conditions:** Priorities: #0=4, #1=4, #2=4. Credits: all 1 (post-reset). Requests: req=0b0110.  

| Cycle | req    | ack | Expected gnt_w | Expected gnt_id |
|-------|--------|-----|----------------|-----------------|
| 0     | 0b0110 | 0   | 0b0010         | 0x1             |
| 1     | 0b0110 | 1   | 0b0100         | 0x2             |
| 2     | 0b0110 | 1   | 0b0000         | —  (REPLENISH)  |
| 3     | 0b0110 | 0   | 0b0010         | 0x1             |

**Check:** Each cycle output from DUT matches the table exactly.

#### SCN-B — Mid-stream priority update
**Spec ref:** Section 17, Scenario B  
**pyUVM class:** `SCNBTest`  
**Objective:** Verify that updating a requestor's priority mid-stream shifts the grant distribution.  
**Initial conditions:** Priorities: #0=2, #1=2, #2=2. req=0b0101.  

| Cycle | ack | prio_upt | prio_id | prio | Expected gnt_id |
|-------|-----|----------|---------|------|-----------------|
| 0     | 0   | 0        | —       | —    | 0x0             |
| 1     | 0   | 0        | —       | —    | 0x0 (held)      |
| 2     | 1   | 1        | 2       | 8    | 0x2             |

**Check:** After the update, requestor 2 wins the next grant due to higher weight.

#### SCN-C — Priority update concurrent with ack
**Spec ref:** Section 17, Scenario C  
**pyUVM class:** `SCNCTest`  
**Objective:** Verify correct behavior when prio_upt=1 and ack=1 are simultaneous.  
**Initial conditions:** req=0b0011.  

| Cycle | ack | prio_upt | prio_id | prio | Expected gnt_id |
|-------|-----|----------|---------|------|-----------------|
| 0     | 1   | 1        | 1       | 6    | 0x0             |
| 1     | 0   | 0        | —       | —    | 0x1             |

**Check:** Priority update applies correctly and requestor 1 wins the subsequent grant.

#### SCN-D — Weighted round robin proportional grants
**Spec ref:** Section 17, Scenario D  
**pyUVM class:** `SCNDTest`  
**Objective:** Confirm grant sequence follows WRR weight ratio with prio #0=2, #1=8, #2=1.  
**Initial conditions:** req=0b111 continuously. prio[0]=2, prio[1]=8, prio[2]=1.  

| Cycle | Expected gnt_id | Notes                        |
|-------|-----------------|------------------------------|
| 0     | 0x1             | #1 wins — highest weight     |
| 1     | 0x0             | #0 gets next                 |
| 2     | 0x2             | #2 gets a turn               |
| 3     | 0x1             | #1 back due to higher weight |

**Check:** Grant sequence matches the table; over a full epoch counts match prio+1 ratios (3 : 9 : 2).

#### SCN-E — Dynamic weight update under load
**Spec ref:** Section 17, Scenario E  
**pyUVM class:** `SCNETest`  
**Objective:** Verify that boosting one requestor's weight mid-stream causes it to dominate future grants.  
**Initial conditions:** req=0b111 throughout.  

| Cycle | ack | prio_upt | prio_id | prio | Expected gnt_id | Notes              |
|-------|-----|----------|---------|------|-----------------|--------------------|
| 0     | 0   | 0        | —       | —    | 0x1             | Initial — #1 wins  |
| 1     | 1   | 1        | 0       | 8    | 0x2             | #0 boosted         |
| 2     | 1   | 0        | —       | —    | 0x0             | #0 wins after boost|
| 3     | 1   | 0        | —       | —    | 0x0             | #0 repeatedly wins |

**Check:** After the priority update, requestor 0 dominates grant allocation as the spec waveform shows.

---

### 3.10 Parameterization Tests

#### PRM-01 — Minimum N=4 operation
**Spec ref:** Section 15, Parameter N — "must be a power of 2"; Section 12.4  
**pyUVM class:** `PRM01Test` (instantiated with `N=4`)  
**Objective:** Verify correct arbitration with N=4 requestors.  
**Stimulus:** Instantiate with N=4; run all four requestors with equal priority through a full epoch.  
**Check:** All 4 requestors receive grants; pointer wraps from 3 to 0 correctly; `gnt_id` is 2 bits wide.

#### PRM-02 — Maximum efficient N=64 operation
**Spec ref:** Section 12.4 — "Works efficiently up to N=64"  
**pyUVM class:** `PRM02Test` (instantiated with `N=64`)  
**Objective:** Verify correct arbitration with N=64 requestors.  
**Stimulus:** Instantiate with N=64; run random request patterns for 1000 cycles.  
**Check:** No requestor is starved; pointer stays within [0, 63]; `gnt_id` is 6 bits wide; grant counts are proportional.

#### PRM-03 — gnt_id width matches ID_BITS = ceil(log2(N))
**Spec ref:** Section 15, ID_BITS parameter; Section 7.2  
**pyUVM class:** `PRM03Test`  
**Objective:** Verify gnt_id output width is correct for a given N.  
**Stimulus:** Instantiate with N=32 (ID_BITS=5) and N=64 (ID_BITS=6); grant to the highest-indexed requestor.  
**Check:** gnt_id correctly encodes index 31 in 5 bits for N=32; index 63 in 6 bits for N=64 — no truncation.

#### PRM-04 — CREDIT_W=8 sustains maximum priority without overflow
**Spec ref:** Section 15 — "CREDIT_W must be wide enough to handle expected max weights"; Section 7.2  
**pyUVM class:** `PRM04Test`  
**Objective:** Verify that an 8-bit credit counter holds prio+1 for the maximum PRIORITY_W=4 value (prio=15, credit=16) without overflow.  
**Stimulus:** Set prio=15 for a requestor via prio_upt; exhaust its credit; trigger replenish.  
**Check:** `dut.credit_r[i]` == 16 after replenish; no overflow/wrap back to 0.

---

## 4. Test Environment Notes

- Verification framework is **cocotb** (simulation bridge) + **pyUVM** (UVM methodology in Python).
- All tests are purely specification-driven and do not reference RTL implementation details.
- Stimulus is applied before the rising edge; outputs are sampled after the rising edge per spec §5 timing.
- Internal state signals (`credit_r`, `prio_reg`, `pointer_r`) are accessed read-only via cocotb hierarchical handles per spec §8.1 and §14.1.
- Tests SCN-A through SCN-E directly verify the spec's own cycle-by-cycle waveform tables as golden references; any divergence is a spec compliance failure.
- The `WRRScoreboard` implements a pure-Python reference model of the WRR algorithm derived from spec §6–§8 and §14.2 to predict every output independently of the DUT.
