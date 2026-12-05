# C21 – Buyer/seller (flow) candles and volume bubbles (display only)

> For Claude on `main2`. Follow `AGENTS.md`. Commit locally as `C21: …`, never push. Approved by the user (display only).

## Data
Per 1m of the session's NIFTY future (same contract as the VWAP weight): buy volume, sell volume, delta.
Volume per tick = rise of cumulative `volume_traded`. Quote rule with the prior best bid/ask (>= ask buy, <= bid sell,
inside: tick rule); no depth: tick rule. Loader from the `ticks` table; the live collector classifies the same ticks as they arrive.

## Engine `pine.flow_candles` (all thresholds PROVISIONAL; vendor rules unknown, test ~Mar 2027)
- z-scores of delta and volume over a rolling `z_len`=50 bars with flow (`z_min`=20), or vs the same time of day over
  `tod_sessions` (switch `tod_baseline`). `k`=2.0.
- BLUE: delta z >= k and close > open. BLACK: delta z <= -k and close < open.
- YELLOW: |z| >= k (`yellow_src` volume|delta, default volume as briefed) with delta against the candle, or volume z >= k with body <= `body_frac`=0.3 of range.
- PARROT-GREEN: the yellow rule on up bars when `exhaustion_green` is on.
- Bubbles: volume z bands 3/6/9/12 -> marker at the high (buying) / low (selling), size by band.
- Plot `flow_color` (kind `color`, applied to the candles in the web chart), `delta` hist (off by default), hidden buy/sell/z plots.
- Bars without futures flow stay normal colour.

## Acceptance
Unit tests: classification (quote + tick rule), colour rules on synthetic bars, no lookahead, snapshot/restore, live == loader.
`make check` green. Docs: `docs/engines/flow-candles.md`.
