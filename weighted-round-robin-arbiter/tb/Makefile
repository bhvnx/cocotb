SIM          ?= verilator
TOPLEVEL_LANG ?= verilog
TOPLEVEL      = weighted_round_robin
COCOTB_TEST_MODULES = run_test

# Point at the RTL source
VERILOG_SOURCES = $(abspath ../rtl/weighted_round_robin.sv)

# DUT parameters — override on the command line, e.g. make N=8 TESTNAME=RST01Test
N          ?= 4
PRIORITY_W ?= 4
CREDIT_W   ?= 8

# Icarus Verilog parameter override syntax
ifeq ($(SIM), icarus)
    COMPILE_ARGS += -PN=$(N) -PPRIORITY_W=$(PRIORITY_W) -PCREDIT_W=$(CREDIT_W)
endif

# Verilator
ifeq ($(SIM), verilator)
    EXTRA_ARGS += --timing --Wno-fatal --Wno-WIDTHEXPAND --Wno-WIDTHTRUNC --Wno-ALWCOMBORDER --Wno-LATCH --Wno-UNOPTFLAT
    COMPILE_ARGS += -GN=$(N) -GPRIORITY_W=$(PRIORITY_W) -GCREDIT_W=$(CREDIT_W)
endif

# Questa / ModelSim
ifeq ($(SIM), questa)
    SIM_ARGS += -g N=$(N) -g PRIORITY_W=$(PRIORITY_W) -g CREDIT_W=$(CREDIT_W)
endif

# VCS
ifeq ($(SIM), vcs)
    COMPILE_ARGS += -pvalue+weighted_round_robin/N=$(N) \
                    -pvalue+weighted_round_robin/PRIORITY_W=$(PRIORITY_W) \
                    -pvalue+weighted_round_robin/CREDIT_W=$(CREDIT_W)
endif

# pyUVM test name passed as a plusarg — read by run_test.py
TESTNAME ?= WRRBaseTest
SIM_ARGS += +UVM_TESTNAME=$(TESTNAME)

# Make tb/ and its subdirectories importable by Python
export PYTHONPATH := $(abspath .):$(PYTHONPATH)

include $(shell cocotb-config --makefiles)/Makefile.sim

# ---------------------------------------------------------------------------
# Test groups — run every test in a group sequentially.
# Usage:
#   make test-reset
#   make test-priority
#   make test-all
#   make test-all SIM=icarus N=8
#
# Each test re-uses the existing sim_build artefacts; only the plusarg changes.
# A non-zero exit from any individual test aborts the loop.
# ---------------------------------------------------------------------------

TESTS_RESET    := RST01Test RST02Test RST03Test RST04Test RST05Test
TESTS_PRIORITY := PRT01Test PRT02Test PRT03Test PRT04Test PRT05Test
TESTS_CREDIT   := CRD01Test CRD02Test CRD03Test CRD04Test CRD05Test
TESTS_ARB      := ARB01Test ARB02Test ARB03Test ARB04Test ARB05Test ARB06Test
TESTS_PTR      := PTR01Test PTR02Test PTR03Test
TESTS_FSM      := FSM01Test FSM02Test FSM03Test
TESTS_LAT      := LAT01Test LAT02Test
TESTS_WRR      := WRR01Test WRR02Test WRR03Test WRR04Test
TESTS_SCN      := SCNATest SCNBTest SCNCTest SCNDTest SCNETest
TESTS_PRM      := PRM01Test PRM02Test PRM03Test PRM04Test
TESTS_COV      := COV01Test COV02Test COV03Test COV04Test COV05Test COV06Test
TESTS_ALL      := $(TESTS_RESET) $(TESTS_PRIORITY) $(TESTS_CREDIT) $(TESTS_ARB) $(TESTS_PTR) $(TESTS_FSM) $(TESTS_LAT) $(TESTS_WRR) $(TESTS_SCN) $(TESTS_PRM) $(TESTS_COV)

# Note: PRM-02 is designed for N=64  — run with: make N=64 TESTNAME=PRM02Test
#       PRM-03 is designed for N=32 or N=64 — run with: make N=32 TESTNAME=PRM03Test
#                                              or:        make N=64 TESTNAME=PRM03Test

.PHONY: test-reset test-priority test-credit test-arb test-ptr test-fsm test-lat test-wrr test-scn test-prm test-cov test-all

test-reset:
	@for t in $(TESTS_RESET); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-priority:
	@for t in $(TESTS_PRIORITY); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-credit:
	@for t in $(TESTS_CREDIT); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-arb:
	@for t in $(TESTS_ARB); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-ptr:
	@for t in $(TESTS_PTR); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-fsm:
	@for t in $(TESTS_FSM); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-lat:
	@for t in $(TESTS_LAT); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-wrr:
	@for t in $(TESTS_WRR); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-scn:
	@for t in $(TESTS_SCN); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-prm:
	@for t in $(TESTS_PRM); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-cov:
	@for t in $(TESTS_COV); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

test-all:
	@for t in $(TESTS_ALL); do \
		echo ""; echo "=== Running $$t ==="; echo ""; \
		$(MAKE) TESTNAME=$$t SIM=$(SIM) N=$(N) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || exit 1; \
	done

# Note: PRM-02 (N=64) and PRM-03 (N=32/64) are intentionally excluded from
# test-all because they need a non-default N.  Run them separately and they
# will appear as a distinct N=64 group in the merged coverage report:
#   make N=64 TESTNAME=PRM02Test
#   make N=32 TESTNAME=PRM03Test
#   make coverage-report          ← reports N=4 and N=64 groups side by side

# ---------------------------------------------------------------------------
# Coverage targets
# ---------------------------------------------------------------------------
# After running tests, merge all per-test JSON files from coverage_out/ into
# a combined functional + code coverage report.
#
# Standard flow:
#   make test-all && make coverage-report
#
# One-shot (clean slate → all tests → merged report):
#   make ci
#
# Single N group only:
#   make coverage-report-n4     (N=4 tests only)
#   make coverage-report-n64    (N=64 tests only)
# ---------------------------------------------------------------------------

.PHONY: coverage-report coverage-report-n4 coverage-report-n64 clean_coverage ci

coverage-report:
	python merge_coverage.py

coverage-report-n4:
	python merge_coverage.py --N 4

coverage-report-n64:
	python merge_coverage.py --N 64

# ci: clean slate → full N=4 suite → PRM edge-case N values → merged report
ci: clean_coverage test-all
	@echo ""; echo "=== Running PRM edge-case tests ==="; echo ""
	$(MAKE) N=64 TESTNAME=PRM02Test SIM=$(SIM) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || true
	$(MAKE) N=32 TESTNAME=PRM03Test SIM=$(SIM) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || true
	$(MAKE) N=64 TESTNAME=PRM03Test SIM=$(SIM) PRIORITY_W=$(PRIORITY_W) CREDIT_W=$(CREDIT_W) || true
	@echo ""; echo "=== Merged coverage report ==="; echo ""
	python merge_coverage.py

clean_coverage:
	rm -rf coverage_out

# Convenience targets
.PHONY: clean_results
clean_results:
	rm -rf sim_build __pycache__ results.xml *.vcd *.fst coverage_out
