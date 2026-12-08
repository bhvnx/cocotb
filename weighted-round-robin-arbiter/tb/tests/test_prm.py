"""
Parameterization Tests: PRM-01 through PRM-04.
Spec refs: §15 (parameter table), §12.4 (N scalability), §7.2 (ID_BITS).

All four tests derive N from len(dut.req) and adapt automatically:
  PRM-01 is designed for N=4  (default)
  PRM-02 is designed for N=64 (run as: make N=64 TESTNAME=PRM02Test)
  PRM-03 is designed for N=32 or N=64 (run with: make N=32 or make N=64)
  PRM-04 is designed for CREDIT_W=8, any N (default N=4)

ID_BITS = ceil(log2(N)) is computed at run-time from N.
"""

import math
import logging

from cocotb.triggers import RisingEdge, Timer

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq
from pyuvm import ConfigDB


# ---------------------------------------------------------------------------
# PRM-01 — Minimum N=4 operation: round-robin, pointer wrap, gnt_id width  (§15, §12.4)
# ---------------------------------------------------------------------------
class PRM01Seq(WRRBaseSeq):
    """
    Run all N requestors with equal priority through one full epoch.
    Verifies:
      1. All N requestors receive at least one grant (no starvation).
      2. pointer_r visits every value 0..N-1 (wraps correctly, stays < N).
      3. len(dut.gnt_id) == ceil(log2(N)) — gnt_id is ID_BITS wide.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 2
        req_all = (1 << N) - 1
        ID_BITS = math.ceil(math.log2(N))

        # gnt_id width must equal ceil(log2(N)) at elaboration time
        assert len(dut.gnt_id) == ID_BITS, (
            f"PRM-01: gnt_id width={len(dut.gnt_id)} expected {ID_BITS} "
            f"(ceil(log2({N}))=ceil(log2(N)))"
        )
        log.info(f"PRM-01: N={N}  ID_BITS={ID_BITS}  gnt_id width={len(dut.gnt_id)} ✓")

        # Set equal priorities — credits preloaded to PRIO+1 as side-effect
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)

        expected   = PRIO + 1          # grants per requestor per epoch
        ep_total   = expected * N      # total grants in one epoch
        grant_count = [0] * N
        ptrs_seen   = set()
        prev_ptr    = None
        wrap_seen   = False

        log.info(f"PRM-01: Running one epoch ({ep_total} grants expected)")
        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        for cycle in range(ep_total + 4):
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)

            if gnt_w == 0:
                log.info(f"PRM-01: REPLENISH after {cycle} cycles. counts={grant_count}")
                break

            grant_count[gnt_id] += 1

            # Read pointer after registered signals settle
            await Timer(1, unit="ns")
            ptr = int(dut.pointer_r.value)

            assert 0 <= ptr < N, (
                f"PRM-01: pointer_r={ptr} out of range [0, {N-1}] at cycle {cycle}"
            )

            ptrs_seen.add(ptr)
            if prev_ptr is not None and prev_ptr == N - 1 and ptr == 0:
                wrap_seen = True
                log.info(f"PRM-01: pointer wrap {N-1} → 0 observed at cycle {cycle}")
            prev_ptr = ptr
        else:
            raise AssertionError(
                f"PRM-01: epoch did not complete within {ep_total+4} cycles"
            )

        # All N requestors received grants
        for i in range(N):
            assert grant_count[i] == expected, (
                f"PRM-01 FAIL: req[{i}] got {grant_count[i]} grants, expected {expected}"
            )
        log.info(f"PRM-01: All {N} requestors received {expected} grants ✓")

        # Pointer visited every value 0..N-1
        assert ptrs_seen == set(range(N)), (
            f"PRM-01 FAIL: pointer never visited positions {set(range(N)) - ptrs_seen}"
        )
        log.info(f"PRM-01: pointer_r visited all values 0..{N-1} ✓")

        # Pointer wrap (N-1 → 0) must have been observed
        assert wrap_seen, (
            f"PRM-01 FAIL: pointer never wrapped from {N-1} to 0 during the epoch"
        )
        log.info(f"PRM-01: pointer wrap {N-1} → 0 confirmed ✓")

        dut.req.value = 0
        dut.ack.value = 0


class PRM01Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRM01Seq("prm01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("PRM-01 PASS: N=4 round-robin, pointer wrap, and gnt_id width verified")


# ---------------------------------------------------------------------------
# PRM-02 — Large N (N=64) scalability: starvation, pointer range, gnt_id width  (§12.4, §15)
# ---------------------------------------------------------------------------
class PRM02Seq(WRRBaseSeq):
    """
    Set prio=1 for all N requestors; run req_all with ack=1 for 1000 cycles.
    Designed for N=64 (run as: make N=64 TESTNAME=PRM02Test).

    Verifies:
      1. No starvation — every requestor receives at least one grant.
      2. pointer_r stays within [0, N-1] throughout.
      3. len(dut.gnt_id) == ceil(log2(N)) — 6 bits for N=64.
      4. Grant counts are balanced — min:max ratio ≥ 0.5 (equal-priority case).
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 1
        req_all = (1 << N) - 1
        ID_BITS = math.ceil(math.log2(N))
        CYCLES  = 1000

        # Verify gnt_id signal width matches spec
        assert len(dut.gnt_id) == ID_BITS, (
            f"PRM-02: gnt_id width={len(dut.gnt_id)} expected {ID_BITS} "
            f"(ceil(log2({N})))"
        )
        log.info(f"PRM-02: N={N}  ID_BITS={ID_BITS}  gnt_id width={len(dut.gnt_id)} ✓")

        # Set prio=1 for all N requestors
        log.info(f"PRM-02: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)

        log.info(f"PRM-02: Running {CYCLES} cycles with req_all and ack=1")
        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0
        grant_count = [0] * N

        for cycle in range(CYCLES):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)

            if gnt_w != 0:
                gnt_id = int(dut.gnt_id.value)
                assert 0 <= gnt_id < N, (
                    f"PRM-02: gnt_id={gnt_id} out of range [0, {N-1}] at cycle {cycle}"
                )
                grant_count[gnt_id] += 1

            # Verify pointer stays within bounds (every cycle, using registered read)
            await Timer(1, unit="ns")
            ptr = int(dut.pointer_r.value)
            assert 0 <= ptr < N, (
                f"PRM-02: pointer_r={ptr} out of range [0, {N-1}] at cycle {cycle}"
            )

        dut.req.value = 0
        dut.ack.value = 0

        # Zero starvation: every requestor must have received at least one grant
        starved = [i for i in range(N) if grant_count[i] == 0]
        assert not starved, (
            f"PRM-02 FAIL: requestors {starved} received 0 grants in {CYCLES} cycles"
        )
        log.info(f"PRM-02: All {N} requestors received grants ✓")

        # Balanced grants: equal priorities → grant counts should be nearly equal.
        # Allow min:max ratio ≥ 0.5 to handle epoch boundary effects.
        min_g = min(grant_count)
        max_g = max(grant_count)
        assert max_g > 0 and min_g >= max_g // 2, (
            f"PRM-02 FAIL: grant imbalance — min={min_g} max={max_g} "
            f"(ratio {min_g/max_g:.2f} < 0.5; expected near-equal with equal prio)"
        )
        log.info(
            f"PRM-02: Grant counts balanced — min={min_g} max={max_g} "
            f"ratio={min_g/max_g:.2f} ✓"
        )


