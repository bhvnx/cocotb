"""
WRR Reference Model — derived purely from WRR-MAS-001 v1.2.

Spec sections implemented:
  §6.1  Priority register file
  §6.2  Credit manager (decrement on ack=1, replenish = prio+1)
  §6.3  Arbiter logic (rotating scan, one-hot + encoded grant)
  §7.1  Data-flow (always advance pointer)
  §8.2  FSM: ARBITRATION / REPLENISH states
  §10.3 Reset state
  §14.2 prio=0 requestors do not get replenished
"""


class WRRRefModel:
    # FSM state labels (§8.2)
    ARBITRATION = "ARBITRATION"
    REPLENISH   = "REPLENISH"

    def __init__(self, N: int, PRIORITY_W: int = 4, CREDIT_W: int = 8):
        self.N          = N
        self.PRIORITY_W = PRIORITY_W
        self.CREDIT_W   = CREDIT_W
        self._max_credit = (1 << CREDIT_W) - 1
        self.reset()

    # ------------------------------------------------------------------
    # §10.3 Reset/Startup Sequence
    # ------------------------------------------------------------------
    def reset(self):
        self.prio_reg  = [0] * self.N   # §10.3: priority registers cleared to 0
        self.credit_r  = [1] * self.N   # §10.3: credit registers initialized to 1
        self.pointer_r = 0              # §10.3: pointer reset to 0
        self.state     = self.ARBITRATION

    # ------------------------------------------------------------------
    # Single-cycle step
    # ------------------------------------------------------------------
    def step(self, req: int, ack: int,
             prio_upt: int, prio_id: int, prio_val: int):
        """
        Compute one rising-edge cycle.

        Args:
            req      : N-bit request vector (integer)
            ack      : 1 = downstream accepted the current grant
            prio_upt : priority-update strobe
            prio_id  : index of requestor to update
            prio_val : new priority value

        Returns:
            (gnt_w, gnt_id, state) — combinational outputs + FSM state label

        Side-effect:
            Updates self.prio_reg, self.credit_r, self.pointer_r, self.state
        """
        # §6.3 / §8.2: priority update is visible combinationally this cycle
        prio_now = list(self.prio_reg)
        if prio_upt:
            safe_id = int(prio_id) % self.N
            prio_now[safe_id] = int(prio_val) & ((1 << self.PRIORITY_W) - 1)

        # §6.3: scan from pointer for first (req[i]=1 AND credit[i]>0)
        found = False
        idx   = 0
        for k in range(self.N):
            idx = (self.pointer_r + k) % self.N
            if ((req >> idx) & 1) and (self.credit_r[idx] > 0):
                found = True
                break

        # ------------------------------------------------------------------
        # Combinational outputs
        # ------------------------------------------------------------------
        if found:
            # §6.3: grant
            gnt_id    = idx
            gnt_w     = 1 << idx
            fsm_state = self.ARBITRATION
        else:
            # §8.2 REPLENISH: no grant this cycle
            gnt_id    = 0
            gnt_w     = 0
            fsm_state = self.REPLENISH

        # ------------------------------------------------------------------
        # Sequential state update (models posedge clk)
        # ------------------------------------------------------------------
        next_credit  = list(self.credit_r)
        next_pointer = self.pointer_r
        next_prio    = list(self.prio_reg)

        if found:
            # §6.2: credit decremented only on ack=1
            if ack:
                next_credit[idx] = max(0, self.credit_r[idx] - 1)
            # §6.3 / §7.1: pointer always advances after a grant decision
            next_pointer = (idx + 1) % self.N
        else:
            # §6.2 / §8.2: replenish credits = prio+1 for each requestor
            # §14.2: prio=0 requestors stay at 0 (prio+1 = 1, but
            #        "Requestors with priority=0 do not get replenished"
            #        means their effective replenish is 0)
            for i in range(self.N):
                p = prio_now[i]
                if p == 0:
                    next_credit[i] = self.credit_r[i]  # §14.2: no replenishment, preserve existing
                else:
                    next_credit[i] = min(p + 1, self._max_credit)
            # §7.1: pointer advances after replenish decision as well
            next_pointer = (idx + 1) % self.N

        # §6.1: priority register update (sequential, on clock edge)
        if prio_upt:
            safe_id = int(prio_id) % self.N
            next_prio[safe_id] = int(prio_val) & ((1 << self.PRIORITY_W) - 1)

        # Commit next state
        self.credit_r  = next_credit
        self.pointer_r = next_pointer
        self.prio_reg  = next_prio
        self.state     = self.ARBITRATION   # §8.2: returns to ARBITRATION after refill

        return gnt_w, gnt_id, fsm_state

    # ------------------------------------------------------------------
    # Convenience helpers used by sequences and scoreboard
    # ------------------------------------------------------------------
    def any_eligible(self, req: int) -> bool:
        """True when at least one requestor has req=1 AND credit>0 (§8.2)."""
        return any(((req >> i) & 1) and (self.credit_r[i] > 0)
                   for i in range(self.N))

    def snapshot(self) -> dict:
        """Return a copy of internal state for assertion helpers."""
        return {
            "prio_reg" : list(self.prio_reg),
            "credit_r" : list(self.credit_r),
            "pointer_r": self.pointer_r,
            "state"    : self.state,
        }
