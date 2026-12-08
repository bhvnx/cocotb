"""
FSM Tests: FSM-01 through FSM-03.
Spec refs: §8.2 (ARBITRATION / REPLENISH state machine).

State-machine transitions under test:
  FSM-01: ARBITRATION stays when ≥1 eligible requestor exists (req=1 & credit>0).
  FSM-02: ARBITRATION → REPLENISH when no eligible requestor (all credits exhausted).
  FSM-03: REPLENISH → ARBITRATION the cycle after replenish (grant resumes).

Timing notes (from monitor.py):
  - gnt_w, gnt_id are COMBINATIONAL — readable AT RisingEdge, before Timer.
  - credit_r, pointer_r are REGISTERED — read after Timer(1ns) post-edge.
  - apply_req_ack returns at edge+2ns (past Timer(1ns)), so registered outputs
    are already settled on return.

NOTE on apply_prio_upt side-effect:
  Each apply_prio_upt cycle has req=0 → found=False → REPLENISH fires, pre-loading
  credit_r[i] to prio+1 for all i with prio_now[i]>0.  FSM-02/03 rely on this to
  fill credits before the drain loop.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# FSM-01 — FSM stays in ARBITRATION when eligible requestor exists  (§8.2)
# ---------------------------------------------------------------------------
class FSM01Seq(WRRBaseSeq):
    """
    Assert req_all with ack=0 for 20 cycles.
    With ack=0, credits never decrement, so at every cycle every requestor is
    eligible (req=1 & credit=1) → FSM stays in ARBITRATION → gnt_w≠0 every cycle.

    Two properties checked each cycle:
      1. gnt_w≠0 (a grant is issued — FSM is in ARBITRATION, not REPLENISH).
      2. credit_r[i]==1 for all i (non-granted requestors unchanged; granted
         requestor also unchanged because ack=0).
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        req_all = (1 << N) - 1
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        log.info("FSM-01: Running 20 cycles with req_all and ack=0 — expecting ARBITRATION throughout")
        for cycle in range(20):
            await RisingEdge(dut.clk)
            gnt_w = int(dut.gnt_w.value)
            assert gnt_w != 0, (
                f"FSM-01 FAIL cycle {cycle}: gnt_w=0 — FSM entered REPLENISH "
                f"despite eligible requestors present (req_all=1, credit>0)"
            )

            await Timer(1, unit="ns")
            for i in range(N):
                c = int(dut.credit_r[i].value)
                assert c == 1, (
                    f"FSM-01 FAIL cycle {cycle}: credit_r[{i}]={c} expected 1 "
                    f"(ack=0 → no decrement)"
                )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("FSM-01: All 20 cycles granted (ARBITRATION held) — credits unchanged throughout")


