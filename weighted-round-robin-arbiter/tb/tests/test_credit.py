"""
Credit Manager Tests: CRD-01 through CRD-05.
Spec ref: §6.2 (credit decrement/replenish), §8.2 (REPLENISH state),
          §7.1 step 4 (no grant during replenish), §14.2 (prio+1 replenish value).

Each test owns its stimulus and inline assertions inside a sequence.
apply_prio_upt, apply_req_ack, idle, and drive_cycle from WRRBaseSeq are used
throughout; rst is never touched (base test handles it).

NOTE: apply_prio_upt drives req=0, so the ref model sees found=False on every
prio_upt cycle and fires REPLENISH, pre-loading credit_r to prio+1.  Tests that
need a specific starting credit therefore issue prio_upt writes first, then drain.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# CRD-01 — Credit decremented by 1 on ack=1  (§6.2)
# ---------------------------------------------------------------------------
class CRD01Seq(WRRBaseSeq):
    """Grant to req[0] with ack=1; credit_r[0] must decrement by exactly 1."""

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        # After reset: credit_r=[1]*N, pointer=0.  req[0]=1 → grant goes to [0].
        credit_before = int(dut.credit_r[0].value)
        log.info(f"CRD-01: credit_r[0] before grant = {credit_before}")

        await self.apply_req_ack(1, 1)   # req[0]=1, ack=1

        credit_after = int(dut.credit_r[0].value)
        log.info(f"CRD-01: credit_r[0] after ack'd grant = {credit_after}")
        assert credit_after == credit_before - 1, (
            f"CRD-01 FAIL: credit_r[0]={credit_after} "
            f"expected {credit_before - 1} (not decremented on ack=1)"
        )


class CRD01Test(WRRBaseTest):
    async def _test_body(self):
        seq = CRD01Seq("crd01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("CRD-01 PASS: credit decremented by 1 on ack=1")


# ---------------------------------------------------------------------------
# CRD-02 — Credit not decremented when ack=0  (§6.2)
# ---------------------------------------------------------------------------
class CRD02Seq(WRRBaseSeq):
    """Grant to req[0] with ack=0; credit_r[0] must be unchanged."""

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        credit_before = int(dut.credit_r[0].value)
        log.info(f"CRD-02: credit_r[0] before grant = {credit_before}")

        await self.apply_req_ack(1, 0)   # req[0]=1, ack=0

        credit_after = int(dut.credit_r[0].value)
        log.info(f"CRD-02: credit_r[0] after unack'd grant = {credit_after}")
        assert credit_after == credit_before, (
            f"CRD-02 FAIL: credit_r[0]={credit_after} "
            f"expected {credit_before} (credit decremented despite ack=0)"
        )


class CRD02Test(WRRBaseTest):
    async def _test_body(self):
        seq = CRD02Seq("crd02_seq")
        await seq.start(self._get_sequencer())
        self._log.info("CRD-02 PASS: credit unchanged when ack=0")


# ---------------------------------------------------------------------------
# CRD-03 — Credits replenished when no eligible requestor exists  (§6.2, §8.2)
# ---------------------------------------------------------------------------
class CRD03Seq(WRRBaseSeq):
    """
    Set prio=4 for all N requestors, drain every credit to 0, then trigger
    REPLENISH.  After the replenish cycle, credit_r[i] must equal prio_reg[i]+1
    for every i where prio_reg[i] > 0.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 4
        req_all = (1 << N) - 1

        # Set prio=4 for all.  Each apply_prio_upt cycle has req=0 → ref model
        # sees found=False → REPLENISH; credits are pre-loaded to prio+1 as a
        # side-effect.  By the last cycle credits = [PRIO+1]*N = [5]*N.
        log.info(f"CRD-03: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)

        credits = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"CRD-03: Pre-drain credit_r={credits}")

        # Drain all credits to 0 via repeated grants+acks
        max_drain = N * (PRIO + 2)
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(N)):
                break
            await self.apply_req_ack(req_all, 1)
        else:
            raise AssertionError("CRD-03: credits did not drain to 0")

        log.info("CRD-03: All credits drained to 0 — triggering REPLENISH")

        # Trigger REPLENISH: req≠0, all credits=0 → no eligible requestor
        await self.apply_req_ack(req_all, 0)

        # apply_req_ack returns at edge+2ns; registered credits are now replenished
        prio_snap    = [int(dut.prio_reg[i].value) for i in range(N)]
        credits_post = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"CRD-03: Post-replenish credit_r={credits_post} prio_reg={prio_snap}")

        for i in range(N):
            p = prio_snap[i]
            if p > 0:
                expected = p + 1
                assert credits_post[i] == expected, (
                    f"CRD-03 FAIL: credit_r[{i}]={credits_post[i]} "
                    f"expected {expected} (prio_reg[{i}]={p} → prio+1)"
                )


