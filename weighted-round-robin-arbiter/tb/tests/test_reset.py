"""
Reset tests: RST-01 through RST-05.
Spec ref: §10.2 (synchronous reset), §10.3 (reset/startup sequence).

Each test defines a sequence that owns stimulus and inline assertions via the
existing sequence helpers (apply_prio_upt, apply_req_ack, idle, drive_cycle).
rst is driven directly inside the sequence body — it is not part of WRRSeqItem
or WRRDriver — using ConfigDB().get(None, "", "dut").

WRRBaseTest.run_phase applies a 2-cycle reset before calling _test_body, so
the DUT arrives in _test_body already post-reset.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# RST-01 — Priority registers cleared to 0 on rst=1  (§10.3)
# ---------------------------------------------------------------------------
class RST01Seq(WRRBaseSeq):
    """Load non-zero priorities, assert rst=1; every prio_reg must read 0."""

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        log.info(f"RST-01: Writing non-zero priorities to all {N} entries")
        for i in range(N):
            prio_val = (i % 15) + 1
            log.info(f"RST-01:   prio_id={i} prio={prio_val}")
            await self.apply_prio_upt(i, prio_val)

        # idle de-asserts prio_upt and gives one settled cycle to read back
        await self.idle(1)

        pre_reset = [int(dut.prio_reg[i].value) for i in range(N)]
        log.info(f"RST-01: Pre-reset snapshot — prio_reg={pre_reset}")
        assert any(v != 0 for v in pre_reset), \
            "Pre-condition failed: all prio_reg already 0 before RST-01 reset"

        log.info("RST-01: Asserting rst=1 (req=0 ack=0 prio_upt=0)")
        dut.rst.value = 1
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")

        for i in range(N):
            val = int(dut.prio_reg[i].value)
            assert val == 0, \
                f"RST-01 FAIL: prio_reg[{i}]={val} expected 0 on rst=1 cycle"
        log.info(f"RST-01 PASS: all {N} prio_reg entries == 0 on rst=1")

        log.info("RST-01: De-asserting rst=0")
        dut.rst.value = 0
        await RisingEdge(dut.clk)


class RST01Test(WRRBaseTest):
    async def _test_body(self):
        seq = RST01Seq("rst01_seq")
        await seq.start(self._get_sequencer())
        self._get_scoreboard().reset()


# ---------------------------------------------------------------------------
# RST-02 — Credit registers initialized to 1 on rst=1  (§10.3)
# ---------------------------------------------------------------------------
class RST02Seq(WRRBaseSeq):
    """Drain credits below 1 via ack'd grants, assert rst=1; credit_r must equal 1."""

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        log.info(f"RST-02: Setting prio=7 for all {N} requestors")
        for i in range(N):
            log.info(f"RST-02:   prio_id={i} prio=7")
            await self.apply_prio_upt(i, 7)

        # One idle cycle triggers REPLENISH — credits fill to prio+1=8
        log.info("RST-02: Waiting 1 cycle for REPLENISH — credit_r fills to 8")
        await self.idle(1)

        req_all = (1 << N) - 1
        log.info(f"RST-02: Draining credits — req=0x{req_all:X} ack=1 for 10 cycles")
        for cycle in range(10):
            await self.apply_req_ack(req_all, 1)
            credits = [int(dut.credit_r[i].value) for i in range(N)]
            log.info(f"RST-02:   cycle {cycle + 1}: credit_r={credits}")

        # De-assert req/ack before reset
        await self.idle(1)

        log.info("RST-02: Asserting rst=1 (req=0 ack=0)")
        dut.rst.value = 1
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")

        for i in range(N):
            val = int(dut.credit_r[i].value)
            assert val == 1, \
                f"RST-02 FAIL: credit_r[{i}]={val} expected 1 on rst=1 cycle"
        log.info(f"RST-02 PASS: all {N} credit_r entries == 1 on rst=1")

        log.info("RST-02: De-asserting rst=0")
        dut.rst.value = 0
        await RisingEdge(dut.clk)


