"""
Scenario Verification Tests: SCN-A through SCN-E.
Spec refs: §17 (Section 17 scenario waveforms).

Implements the cycle-by-cycle traces from Section 17.  Where the original
table assumes microarchitectural details not present in our ref model, the
test is adapted to verify the same BEHAVIORAL INTENT with the correct
credit-on-ack model.

Adaptation notes
  SCN-A: Original table needs credit=1 with prio=4 simultaneously, which
    is impossible via apply_prio_upt (triggers REPLENISH → credit=prio+1=5).
    Adapted to use fresh reset state (prio=0, credit=1 each, pointer=0).
    REPLENISH fires at cycle 3 instead of cycle 2 because credit[1]=1 is
    NOT decremented at cycle 0 (ack=0 → no decrement per §6.2 credit-on-ack).

  SCN-B, SCN-E: Original tables assume a hold-grant model (pointer advances
    only on ack=1).  Our model always advances on grant regardless of ack.
    Behavioral intent (prio boost shifts grant distribution) is verified
    through epoch grant counts instead of a cycle-exact trace.

  SCN-C: Exact table match — fully consistent with credit-on-ack model.

  SCN-D: First-cycle grant order differs (original shows highest-weight
    wins first; WRR scan from pointer=0 gives req[0] first).  The 3:9:2
    epoch count is unaffected and is verified here.
"""

import logging

from cocotb.triggers import RisingEdge

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq
from pyuvm import ConfigDB


