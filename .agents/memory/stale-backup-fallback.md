---
name: Stale bundled market backup
description: A short database read budget silently swaps in the bundled market snapshot; symptom is truncated overlay history and old end dates.
---

The saved market state is over 1 MB, so a sub-second read budget can miss on a normal database. A cold process then showed data/last_known_market_state.json.

**Why:** an old, one-year-overlay backup looked like real data: a comparison line appeared to start only a year back and the chart ended weeks ago.

**How to apply:** when history looks truncated or stale, check which source served it before blaming the data provider. Keep the bundled backup full-history, and let cold reads wait longer than warm ones.