class RST02Test(WRRBaseTest):
    async def _test_body(self):
        seq = RST02Seq("rst02_seq")
        await seq.start(self._get_sequencer())
        self._get_scoreboard().reset()


# ---------------------------------------------------------------------------
# RST-03 — Pointer reset to 0 on rst=1  (§10.3)
# ---------------------------------------------------------------------------
class RST03Seq(WRRBaseSeq):
    """Advance pointer via arbitration, assert rst=1; pointer_r must equal 0."""

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        req_all = (1 << N) - 1
        log.info(f"RST-03: Advancing pointer — req=0x{req_all:X} ack=1 for 3 cycles")
        for cycle in range(3):
            await self.apply_req_ack(req_all, 1)
            log.info(
                f"RST-03:   cycle {cycle + 1}: "
                f"pointer_r={int(dut.pointer_r.value)} "
                f"gnt_id={int(dut.gnt_id.value)} "
                f"gnt_w=0x{int(dut.gnt_w.value):X}"
            )

        # De-assert req/ack; read settled pointer
        await self.idle(1)
        ptr_before = int(dut.pointer_r.value)
        log.info(f"RST-03: pointer_r before reset = {ptr_before}")
        assert ptr_before != 0, \
            "Pre-condition failed: pointer_r is still 0 before RST-03 reset"

        log.info("RST-03: Asserting rst=1 (req=0 ack=0)")
        dut.rst.value = 1
        await RisingEdge(dut.clk)
        await Timer(1, unit="ns")

        ptr_after = int(dut.pointer_r.value)
        assert ptr_after == 0, \
            f"RST-03 FAIL: pointer_r={ptr_after} expected 0 (was {ptr_before} before reset)"
        log.info(
            f"RST-03 PASS: pointer_r == 0 on rst=1 (was {ptr_before} before reset)"
        )

        log.info("RST-03: De-asserting rst=0")
        dut.rst.value = 0
        await RisingEdge(dut.clk)


class RST03Test(WRRBaseTest):
    async def _test_body(self):
        seq = RST03Seq("rst03_seq")
        await seq.start(self._get_sequencer())
        self._get_scoreboard().reset()


