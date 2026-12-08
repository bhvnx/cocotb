"""
WRRBaseTest — base class for all WRR pyUVM tests.

Responsibilities:
  - build the WRREnv
  - start the clock (if not already started by run_test.py)
  - apply synchronous reset per §10.3
  - expose helpers used by every derived test
"""

import logging
import cocotb
from cocotb.clock    import Clock
from cocotb.triggers import RisingEdge, ClockCycles
from pyuvm           import uvm_test, ConfigDB

from env.env        import WRREnv
from env.scoreboard import WRRScoreboard


class WRRBaseTest(uvm_test):

    def build_phase(self):
        self.env = WRREnv("env", self)
        self._log = logging.getLogger(self.get_full_name())

    # ------------------------------------------------------------------
    # run_phase: reset, then delegate to the test body
    # ------------------------------------------------------------------
    async def run_phase(self):
        self.raise_objection()
        self.dut = ConfigDB().get(self, "", "dut")
        self._N  = len(self.dut.req)

        await self._reset()
        await self._test_body()
        # Allow the monitor/scoreboard a few idle cycles to drain
        await self._idle_cycles(4)
        self.drop_objection()

    # ------------------------------------------------------------------
    # §10.3 Reset sequence
    # ------------------------------------------------------------------
    async def _reset(self):
        """
        Apply synchronous reset for 2 rising edges (§10.2, §10.3).
        All inputs are held at safe idle values during reset.
        """
        self.dut.rst.value     = 1
        self.dut.req.value     = 0
        self.dut.ack.value     = 0
        self.dut.prio.value    = 0
        self.dut.prio_id.value = 0
        self.dut.prio_upt.value = 0
        await ClockCycles(self.dut.clk, 2)
        self.dut.rst.value = 0
        await RisingEdge(self.dut.clk)
        # Sync the reference model to match the post-reset DUT state
        self.env.scoreboard.reset()
        self._log.info("Reset complete — DUT ready for arbitration (§10.3 Cycle 1)")

    # ------------------------------------------------------------------
    # Subclasses override this with their test stimulus
    # ------------------------------------------------------------------
    async def _test_body(self):
        """Override in derived tests to apply test-specific stimulus."""
        await self._idle_cycles(1)

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    async def _idle_cycles(self, n: int = 1):
        """Drive all-zero stimulus for n clock cycles."""
        self.dut.req.value      = 0
        self.dut.ack.value      = 0
        self.dut.prio_upt.value = 0
        await ClockCycles(self.dut.clk, n)

    def _get_sequencer(self):
        return self.env.agent.sequencer

    def _get_scoreboard(self) -> WRRScoreboard:
        return self.env.scoreboard
