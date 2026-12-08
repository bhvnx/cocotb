"""
Arbiter Logic Tests: ARB-01 through ARB-06.
Spec refs: §5 (timing), §6.3 (scan rule), §7.1 (grant/replenish), §7.2 (gnt_w/gnt_id).

Timing notes (from monitor.py):
  - gnt_w and gnt_id are COMBINATIONAL — both captured AT RisingEdge, before Timer.
  - credit_r, prio_reg, pointer_r are REGISTERED — read after Timer(1ns) post-edge.

Pattern used throughout:
  - Sequencer helpers (apply_prio_upt, apply_req_ack, idle) for setup/teardown.
  - Direct `await RisingEdge` with explicit signal reads for cycles that need to
    observe gnt_w/gnt_id AT the edge (before registered state updates).
  - Direct drives never conflict with the driver: once start_item/finish_item
    round-trips are done the driver is idle; direct assigns take effect cleanly.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# ARB-01 — Grant only to requestor with req=1 AND credit>0  (§6.3)
# ---------------------------------------------------------------------------
class ARB01Seq(WRRBaseSeq):
    """
    Present a mix of requestors:
      req[0]=1, credit[0]=0  → ineligible (credit drained)
      req[1]=0, credit[1]=1  → not requesting
      req[2]=1, credit[2]=1  → sole eligible candidate
    Verify grant goes ONLY to req[2] and not to req[0].
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        # Phase 1: drain credit[0] — pointer=0 at reset, req[0] gets granted.
        log.info("ARB-01: Draining credit[0] to 0")
        await self.apply_req_ack(1, 1)   # req[0]=1, ack=1 → credit[0]=0, pointer→1

        credit_0 = int(dut.credit_r[0].value)
        assert credit_0 == 0, f"ARB-01 setup FAIL: credit[0]={credit_0} expected 0"

        # Phase 2: mixed request — observe grant AT the rising edge.
        # pointer=1; scan from 1 → req[1]=0 skip, req[2]=1&credit=1 → GRANT to req[2].
        req_mix = (1 << 0) | (1 << 2)   # req[0]=1&credit=0 , req[2]=1&credit=1
        dut.req.value     = req_mix
        dut.ack.value     = 0
        dut.prio_upt.value = 0

        await RisingEdge(dut.clk)
        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)
        log.info(f"ARB-01: gnt_w=0x{gnt_w:X}  gnt_id={gnt_id}")

        assert gnt_w != 0, (
            "ARB-01 FAIL: no grant — req[2]=1 and credit[2]>0 must produce a grant"
        )
        assert (gnt_w & (1 << 0)) == 0, (
            f"ARB-01 FAIL: gnt_w bit-0 set — req[0] was granted despite credit=0"
        )
        assert gnt_w == (1 << 2), (
            f"ARB-01 FAIL: gnt_w=0x{gnt_w:X} expected 0x{1<<2:X} (req[2] only)"
        )
        assert gnt_id == 2, (
            f"ARB-01 FAIL: gnt_id={gnt_id} expected 2"
        )

        dut.req.value = 0
        dut.ack.value = 0


