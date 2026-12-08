"""
Priority register tests: PRT-01 through PRT-05.
Spec ref: §6.1 (priority register update), §11.1 (priority during arbitration),
          §14.2 (prio=0 requestor not replenished).

Each test defines a sequence that owns the stimulus and inline assertions,
then starts it via the sequencer.  WRRBaseTest.run_phase applies a 2-cycle
reset before calling _test_body, so every test begins with:
  prio_reg=[0]*N, credit_r=[1]*N, pointer_r=0.
"""

import logging

from pyuvm import ConfigDB

from tests.base_test   import WRRBaseTest
from sequences.base_seq import WRRBaseSeq


# ---------------------------------------------------------------------------
# PRT-01 — Priority value written on prio_upt strobe  (§6.1)
# ---------------------------------------------------------------------------
class PRT01Seq(WRRBaseSeq):
    """Assert prio_upt for each (prio_id, prio) pair and verify the register."""

    async def body(self):
        dut = ConfigDB().get(None, "", "dut")
        N   = len(dut.req)
        log = logging.getLogger(type(self).__name__)

        test_cases = [
            (0,         5),
            (1,         10),
            (N - 1,     15),
            (N // 2,    3),
        ]

        for prio_id_val, prio_val in test_cases:
            await self.apply_prio_upt(prio_id_val, prio_val)
            actual = int(dut.prio_reg[prio_id_val].value)
            assert actual == prio_val, (
                f"PRT-01 FAIL: prio_reg[{prio_id_val}]={actual} "
                f"expected {prio_val} after prio_upt"
            )
            log.info(f"PRT-01: prio_reg[{prio_id_val}]=={actual} ✓")


class PRT01Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRT01Seq("prt01_seq")
        await seq.start(self._get_sequencer())
        self._log.info("PRT-01 PASS: all prio_upt writes captured correctly")


# ---------------------------------------------------------------------------
# PRT-02 — prio_id selects only the correct entry  (§6.1)
# ---------------------------------------------------------------------------
class PRT02Seq(WRRBaseSeq):
    """Write to one prio_id; every other entry must be unchanged."""

    async def body(self):
        dut       = ConfigDB().get(None, "", "dut")
        N         = len(dut.req)
        target_id = min(3, N - 1)
        prio_val  = 7

        pre = [int(dut.prio_reg[i].value) for i in range(N)]

        await self.apply_prio_upt(target_id, prio_val)

        actual_target = int(dut.prio_reg[target_id].value)
        assert actual_target == prio_val, (
            f"PRT-02 FAIL: prio_reg[{target_id}]={actual_target} "
            f"expected {prio_val}"
        )
        for i in range(N):
            if i == target_id:
                continue
            actual = int(dut.prio_reg[i].value)
            assert actual == pre[i], (
                f"PRT-02 FAIL: prio_reg[{i}] changed to {actual} "
                f"(expected {pre[i]}); only prio_reg[{target_id}] should change"
            )


class PRT02Test(WRRBaseTest):
    async def _test_body(self):
        N = self._N
        seq = PRT02Seq("prt02_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            f"PRT-02 PASS: only prio_reg[{min(3, N - 1)}] updated; "
            f"all {N - 1} other entries unchanged"
        )


# ---------------------------------------------------------------------------
# PRT-03 — Simultaneous prio_upt and ack applies both correctly  (§6.1, §5)
# ---------------------------------------------------------------------------
class PRT03Seq(WRRBaseSeq):
    """Single cycle with prio_upt=1 on Y and ack=1 for X; both effects must land."""

    async def body(self):
        dut        = ConfigDB().get(None, "", "dut")
        X          = 0
        Y          = 1
        new_prio_Y = 6

        credit_before_X = int(dut.credit_r[X].value)

        await self.drive_cycle(req=1 << X, ack=1,
                               prio_upt=1, prio_id=Y, prio=new_prio_Y)

        actual_prio = int(dut.prio_reg[Y].value)
        assert actual_prio == new_prio_Y, (
            f"PRT-03 FAIL: prio_reg[{Y}]={actual_prio} expected {new_prio_Y} "
            f"(simultaneous prio_upt not applied)"
        )
        actual_credit   = int(dut.credit_r[X].value)
        expected_credit = max(0, credit_before_X - 1)
        assert actual_credit == expected_credit, (
            f"PRT-03 FAIL: credit_r[{X}]={actual_credit} expected "
            f"{expected_credit} (simultaneous ack not applied)"
        )


class PRT03Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRT03Seq("prt03_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "PRT-03 PASS: prio_reg and credit_r both updated on the same cycle"
        )


# ---------------------------------------------------------------------------
# PRT-04 — Priority update does not stall or corrupt arbitration  (§11.1)
# ---------------------------------------------------------------------------
class PRT04Seq(WRRBaseSeq):
    """20 cycles: prio_upt on every even cycle; check gnt_w is one-hot or zero."""

    async def body(self):
        dut    = ConfigDB().get(None, "", "dut")
        N      = len(dut.req)
        log    = logging.getLogger(type(self).__name__)
        ACTIVE = min(N, 4)
        CYCLES = 20

        for i in range(ACTIVE):
            await self.apply_prio_upt(i, 4)

        req_mask = (1 << ACTIVE) - 1
        errors   = 0

        for cycle in range(CYCLES):
            if cycle % 2 == 0:
                await self.drive_cycle(
                    req=req_mask, ack=1,
                    prio_upt=1,
                    prio_id=cycle % ACTIVE,
                    prio=(cycle % 14) + 1,
                )
            else:
                await self.apply_req_ack(req_mask, 1)

            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)

            if gnt_w != 0 and (gnt_w & (gnt_w - 1)) != 0:
                log.error(
                    f"PRT-04 FAIL cycle {cycle}: gnt_w=0x{gnt_w:X} is not one-hot"
                )
                errors += 1

            if gnt_w != 0 and not ((req_mask >> gnt_id) & 1):
                log.error(
                    f"PRT-04 FAIL cycle {cycle}: gnt_id={gnt_id} not in "
                    f"req_mask=0x{req_mask:X}"
                )
                errors += 1

        assert errors == 0, (
            f"PRT-04 FAIL: {errors} arbitration integrity violation(s) "
            f"across {CYCLES} cycles with interleaved prio_upt"
        )