class PRM02Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRM02Seq("prm02_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "PRM-02 PASS: no starvation, pointer in range, gnt_id width, "
            "balanced grants over 1000 cycles"
        )


# ---------------------------------------------------------------------------
# PRM-03 — gnt_id width = ceil(log2(N)) and encodes highest index  (§15, §7.2)
# ---------------------------------------------------------------------------
class PRM03Seq(WRRBaseSeq):
    """
    Two properties for any N:
      1. len(dut.gnt_id) == ceil(log2(N))  — signal is exactly ID_BITS wide.
      2. gnt_id correctly encodes the highest requestor index (N-1) without
         truncation — the MSB and all bits are present in the output.

    After reset (credit=1 each, pointer=0): asserting req[N-1]=1 only causes
    the round-robin scan from pointer=0 to skip 0..N-2 and grant to req[N-1].
    gnt_id must equal N-1 exactly (not N-1 truncated to fewer bits).
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        ID_BITS = math.ceil(math.log2(N))

        # 1. gnt_id signal width check
        actual_width = len(dut.gnt_id)
        assert actual_width == ID_BITS, (
            f"PRM-03 FAIL: gnt_id width={actual_width} expected {ID_BITS} "
            f"(ceil(log2({N})))"
        )
        log.info(
            f"PRM-03: N={N}  ID_BITS={ID_BITS}  "
            f"gnt_id width={actual_width} ✓"
        )

        # 2. Grant to requestor N-1 and verify gnt_id encodes it without truncation
        # After reset: credit=[1,...,1], pointer=0.
        # req = only req[N-1]=1 → scan skips 0..N-2, grants to N-1.
        req_hi = 1 << (N - 1)

        dut.req.value      = req_hi
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        await RisingEdge(dut.clk)
        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)
        log.info(
            f"PRM-03: req=0x{req_hi:X} → gnt_w=0x{gnt_w:X}  gnt_id={gnt_id}  "
            f"(expected gnt_id={N-1})"
        )

        assert gnt_w == req_hi, (
            f"PRM-03 FAIL: gnt_w=0x{gnt_w:X} expected 0x{req_hi:X} "
            f"(grant should go to req[{N-1}])"
        )
        assert gnt_id == N - 1, (
            f"PRM-03 FAIL: gnt_id={gnt_id} expected {N-1} — "
            f"highest-index requestor not correctly encoded in {ID_BITS} bits"
        )
        log.info(
            f"PRM-03: gnt_id={gnt_id} encodes req[{N-1}] in {ID_BITS} bits "
            f"without truncation ✓"
        )

        dut.req.value = 0


class PRM03Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRM03Seq("prm03_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "PRM-03 PASS: gnt_id width == ID_BITS and highest index encoded without truncation"
        )


# ---------------------------------------------------------------------------
# PRM-04 — CREDIT_W=8 sustains prio=15 (credit=16) without overflow  (§15, §7.2)
# ---------------------------------------------------------------------------
class PRM04Seq(WRRBaseSeq):
    """
    Set prio=15 for req[0] via prio_upt (auto-preloads credit=16).
    Exhaust credit[0] to 0 by driving req[0] with ack=1 for 16 cycles.
    Trigger REPLENISH by asserting req[0] after credit hits 0.
    Verify credit_r[0] == 16 after replenish — no overflow/wrap.

    With CREDIT_W=8: max representable value = 255.
    prio=15 → credit=16; 16 < 256 → no overflow is possible.
    If CREDIT_W were too narrow, credit would wrap to 0 instead of 16.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 15
        CREDIT  = PRIO + 1   # 16

        # Set prio=15 for req[0] — REPLENISH fires immediately (req=0 → found=False)
        # and preloads credit[0] = prio+1 = 16
        log.info(f"PRM-04: Setting prio[0]={PRIO} → expect credit={CREDIT}")
        await self.apply_prio_upt(0, PRIO)
        await self.idle(1)

        # Confirm initial credit after preload
        await Timer(1, unit="ns")
        credit_init = int(dut.credit_r[0].value)
        assert credit_init == CREDIT, (
            f"PRM-04: Initial credit[0]={credit_init} expected {CREDIT} "
            f"after prio_upt(0, {PRIO}) preload"
        )
        log.info(f"PRM-04: Initial credit[0]={credit_init} ✓")

        # Exhaust credit[0]: 16 cycles of req[0]=1, ack=1
        log.info(f"PRM-04: Exhausting credit[0] ({CREDIT} grant+ack cycles)")
        for drain_cycle in range(CREDIT + 2):
            curr_credit = int(dut.credit_r[0].value)
            if curr_credit == 0:
                log.info(f"PRM-04: credit[0]=0 after {drain_cycle} drain cycles")
                break
            await self.apply_req_ack(1, 1)   # req[0]=1, ack=1
        else:
            raise AssertionError(
                f"PRM-04: credit[0] did not drain to 0 within {CREDIT+2} cycles"
            )

        # Trigger REPLENISH: req[0]=1 with credit=0 → no eligible → REPLENISH fires
        dut.req.value      = 1
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        await RisingEdge(dut.clk)
        gnt_w = int(dut.gnt_w.value)
        assert gnt_w == 0, (
            f"PRM-04: Expected REPLENISH (gnt_w=0) with credit=0 and req[0]=1, "
            f"got gnt_w=0x{gnt_w:X}"
        )

        # Read replenished credit (registered, settle at +1 ns)
        await Timer(1, unit="ns")
        credit_after = int(dut.credit_r[0].value)
        log.info(f"PRM-04: Post-replenish credit[0]={credit_after} (expected {CREDIT})")

        assert credit_after == CREDIT, (
            f"PRM-04 FAIL: credit_r[0]={credit_after} expected {CREDIT} "
            f"after replenish with prio={PRIO} — "
            f"{'overflow: wrapped to 0' if credit_after == 0 else 'incorrect value'}"
        )
        assert credit_after < (1 << 8), (
            f"PRM-04 FAIL: credit_r[0]={credit_after} overflowed CREDIT_W=8 "
            f"(max representable = 255)"
        )

        dut.req.value = 0
        log.info(
            f"PRM-04: credit={CREDIT} (prio={PRIO}+1) fits in CREDIT_W=8 "
            f"without overflow ✓"
        )


class PRM04Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRM04Seq("prm04_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "PRM-04 PASS: CREDIT_W=8 holds prio=15 → credit=16 without overflow"
        )