class ARB01Test(WRRBaseTest):
    async def _test_body(self):
        seq = ARB01Seq("arb01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("ARB-01 PASS: grant issued only to req[2] (req[0] skipped, credit=0)")


# ---------------------------------------------------------------------------
# ARB-02 — gnt_w is one-hot on every grant cycle  (§5, §7.2)
# ---------------------------------------------------------------------------
class ARB02Seq(WRRBaseSeq):
    """
    Run 200 cycles with varying req patterns, ack=0 (no credit drain).
    Every cycle: gnt_w must have exactly 0 or 1 bit set.
    With ack=0 credits never reach 0, so grant cycles always produce one-hot gnt_w.
    req=0 cycles produce gnt_w=0 (0 bits) which also satisfies the one-hot spec.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        req_all  = (1 << N) - 1
        # Cycle through eight distinct req patterns; include req=0 for ARB-05 coverage.
        patterns = [req_all, 0b0001, 0b0011, 0b0111, 0b0000, 0b1010, 0b0101, 0b1100]

        dut.ack.value      = 0
        dut.prio_upt.value = 0

        log.info("ARB-02: Checking gnt_w one-hot for 200 cycles")
        for cycle in range(200):
            dut.req.value = patterns[cycle % len(patterns)]
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            bits  = bin(gnt_w).count('1')
            assert bits <= 1, (
                f"ARB-02 FAIL cycle {cycle}: gnt_w=0x{gnt_w:X} has {bits} bits set "
                f"(req=0x{patterns[cycle % len(patterns)]:X})"
            )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("ARB-02: All 200 cycles passed one-hot check")


class ARB02Test(WRRBaseTest):
    async def _test_body(self):
        seq = ARB02Seq("arb02_seq")
        await seq.start(self._get_sequencer())
        self._log.info("ARB-02 PASS: gnt_w one-hot (or zero) on every cycle")


# ---------------------------------------------------------------------------
# ARB-03 — gnt_id is the binary-encoded index of the asserted gnt_w bit  (§5, §7.2)
# ---------------------------------------------------------------------------
class ARB03Seq(WRRBaseSeq):
    """
    Run 200 cycles with req_all, ack=0.
    For every cycle where gnt_w≠0: gnt_id must equal bit_length(gnt_w)-1,
    which for a one-hot value gives the position of the single set bit.
    Both gnt_w and gnt_id are combinational; sample them at the same edge.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        req_all = (1 << N) - 1
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        log.info("ARB-03: Checking gnt_id == log2(gnt_w) for 200 cycles")
        for cycle in range(200):
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)
            if gnt_w != 0:
                expected_id = gnt_w.bit_length() - 1   # only set bit's position
                assert gnt_id == expected_id, (
                    f"ARB-03 FAIL cycle {cycle}: gnt_id={gnt_id} expected {expected_id} "
                    f"(gnt_w=0x{gnt_w:X})"
                )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("ARB-03: All grant cycles passed gnt_id encoding check")


class ARB03Test(WRRBaseTest):
    async def _test_body(self):
        seq = ARB03Seq("arb03_seq")
        await seq.start(self._get_sequencer())
        self._log.info("ARB-03 PASS: gnt_id correctly encodes gnt_w bit position")


# ---------------------------------------------------------------------------
# ARB-04 — gnt_w[gnt_id] == 1 always when grant is active  (§16.1)
# ---------------------------------------------------------------------------
class ARB04Seq(WRRBaseSeq):
    """
    1000-cycle stress check: whenever gnt_w≠0, the specific bit gnt_w[gnt_id]
    must be 1 — the encoded index must point back into the one-hot vector.
    Uses req_all with ack=0 so credits never drain (no replenish gaps).
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        req_all = (1 << N) - 1
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        log.info("ARB-04: Checking gnt_w[gnt_id]==1 for 1000 cycles")
        for cycle in range(1000):
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)
            if gnt_w != 0:
                assert (gnt_w >> gnt_id) & 1, (
                    f"ARB-04 FAIL cycle {cycle}: gnt_w=0x{gnt_w:X} gnt_id={gnt_id} → "
                    f"gnt_w[gnt_id]=0 (consistency violation)"
                )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("ARB-04: All 1000 cycles passed gnt_w[gnt_id]==1 check")


class ARB04Test(WRRBaseTest):
    async def _test_body(self):
        seq = ARB04Seq("arb04_seq")
        await seq.start(self._get_sequencer())
        self._log.info("ARB-04 PASS: gnt_w[gnt_id]==1 on all 1000 grant cycles")


# ---------------------------------------------------------------------------
# ARB-05 — No grant when req is all-zeros  (§7.1 step 1, §6.3)
# ---------------------------------------------------------------------------
class ARB05Seq(WRRBaseSeq):
    """
    Assert req=0 for 10 consecutive cycles; gnt_w must be 0 on every cycle.
    gnt_w is combinational: it goes to 0 immediately when req=0.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        dut.req.value      = 0
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        log.info("ARB-05: Checking gnt_w=0 for 10 cycles with req=0")
        for cycle in range(10):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            assert gnt_w == 0, (
                f"ARB-05 FAIL cycle {cycle}: gnt_w=0x{gnt_w:X} expected 0 (req=0)"
            )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("ARB-05: 10 consecutive cycles with req=0 all produced gnt_w=0")


