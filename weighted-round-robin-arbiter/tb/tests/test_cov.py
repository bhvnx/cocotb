"""
Coverage-targeted randomized tests: COV-01 through COV-04.

Each test targets a specific cluster of missing functional coverage bins.

COV-01: CG_GRANT_ID :: gnt_id_1, gnt_id_2, gnt_id_3
        CG_REQ_PATTERN :: multi_request__1_lt_pc_lt_N, all_requests__req_all_ones
        CG_ACK_GRANT :: grant_AND_ack_0

COV-02: CG_PRIO_UPDATE :: prio_upt_concurrent_ack, prio_zero, prio_one, prio_14
        CG_PRIO_ID :: prio_id_1, prio_id_2, prio_id_3
        CG_PRIO_VALUE :: prio_val_0, prio_val_1, prio_val_14

COV-03: CG_PTR_POSN :: ptr_2, ptr_3
        CG_PTR_WRAP :: ptr_wrapped_N_minus1_to_0
        CG_CODE :: ptr_at_N_minus1__wrap_case

COV-04: CG_LATENCY :: two_cycle_grant__after_replenish
        CG_WRR :: low_weight_granted__prio_lt_4

Timing notes:
  - gnt_w, gnt_id are COMBINATIONAL — readable AT RisingEdge, before Timer.
  - credit_r, pointer_r are REGISTERED — read after Timer(1 ns) post-edge.
  - apply_prio_upt uses req=0 → REPLENISH fires each call, pre-loading credit_r[i].
  - After sequencer setup cycles, switch to direct DUT drive for precise timing.
"""

import random
import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# COV-01: grant IDs, request cardinality, grant_AND_ack_0
# ---------------------------------------------------------------------------