# ---------------------------------------------------------------------------
# RST-04 — Reset is synchronous, not asynchronous  (§10.2)
# ---------------------------------------------------------------------------
class RST04Seq(WRRBaseSeq):
    """
    Assert rst=1 combinationally mid-cycle; state must be unchanged until the
    next rising edge (synchronous reset confirmed).
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        log.info(f"RST-04: Building non-trivial state — writing priorities to all {N} entries")
        for i in range(N):
            prio_val = (i % 15) + 1
            log.info(f"RST-04:   prio_id={i} prio={prio_val}")
            await self.apply_prio_upt(i, prio_val)

        req_all = (1 << N) - 1
        log.info(f"RST-04: Advancing credits/pointer — req=0x{req_all:X} ack=1 for 2 cycles")
        await self.apply_req_ack(req_all, 1, cycles=2)

        # idle de-asserts req/ack; we're at edge+2ns on return
        await self.idle(1)

        snap_prio   = [int(dut.prio_reg[i].value)  for i in range(N)]
        snap_credit = [int(dut.credit_r[i].value)   for i in range(N)]
        snap_ptr    = int(dut.pointer_r.value)
        log.info(
            f"RST-04: Pre-rst snapshot — "
            f"prio_reg={snap_prio} credit_r={snap_credit} pointer_r={snap_ptr}"
        )

        # Assert rst=1 mid-cycle: we are at edge+2ns; next edge is +10ns away,
        # so Timer(1ns) keeps us well inside the same half-cycle.
        await Timer(1, unit="ns")
        log.info("RST-04: Asserting rst=1 combinationally mid-cycle (before next rising edge)")
        dut.rst.value = 1

        await Timer(1, unit="ns")
        mid_prio   = [int(dut.prio_reg[i].value)  for i in range(N)]
        mid_credit = [int(dut.credit_r[i].value)   for i in range(N)]
        mid_ptr    = int(dut.pointer_r.value)
        log.info(
            f"RST-04: Mid-cycle sample (rst=1, before clk edge) — "
            f"prio_reg={mid_prio} credit_r={mid_credit} pointer_r={mid_ptr}"
        )

        assert mid_prio == snap_prio, \
            f"RST-04 FAIL: prio_reg changed mid-cycle (async): " \
            f"before={snap_prio} mid={mid_prio}"
        assert mid_credit == snap_credit, \
            f"RST-04 FAIL: credit_r changed mid-cycle (async): " \
            f"before={snap_credit} mid={mid_credit}"
        assert mid_ptr == snap_ptr, \
            f"RST-04 FAIL: pointer_r changed mid-cycle (async): " \
            f"before={snap_ptr} mid={mid_ptr}"
        log.info(
            "RST-04 PASS: state unchanged between rising edges "
            "after combinational rst assertion (synchronous reset confirmed)"
        )

        log.info("RST-04: Waiting for rising edge to apply reset, then de-asserting rst=0")
        await RisingEdge(dut.clk)
        dut.rst.value = 0
        await RisingEdge(dut.clk)


class RST04Test(WRRBaseTest):
    async def _test_body(self):
        seq = RST04Seq("rst04_seq")
        await seq.start(self._get_sequencer())
        self._get_scoreboard().reset()


# ---------------------------------------------------------------------------
# RST-05 — Ready for arbitration one cycle after reset release  (§10.3)
# ---------------------------------------------------------------------------
class RST05Seq(WRRBaseSeq):
    """
    De-assert rst=0 and simultaneously drive req[0]=1 on the same cycle.
    gnt_w must be non-zero and gnt_id must equal 0, confirming the DUT is
    immediately ready to arbitrate.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        log = logging.getLogger(type(self).__name__)

        # Re-apply reset for 2 cycles; idle() drives req/ack/prio_upt=0
        # through the sequencer while rst=1 is held directly.
        log.info("RST-05: Re-applying reset — rst=1 for 2 cycles (req=0 ack=0)")
        dut.rst.value = 1
        await self.idle(2)

        # Simultaneously de-assert rst=0 and request req[0]=1 on the same edge.
        # Setting rst=0 combinationally here and then immediately starting
        # apply_req_ack means the driver drives req=1 before the next rising
        # edge, so the DUT samples rst=0 and req[0]=1 on that same edge (§10.3).
        log.info(
            "RST-05: Simultaneously de-asserting rst=0 and driving req[0]=1 "
            "(§10.3 Cycle 1 — DUT must be ready to arbitrate immediately)"
        )
        dut.rst.value = 0
        await self.apply_req_ack(1, 0)

        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)
        log.info(f"RST-05: Post-reset-release outputs — gnt_w=0x{gnt_w:X} gnt_id={gnt_id}")

        assert gnt_w != 0, \
            "RST-05 FAIL: gnt_w == 0 on the cycle after reset de-asserts " \
            "with req[0]=1 (DUT not ready for arbitration)"
        assert gnt_id == 0, \
            f"RST-05 FAIL: gnt_id={gnt_id} expected 0 (only req[0] is asserted)"
        assert (gnt_w >> 0) & 1, \
            f"RST-05 FAIL: gnt_w=0x{gnt_w:X} does not assert bit 0"
        log.info(
            f"RST-05 PASS: gnt_w=0x{gnt_w:X} gnt_id={gnt_id} "
            "on cycle immediately after rst de-asserts (§10.3 Cycle 1)"
        )

        # De-assert req
        await self.idle(1)


class RST05Test(WRRBaseTest):
    async def _test_body(self):
        seq = RST05Seq("rst05_seq")
        await seq.start(self._get_sequencer())
        # scoreboard.reset() is intentionally omitted: the base _reset() already
        # aligned the ref model, and the monitor's rst=1 guard keeps it in sync
        # during the re-applied reset.  Calling reset() here would zero
        # pointer_r AFTER the scoreboard has already correctly stepped it to 1
        # from the apply_req_ack grant cycle.