class ARB05Test(WRRBaseTest):
    async def _test_body(self):
        seq = ARB05Seq("arb05_seq")
        await seq.start(self._get_sequencer())
        self._log.info("ARB-05 PASS: gnt_w=0 on all 10 cycles with req=0")


# ---------------------------------------------------------------------------
# ARB-06 — No grant when all requesting requestors have credit=0  (§6.3, §8.2)
# ---------------------------------------------------------------------------
class ARB06Seq(WRRBaseSeq):
    """
    Set req[0..2]=1 with credit[0..2]=0 (all requesting but all exhausted).
    req[3]=0 (not requesting, credit[3]>0 — present but idle).
    At that cycle: REPLENISH fires → gnt_w=0.
    After the cycle: credits are refilled to prio+1.

    Setup:
      1. Set prio=2 for requestors 0,1,2 via apply_prio_upt (auto-preloads credit=3
         from the req=0 → REPLENISH side-effect during prio_upt cycles).
      2. Clear prio_upt via idle(1).
      3. Drain credit[0..2] to 0 by granting with ack=1 (req_mask = 0b0111).
      4. Direct drive: apply req_mask at REPLENISH cycle; sample gnt_w=0 and credit.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        PRIO     = 2
        num      = min(N, 3)                # requestors 0,1,2
        req_mask = (1 << num) - 1           # 0b0111 for N≥3

        # --- Set prio=2 for requestors 0,1,2 ---
        # Each apply_prio_upt cycle has req=0 → REPLENISH fires, pre-loading credits
        # to PRIO+1=3 as a side-effect.
        log.info(f"ARB-06: Setting prio={PRIO} for requestors 0..{num-1}")
        for i in range(num):
            await self.apply_prio_upt(i, PRIO)

        # idle(1) clears prio_upt signal from the driver's last item
        await self.idle(1)

        # --- Drain credit[0..2] to 0 ---
        log.info("ARB-06: Draining credits to 0")
        max_drain = num * (PRIO + 2)
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(num)):
                break
            await self.apply_req_ack(req_mask, 1)
        else:
            raise AssertionError("ARB-06: credits did not drain to 0")

        credits_drained = [int(dut.credit_r[i].value) for i in range(num)]
        log.info(f"ARB-06: Credits drained — credit_r[0..{num-1}]={credits_drained}")

        # --- REPLENISH trigger cycle: direct drive to sample gnt_w AT the edge ---
        # At this edge: req_mask≠0, all requesting credits=0 → REPLENISH → gnt_w=0.
        # Registered update at this edge: credit[0..num-1] = PRIO+1=3.
        dut.req.value      = req_mask
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        await RisingEdge(dut.clk)
        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)

        assert gnt_w == 0, (
            f"ARB-06 FAIL: gnt_w=0x{gnt_w:X} gnt_id={gnt_id} expected gnt_w=0 "
            f"(all requesting credits exhausted → REPLENISH, no grant)"
        )

        # Wait for registered outputs to settle, then verify credits replenished
        await Timer(1, unit="ns")
        credits_after = [int(dut.credit_r[i].value) for i in range(num)]
        log.info(f"ARB-06: Post-replenish credit_r[0..{num-1}]={credits_after}")

        for i in range(num):
            expected = PRIO + 1
            assert credits_after[i] == expected, (
                f"ARB-06 FAIL: credit_r[{i}]={credits_after[i]} expected {expected} "
                f"after REPLENISH (prio={PRIO})"
            )

        log.info(
            f"ARB-06 PASS: gnt_w=0x0 during REPLENISH; "
            f"credits refilled to {PRIO+1} ✓"
        )

        dut.req.value = 0
        dut.ack.value = 0


class ARB06Test(WRRBaseTest):
    async def _test_body(self):
        seq = ARB06Seq("arb06_seq")
        await seq.start(self._get_sequencer())
        self._log.info("ARB-06 PASS: gnt_w=0 when all requesting requestors have credit=0")