class COV01Seq(WRRBaseSeq):
    """
    Set prio=2 for all N requestors (credit=3 each).  Three deterministic
    warm-up cycles guarantee the hard bins; 200 randomised cycles (seed=0xC001)
    with varying req cardinality and ack provide statistical coverage.

    Warm-up:
      (a) req=req_all, ack=1       → all_requests cardinality (gnt_id_0)
      (b) req=0b0110, ack=1        → multi_request (1 < popcount < N)
      (c) req=1<<i, ack=0 for i in 0..N-1 → grant_AND_ack_0, gnt_id_1..N-1
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        rng     = random.Random(0xC0_01)
        req_all = (1 << N) - 1
        CYCLES  = 200

        for i in range(N):
            await self.apply_prio_upt(i, 2)
        await self.idle(1)
        # State: credit=[3]*N, pointer=0

        dut.prio_upt.value = 0
        gnt_ids_seen    = set()
        multi_req_seen  = False
        all_ones_seen   = False
        grant_ack0_seen = False

        # (a) all-ones request
        dut.req.value = req_all
        dut.ack.value = 1
        await RisingEdge(dut.clk)
        gnt_w = int(dut.gnt_w.value)
        if gnt_w:
            gnt_ids_seen.add(int(dut.gnt_id.value))
        all_ones_seen = True

        # (b) multi-request (bits 1 and 2 set; popcount=2 for N≥3)
        multi_req = (1 << 1) | (1 << 2)
        dut.req.value = multi_req
        dut.ack.value = 1
        await RisingEdge(dut.clk)
        gnt_w = int(dut.gnt_w.value)
        if gnt_w:
            gnt_ids_seen.add(int(dut.gnt_id.value))
        if 1 < bin(multi_req).count('1') < N:
            multi_req_seen = True

        # (c) single-bit reqs with ack=0 → grant_AND_ack_0 and all gnt_ids
        for i in range(N):
            dut.req.value = 1 << i
            dut.ack.value = 0
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w:
                gnt_ids_seen.add(int(dut.gnt_id.value))
                grant_ack0_seen = True

        # Randomised run: varies req cardinality and ack
        for _ in range(CYCLES):
            choice = rng.random()
            if choice < 0.20:
                req = req_all
                all_ones_seen = True
            elif choice < 0.50:
                n_bits = rng.randint(2, max(2, N - 1))
                bits = rng.sample(range(N), min(n_bits, N))
                req = sum(1 << b for b in bits) or 1
                if 1 < bin(req).count('1') < N:
                    multi_req_seen = True
            else:
                req = 1 << rng.randint(0, N - 1)

            ack = rng.randint(0, 1)
            dut.req.value = req
            dut.ack.value = ack
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w:
                gnt_ids_seen.add(int(dut.gnt_id.value))
                if ack == 0:
                    grant_ack0_seen = True
                if req == req_all:
                    all_ones_seen = True
                if 1 < bin(req).count('1') < N:
                    multi_req_seen = True

        dut.req.value = 0
        dut.ack.value = 0

        for target in range(N):
            assert target in gnt_ids_seen, (
                f"COV-01: gnt_id={target} never granted "
                f"(seen: {sorted(gnt_ids_seen)})"
            )
        log.info(f"COV-01: gnt_ids covered: {sorted(gnt_ids_seen)} ✓")

        assert multi_req_seen, \
            "COV-01: multi-request (1 < popcount < N) never driven"
        assert all_ones_seen, \
            "COV-01: all-ones request (req_all) never driven"
        assert grant_ack0_seen, \
            "COV-01: grant_AND_ack_0 (gnt_w≠0 with ack=0) never observed"
        log.info("COV-01: multi_request, all_requests, grant_AND_ack_0 ✓")


class COV01Test(WRRBaseTest):
    async def _test_body(self):
        seq = COV01Seq("cov01_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "COV-01 PASS: gnt_id_1/2/3, multi_request, all_requests, grant_AND_ack_0"
        )


# ---------------------------------------------------------------------------
# COV-02: prio IDs, boundary prio values, concurrent prio_upt+ack
# ---------------------------------------------------------------------------

class COV02Seq(WRRBaseSeq):
    """
    Write boundary prio values {0, 1, 14} for every prio_id (0..N-1).
    Then perform concurrent prio_upt=1 AND ack=1 cycles (while credits are
    non-zero) to fire prio_upt_concurrent_ack.

    Boundary value sweep order:
      prio=15 for all  (baseline, credit=16)
      prio=0  for all  (prio_zero; credit preserved via REPLENISH)
      prio=1  for all  (prio_one;  credit=2)
      prio=14 for all  (prio_14;   credit=15)
    Then restore prio=5 (credit=6) before the concurrent ack cycles.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        req_all = (1 << N) - 1

        # Baseline: prio=15 for all → credit=16 each
        for i in range(N):
            await self.apply_prio_upt(i, 15)
        await self.idle(1)

        # Boundary values: 0, 1, 14, 15 for every prio_id
        for prio_val in (0, 1, 14, 15):
            for prio_id in range(N):
                await self.apply_prio_upt(prio_id, prio_val)
            log.info(f"COV-02: prio={prio_val} written for all {N} prio_ids ✓")

        # Restore working prio=5 so credits are non-zero for concurrent test
        for i in range(N):
            await self.apply_prio_upt(i, 5)
        await self.idle(1)
        # State: prio=[5]*N, credit=[6]*N, pointer=0

        # Concurrent prio_upt=1 AND ack=1: req_all with credit=6 → grant present
        log.info("COV-02: Concurrent prio_upt=1, ack=1 (prio_upt_concurrent_ack)")
        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 1
        dut.prio_id.value  = 1
        dut.prio.value     = 5
        await RisingEdge(dut.clk)
        gnt_w = int(dut.gnt_w.value)
        assert gnt_w != 0, (
            f"COV-02: Expected gnt_w≠0 during concurrent prio_upt+ack "
            f"(req_all, credit=6); got gnt_w=0x{gnt_w:X}"
        )
        log.info(f"COV-02: Concurrent prio_upt+ack: gnt_w=0x{gnt_w:X} ✓")

        # Cover prio_id=2..N-1 in concurrent mode
        for pid in range(2, N):
            dut.req.value      = req_all
            dut.ack.value      = 1
            dut.prio_upt.value = 1
            dut.prio_id.value  = pid
            dut.prio.value     = 4
            await RisingEdge(dut.clk)

        dut.req.value      = 0
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        log.info("COV-02: All prio_id/prio_val boundary bins covered ✓")