class PRT04Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRT04Seq("prt04_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "PRT-04 PASS: 20 cycles, prio_upt every other cycle — "
            "gnt_w always one-hot or zero, gnt_id always in req_mask"
        )


# ---------------------------------------------------------------------------
# PRT-05 — Requestor with prio=0 is not replenished  (§14.2)
# ---------------------------------------------------------------------------
class PRT05Seq(WRRBaseSeq):
    """Drain both credits to 0, trigger REPLENISH, verify prio=0 stays at 0."""

    async def body(self):
        dut      = ConfigDB().get(None, "", "dut")
        N        = len(dut.req)
        log      = logging.getLogger(type(self).__name__)
        ZERO_REQ = 0
        OTHER    = 1

        # Set prio_reg[OTHER]=3; ZERO_REQ stays at 0 from reset.
        # req[ZERO_REQ]=1, ack=0 keeps the FSM in ARBITRATION without
        # consuming credit_r[ZERO_REQ] yet.
        await self.drive_cycle(req=1 << ZERO_REQ, ack=0,
                               prio_upt=1, prio_id=OTHER, prio=3)
        log.info(
            f"After prio setup: credit[{ZERO_REQ}]="
            f"{int(dut.credit_r[ZERO_REQ].value)} "
            f"credit[{OTHER}]={int(dut.credit_r[OTHER].value)}"
        )

        # Drain ZERO_REQ's credit to 0
        for _ in range(N + 4):
            if int(dut.credit_r[ZERO_REQ].value) == 0:
                break
            await self.apply_req_ack(1 << ZERO_REQ, 1)
        else:
            raise AssertionError(
                f"PRT-05: credit_r[{ZERO_REQ}] never drained to 0"
            )

        # Drain OTHER's credit to 0
        for _ in range(N + 20):
            if int(dut.credit_r[OTHER].value) == 0:
                break
            await self.apply_req_ack(1 << OTHER, 1)
        else:
            raise AssertionError(
                f"PRT-05: credit_r[{OTHER}] never drained to 0"
            )

        # Trigger REPLENISH: both request, neither eligible (credits == 0)
        await self.apply_req_ack((1 << ZERO_REQ) | (1 << OTHER), 0)

        credit_zero_after  = int(dut.credit_r[ZERO_REQ].value)
        credit_other_after = int(dut.credit_r[OTHER].value)

        assert credit_zero_after == 0, (
            f"PRT-05 FAIL: credit_r[{ZERO_REQ}]={credit_zero_after} expected 0 "
            f"after REPLENISH (prio=0 requestor must not be replenished)"
        )
        assert credit_other_after == 4, (
            f"PRT-05 FAIL: credit_r[{OTHER}]={credit_other_after} expected 4 "
            f"after REPLENISH (prio=3 → prio+1=4)"
        )
        log.info(
            f"PRT-05: post-REPLENISH credit[{ZERO_REQ}]={credit_zero_after} "
            f"credit[{OTHER}]={credit_other_after}"
        )

        # Verify ZERO_REQ never receives a grant while OTHER is requesting
        for cycle in range(10):
            await self.apply_req_ack((1 << ZERO_REQ) | (1 << OTHER), 1)
            gnt_w  = int(dut.gnt_w.value)
            gnt_id = int(dut.gnt_id.value)
            if gnt_w != 0:
                assert gnt_id != ZERO_REQ, (
                    f"PRT-05 FAIL cycle {cycle}: requestor {ZERO_REQ} "
                    f"(prio=0, credit=0) received a grant"
                )


class PRT05Test(WRRBaseTest):
    async def _test_body(self):
        seq = PRT05Seq("prt05_seq")
        await seq.start(self._get_sequencer())
        self._log.info(
            "PRT-05 PASS: requestor 0 (prio=0) never granted; "
            "credit stays 0 through replenish and 10 subsequent cycles"
        )