class CRD03Test(WRRBaseTest):
    async def _test_body(self):
        seq = CRD03Seq("crd03_seq")
        await seq.start(self._get_sequencer())
        self._log.info("CRD-03 PASS: credits replenished to prio+1 for all requestors")


# ---------------------------------------------------------------------------
# CRD-04 — Replenish value is exactly prio+1  (§14.2)
# ---------------------------------------------------------------------------
class CRD04Seq(WRRBaseSeq):
    """
    Set distinct prio values (1, 4, 8, 15), drain to 0, trigger REPLENISH.
    Each credit_r[i] must equal its prio_reg[i]+1 exactly.
    """

    async def body(self):
        dut        = ConfigDB().get(None, "", "dut")
        N          = len(dut.req)
        log        = logging.getLogger(type(self).__name__)
        num        = min(N, 4)
        prios      = [1, 4, 8, 15][:num]
        req_mask   = (1 << num) - 1

        log.info(f"CRD-04: Setting prio_reg[0..{num-1}] = {prios}")
        for i, p in enumerate(prios):
            await self.apply_prio_upt(i, p)
            # After this cycle credits[i] = p+1 (replenish during req=0 prio_upt)

        credits = [int(dut.credit_r[i].value) for i in range(num)]
        log.info(f"CRD-04: Pre-drain credit_r[0..{num-1}]={credits}")

        # Drain credits for the num requestors to 0
        max_drain = sum(prios) + num * 2 + 10
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(num)):
                break
            await self.apply_req_ack(req_mask, 1)
        else:
            raise AssertionError("CRD-04: credits did not drain to 0")

        log.info("CRD-04: Credits drained — triggering REPLENISH")
        await self.apply_req_ack(req_mask, 0)

        # Verify each credit_r[i] == prios[i] + 1
        for i, p in enumerate(prios):
            expected = p + 1
            actual   = int(dut.credit_r[i].value)
            assert actual == expected, (
                f"CRD-04 FAIL: credit_r[{i}]={actual} expected {expected} "
                f"(prio_reg[{i}]={p} → prio+1={expected})"
            )
            log.info(f"CRD-04: credit_r[{i}]=={actual} (prio={p} → {expected}) ✓")


class CRD04Test(WRRBaseTest):
    async def _test_body(self):
        seq = CRD04Seq("crd04_seq")
        await seq.start(self._get_sequencer())
        self._log.info("CRD-04 PASS: replenish value == prio+1 for all tested prio values")


# ---------------------------------------------------------------------------
# CRD-05 — No grant issued during the replenish cycle  (§7.1 step 4)
# ---------------------------------------------------------------------------
class CRD05Seq(WRRBaseSeq):
    """
    Drain all credits to 0, then trigger REPLENISH while req lines remain
    asserted.  gnt_w must be 0 on the replenish cycle.

    The replenish trigger edge is driven directly (not through the sequencer)
    so gnt_w can be read AT the rising edge before the registered credit update
    — which is what the DUT produces combinationally during REPLENISH state.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 4
        req_all = (1 << N) - 1

        log.info(f"CRD-05: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        # Credits are now [PRIO+1]*N from the replenish during prio_upt cycles

        log.info("CRD-05: Draining all credits to 0")
        max_drain = N * (PRIO + 2)
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(N)):
                break
            await self.apply_req_ack(req_all, 1)
        else:
            raise AssertionError("CRD-05: credits did not drain to 0")

        log.info("CRD-05: Triggering REPLENISH — checking gnt_w=0 at the replenish edge")

        # Drive the replenish trigger cycle directly so we can sample gnt_w
        # combinationally AT the rising edge (before the credit update commits).
        # We're currently at some_edge+2ns from the drain loop's last item;
        # the driver is idle, so direct drives here are safe.
        dut.req.value = req_all
        dut.ack.value = 0
        await RisingEdge(dut.clk)        # REPLENISH state: gnt_w=0 combinationally
        gnt_w  = int(dut.gnt_w.value)
        await Timer(1, unit="ns")        # outputs stable
        gnt_id = int(dut.gnt_id.value)

        assert gnt_w == 0, (
            f"CRD-05 FAIL: gnt_w=0x{gnt_w:X} expected 0x0 during REPLENISH cycle"
        )
        assert gnt_id == 0, (
            f"CRD-05 FAIL: gnt_id={gnt_id} expected 0 during REPLENISH cycle"
        )
        log.info(
            f"CRD-05 PASS: gnt_w=0x{gnt_w:X} gnt_id={gnt_id} "
            "on REPLENISH cycle — no grant issued ✓"
        )

        # De-assert req/ack; leave signals clean for drain cycles
        dut.req.value = 0
        dut.ack.value = 0


class CRD05Test(WRRBaseTest):
    async def _test_body(self):
        seq = CRD05Seq("crd05_seq")
        await seq.start(self._get_sequencer())
        self._log.info("CRD-05 PASS: gnt_w=0 confirmed during REPLENISH cycle")