class COV02Test(WRRBaseTest):
    async def _test_body(self):
        seq = COV02Seq("cov02_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "COV-02 PASS: prio_id_1/2/3, prio_val_0/1/14, prio_upt_concurrent_ack"
        )


# ---------------------------------------------------------------------------
# COV-03: pointer positions and wraparound
# ---------------------------------------------------------------------------

class COV03Seq(WRRBaseSeq):
    """
    Set prio=2 for all (credit=3).  Drive req_all, ack=1 for N+2 cycles.
    Read pointer_r after each RisingEdge + Timer(1 ns) to track positions.

    For N=4, pointer advances: 0→1→2→3→0 …
      After cycle 1: pointer_r=2  → ptr_2 bin
      After cycle 2: pointer_r=3  → ptr_3 and ptr_at_N_minus1 bins
      After cycle 3: pointer_r=0  → wrap N-1→0 detected (prev=3, curr=0)
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        req_all = (1 << N) - 1

        for i in range(N):
            await self.apply_prio_upt(i, 2)
        await self.idle(1)
        # State: credit=[3]*N, pointer=0

        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        ptrs_seen = set()
        prev_ptr  = None
        wrap_seen = False

        log.info(f"COV-03: Running {N + 2} cycles, tracking pointer_r")
        for cycle in range(N + 2):
            await RisingEdge(dut.clk)
            await Timer(1, unit="ns")
            curr_ptr = int(dut.pointer_r.value)
            ptrs_seen.add(curr_ptr)

            if prev_ptr is not None and prev_ptr == N - 1 and curr_ptr == 0:
                wrap_seen = True
                log.info(f"COV-03: pointer wrap {N-1}→0 at cycle {cycle} ✓")

            log.info(f"COV-03: cycle {cycle}: pointer_r={curr_ptr}")
            prev_ptr = curr_ptr

        dut.req.value = 0
        dut.ack.value = 0

        for pos in range(N):
            assert pos in ptrs_seen, (
                f"COV-03: pointer_r never reached position {pos} "
                f"(visited: {sorted(ptrs_seen)})"
            )
        log.info(f"COV-03: All pointer positions 0..{N-1} visited ✓")

        assert wrap_seen, (
            f"COV-03: Pointer wrap {N-1}→0 never observed "
            f"(visited: {sorted(ptrs_seen)})"
        )
        log.info("COV-03: ptr_2, ptr_3, ptr_at_N_minus1, ptr_wrapped ✓")


class COV03Test(WRRBaseTest):
    async def _test_body(self):
        seq = COV03Seq("cov03_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "COV-03 PASS: ptr_2, ptr_3, ptr_at_N_minus1, ptr_wrapped_N_minus1_to_0"
        )


# ---------------------------------------------------------------------------
# COV-04: 2-cycle grant latency and low-weight grants
# ---------------------------------------------------------------------------

class COV04Seq(WRRBaseSeq):
    """
    Two properties covered:

    (A) low_weight_granted__prio_lt_4:
        Set prio=1 (<4) for all N requestors.  Run one full epoch (req_all,
        ack=1 until gnt_w==0).  Each requestor must receive exactly prio+1=2
        grants, confirming low-weight requestors are not starved.

    (B) two_cycle_grant__after_replenish:
        After the epoch, all credits=0 (REPLENISH just fired → credit=2).
        Drain credits to 0 again, then assert req[0]=1 only:
          Cycle 1: credits=0 → REPLENISH → gnt_w=0  (no grant)
          Cycle 2: credits=2 → ARBITRATION → gnt_w=1  (grant to req[0])
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 1        # low weight, prio < 4
        req_all = (1 << N) - 1

        # --- (A) Low-weight grants: prio=1 → credit=2 ---
        log.info(f"COV-04: Setting prio={PRIO} (< 4) for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)
        # State: credit=[2]*N (REPLENISH pre-loaded), pointer=0

        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0
        low_weight_counts  = [0] * N
        ep_max             = N * (PRIO + 1) + 4

        for cycle in range(ep_max):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w == 0:
                log.info(
                    f"COV-04: Epoch REPLENISH after {cycle} cycles "
                    f"(counts={low_weight_counts})"
                )
                break
            low_weight_counts[int(dut.gnt_id.value)] += 1
        else:
            raise AssertionError(
                f"COV-04: Epoch did not complete within {ep_max} cycles"
            )

        for i in range(N):
            assert low_weight_counts[i] == PRIO + 1, (
                f"COV-04: req[{i}] prio={PRIO} got {low_weight_counts[i]} grants, "
                f"expected {PRIO+1} (low_weight_granted__prio_lt_4)"
            )
        log.info(f"COV-04: All {N} low-weight requestors granted {PRIO+1}× ✓")

        # State after epoch REPLENISH: credit=[2]*N again

        # --- (B) Drain credits to 0, then measure 2-cycle latency ---
        log.info("COV-04: Draining credits for 2-cycle latency test")
        drain_max = N * (PRIO + 1) + 4
        for _ in range(drain_max):
            await Timer(1, unit="ns")
            if all(int(dut.credit_r[i].value) == 0 for i in range(N)):
                break
            await self.apply_req_ack(req_all, 1)
        else:
            raise AssertionError("COV-04: Credits did not drain to 0")

        log.info("COV-04: All credits = 0 — measuring 2-cycle latency for req[0]")

        # Latency cycle 1: req[0]=1, credits=0 → REPLENISH → gnt_w=0
        dut.req.value      = 1
        dut.ack.value      = 0
        dut.prio_upt.value = 0
        await RisingEdge(dut.clk)
        gnt_w_1 = int(dut.gnt_w.value)
        assert gnt_w_1 == 0, (
            f"COV-04: Latency cycle 1: expected gnt_w=0 (REPLENISH), "
            f"got gnt_w=0x{gnt_w_1:X}"
        )
        log.info("COV-04: Latency cycle 1: gnt_w=0 (REPLENISH) ✓")

        # Latency cycle 2: credits=prio+1=2 → ARBITRATION → gnt_w=1
        await RisingEdge(dut.clk)
        gnt_w_2  = int(dut.gnt_w.value)
        gnt_id_2 = int(dut.gnt_id.value)
        assert gnt_w_2 == 1, (
            f"COV-04: Latency cycle 2: expected gnt_w=0x01 (grant req[0]), "
            f"got gnt_w=0x{gnt_w_2:X}"
        )
        assert gnt_id_2 == 0, (
            f"COV-04: Latency cycle 2: expected gnt_id=0, got {gnt_id_2}"
        )
        log.info("COV-04: Latency cycle 2: gnt_w=1, gnt_id=0 ✓")
        log.info("COV-04: 2-cycle grant latency after replenish confirmed ✓")

        dut.req.value = 0
        dut.ack.value = 0


class COV04Test(WRRBaseTest):
    async def _test_body(self):
        seq = COV04Seq("cov04_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "COV-04 PASS: two_cycle_grant_after_replenish, low_weight_granted_prio_lt_4"
        )


# ---------------------------------------------------------------------------
# COV-05: high-weight requestor granted (prio ≥ 8)
# ---------------------------------------------------------------------------

class COV05Seq(WRRBaseSeq):
    """
    Apply prio=8 to req[0] (credit=9) and to req[N-1] (prio=12, credit=13)
    for extra high-weight coverage.  Assert each one alone with ack=1 and
    verify the grant is issued — fires high_weight_granted__prio_gte_8.

    Coverage target:
      CG_WRR__weighted_fairness :: high_weight_granted__prio_gte_8
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)

        HIGH_PRIOS = [(0, 8), (N - 1, 12)]   # (prio_id, prio_val)
        for pid, pval in HIGH_PRIOS:
            log.info(f"COV-05: Applying prio={pval} to req[{pid}]")
            await self.apply_prio_upt(pid, pval)
            await self.idle(1)
            # credit[pid] = pval+1; pointer=0 after setup

            dut.req.value      = 1 << pid
            dut.ack.value      = 1
            dut.prio_upt.value = 0
            await RisingEdge(dut.clk)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)
            assert gnt_w == (1 << pid), (
                f"COV-05: Expected grant to req[{pid}] (prio={pval}≥8), "
                f"got gnt_w=0x{gnt_w:X}"
            )
            assert gnt_id == pid, (
                f"COV-05: Expected gnt_id={pid}, got {gnt_id}"
            )
            log.info(f"COV-05: req[{pid}] prio={pval}≥8 granted ✓")

        dut.req.value = 0
        dut.ack.value = 0
        log.info("COV-05: high_weight_granted__prio_gte_8 covered ✓")


class COV05Test(WRRBaseTest):
    async def _test_body(self):
        seq = COV05Seq("cov05_seq")
        await seq.start(self._get_sequencer())
        self._log.info("COV-05 PASS: high_weight_granted__prio_gte_8")


# ---------------------------------------------------------------------------
# COV-06: prio=0 guard during natural REPLENISH
# ---------------------------------------------------------------------------

class COV06Seq(WRRBaseSeq):
    """
    Leave req[0] at prio=0 (reset default).  Set prio=2 for req[1..N-1]
    (credit=3 each).  Run req_all with ack=1 until credits exhaust and
    REPLENISH fires naturally (found=False with req≠0).

    At REPLENISH: prio[0]=0 → RTL guard at line 127 fires, preventing
    credit[0] from being set to prio+1=1 (credit stays at 0).

    Coverage target:
      CG_CODE__RTL_branch_coverage_proxies :: prio_zero_guard__no_replenish
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        req_all = (1 << N) - 1

        # req[0] stays at reset prio=0, credit=1
        # Set prio=2 for req[1..N-1] → credit=3 each
        log.info("COV-06: prio[0]=0 (default), prio[1..N-1]=2")
        for i in range(1, N):
            await self.apply_prio_upt(i, 2)
        await self.idle(1)
        # State: prio=[0,2,2,2], credit=[1,3,3,3]

        # Run req_all, ack=1 — epoch: req[0] gets 1 grant, req[1..N-1] get 3 each
        dut.req.value      = req_all
        dut.ack.value      = 1
        dut.prio_upt.value = 0

        ep_max = 1 + (N - 1) * 3 + 4   # 1 + 9 + 4 for N=4
        replenish_seen = False

        log.info(f"COV-06: Running req_all until natural REPLENISH (ep_max={ep_max})")
        for cycle in range(ep_max):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            if gnt_w == 0:
                log.info(f"COV-06: Natural REPLENISH at cycle {cycle} ✓")
                replenish_seen = True
                break

        assert replenish_seen, (
            f"COV-06: Natural REPLENISH never fired within {ep_max} cycles "
            f"(all credits should have drained with req_all, ack=1)"
        )

        # After REPLENISH with prio[0]=0: credit[0] preserved at 0 (guard fired)
        await Timer(1, unit="ns")
        credit_0 = int(dut.credit_r[0].value)
        assert credit_0 == 0, (
            f"COV-06: credit_r[0]={credit_0} after prio=0 guard; "
            f"expected 0 (guard should preserve credit, not set to prio+1=1)"
        )
        log.info(f"COV-06: credit_r[0]={credit_0} after prio=0 REPLENISH guard ✓")
        log.info("COV-06: prio_zero_guard__no_replenish covered ✓")

        dut.req.value = 0
        dut.ack.value = 0


class COV06Test(WRRBaseTest):
    async def _test_body(self):
        seq = COV06Seq("cov06_seq")
        await seq.start(self._get_sequencer())
        self._log.info("COV-06 PASS: prio_zero_guard__no_replenish")