class FSM01Test(WRRBaseTest):
    async def _test_body(self):
        seq = FSM01Seq("fsm01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("FSM-01 PASS: FSM stayed in ARBITRATION for 20 consecutive cycles")


# ---------------------------------------------------------------------------
# FSM-02 — FSM transitions from ARBITRATION to REPLENISH  (§8.2)
# ---------------------------------------------------------------------------
class FSM02Seq(WRRBaseSeq):
    """
    Set prio=4 for all requestors (auto-preloads credits to 5 during prio_upt).
    Drain every credit to 0 via apply_req_ack(req_all, 1).
    On the REPLENISH trigger cycle (req_all, all credits=0):
      - gnt_w must be 0 (FSM entered REPLENISH → no grant).
      - After Timer(1ns), credit_r[i] must be prio+1 for all i.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 4
        req_all = (1 << N) - 1

        # Set priorities — each apply_prio_upt cycle has req=0 → REPLENISH fires,
        # pre-loading credits to PRIO+1=5.
        log.info(f"FSM-02: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)   # clear prio_upt from driver's last item

        credits_init = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"FSM-02: Pre-drain credit_r={credits_init}")

        # Drain all credits to 0
        log.info("FSM-02: Draining all credits to 0")
        max_drain = N * (PRIO + 2)
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(N)):
                break
            await self.apply_req_ack(req_all, 1)
        else:
            raise AssertionError("FSM-02: credits did not drain to 0")

        # REPLENISH trigger cycle — direct drive to sample gnt_w AT the edge
        # (apply_req_ack would return at edge+2ns, past the combinational window)
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        await RisingEdge(dut.clk)        # FSM: no eligible → REPLENISH → gnt_w=0
        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)
        log.info(f"FSM-02: REPLENISH cycle — gnt_w=0x{gnt_w:X}  gnt_id={gnt_id}")

        assert gnt_w == 0, (
            f"FSM-02 FAIL: gnt_w=0x{gnt_w:X} expected 0 — "
            f"FSM should be in REPLENISH (all credits exhausted)"
        )

        # Registered credits settle after Timer(1ns); they should now be prio+1
        await Timer(1, unit="ns")
        credits_rep = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"FSM-02: Post-replenish credit_r={credits_rep}")

        for i in range(N):
            expected = PRIO + 1
            assert credits_rep[i] == expected, (
                f"FSM-02 FAIL: credit_r[{i}]={credits_rep[i]} expected {expected} "
                f"after REPLENISH (prio={PRIO})"
            )

        dut.req.value = 0
        dut.ack.value = 0
        log.info("FSM-02: REPLENISH transition confirmed — gnt_w=0 and credits refilled")


class FSM02Test(WRRBaseTest):
    async def _test_body(self):
        seq = FSM02Seq("fsm02_seq")
        await seq.start(self._get_sequencer())
        self._log.info("FSM-02 PASS: FSM transitioned ARBITRATION → REPLENISH on credit exhaustion")


# ---------------------------------------------------------------------------
# FSM-03 — FSM returns to ARBITRATION after replenish  (§8.2)
# ---------------------------------------------------------------------------
class FSM03Seq(WRRBaseSeq):
    """
    Set prio=4, drain credits to 0, then observe TWO consecutive cycles:

    Cycle A (REPLENISH trigger): req_all, credits=0 → gnt_w=0, credits refill to 5.
    Cycle B (post-replenish):    req_all, credits=5 → gnt_w≠0 (back in ARBITRATION).

    On cycle B with ack=1:
      - gnt_w is non-zero (grant issued — ARBITRATION restored).
      - credit_r[gnt_id] decreased from PRIO+1 to PRIO (credit consumed on ack).
      - All other credit_r[i] remain at PRIO+1 (not granted, ack doesn't affect them).

    No additional stimulus is needed between REPLENISH and ARBITRATION — the FSM
    transitions automatically on the next cycle.
    """

    async def body(self):
        dut     = ConfigDB().get(None, "", "dut")
        N       = len(dut.req)
        log     = logging.getLogger(type(self).__name__)
        PRIO    = 4
        req_all = (1 << N) - 1

        # Set priorities and pre-load credits to PRIO+1 via prio_upt side-effect
        log.info(f"FSM-03: Setting prio={PRIO} for all {N} requestors")
        for i in range(N):
            await self.apply_prio_upt(i, PRIO)
        await self.idle(1)

        # Drain all credits to 0
        log.info("FSM-03: Draining all credits to 0")
        max_drain = N * (PRIO + 2)
        for _ in range(max_drain):
            if all(int(dut.credit_r[i].value) == 0 for i in range(N)):
                break
            await self.apply_req_ack(req_all, 1)
        else:
            raise AssertionError("FSM-03: credits did not drain to 0")

        # ---- Cycle A: REPLENISH trigger ----
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        await RisingEdge(dut.clk)        # REPLENISH fires
        gnt_w_a = int(dut.gnt_w.value)
        log.info(f"FSM-03 cycle A (REPLENISH): gnt_w=0x{gnt_w_a:X}")

        assert gnt_w_a == 0, (
            f"FSM-03 FAIL cycle A: gnt_w=0x{gnt_w_a:X} expected 0 (REPLENISH active)"
        )

        await Timer(1, unit="ns")
        credits_a = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"FSM-03 cycle A: post-replenish credit_r={credits_a}")
        for i in range(N):
            assert credits_a[i] == PRIO + 1, (
                f"FSM-03 FAIL: credit_r[{i}]={credits_a[i]} expected {PRIO+1} after REPLENISH"
            )

        # ---- Cycle B: post-replenish — FSM returns to ARBITRATION ----
        # req_all is still asserted; switch ack=1 to consume the grant.
        dut.ack.value = 1

        await RisingEdge(dut.clk)        # ARBITRATION: credits restored → grant issued
        gnt_w_b  = int(dut.gnt_w.value)
        gnt_id_b = int(dut.gnt_id.value)
        log.info(f"FSM-03 cycle B (ARBITRATION): gnt_w=0x{gnt_w_b:X}  gnt_id={gnt_id_b}")

        assert gnt_w_b != 0, (
            f"FSM-03 FAIL cycle B: gnt_w=0 — FSM did not return to ARBITRATION "
            f"after replenish; expected a grant with req_all and credits={PRIO+1}"
        )

        # ---- Verify credit decreased from replenished value on the granted requestor ----
        await Timer(1, unit="ns")
        credits_b = [int(dut.credit_r[i].value) for i in range(N)]
        log.info(f"FSM-03 cycle B: credit_r={credits_b}  gnt_id={gnt_id_b}")

        for i in range(N):
            if i == gnt_id_b:
                expected = PRIO     # PRIO+1 - 1 = PRIO (ack=1 consumed one credit)
                assert credits_b[i] == expected, (
                    f"FSM-03 FAIL: credit_r[{i}]={credits_b[i]} expected {expected} "
                    f"(granted requestor, ack=1)"
                )
            else:
                expected = PRIO + 1  # untouched
                assert credits_b[i] == expected, (
                    f"FSM-03 FAIL: credit_r[{i}]={credits_b[i]} expected {expected} "
                    f"(non-granted requestor, should stay at prio+1)"
                )

        dut.req.value = 0
        dut.ack.value = 0
        log.info(
            f"FSM-03: REPLENISH → ARBITRATION transition confirmed; "
            f"credit_r[{gnt_id_b}] decreased from {PRIO+1} to {PRIO} ✓"
        )


class FSM03Test(WRRBaseTest):
    async def _test_body(self):
        seq = FSM03Seq("fsm03_seq")
        await seq.start(self._get_sequencer())
        self._log.info("FSM-03 PASS: FSM returned to ARBITRATION on the cycle after REPLENISH")
