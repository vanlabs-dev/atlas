"""Block time of the chain, in one place.

Two figures, for two questions:

- The target: one block every 12 seconds, 7,200 blocks a day. The chain's
  own parameters count days this way (a limit of 7,200 blocks is "one
  day"). Use it to turn a count of blocks into days, or an amount per
  block into an amount per day.
- The measured mean: 12.015 seconds. Use it only to place a block on the
  clock where no recorded block time is near.
"""

from __future__ import annotations

BLOCK_SECONDS = 12
BLOCKS_PER_DAY = 86400 // BLOCK_SECONDS

# Measured over 1,496 panel_snapshot anchors (2026-08-31 to 2026-11-03).
# An assumption outside that range, not a chain fact.
BLOCK_SECONDS_MEASURED = 12.015
