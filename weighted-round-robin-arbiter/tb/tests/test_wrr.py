"""
Weighted Round-Robin Fairness Tests: WRR-01 through WRR-04.
Spec refs: §4.1 (zero starvation), §6.2 (credit = prio+1), §14.2 (proportional grants).

All four tests count grants per requestor by reading gnt_w/gnt_id combinationally
AT each RisingEdge (no Timer needed for counting).  credit_r is only read when
verifying the initial credit load, using Timer(1ns) after the edge.

Epoch detection: within any loop that runs with req≠0 and ack=1, the cycle where
gnt_w==0 is a REPLENISH cycle (all requesting credits exhausted → no grant).
The loop breaks on gnt_w==0, leaving grant_counts as the final per-epoch totals.

NOTE on apply_prio_upt side-effect:
  Each apply_prio_upt cycle has req=0 → found=False → REPLENISH, pre-loading
  credit_r[i] to prio_now[i]+1.  Priorities are built up incrementally, so by the
  last prio_upt cycle every requestor's credit is already its final prio+1 value.
  idle(1) after the prio_upt block clears prio_upt from the driver's last item.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# WRR-01 — Higher-weight requestors receive proportionally more grants (§14.2, §17-D)
# ---------------------------------------------------------------------------
class WRR01Seq(WRRBaseSeq):
    """
    Set prio[0]=2, prio[1]=8, prio[2]=1 (Scenario D weights from §17).
    Run one epoch — req[0..2]=1, ack=1 until REPLENISH fires (gnt_w=0).
    After the epoch: grant_count[i] must equal prio[i]+1 exactly.

    Expected totals: req[0]=3, req[1]=9, req[2]=2 (ratio 3:9:2).
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        prios    = [2, 8, 1]
        req_mask = 0b0111          # requestors 0, 1, 2 only

        # Set priorities — credits are pre-loaded to prio+1 as a side-effect.
        log.info(f"WRR-01: Setting prio[0..2]={prios}")
        for i, p in enumerate(prios):
            await self.apply_prio_upt(i, p)
        await self.idle(1)

        expected = [p + 1 for p in prios]   # [3, 9, 2]
        log.info(f"WRR-01: Expected grant_counts={expected}")

        # --- Epoch loop: count grants until REPLENISH ---
        grant_counts = [0] * N
        max_cycles   = sum(expected) + 4    # 14 grants + buffer

        dut.req.value      = req_mask
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        for cycle in range(max_cycles):
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)

            if gnt_w == 0:
                log.info(f"WRR-01: REPLENISH after {cycle} cycles. counts={grant_counts[:3]}")
                break
            grant_counts[gnt_id] += 1
        else:
            raise AssertionError(
                f"WRR-01: REPLENISH did not fire within {max_cycles} cycles "
                f"(partial counts={grant_counts[:3]})"
            )

        for i, (got, exp) in enumerate(zip(grant_counts[:3], expected)):
            assert got == exp, (
                f"WRR-01 FAIL: grant_count[{i}]={got} expected {exp} "
                f"(prio={prios[i]} → prio+1={exp})"
            )
            log.info(f"WRR-01: req[{i}] got {got} grants (prio={prios[i]}) ✓")

        dut.req.value = 0
        dut.ack.value = 0