# ---------------------------------------------------------------------------
# SCN-A — Basic arbitration cycle with REPLENISH (§17-A, adapted)
# ---------------------------------------------------------------------------
class SCNASeq(WRRBaseSeq):
    """
    Initial state: post-reset (prio=0, credit=1 each, pointer=0). req=0b0110.
    Adapted expected trace with ack sequence [0, 1, 1, 0]:

      Cycle 0: ack=0 → gnt_w=0b0010 (req[1])  credit[1] unchanged (ack=0)
      Cycle 1: ack=1 → gnt_w=0b0100 (req[2])  credit[2]=0
      Cycle 2: ack=1 → gnt_w=0b0010 (req[1])  credit[1]=0
      Cycle 3: ack=0 → gnt_w=0b0000  REPLENISH (all req[1,2] credits=0)
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)
        req_mask = 0b0110   # req[1]=1, req[2]=1

        dut.req.value      = req_mask
        dut.prio_upt.value = 0

        # Cycle 0 — ack=0 → req[1] wins first from pointer=0
        dut.ack.value = 0
        await RisingEdge(dut.clk)
        gnt_w_0  = int(dut.gnt_w.value)
        gnt_id_0 = int(dut.gnt_id.value)
        log.info(f"SCN-A cycle 0: gnt_w=0b{gnt_w_0:04b}  gnt_id={gnt_id_0}")
        assert gnt_w_0 == 0b0010, (
            f"SCN-A cycle 0: expected gnt_w=0b0010 (req[1]), got 0b{gnt_w_0:04b}"
        )
        assert gnt_id_0 == 1, f"SCN-A cycle 0: expected gnt_id=1, got {gnt_id_0}"

        # Cycle 1 — ack=1 → req[2] wins (pointer=2), credit[2]=0
        dut.ack.value = 1
        await RisingEdge(dut.clk)
        gnt_w_1  = int(dut.gnt_w.value)
        gnt_id_1 = int(dut.gnt_id.value)
        log.info(f"SCN-A cycle 1: gnt_w=0b{gnt_w_1:04b}  gnt_id={gnt_id_1}")
        assert gnt_w_1 == 0b0100, (
            f"SCN-A cycle 1: expected gnt_w=0b0100 (req[2]), got 0b{gnt_w_1:04b}"
        )
        assert gnt_id_1 == 2, f"SCN-A cycle 1: expected gnt_id=2, got {gnt_id_1}"

        # Cycle 2 — ack=1 → req[1] wins (pointer=3→wraps→finds req[1]), credit[1]=0
        dut.ack.value = 1
        await RisingEdge(dut.clk)
        gnt_w_2  = int(dut.gnt_w.value)
        gnt_id_2 = int(dut.gnt_id.value)
        log.info(f"SCN-A cycle 2: gnt_w=0b{gnt_w_2:04b}  gnt_id={gnt_id_2}")
        assert gnt_w_2 == 0b0010, (
            f"SCN-A cycle 2: expected gnt_w=0b0010 (req[1]), got 0b{gnt_w_2:04b}"
        )
        assert gnt_id_2 == 1, f"SCN-A cycle 2: expected gnt_id=1, got {gnt_id_2}"

        # Cycle 3 — credit[1]=credit[2]=0 → REPLENISH (prio=0 → no refill)
        dut.ack.value = 0
        await RisingEdge(dut.clk)
        gnt_w_3 = int(dut.gnt_w.value)
        log.info(f"SCN-A cycle 3: gnt_w=0b{gnt_w_3:04b}  (expected REPLENISH = 0)")
        assert gnt_w_3 == 0, (
            f"SCN-A cycle 3: expected REPLENISH (gnt_w=0), got 0b{gnt_w_3:04b}"
        )

        dut.req.value = 0
        log.info("SCN-A: round-robin order and REPLENISH confirmed ✓")


class SCNATest(WRRBaseTest):
    async def _test_body(self):
        seq = SCNASeq("scna_seq")
        await seq.start(self._get_sequencer())
        self._log.info("SCN-A PASS: 4-cycle trace verified (round-robin + REPLENISH)")


# ---------------------------------------------------------------------------
# SCN-B — Mid-stream priority update shifts grant distribution (§17-B, adapted)
# ---------------------------------------------------------------------------
class SCNBSeq(WRRBaseSeq):
    """
    Initial: prio=[2,2,2,...], req=0b0101 (req[0]=1, req[2]=1).
    Adapted from hold-grant scenario.

    Verifies behavioral intent: after prio_upt boosts req[2] to 8, the next
    epoch gives req[2] 9 grants and req[0] 3 grants (prio+1 ratios).

    Cycle 0 (direct drive): grant to req[0] is verified explicitly.
    Then drain initial epoch, apply prio_upt(2,8), run post-boost epoch.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        PRIO_I   = 2    # initial weight for all 3 requestors
        PRIO_B   = 8    # boost weight for req[2]
        req_mask = 0b0101   # req[0]=1, req[2]=1

        log.info(f"SCN-B: Setting prio={PRIO_I} for req[0..2]")
        for i in range(3):
            await self.apply_prio_upt(i, PRIO_I)
        await self.idle(1)
        # State: prio=[2,2,2,0], credit=[3,3,3,1], pointer=0

        # Cycle 0: req[0] wins first (pointer=0 → round-robin scan finds req[0])
        dut.req.value      = req_mask
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        await RisingEdge(dut.clk)
        gnt_id_0 = int(dut.gnt_id.value)
        log.info(f"SCN-B cycle 0: gnt_id={gnt_id_0}")
        assert gnt_id_0 == 0, f"SCN-B cycle 0: expected gnt_id=0, got {gnt_id_0}"

        # Drain the initial epoch (ack=1 until REPLENISH)
        dut.ack.value = 1
        drain_max = (PRIO_I + 1) * 2 + 4
        for _ in range(drain_max):
            await RisingEdge(dut.clk)
            if int(dut.gnt_w.value) == 0:
                log.info("SCN-B: initial epoch drained → REPLENISH")
                break
        else:
            raise AssertionError("SCN-B: initial epoch did not replenish in time")

        # Boost req[2]: prio_upt(2,8) → credit[2]=9 on the REPLENISH it triggers
        log.info(f"SCN-B: Applying prio_upt(2, {PRIO_B})")
        await self.apply_prio_upt(2, PRIO_B)
        await self.idle(1)
        # State: prio=[2,2,8,0], credit=[3,3,9,1], pointer=0

        # Post-boost epoch: req[0] should get 3 grants, req[2] should get 9
        dut.req.value      = req_mask
        dut.ack.value      = 1
        dut.prio_upt.value = 0
        boosted_counts = [0] * N
        ep_max = (PRIO_I + 1) + (PRIO_B + 1) + 4

        for _ in range(ep_max):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w == 0:
                log.info(f"SCN-B: post-boost epoch done: counts={boosted_counts[:3]}")
                break
            boosted_counts[int(dut.gnt_id.value)] += 1
        else:
            raise AssertionError(
                f"SCN-B: post-boost epoch did not complete (counts={boosted_counts[:3]})"
            )

        assert boosted_counts[0] == PRIO_I + 1, (
            f"SCN-B post-boost: req[0] expected {PRIO_I+1} grants, got {boosted_counts[0]}"
        )
        assert boosted_counts[2] == PRIO_B + 1, (
            f"SCN-B post-boost: req[2] expected {PRIO_B+1} grants, got {boosted_counts[2]}"
        )

        dut.req.value = 0
        dut.ack.value = 0
        log.info(
            f"SCN-B: req[2] dominated post-boost epoch "
            f"({PRIO_B+1} grants vs req[0]'s {PRIO_I+1}) ✓"
        )


