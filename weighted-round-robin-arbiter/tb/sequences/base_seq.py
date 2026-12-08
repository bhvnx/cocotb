"""
WRRBaseSeq — foundation for all WRR sequences.

Provides helpers that individual sequences use to build stimulus:
  - send(item)         : send one WRRSeqItem through the sequencer
  - idle(n)            : drive idle stimulus for n cycles
  - set_priority(id,v) : issue a prio_upt write in one cycle
  - drive_cycle(...)   : fully specified single-cycle helper
"""

from pyuvm import uvm_sequence, ConfigDB
from cocotb.triggers import ClockCycles
from env.seq_item import WRRSeqItem


class WRRBaseSeq(uvm_sequence):

    async def body(self):
        # Subclasses override body() with their specific stimulus
        raise NotImplementedError

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def send(self, item: WRRSeqItem):
        """Send a single WRRSeqItem through the sequencer."""
        await self.start_item(item)
        await self.finish_item(item)

    async def drive_cycle(self, req=0, ack=0,
                          prio_upt=0, prio_id=0, prio=0) -> WRRSeqItem:
        """Build and send a fully specified single cycle."""
        item = WRRSeqItem()
        item.req      = req
        item.ack      = ack
        item.prio_upt = prio_upt
        item.prio_id  = prio_id
        item.prio     = prio
        await self.send(item)
        return item

    async def idle(self, cycles: int = 1):
        """Drive all-zero stimulus for 'cycles' clock cycles."""
        for _ in range(cycles):
            await self.drive_cycle()

    async def apply_req_ack(self, req: int, ack: int, cycles: int = 1):
        """Drive req and ack for 'cycles' clock cycles (prio_upt stays 0)."""
        for _ in range(cycles):
            await self.drive_cycle(req=req, ack=ack)

    async def apply_prio_upt(self, prio_id: int, prio_val: int):
        """Assert prio_upt for one cycle to update requestor prio_id's weight."""
        await self.drive_cycle(prio_upt=1, prio_id=prio_id, prio=prio_val)

    async def set_priority(self, prio_id: int, prio_val: int,
                           req: int = 0, ack: int = 0):
        """Issue a priority update strobe for one cycle."""
        await self.drive_cycle(
            req      = req,
            ack      = ack,
            prio_upt = 1,
            prio_id  = prio_id,
            prio     = prio_val,
        )

    async def init_priorities(self, priorities: list, req: int = 0):
        """
        Write a list of priorities one-by-one (index = requestor ID).
        priorities[i] = weight for requestor i.
        """
        for i, p in enumerate(priorities):
            if p is not None:
                await self.set_priority(prio_id=i, prio_val=p, req=req)
