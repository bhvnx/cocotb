"""
Cocotb entry point.  Reads +UVM_TESTNAME plusarg and delegates to pyUVM.
All test classes must be imported here so pyUVM's factory can find them.
"""

import logging

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles
from pyuvm import ConfigDB, uvm_root

# Lower the root logger threshold so INFO messages from test components reach
# cocotb's handler. Without this the root logger defaults to WARNING, silencing
# all self._log.info() calls even though the cocotb handler accepts INFO.
logging.getLogger().setLevel(logging.DEBUG)

# Register all test modules with the pyUVM factory
import tests.base_test   # noqa: F401  — registers WRRBaseTest
import tests.test_reset    # noqa: F401  — registers RST01..RST05 tests
import tests.test_priority  # noqa: F401  — registers PRT01..PRT05 tests
import tests.test_credit   # noqa: F401  — registers CRD01..CRD05 tests
import tests.test_arb      # noqa: F401  — registers ARB01..ARB06 tests
import tests.test_ptr      # noqa: F401  — registers PTR01..PTR03 tests
import tests.test_fsm      # noqa: F401  — registers FSM01..FSM03 tests
import tests.test_lat      # noqa: F401  — registers LAT01..LAT02 tests
import tests.test_wrr      # noqa: F401  — registers WRR01..WRR04 tests
import tests.test_scn      # noqa: F401  — registers SCNATest..SCNETest
import tests.test_prm      # noqa: F401  — registers PRM01Test..PRM04Test
import tests.test_cov      # noqa: F401  — registers COV01Test..COV04Test


@cocotb.test()
async def run_test(dut):
    # Start clock before handing control to pyUVM
    cocotb.start_soon(Clock(dut.clk, 10, unit="ns").start())

    # Make the DUT handle available to every component via ConfigDB
    ConfigDB().set(None, "*", "dut", dut)

    # Delegate to whichever test +UVM_TESTNAME selects
    test_name = cocotb.plusargs.get("UVM_TESTNAME", "WRRBaseTest")
    await uvm_root().run_test(test_name, keep_set={ConfigDB})