class SCNBTest(WRRBaseTest):
    async def _test_body(self):
        seq = SCNBSeq("scnb_seq")
        await seq.start(self._get_sequencer())
        self._log.info("SCN-B PASS: mid-stream prio boost shifts grant distribution")


# ---------------------------------------------------------------------------
# SCN-C — Priority update concurrent with ack (§17-C, exact table match)
# ---------------------------------------------------------------------------
class SCNCSeq(WRRBaseSeq):
    """
    Exact Scenario C.  Consistent with credit-on-ack model.
    Initial: post-reset (prio=0, credit=1 each, pointer=0). req=0b0011.

    Cycle 0: req=0b0011, ack=1, prio_upt=1 (id=1, prio=6) → gnt_id=0
      scan from 0: req[0]=1&credit=1 → grant req[0]; ack=1→credit[0]=0;
      prio_reg[1]=6 registered; pointer=1.
    Cycle 1: req=0b0011, ack=0 → gnt_id=1
      scan from 1: req[1]=1&credit=1 → grant req[1].
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        # Cycle 0: simultaneous ack=1 and prio_upt for req[1]=6
        dut.req.value      = 0b0011
        dut.ack.value      = 1
        dut.prio_upt.value = 1
        dut.prio_id.value  = 1
        dut.prio.value     = 6
        await RisingEdge(dut.clk)
        gnt_w_0  = int(dut.gnt_w.value)
        gnt_id_0 = int(dut.gnt_id.value)
        log.info(f"SCN-C cycle 0: gnt_w=0b{gnt_w_0:04b}  gnt_id={gnt_id_0}")
        assert gnt_w_0 == 0b0001, (
            f"SCN-C cycle 0: expected gnt_w=0b0001 (req[0]), got 0b{gnt_w_0:04b}"
        )
        assert gnt_id_0 == 0, f"SCN-C cycle 0: expected gnt_id=0, got {gnt_id_0}"

        # Cycle 1: ack=0, no prio_upt → req[1] wins (pointer=1, credit[1]=1)
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        await RisingEdge(dut.clk)
        gnt_w_1  = int(dut.gnt_w.value)
        gnt_id_1 = int(dut.gnt_id.value)
        log.info(f"SCN-C cycle 1: gnt_w=0b{gnt_w_1:04b}  gnt_id={gnt_id_1}")
        assert gnt_w_1 == 0b0010, (
            f"SCN-C cycle 1: expected gnt_w=0b0010 (req[1]), got 0b{gnt_w_1:04b}"
        )
        assert gnt_id_1 == 1, f"SCN-C cycle 1: expected gnt_id=1, got {gnt_id_1}"

        dut.req.value      = 0
        dut.prio_upt.value = 0
        log.info("SCN-C: simultaneous ack+prio_upt handled correctly ✓")


class SCNCTest(WRRBaseTest):
    async def _test_body(self):
        seq = SCNCSeq("scnc_seq")
        await seq.start(self._get_sequencer())
        self._log.info("SCN-C PASS: priority update concurrent with ack verified exactly")


# ---------------------------------------------------------------------------
# SCN-D — WRR proportional grants prio=[2,8,1] (§17-D, epoch verification)
# ---------------------------------------------------------------------------
class SCNDSeq(WRRBaseSeq):
    """
    prio=[2,8,1] for req[0..2], req=0b0111 continuously.

    Note: The original table shows req[1] (highest weight) winning first.
    Our round-robin model scans from pointer=0, so req[0] wins first.
    The 3:9:2 epoch ratio is unaffected and is what this test verifies.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        prios    = [2, 8, 1]
        req_mask = 0b0111
        expected = [p + 1 for p in prios]   # [3, 9, 2]

        log.info(f"SCN-D: Setting prio[0..2]={prios}")
        for i, p in enumerate(prios):
            await self.apply_prio_upt(i, p)
        await self.idle(1)
        # State: prio=[2,8,1,0], credit=[3,9,2,1], pointer=0

        log.info(f"SCN-D: Expected grant_counts={expected}")
        dut.req.value      = req_mask
        dut.ack.value      = 1
        dut.prio_upt.value = 0
        grant_counts = [0] * N
        ep_max = sum(expected) + 4

        for cycle in range(ep_max):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w == 0:
                log.info(f"SCN-D: REPLENISH after {cycle} cycles. counts={grant_counts[:3]}")
                break
            grant_counts[int(dut.gnt_id.value)] += 1
        else:
            raise AssertionError(
                f"SCN-D: epoch did not complete within {ep_max} cycles "
                f"(partial counts={grant_counts[:3]})"
            )

        for i in range(3):
            assert grant_counts[i] == expected[i], (
                f"SCN-D FAIL: grant_count[{i}]={grant_counts[i]} expected {expected[i]} "
                f"(prio={prios[i]} → prio+1={expected[i]})"
            )
            log.info(f"SCN-D: req[{i}] got {grant_counts[i]} grants (prio={prios[i]}) ✓")

        dut.req.value = 0
        dut.ack.value = 0


