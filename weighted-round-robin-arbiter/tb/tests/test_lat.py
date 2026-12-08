"""
Latency Tests: LAT-01 and LAT-02.
Spec refs: §9.1 (combinational grant path), §9.2 (best/worst-case latency), §12.2.

Latency is measured from the first rising edge where req[i]=1 is sampled to the
rising edge where gnt_w[i]=1 appears.  gnt_w is combinational, so it is read
AT the RisingEdge before any Timer.

  LAT-01 (best case):  1 cycle  — credit available when request arrives.
  LAT-02 (worst case): 2 cycles — credit exhausted; REPLENISH fires on cycle 1,
                                   grant issued on cycle 2.

Timing notes (from monitor.py):
  - gnt_w, gnt_id are COMBINATIONAL — readable AT RisingEdge, before Timer.
  - credit_r is REGISTERED — read after Timer(1ns) post-edge.
  - apply_req_ack returns at edge+2ns (past Timer settle); registered outputs
    are already current on return.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# LAT-01 — 1-cycle grant latency under normal operation  (§9.1, §9.2, §12.2)
# ---------------------------------------------------------------------------
class LAT01Seq(WRRBaseSeq):
    """
    Assert req[0]=1 when credit[0]>0 and pointer==0 (first in scan order).
    The arbiter's combinational grant path produces gnt_w[0]=1 on the SAME
    rising edge where req[0] is first seen — 1-cycle latency.

    Two baseline cycles with req=0 establish gnt_w=0 before the request,
    confirming there is no spurious pre-grant.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        # --- Baseline: req=0 → gnt_w=0 ---
        dut.req.value      = 0
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        for pre in range(2):
            await RisingEdge(dut.clk)
            gnt_w_pre = int(dut.gnt_w.value)
            assert gnt_w_pre == 0, (
                f"LAT-01 baseline cycle {pre}: gnt_w=0x{gnt_w_pre:X} "
                f"expected 0 (req=0, no grant should exist)"
            )

        # --- Latency cycle: assert req[0]=1 for the FIRST time ---
        # State at this point: credit[0]=1 (reset value), pointer=0 (scan starts here).
        # The combinational grant path sees req[0]=1 & credit[0]=1 immediately
        # → gnt_w[0]=1 on this same edge.  Latency = 1 cycle.
        dut.req.value = 1   # req[0]=1 only
        await RisingEdge(dut.clk)
        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)
        log.info(f"LAT-01: First cycle with req[0]=1 → gnt_w=0x{gnt_w:X}  gnt_id={gnt_id}")

        assert gnt_w == (1 << 0), (
            f"LAT-01 FAIL: gnt_w=0x{gnt_w:X} expected 0x01 — "
            f"grant was not issued on the same cycle req[0] was first asserted "
            f"(1-cycle latency violated)"
        )
        assert gnt_id == 0, (
            f"LAT-01 FAIL: gnt_id={gnt_id} expected 0"
        )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("LAT-01: Grant received on the same cycle as the first req edge ✓")


class LAT01Test(WRRBaseTest):
    async def _test_body(self):
        seq = LAT01Seq("lat01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("LAT-01 PASS: 1-cycle grant latency confirmed under normal operation")


# ---------------------------------------------------------------------------
# LAT-02 — 2-cycle grant latency when credit refill is required  (§9.2, §12.2)
# ---------------------------------------------------------------------------
class LAT02Seq(WRRBaseSeq):
    """
    Exhaust all credits to 0, then assert req[0]=1 and observe two consecutive
    cycles:

      Latency cycle 1: credits=0, req[0]=1 → no eligible requestor → REPLENISH
                        fires → gnt_w=0 (no grant, credits refill to prio+1).
      Latency cycle 2: credits=prio+1, req[0]=1 → eligible → ARBITRATION →
                        gnt_w[0]=1 (grant issued, 2nd cycle = worst-case latency).

    Setup: set prio=4 for all requestors (auto-preloads credits to 5 from the
    req=0 → REPLENISH side-effect during prio_upt cycles), then drain to 0.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 4
        req_all = (1 << N) - 1

        # Set prio=PRIO for all — credits pre-loaded to PRIO+1 as side-effect
        log.info(f"LAT-02: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)   # clear prio_upt from driver's last item

        # Drain ALL credits to 0
        log.info("LAT-02: Draining all credits to 0")
        max_drain = N * (PRIO + 2)
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(N)):
                break
            await self.apply_req_ack(req_all, 1)
        else:
            raise AssertionError("LAT-02: credits did not drain to 0")

        log.info("LAT-02: All credits = 0 — asserting req[0]=1; measuring 2-cycle latency")

        # Direct drive from here so we can read gnt_w AT each edge.
        # req[0]=1 only: a fresh request arriving with no available credits.
        dut.req.value      = 1   # req[0]=1 only
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        # ---- Latency cycle 1 ---- credits=0, req[0]=1 → REPLENISH → gnt_w=0
        await RisingEdge(dut.clk)
        gnt_w_1  = int(dut.gnt_w.value)
        gnt_id_1 = int(dut.gnt_id.value)
        log.info(f"LAT-02 cycle 1: gnt_w=0x{gnt_w_1:X}  gnt_id={gnt_id_1}")

        assert gnt_w_1 == 0, (
            f"LAT-02 FAIL cycle 1: gnt_w=0x{gnt_w_1:X} expected 0 — "
            f"REPLENISH should fire when all credits=0 (no grant on latency cycle 1)"
        )

        # Verify credits replenished (registered, settle at +1ns)
        await Timer(1, unit="ns")
        credits_1 = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"LAT-02 cycle 1: post-replenish credit_r={credits_1}")
        for i in range(N):
            assert credits_1[i] == PRIO + 1, (
                f"LAT-02 FAIL: credit_r[{i}]={credits_1[i]} expected {PRIO+1} "
                f"after REPLENISH (prio={PRIO})"
            )

        # ---- Latency cycle 2 ---- credits=PRIO+1, req[0]=1 → ARBITRATION → grant
        await RisingEdge(dut.clk)
        gnt_w_2  = int(dut.gnt_w.value)
        gnt_id_2 = int(dut.gnt_id.value)
        log.info(f"LAT-02 cycle 2: gnt_w=0x{gnt_w_2:X}  gnt_id={gnt_id_2}")

        assert gnt_w_2 != 0, (
            f"LAT-02 FAIL cycle 2: gnt_w=0 — no grant after REPLENISH; "
            f"ARBITRATION should resume immediately with credit={PRIO+1} and req[0]=1"
        )
        assert gnt_w_2 == (1 << 0), (
            f"LAT-02 FAIL cycle 2: gnt_w=0x{gnt_w_2:X} expected 0x01 "
            f"(only req[0]=1; must grant to req[0])"
        )
        assert gnt_id_2 == 0, (
            f"LAT-02 FAIL cycle 2: gnt_id={gnt_id_2} expected 0"
        )

        dut.req.value = 0
        dut.ack.value = 0
        log.info(
            "LAT-02: 2-cycle latency confirmed — "
            "cycle 1: REPLENISH (gnt_w=0), cycle 2: ARBITRATION (gnt_w=0x01) ✓"
        )


class LAT02Test(WRRBaseTest):
    async def _test_body(self):
        seq = LAT02Seq("lat02_seq")
        await seq.start(self._get_sequencer())
        self._log.info("LAT-02 PASS: 2-cycle grant latency confirmed when credit refill required")