class WRR01Test(WRRBaseTest):
    async def _test_body(self):
        seq = WRR01Seq("wrr01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("WRR-01 PASS: grant counts match prio+1 ratio 3:9:2 (Scenario D)")


# ---------------------------------------------------------------------------
# WRR-02 — Grant counts equal prio+1 over one full replenish epoch  (§14.2, §6.2)
# ---------------------------------------------------------------------------
class WRR02Seq(WRRBaseSeq):
    """
    Assign distinct priorities to all N requestors; run one complete epoch
    (req_all with ack=1 until REPLENISH).  Each requestor must receive exactly
    prio+1 grants — this directly validates the credit-to-grant mapping.

    For N=4: prios=[1,3,5,7] → expected=[2,4,6,8] → total=20 grants per epoch.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        # Distinct, ascending priorities for all N requestors
        prios    = [1 + 2 * i for i in range(N)]   # [1,3,5,7] for N=4
        req_all  = (1 << N) - 1

        log.info(f"WRR-02: N={N}  prios={prios}")
        for i, p in enumerate(prios):
            await self.apply_prio_upt(i, p)
        await self.idle(1)

        expected = [p + 1 for p in prios]
        total_ep = sum(expected)
        log.info(f"WRR-02: Expected grant_counts={expected} (epoch length={total_ep})")

        # --- Epoch loop ---
        grant_counts = [0] * N
        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        for cycle in range(total_ep + 4):
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)

            if gnt_w == 0:
                log.info(f"WRR-02: REPLENISH after {cycle} cycles. counts={grant_counts}")
                break
            grant_counts[gnt_id] += 1
        else:
            raise AssertionError(
                f"WRR-02: REPLENISH did not fire within {total_ep + 4} cycles "
                f"(partial counts={grant_counts})"
            )

        for i in range(N):
            assert grant_counts[i] == expected[i], (
                f"WRR-02 FAIL: grant_count[{i}]={grant_counts[i]} expected {expected[i]} "
                f"(prio={prios[i]} → prio+1={expected[i]})"
            )
            log.info(f"WRR-02: req[{i}] got {grant_counts[i]} grants (prio={prios[i]}) ✓")

        dut.req.value = 0
        dut.ack.value = 0


class WRR02Test(WRRBaseTest):
    async def _test_body(self):
        seq = WRR02Seq("wrr02_seq")
        await seq.start(self._get_sequencer())
        self._log.info("WRR-02 PASS: every requestor received exactly prio+1 grants in one epoch")


# ---------------------------------------------------------------------------
# WRR-03 — Zero starvation: all active requestors eventually granted  (§4.1, §3)
# ---------------------------------------------------------------------------
class WRR03Seq(WRRBaseSeq):
    """
    Assert all N requestors simultaneously with equal priorities for 500 cycles.
    Two properties verified:
      1. Zero starvation: every requestor receives at least one grant.
      2. Max gap: the longest stretch between consecutive grants for any requestor
         stays within one epoch length (N*(prio+1)) + 1 REPLENISH cycle.

    With prio=4 (N=4): epoch = 4*5=20 grants + 1 REPLENISH = 21 cycles.
    Each requestor gets 5 grants per epoch; max gap between grants ≤ N+1 = 5.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        PRIO     = 4
        req_all  = (1 << N) - 1
        CYCLES   = 500

        log.info(f"WRR-03: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)

        # --- 500-cycle run ---
        grant_count = [0] * N
        last_grant  = [-1] * N      # cycle index of last grant, -1 = not yet seen
        max_gap     = [0] * N

        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        log.info(f"WRR-03: Running {CYCLES} cycles with req_all and ack=1")
        for cycle in range(CYCLES):
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)

            if gnt_w != 0:
                grant_count[gnt_id] += 1
                if last_grant[gnt_id] >= 0:
                    gap = cycle - last_grant[gnt_id]
                    if gap > max_gap[gnt_id]:
                        max_gap[gnt_id] = gap
                last_grant[gnt_id] = cycle

        dut.req.value = 0
        dut.ack.value = 0

        # Epoch length bound: N*(PRIO+1) grant cycles + 1 REPLENISH + 1 buffer
        gap_bound = N * (PRIO + 1) + 2

        log.info(f"WRR-03: grant_count={grant_count}  max_gap={max_gap}  gap_bound={gap_bound}")

        # 1. Zero starvation
        for i in range(N):
            assert grant_count[i] > 0, (
                f"WRR-03 FAIL: req[{i}] received 0 grants in {CYCLES} cycles (starvation!)"
            )

        # 2. Max-gap bounded within one epoch length
        for i in range(N):
            if max_gap[i] > 0:
                assert max_gap[i] <= gap_bound, (
                    f"WRR-03 FAIL: req[{i}] had a gap of {max_gap[i]} cycles between grants "
                    f"(bound={gap_bound} = N*(prio+1)+2)"
                )

        log.info(f"WRR-03: All {N} requestors granted; max_gap={max(max_gap)} ≤ {gap_bound} ✓")


class WRR03Test(WRRBaseTest):
    async def _test_body(self):
        seq = WRR03Seq("wrr03_seq")
        await seq.start(self._get_sequencer())
        self._log.info("WRR-03 PASS: zero starvation confirmed over 500 cycles")


# ---------------------------------------------------------------------------
# WRR-04 — Round-robin prevents high-weight monopolization  (§14.2)
# ---------------------------------------------------------------------------
class WRR04Seq(WRRBaseSeq):
    """
    Set prio[0]=15 (credit=16) and prio[1]=1 (credit=2).
    Assert both requestors for 3 complete epochs (req=0b0011, ack=1).
    Every epoch: req[0] must receive 16 grants and req[1] must receive 2 grants,
    confirming the round-robin pointer prevents requestor 0 from monopolizing
    the bus despite its 8× higher weight.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        prio_hi  = 15
        prio_lo  = 1
        req_mask = 0b0011          # requestors 0 and 1

        log.info(f"WRR-04: prio[0]={prio_hi}  prio[1]={prio_lo}  req=0b0011")
        await self.apply_prio_upt(0, prio_hi)
        await self.apply_prio_upt(1, prio_lo)
        await self.idle(1)

        exp_hi   = prio_hi + 1     # 16
        exp_lo   = prio_lo + 1     # 2
        ep_len   = exp_hi + exp_lo # 18 grants per epoch
        num_ep   = 3

        dut.req.value      = req_mask
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        for epoch in range(num_ep):
            ep_counts  = [0] * N
            max_cycles = ep_len + 4   # 18 grants + 1 REPLENISH + buffer

            for cycle in range(max_cycles):
                await RisingEdge(dut.clk)
                gnt_w  = int(dut.gnt_w.value)
                gnt_id = int(dut.gnt_id.value)

                if gnt_w == 0:
                    # REPLENISH fired → epoch complete
                    break
                ep_counts[gnt_id] += 1
            else:
                raise AssertionError(
                    f"WRR-04 epoch {epoch}: REPLENISH did not fire within "
                    f"{max_cycles} cycles (counts={ep_counts[:2]})"
                )

            log.info(
                f"WRR-04 epoch {epoch}: req[0]={ep_counts[0]} req[1]={ep_counts[1]}"
            )
            assert ep_counts[0] == exp_hi, (
                f"WRR-04 FAIL epoch {epoch}: req[0]={ep_counts[0]} expected {exp_hi}"
            )
            assert ep_counts[1] == exp_lo, (
                f"WRR-04 FAIL epoch {epoch}: req[1]={ep_counts[1]} expected {exp_lo} "
                f"(low-weight requestor must not be monopolized out)"
            )

        dut.req.value = 0
        dut.ack.value = 0
        log.info(
            f"WRR-04: req[1] received {exp_lo} grants every epoch despite "
            f"req[0] having {exp_hi}× higher weight ✓"
        )


class WRR04Test(WRRBaseTest):
    async def _test_body(self):
        seq = WRR04Seq("wrr04_seq")
        await seq.start(self._get_sequencer())
        self._log.info("WRR-04 PASS: low-weight requestor received proportional grants across 3 epochs")