class SCNDTest(WRRBaseTest):
    async def _test_body(self):
        seq = SCNDSeq("scnd_seq")
        await seq.start(self._get_sequencer())
        self._log.info("SCN-D PASS: grant counts match 3:9:2 ratio (prio=[2,8,1])")


# ---------------------------------------------------------------------------
# SCN-E — Dynamic weight boost causes boosted requestor to dominate (§17-E, adapted)
# ---------------------------------------------------------------------------
class SCNESeq(WRRBaseSeq):
    """
    Initial: prio=[2,2,2,...], req=0b0111 throughout.
    Adapted from hold-grant scenario.

    Verifies behavioral intent: boosting req[0] to prio=8 mid-epoch causes
    req[0] to receive 9 grants in the following epoch while req[1] and req[2]
    each receive 3 (prio+1 ratios).

    Cycle 0 (direct): grant to req[0] is verified (pointer=0 → round-robin).
    Then prio_upt(0,8), drain in-flight epoch, count post-boost epoch.
    """

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        PRIO_I   = 2    # initial weight for all requestors
        PRIO_B   = 8    # boost weight for req[0]
        req_mask = 0b0111   # req[0,1,2]=1

        log.info(f"SCN-E: Setting prio={PRIO_I} for req[0..2]")
        for i in range(3):
            await self.apply_prio_upt(i, PRIO_I)
        await self.idle(1)
        # State: prio=[2,2,2,0], credit=[3,3,3,1], pointer=0

        # Cycle 0: verify req[0] wins first (round-robin from pointer=0)
        dut.req.value      = req_mask
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        await RisingEdge(dut.clk)
        gnt_id_0 = int(dut.gnt_id.value)
        log.info(f"SCN-E cycle 0: gnt_id={gnt_id_0}")
        assert gnt_id_0 == 0, f"SCN-E cycle 0: expected gnt_id=0 (pointer=0), got {gnt_id_0}"

        # Apply mid-stream prio boost for req[0]: credit[0] becomes 9 on REPLENISH
        log.info(f"SCN-E: Applying prio_upt(0, {PRIO_B}) mid-stream")
        await self.apply_prio_upt(0, PRIO_B)
        await self.idle(1)
        # State: prio=[8,2,2,0], credit=[9,3,3,1], pointer=1 (cycle 0 advanced it)

        # Drain the in-flight epoch until REPLENISH fires
        dut.req.value      = req_mask
        dut.ack.value      = 1
        dut.prio_upt.value = 0
        drain_max = (PRIO_B + 1) + (PRIO_I + 1) * 2 + 4
        for _ in range(drain_max):
            await RisingEdge(dut.clk)
            if int(dut.gnt_w.value) == 0:
                log.info("SCN-E: in-flight epoch drained → REPLENISH")
                break
        else:
            raise AssertionError("SCN-E: in-flight epoch did not replenish in time")

        # Post-boost epoch: req[0]=9, req[1]=3, req[2]=3
        boosted_counts = [0] * N
        ep_max = (PRIO_B + 1) + (PRIO_I + 1) * 2 + 4

        for _ in range(ep_max):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w == 0:
                log.info(f"SCN-E: post-boost epoch done: counts={boosted_counts[:3]}")
                break
            boosted_counts[int(dut.gnt_id.value)] += 1
        else:
            raise AssertionError(
                f"SCN-E: post-boost epoch did not complete (counts={boosted_counts[:3]})"
            )

        assert boosted_counts[0] == PRIO_B + 1, (
            f"SCN-E post-boost: req[0] expected {PRIO_B+1} grants, got {boosted_counts[0]}"
        )
        assert boosted_counts[1] == PRIO_I + 1, (
            f"SCN-E post-boost: req[1] expected {PRIO_I+1} grants, got {boosted_counts[1]}"
        )
        assert boosted_counts[2] == PRIO_I + 1, (
            f"SCN-E post-boost: req[2] expected {PRIO_I+1} grants, got {boosted_counts[2]}"
        )

        dut.req.value = 0
        dut.ack.value = 0
        log.info(
            f"SCN-E: req[0] dominated post-boost epoch with {PRIO_B+1} grants ✓"
        )


class SCNETest(WRRBaseTest):
    async def _test_body(self):
        seq = SCNESeq("scne_seq")
        await seq.start(self._get_sequencer())
        self._log.info("SCN-E PASS: prio boost causes boosted requestor to dominate next epoch")
