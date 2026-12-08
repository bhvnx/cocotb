"""
Pointer Tests: PTR-01 through PTR-03.
Spec refs: §6.3 (pointer advance rule), §3 (rotating scan start), §16.1 (pointer < N invariant).

Timing notes (from monitor.py):
  - gnt_w, gnt_id are COMBINATIONAL — readable AT RisingEdge, before Timer.
  - pointer_r is REGISTERED — only valid after Timer(1ns) post-edge.
  - apply_req_ack returns at edge+2ns, so pointer_r is already settled on return.

Pattern:
  - Sequencer helpers (apply_req_ack, idle) for setup cycles.
  - Direct `await RisingEdge` where gnt_w/gnt_id must be read combinationally.
  - Direct `await RisingEdge` + `await Timer(1ns)` where pointer_r must be read.
  - ack=0 throughout: credits stay at 1 (from reset) so no prio setup or replenish needed.
"""

import logging

from cocotb.triggers import RisingEdge, Timer
from pyuvm          import ConfigDB

from tests.base_test    import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# PTR-01 — Pointer advances to (granted_index + 1) % N after each grant  (§6.3)
# ---------------------------------------------------------------------------
class PTR01Seq(WRRBaseSeq):
    """
    Starting from pointer=0 (post-reset), request one requestor per cycle in
    pointer order: when pointer==i, assert req[i]=1 only.  The arbiter scans
    from pointer and immediately finds req[i] eligible → grants to req[i].
    After each grant cycle, pointer_r must equal (i+1) % N.

    ack=0 throughout so credits stay at 1 each cycle (no drain, no replenish).
    The final step (i=N-1) verifies the wrap: pointer goes from N-1 to 0.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        # Confirm starting state
        assert int(dut.pointer_r.value) == 0, (
            f"PTR-01 setup: pointer_r={int(dut.pointer_r.value)} expected 0 at reset"
        )

        for i in range(N):
            # Request only req[i]; pointer==i so the scan finds it immediately.
            await self.apply_req_ack(1 << i, 0)

            # pointer_r is a registered output; apply_req_ack returns at edge+2ns,
            # well past the Timer(1ns) settle point, so the value is current.
            pointer    = int(dut.pointer_r.value)
            expected   = (i + 1) % N
            log.info(f"PTR-01: After grant to req[{i}]: pointer_r={pointer} (expected {expected})")
            assert pointer == expected, (
                f"PTR-01 FAIL after granting req[{i}]: "
                f"pointer_r={pointer} expected {expected} ((i+1)%N={expected})"
            )

        log.info(f"PTR-01: All {N} steps passed, including wrap at i={N-1} → pointer=0")


class PTR01Test(WRRBaseTest):
    async def _test_body(self):
        seq = PTR01Seq("ptr01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("PTR-01 PASS: pointer advances by 1 after every grant, wraps at N")


# ---------------------------------------------------------------------------
# PTR-02 — Arbitration scan begins from current pointer position  (§6.3, §3)
# ---------------------------------------------------------------------------
class PTR02Seq(WRRBaseSeq):
    """
    Advance pointer to position P=2 by granting req[0] then req[1] (ack=0 each).
    Then present req_all: the scan MUST start at pointer=2 and award the grant to
    req[2], NOT to req[0] (which would be the result of a scan that always starts
    at index 0).

    Observation cycle uses a direct RisingEdge so gnt_w and gnt_id are read
    combinationally AT the edge, before the registered pointer update.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        TARGET_PTR = 2   # advance pointer here; N≥4 guaranteed by test plan PRM-01

        # --- Advance pointer to TARGET_PTR via sequencer ---
        # Each grant: req[i] only, ack=0 (credits stay at 1).
        log.info(f"PTR-02: Advancing pointer to {TARGET_PTR} via {TARGET_PTR} grants")
        for i in range(TARGET_PTR):
            await self.apply_req_ack(1 << i, 0)

        pointer_now = int(dut.pointer_r.value)
        assert pointer_now == TARGET_PTR, (
            f"PTR-02 setup: pointer_r={pointer_now} expected {TARGET_PTR}"
        )

        # --- Observation: direct drive req_all, check grant goes to req[TARGET_PTR] ---
        # Scan from pointer=2: req[2]=1 & credit=1 → first eligible → grant to req[2].
        # If the scan incorrectly started at 0, it would grant to req[0] instead.
        req_all = (1 << N) - 1
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        await RisingEdge(dut.clk)
        gnt_w  = int(dut.gnt_w.value)
        gnt_id = int(dut.gnt_id.value)
        log.info(f"PTR-02: req_all with pointer={TARGET_PTR} → gnt_w=0x{gnt_w:X} gnt_id={gnt_id}")

        assert gnt_w != 0, (
            f"PTR-02 FAIL: no grant issued with req_all and all credits=1"
        )
        assert gnt_id == TARGET_PTR, (
            f"PTR-02 FAIL: gnt_id={gnt_id} expected {TARGET_PTR} "
            f"(scan should start at pointer={TARGET_PTR}, not at 0)"
        )
        assert gnt_w == (1 << TARGET_PTR), (
            f"PTR-02 FAIL: gnt_w=0x{gnt_w:X} expected 0x{1 << TARGET_PTR:X}"
        )

        # Verify pointer advanced past TARGET_PTR
        await Timer(1, unit="ns")
        pointer_after = int(dut.pointer_r.value)
        log.info(f"PTR-02: pointer_r after grant = {pointer_after} (expected {(TARGET_PTR+1) % N})")
        assert pointer_after == (TARGET_PTR + 1) % N, (
            f"PTR-02 FAIL: pointer_r={pointer_after} expected {(TARGET_PTR+1) % N}"
        )

        dut.req.value = 0
        dut.ack.value = 0


class PTR02Test(WRRBaseTest):
    async def _test_body(self):
        seq = PTR02Seq("ptr02_seq")
        await seq.start(self._get_sequencer())
        self._log.info("PTR-02 PASS: scan starts at pointer position, not at index 0")


# ---------------------------------------------------------------------------
# PTR-03 — Pointer never exceeds N-1  (§16.1, assert pointer_r < N)
# ---------------------------------------------------------------------------
class PTR03Seq(WRRBaseSeq):
    """
    Run 500 cycles with req_all and ack=0.
    ack=0 means credits stay at 1 each cycle (no drain, no replenish gaps),
    so the pointer advances every cycle: 0 → 1 → … → N-1 → 0 → …

    At each cycle, pointer_r is sampled after Timer(1ns) (registered settle)
    and must be strictly less than N.  An overflow or missing modulo would
    produce a value ≥ N.
    """

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        req_all = (1 << N) - 1
        dut.req.value      = req_all
        dut.ack.value      = 0
        dut.prio_upt.value = 0

        log.info(f"PTR-03: Checking pointer_r < {N} for 500 cycles")
        for cycle in range(500):
            await RisingEdge(dut.clk)
            await Timer(1, unit="ns")           # wait for registered pointer to settle
            pointer = int(dut.pointer_r.value)
            assert pointer < N, (
                f"PTR-03 FAIL cycle {cycle}: pointer_r={pointer} >= N={N} "
                f"(pointer exceeded valid range [0, {N-1}])"
            )

        dut.req.value = 0
        dut.ack.value = 0
        log.info(f"PTR-03: All 500 cycles: pointer_r stayed within [0, {N-1}]")


class PTR03Test(WRRBaseTest):
    async def _test_body(self):
        seq = PTR03Seq("ptr03_seq")
        await seq.start(self._get_sequencer())
        self._log.info("PTR-03 PASS: pointer_r < N on all 500 cycles including wrap-around")
