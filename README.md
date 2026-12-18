# polars-execution-lab

**One execution-analytics engine, written once in Polars, run from both Rust and Python — proven identical on the same market-data replay.**

Crypto trading desks measure execution the same way equities desks do: against
**VWAP** and **TWAP** benchmarks, by **order-flow imbalance** (which side of the
book drove the trades), by **top-of-book and L2 depth microstructure** (spread,
microprice, resting depth, depth imbalance, top-of-book queue size, the cost of
**sweeping** the book, and the impact coefficient the book's own sweep costs
imply), by the **market impact** a schedule pays for the size it takes, by the
**execution schedule** that impact and timing risk together imply, by
**implementation shortfall** versus the price when the order arrived, and by
how much of that shortfall the impact model was always going to charge, and by
whether the schedule that was actually run beat the simple benchmarks it could
have been — and by whether that verdict survives the impact coefficient it was
priced with. This project builds that measurement
engine over live crypto tick, quote, and order-book data — the aggregations and
benchmarks are expressed **once** with
the [Polars](https://pola.rs) query engine and executed **natively in Rust** (the
compiled hot path) and **in Python** (the research and evaluation layer). A
cross-language test asserts the two produce **byte-identical** summaries, so
"prototype in Python, ship in Rust" carries zero logic drift. (Results are
rounded to 8 decimals; how many of those decimals are meaningful depends on
magnitude — see the disclaimer.)

It is deliberately shaped like a slice of what an onchain market-data / execution
firm (e.g. [LO:TECH](https://lo.tech)) operates: live market data, deterministic
**websocket replay**, and an execution-algorithm suite (VWAP / TWAP / POV) with
transaction-cost analytics.

---

## Architecture

```mermaid
flowchart LR
    subgraph ingest[Market data]
        CB[Coinbase WebSocket<br/>trades + ticker + level2, auto-reconnect]
        SYN[Synthetic generator<br/>deterministic]
    end
    CB -->|normalize| RP[(NDJSON replay<br/>canonical ticks)]
    CB -->|normalize| QRP[(NDJSON replay<br/>top-of-book quotes)]
    CB -->|reconstruct L2| BRP[(NDJSON replay<br/>order-book levels)]
    SCHED[Execution schedule<br/>participation slices] --> IRP[(NDJSON replay<br/>impact slices)]
    FILLS_IN[Realised fills<br/>participation + realised cost] --> CRP[(NDJSON replay<br/>calibration samples)]
    SYN --> RP
    SYN --> QRP
    SYN --> BRP
    SYN --> CRP

    subgraph engine[Shared Polars engine - defined once]
        direction TB
        RUST["Rust crate - execution.rs, quote.rs, depth.rs, impact.rs<br/>polars crate - compiled hot path"]
        PY["Python - xexeclab/engine.py<br/>polars bindings - research layer"]
    end

    RP --> RUST
    RP --> PY
    QRP --> RUST
    QRP --> PY
    BRP --> RUST
    BRP --> PY
    IRP --> RUST
    IRP --> PY
    CRP --> RUST
    CRP --> PY

    RUST --> BENCH[VWAP / TWAP / OHLCV bars<br/>order-flow imbalance]
    PY --> BENCH
    RUST --> BOOK[Quote microstructure<br/>spread / microprice / book imbalance]
    PY --> BOOK
    RUST --> DEPTH[L2 depth microstructure<br/>resting depth / depth imbalance / spread]
    PY --> DEPTH
    RUST --> QUEUE[Queue position<br/>touch size / fill-priority imbalance]
    PY --> QUEUE
    RUST --> GRID[Book grid<br/>what thinning hides - per spacing, across books, at each start]
    PY --> GRID
    RUST --> SWEEP[Book sweep<br/>taker VWAP / slippage / fill ratio]
    PY --> SWEEP
    RUST --> CURVE[Sweep cost curve<br/>impact coefficient fitted from the book]
    PY --> CURVE
    RUST --> IMPACT[Market-impact curve<br/>Almgren-Chriss temporary + permanent]
    PY --> IMPACT
    RUST --> SCHED[Execution schedule<br/>impact vs timing risk — urgency search]
    PY --> SCHED
    RUST --> SF[Post-trade attribution<br/>realised vs modelled vs residual]
    PY --> SF
    RUST --> CF[Counterfactual scheduling<br/>realised vs TWAP vs volume]
    PY --> CF
    RUST --> SENS[Coefficient sensitivity<br/>does the verdict survive the calibration?]
    PY --> SENS
    RUST --> POV[Volume-following plan<br/>allocation read out of the capture]
    PY --> POV
    POV --> BT[Out-of-sample backtest<br/>plan from one session, priced on the next]
    BT --> FC[Pooled forecast<br/>several sessions pooled, recency-weighted, vs the last one]
    RUST --> STREAM[Streamed session<br/>bounded memory — the file is never held]
    PY --> STREAM
    RUST --> CALIB[Impact calibration<br/>fit coef + perm_coef — OLS or robust Huber + ridge]
    PY --> CALIB
    PY --> FILLS["Execution sim - POV / TWAP<br/>market impact, shortfall, slippage"]

    BENCH -.->|assert identical| EQ{{Cross-language<br/>equivalence test}}
    BOOK -.->|assert identical| EQ
    DEPTH -.->|assert identical| EQ
    SWEEP -.->|assert identical| EQ
    CURVE -.->|assert identical| EQ
    IMPACT -.->|assert identical| EQ
    SCHED -.->|assert identical| EQ
    SF -.->|assert identical| EQ
    CF -.->|assert identical| EQ
    SENS -.->|assert identical| EQ
    POV -.->|assert identical| EQ
    BT -.->|assert identical| EQ
    FC -.->|assert identical| EQ
    STREAM -.->|assert identical| EQ
    CALIB -.->|assert identical| EQ

    style engine fill:#0f172a,stroke:#38bdf8,color:#e2e8f0
    style EQ fill:#134e4a,stroke:#2dd4bf,color:#e2e8f0
```

The **replay file is the contract** between languages: the same NDJSON bytes
drive both engines, which is what makes the equivalence guarantee meaningful and
every benchmark reproducible.

---

## Run it

Two toolchains: a Python venv for the analytics/CLI and `cargo` for the Rust
engine. Everything below runs from the repo root.

```bash
# --- Python engine -------------------------------------------------
uv venv && uv pip install -e ".[dev]"

# analytics over the checked-in sample replay
uv run xexeclab summary --input data/sample_ticks.ndjson --bucket-ms 1000
uv run xexeclab eval    --input data/sample_ticks.ndjson --algo pov --side buy --qty 1.0 --participation 0.2

# top-of-book microstructure (spread / microprice / book imbalance)
uv run xexeclab book    --input data/sample_quotes.ndjson

# L2 depth microstructure (resting depth / depth imbalance / spread)
uv run xexeclab depth   --input data/sample_book.ndjson

# top-of-book queue position (touch size / fill-priority imbalance)
uv run xexeclab queue   --input data/sample_book.ndjson

# what thinning a full-rate book to a time grid hides (depth and queue at each spacing)
uv run xexeclab book-grid --input data/real/btc_usd_d6_book_full.ndjson --every-grid 0.25,0.5,1,2,5,10

# one grid over several full-rate books: which spacings keep the queue's side on every one
uv run xexeclab book-grid-across --input data/real/btc_usd_d5_book_full.ndjson,data/real/btc_usd_d6_book_full.ndjson,data/real/btc_usd_d7_book_full.ndjson,data/real/btc_usd_d8_book_full.ndjson,data/real/btc_usd_d9_book_full.ndjson,data/real/btc_usd_d10_book_full.ndjson,data/real/btc_usd_d11_book_full.ndjson --every-grid 0.25,0.5,1,2,5,10

# each spacing started ten ways across itself: does the queue's side depend on where the grid began
uv run xexeclab book-grid-phase --input data/real/btc_usd_d7_book_full.ndjson --every-grid 0.25,0.5,1,2,5,10 --phases 10

# the same starts on every book at once: which spacings hold on all of them at every start
uv run xexeclab book-grid-phase-across --input data/real/btc_usd_d5_book_full.ndjson,data/real/btc_usd_d6_book_full.ndjson,data/real/btc_usd_d7_book_full.ndjson,data/real/btc_usd_d8_book_full.ndjson,data/real/btc_usd_d9_book_full.ndjson,data/real/btc_usd_d10_book_full.ndjson,data/real/btc_usd_d11_book_full.ndjson,data/real/btc_usd_d12_book_full.ndjson,data/real/btc_usd_d13_book_full.ndjson,data/real/btc_usd_d14_book_full.ndjson,data/real/btc_usd_d15_book_full.ndjson,data/real/btc_usd_d16_book_full.ndjson,data/real/btc_usd_d17_book_full.ndjson,data/real/btc_usd_d18_book_full.ndjson,data/real/btc_usd_d19_book_full.ndjson,data/real/btc_usd_d20_book_full.ndjson,data/real/btc_usd_d21_book_full.ndjson,data/real/btc_usd_d22_book_full.ndjson,data/real/btc_usd_d23_book_full.ndjson,data/real/btc_usd_d24_book_full.ndjson,data/real/btc_usd_d25_book_full.ndjson,data/real/btc_usd_d26_book_full.ndjson,data/real/btc_usd_d27_book_full.ndjson,data/real/btc_usd_d28_book_full.ndjson,data/real/btc_usd_d29_book_full.ndjson,data/real/btc_usd_d30_book_full.ndjson,data/real/btc_usd_d31_book_full.ndjson,data/real/btc_usd_d32_book_full.ndjson,data/real/btc_usd_d33_book_full.ndjson,data/real/btc_usd_d34_book_full.ndjson,data/real/btc_usd_d35_book_full.ndjson,data/real/btc_usd_d36_book_full.ndjson,data/real/btc_usd_d37_book_full.ndjson,data/real/btc_usd_d38_book_full.ndjson,data/real/btc_usd_d39_book_full.ndjson,data/real/btc_usd_d40_book_full.ndjson,data/real/btc_usd_d41_book_full.ndjson,data/real/btc_usd_d42_book_full.ndjson,data/real/btc_usd_d43_book_full.ndjson,data/real/btc_usd_d44_book_full.ndjson,data/real/btc_usd_d45_book_full.ndjson,data/real/btc_usd_d46_book_full.ndjson,data/real/btc_usd_d47_book_full.ndjson,data/real/btc_usd_d48_book_full.ndjson,data/real/btc_usd_d49_book_full.ndjson --every-grid 0.25,0.5,1,2,5,10 --phases 10

# cost of sweeping a marketable order through the L2 book (realised VWAP / slippage)
uv run xexeclab sweep   --input data/sample_book.ndjson --side buy --size 2.0

# fit the impact coefficient to the book's own sweep costs across a size ladder
uv run xexeclab curve   --input data/sample_book.ndjson --side buy --sizes 0.5,1.0,2.0,3.0

# two-term Almgren-Chriss market-impact cost curve (temporary sqrt + permanent linear)
uv run xexeclab impact  --input data/sample_impact.ndjson --coef-bps 10 --perm-coef-bps 5

# choose the cheapest execution trajectory: impact against timing risk
uv run xexeclab schedule --slices 6 --total-size 3 --slice-volume 2 \
                         --coef-bps 25 --perm-coef-bps 5 --sigma-bps 8

# attribute what an execution actually paid: realised vs the cost its size implied
uv run xexeclab shortfall --input data/sample_fills.ndjson --parent-qty 3.5 \
                          --arrival 30000 --coef-bps 25 --perm-coef-bps 5

# and ask whether that schedule was worth anything: realised vs TWAP vs volume
uv run xexeclab counterfactual --input data/sample_fills.ndjson --arrival 30000 \
                               --coef-bps 25 --perm-coef-bps 5

# ...and whether that verdict survives the coefficient it was priced with
uv run xexeclab sensitivity --input data/sample_fills.ndjson --arrival 30000 \
                            --coef-grid 10,15,20,25,30 --perm-coef-bps 5

# plan the parent order against the volume the capture actually traded, not a
# flat assumption (participation is constant by construction; it tracks the VWAP)
uv run xexeclab pov-plan --input data/sample_ticks.ndjson --parent-qty 0.2 --cap 0.25 \
                         --coef-bps 25 --perm-coef-bps 5

# ...then hold that plan to the next session: what the volume forecast cost, and
# whether the real volume pushed any bucket over the cap -- plus two ways of
# staying inside it: a `capped` replay that defers the excess to later slots, and
# a `spread` that re-shapes the whole plan to fit and so fills more of the parent
uv run xexeclab pov-backtest --plan-input data/sample_ticks.ndjson \
                             --input data/sample_ticks_next.ndjson \
                             --parent-qty 0.2 --cap 0.25 --coef-bps 25 --perm-coef-bps 5

# ...and forecast from more than one session: plan on the pooled volume profile
# of the history, scored against the most recent session alone and the oracle --
# both plans also reported under the cap, deferred and re-shaped, as pov-backtest,
# and `capped_improvement` re-prices what pooling was worth inside that cap
uv run xexeclab pov-forecast --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                             --input data/sample_ticks_third.ndjson \
                             --parent-qty 0.2 --cap 0.25 --coef-bps 25 --perm-coef-bps 5

# ...and lean the pool towards the recent sessions when the profile is drifting:
# a session two half-lives back carries a quarter of yesterday's weight
uv run xexeclab pov-forecast --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                             --input data/sample_ticks_third.ndjson --half-life 1.5 \
                             --parent-qty 0.2 --cap 0.25 --coef-bps 25 --perm-coef-bps 5

# ...and, if the desk can price it, say what missing a unit of the parent costs:
# `net_bps` then charges each capped comparison for the quantity it did not fill.
# Omit the flag and `net_bps` is null -- the engine has no rate of its own.
uv run xexeclab pov-forecast --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                             --input data/sample_ticks_third.ndjson --shortfall-bps 40 \
                             --parent-qty 0.2 --cap 0.14 --coef-bps 25 --perm-coef-bps 5

# ...and, if it cannot, read `breakeven_bps` instead: the rate at which the gain
# and the missed quantity cancel. This session's volume collapses after the first
# second, so the cap really does leave a remainder -- the pooled plan is 0.406 bps
# cheaper per unit filled and misses 0.0228 more, and the two tie at 3.57 bps
uv run xexeclab pov-forecast --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                             --input data/sample_ticks_thin.ndjson \
                             --parent-qty 0.2 --cap 0.25 --coef-bps 25 --perm-coef-bps 5

# ...and read that rate as a shape rather than a number: the cap is the desk's own
# parameter, so a threshold quoted at one cap is quoted at an arbitrary point.
# Swept across the grid the bar runs 3.57 bps at a 25% cap up to 7.73 bps at 10% --
# a desk that reads only the loosest point understates its own threshold twofold
uv run xexeclab pov-sweep --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                          --input data/sample_ticks_thin.ndjson --cap-grid 0.05,0.1,0.15,0.2,0.25 \
                          --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5

# ...then sweep the other parameter, the one nobody owns. The cap is the desk's
# choice; the pooling half-life is a guess -- nothing in this repo fits it. On the
# very settings above, pooling is worth +0.41 bps at the default half-life of 0
# (equal weights) and **-0.05 bps at a half-life of 0.25 sessions**: sign_stable
# comes back false, so the sign of the headline was decided by the default
uv run xexeclab pov-hl-sweep --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                             --input data/sample_ticks_thin.ndjson --half-life-grid 0.25,0.5,1,2,4 \
                             --parent-qty 0.2 --cap 0.25 --coef-bps 25 --perm-coef-bps 5

# ...and sweep both at once: one half-life sweep per cap. Three of these five caps
# keep their sign at every half-life, one is inert, and the one that flips is
# 0.25, the cap the headline above was quoted at. The grid reports stability and
# never a best cell
uv run xexeclab pov-stability --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                              --input data/sample_ticks_thin.ndjson --cap-grid 0.05,0.1,0.15,0.2,0.25 \
                              --half-life-grid 0.25,0.5,1,2,4 \
                              --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5

# ...and run that grid once per session, each taking a turn as the one held out.
# Same arguments; the last fold is the command above. Only three of the five caps
# read the same in every fold, and one of those is the inert one
uv run xexeclab pov-holdout --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson \
                            --input data/sample_ticks_thin.ndjson --cap-grid 0.05,0.1,0.15,0.2,0.25 \
                            --half-life-grid 0.25,0.5,1,2,4 \
                            --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5

# ...and the version a desk could have run: each session forecast only from the
# ones before it. Captures oldest first -- the order is checked against their
# timestamps. The two steps share one verdict, and it is the inert one
uv run xexeclab pov-walkforward \
    --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson,data/sample_ticks_third.ndjson \
    --input data/sample_ticks_thin.ndjson --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5
# ...or hold every step to the two captures before it, so the steps are like for
# like. Every verdict is the same; the thin capture's loss is 8-12x deeper
uv run xexeclab pov-walkforward \
    --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson,data/sample_ticks_third.ndjson \
    --input data/sample_ticks_thin.ndjson --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5 --window 2
# ...or run the walk at every window the captures allow and read what moved.
# Every cap reads the same along both walks, only the inert one on a verdict,
# and the thin capture's figure shifts by up to 0.39 bps
uv run xexeclab pov-window-sweep \
    --history data/sample_ticks.ndjson,data/sample_ticks_next.ndjson,data/sample_ticks_third.ndjson \
    --input data/sample_ticks_thin.ndjson --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5
# ...and the same sweep over six recorded sessions: 1,916 real BTC-USD trades,
# ten minutes of Coinbase's feed in 100-second slices (see data/real/README.md).
# The 25% cap gains at every step of every walk; the other four change sign
R=data/real/btc_usd
uv run xexeclab pov-window-sweep \
    --history ${R}_1.ndjson,${R}_2.ndjson,${R}_3.ndjson,${R}_4.ndjson,${R}_5.ndjson \
    --input ${R}_6.ndjson --bucket-ms 10000 --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5
# ...and walked across both recorded days, each session scored from the six
# before it, so day two's first session is judged on day one alone.
# That cap is no longer settled: the newest session is unstable at every cap
D1=$(echo ${R}_{1..6}.ndjson | tr ' ' ,); D2=$(echo ${R}_d2_{1..5}.ndjson | tr ' ' ,)
uv run xexeclab pov-walkforward --history $D1,$D2 --input ${R}_d2_6.ndjson \
    --window 6 --bucket-ms 10000 --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --parent-qty 0.2 --coef-bps 25 --perm-coef-bps 5
# ...and day one again, with each step's parent sized from its own history:
# 8.5% of the mean session behind it, which is 0.2 BTC on average. Nothing
# settles -- day one's 25% result came from a fixed size on uneven sessions
uv run xexeclab pov-window-sweep \
    --history ${R}_1.ndjson,${R}_2.ndjson,${R}_3.ndjson,${R}_4.ndjson,${R}_5.ndjson \
    --input ${R}_6.ndjson --bucket-ms 10000 --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --parent-share 0.085 --coef-bps 25 --perm-coef-bps 5
# ...and at every share from 5% to 60%: no cap settles at any of them, and
# the newest session's verdict turns with the share
uv run xexeclab pov-share-sweep \
    --history ${R}_1.ndjson,${R}_2.ndjson,${R}_3.ndjson,${R}_4.ndjson,${R}_5.ndjson \
    --input ${R}_6.ndjson --bucket-ms 10000 --cap-grid 0.05,0.1,0.15,0.2,0.25 \
    --half-life-grid 0.25,0.5,1,2,4 \
    --share-grid 0.05,0.085,0.15,0.3,0.6 --coef-bps 25 --perm-coef-bps 5

# the same session benchmarks, folded out of the capture without ever holding it
# (chunk_rows sets the memory, not the answer; peak_rows_in_memory reports the bound)
uv run xexeclab stream  --input data/sample_ticks.ndjson --chunk-rows 4

# fit the impact coefficients from realised fills (participation + realised cost per child)
uv run xexeclab calibrate --input data/sample_calibration.ndjson
# robust fit: Huber down-weights outlier fills; ridge stabilises a thin design
uv run xexeclab calibrate --input data/sample_calibration_noisy.ndjson --huber-delta 3
uv run xexeclab calibrate --input data/sample_calibration.ndjson --ridge-lambda 0.01
# ...or generate a synthetic realised-fill replay from known coefficients and recover them
uv run xexeclab synth-calibration --out out/fills.ndjson --coef-bps 10 --perm-coef-bps 20 --noise-bps 0.5
uv run xexeclab calibrate --input out/fills.ndjson
# ...inject outlier fills, then watch OLS blow out while the robust fit holds
uv run xexeclab synth-calibration --out out/noisy.ndjson --outlier-frac 0.1 --outlier-bps 80
uv run xexeclab calibrate --input out/noisy.ndjson                 # OLS: dragged off
uv run xexeclab calibrate --input out/noisy.ndjson --huber-delta 3 # robust: holds

# execution sim with temporary (linear|sqrt) and permanent market-impact terms
uv run xexeclab eval    --input data/sample_ticks.ndjson --algo pov --side buy --qty 1.0 --participation 0.2 --impact-bps 50 --impact-model sqrt --perm-impact-bps 10

# capture real live market data from Coinbase (no API key needed)
uv run xexeclab ingest        --product BTC-USD --out out/btc.ndjson       --max-trades 500 --event-log out/events.jsonl
uv run xexeclab ingest-quotes --product BTC-USD --out out/btc_quotes.ndjson --max-quotes 500      # auto-reconnects
uv run xexeclab ingest-book   --product BTC-USD --out out/btc_book.ndjson   --max-snapshots 500 --levels 10  # reconstructs L2, backfills on reconnect
# ...or bound a capture by exchange time instead of a count: ten minutes is ten
# minutes whether the market prints 2,000 trades in it or 6,000
uv run xexeclab ingest        --product BTC-USD --out out/btc.ndjson        --seconds 610
uv run xexeclab ingest-quotes --product BTC-USD --out out/btc_quotes.ndjson --seconds 610
uv run xexeclab ingest-book   --product BTC-USD --out out/btc_book.ndjson   --seconds 130 --levels 10
# ...a deep book over a whole run: every update is applied, one snapshot in
# five seconds is written, so fifty levels for ten minutes stay a small file
uv run xexeclab ingest-book   --product BTC-USD --out out/btc_book.ndjson   --seconds 610 --levels 50 --every 5
# ...or every change at the full rate, for a short stretch: without --every a
# snapshot is written only when the recorded levels moved
uv run xexeclab ingest-book   --product BTC-USD --out out/btc_book.ndjson   --seconds 30 --levels 50
uv run xexeclab summary --input out/btc.ndjson
uv run xexeclab depth   --input out/btc_book.ndjson
# ...or the book recorded beside day three: a 0.2 BTC buy swept at once fits
# the top ten levels in 1,279 of 1,431 snapshots, and 2 BTC in none
uv run xexeclab sweep   --input data/real/btc_usd_d3_1_book.ndjson --side buy --size 0.2
# ...and the fifty-level book beside day four, where 5 BTC fills every time
uv run xexeclab sweep   --input data/real/btc_usd_d4_book.ndjson   --side buy --size 5

# --- Rust engine ---------------------------------------------------
cargo run --release --bin xexec -- summary --input data/sample_ticks.ndjson --bucket-ms 1000

# --- prove the two agree -------------------------------------------
cargo build --release
XEXEC_BIN=target/release/xexec uv run pytest -m equivalence
```

---

## Why this stack

| Choice | Rationale |
|---|---|
| **Polars** | One columnar engine with a first-class API in *both* Rust and Python. The bar aggregation and benchmarks are the same lazy expressions on each side, so there is a single source of truth for the maths — not a Rust implementation and a drifting Python re-implementation. |
| **Rust** for the hot path | Compiled, allocation-lean, embeddable. This is the code you would put next to a live feed; the Python mirror is where you prototype and evaluate. |
| **Python** for research | The fill simulation, transaction-cost analytics, and evaluation live where iteration is fastest, over the identical engine. |
| **Coinbase WS** | Genuinely live, tick-level, ungated market data (no API key for market data) — the one free source that makes execution-algorithm analytics *real* rather than illustrative. |
| **NDJSON replay** | A dead-simple, diffable, language-neutral contract. It is the websocket-replay primitive and doubles as the deterministic CI/backtest source. A **Parquet** sink (`xexeclab convert`) is available for large captures where columnar storage pays off. |

## Operational characteristics

- **Deterministic replay**: identical bytes → identical benchmarks, every run,
  both languages.
- **Cross-language equivalence** is enforced in CI, not just documented.
- **Structured observability**: ingest emits a JSONL event log
  (`ingest_start` / `ingest_progress` / `ingest_complete`, and per-reconnect
  `ingest_reconnect` / `quote_ingest_reconnect` / `book_ingest_reconnect` when a
  live feed drops and resumes) with a documented schema (see
  `python/xexeclab/events.py`).
- **Resilient live capture**: the trade, quote and L2-book collectors
  auto-reconnect to the Coinbase feed and resume. A resumed trade capture skips
  the trade the exchange replays on resubscribe if it is already on disk; on
  reconnect the book is re-seeded from a fresh snapshot (backfill); and each
  reconnect is logged so discontinuities are visible. All three collectors are
  tested offline against a scripted feed.
- **Bar width is a parameter** (`--bucket-ms`); benchmarks scale to any horizon.
- CI runs two jobs: Rust (`fmt` + `clippy -D warnings` + `test`) and Python on
  Polars 2.x (`ruff` + `pytest` + the equivalence tests that build the Rust
  binary).

## Evaluation

`xexeclab eval` is the quantitative check: it runs POV and TWAP schedules
against the replay and scores each on **slippage versus the session VWAP
benchmark** and **implementation shortfall versus the arrival price**, both in
basis points — the same transaction-cost lens a desk uses to grade an algo.

`xexeclab calibrate` is a second quantitative check on the model itself: it fits
the two Almgren-Chriss impact coefficients to realised fills by least squares and
reports `r_squared` and `rmse_bps`, so how well the two-term model explains
observed costs is a measured number, not an assumption. Real fill logs carry the
occasional bad print, so `--huber-delta` switches the fit to **robust**
(iteratively reweighted least squares): a single fat-finger fill that sends the
plain fit to nonsense — on the checked-in noisy replay OLS blows out to
`coef≈80 / perm≈-24` (a *negative* permanent impact) — is bounded by the Huber
weights, keeping the robust fit near the true `10 / 20`. `--ridge-lambda` adds an
L2 penalty that stabilises a thin, single-participation-level design that plain
least squares refuses.

## Testing

```bash
uv run pytest                                  # Python engine + fills
cargo test --release                           # Rust engine
XEXEC_BIN=target/release/xexec uv run pytest -m equivalence   # both agree
```

---

## Honest disclaimer

This is a **market-data and execution-analytics** project, not a trading system.

- The execution algorithms (POV, TWAP) are **simulated over historical bars**.
  Each child order fills at its bar's VWAP, optionally adjusted by the two-term
  Almgren-Chriss market-impact model: a **temporary** cost (`--impact-bps` with
  `--impact-model linear` or the concave `sqrt` law) that resets each bar, and a
  **permanent** drift (`--perm-impact-bps`) that accumulates as the schedule walks
  the mid away for good. There is still **no order routing** to any venue. It
  measures *schedule quality*, not live execution, and must not be used to trade.
  Both impact terms are single coefficients; **`xexeclab calibrate` fits them from
  a desk's own realised fills** (participation and realised cost per child) by
  ordinary least squares, reporting the fit's `r_squared` and `rmse_bps`. A
  **robust** variant (`--huber-delta` for Huber down-weighting, `--ridge-lambda`
  for L2 regularisation) defends against outlier fills and thin designs — note
  Huber *bounds* a bad print's influence, it does not reject it, so under
  one-sided contamination the robust fit is much closer to the truth than OLS but
  not exactly on it. The fit is only as trustworthy as the realised costs fed in,
  and it calibrates the two-coefficient Almgren-Chriss model rather than
  discovering the model — so the coefficients still need sensible fills behind
  them before the numbers mean anything absolute.
- **Market making and smart order routing** — parts of what a real execution
  firm does — are out of scope here; only the market-data and post-trade
  analytics slice is built.
- Live data comes from Coinbase's public feed; availability and rate limits are
  the exchange's. The checked-in `data/sample_ticks.ndjson`,
  `data/sample_quotes.ndjson`, and `data/sample_book.ndjson` let every command
  and test run with no network. The `data/sample_*` files are written by hand
  to make each command's point on a few rows. `data/real/` holds two hundred
  and ninety-four recorded sessions — forty-nine ten-minute runs of consecutive BTC-USD trades on
  different days, 1,916, 5,248, 1,986, 938, 2,425, 1,738, 2,778, 2,987, 2,355, 3,042, 1,882, 3,049, 5,228, 3,288, 2,794, 2,963, 3,092, 3,003, 6,548, 9,128, 45,718, 9,193, 7,636, 6,272, 5,121, 9,841, 25,400, 13,311, 5,287, 4,095, 4,333, 7,322, 4,561, 6,252, 7,995, 13,258, 106,103, 9,960, 15,790, 8,725, 8,291, 5,065, 5,701, 4,907, 7,466, 7,063, 14,130, 8,460 and 23,775 of them —
  plus 100 seconds of recorded quotes and forty-seven recorded books. They are real but are not a sample
  of a market: see `data/real/README.md`. The day-three book keeps ten levels
  a side, which averaged 0.66 BTC on the ask: a 2 BTC sweep runs off it in
  every snapshot, so its cost there is a floor. The day-four book keeps fifty,
  sampled every five seconds, and fills 5 BTC on either side every time.
  **How deep the file is changes the fitted coefficient.** `curve` divides by
  the depth recorded, so on the same day-four snapshots it fits 1.744 bps from
  all eight sizes at fifty levels and 0.483 bps from the three that fill at
  ten. The 0.085 bps fitted on the ten-level day-three book is the same kind
  of floor. Neither is in the units of `--coef-bps`, which is set against
  traded volume. **A five-second grid keeps the depth and loses the touch.**
  The third book is thirty seconds of fifty levels at the full update rate,
  330 snapshots. The six a five-second grid keeps from it fit a curve
  coefficient within 4% of the full-rate one. Their average spread is a
  quarter of the full-rate figure, though, and their queue imbalance has the
  opposite sign. Record the touch at the full rate. **No grid spacing keeps
  the touch.** `book-grid` thins a full-rate book to each spacing on a grid
  and reports depth and queue at each beside the book as recorded, with the
  spread ratio and whether the queue imbalance kept its side. On the day-five
  book and a second one from day six, from a quarter second to ten, the spread
  a grid sees does not settle as the grid tightens: it runs more than twice the
  full-rate figure at one spacing and under half of it at another on both
  days. The depth imbalance stays within 0.035 to five seconds. The queue
  keeps its side at every spacing on day six and loses it from five seconds
  on day five, so a spacing that held on one day is no evidence for the next.
  The command names no best spacing. **A third book takes three held spacings
  away.** `book-grid-across` runs one grid over several full-rate books and
  reports, per spacing, how many keep their queue's side, the spread-ratio
  range and the widest depth-imbalance drift. Days five and six keep their
  side together at four spacings of six. Day seven's queue sits almost level
  (+0.017) and flips at a quarter second, so across all three books one
  spacing holds (half a second), and its spread still runs 1.04 to 1.20 of
  each book's own. Day seven's depth imbalance also drifts 0.043 at five
  seconds, past the 0.035 the first two books stayed within. How many
  spacings hold depends on which books were recorded, so the count is a
  property of the sample, not of the market. **A fourth book takes nothing
  away, and one book took three.** Day eight's queue rests on the bid
  (+0.114) and keeps its side to five seconds, so across four books the same
  half second still holds. `held_without` reports, per book, how many
  spacings hold with that book left out: without day seven four do; without
  day five, two; without day six or day eight, one. Day eight's depth
  imbalance also drifts 0.044 at five seconds, so passing 0.035 was not day
  seven's alone. **A book that never flips still leaves one spacing, and
  the losers are named.** Day nine's queue rests deep on the ask (-0.536) and
  keeps its side at every spacing, at a one-cent spread throughout, so across
  five books the half second still holds and nothing else does.
  `sign_lost_by` lists, per spacing, the books that lose their side: day
  seven alone at a quarter second, one and two seconds; day five alone at
  five; days five and eight together at ten. A spacing lost by one book is
  the one that book's absence frees, which is what `held_without` counts; a
  spacing lost by two is freed by neither. **Most of those losses depend on
  where the grid started.** Every figure above comes from a grid that opens on
  the book's first snapshot. `book-grid-phase` starts each spacing several ways
  across itself. On six books at ten starts, 24 of the 36 book-and-spacing
  verdicts held at every start, one was lost at every start (day seven at a
  quarter second) and 11 depended on the start; three reported above as flips
  (day five at 5 and 10 s, day eight at 10 s) are kept by most starts. Day ten's
  queue keeps its side at every start of every spacing, as day nine's does. The
  half second is still the one spacing held everywhere, on thirty seconds of
  each of six mornings. Ten starts is a sample as well: a spacing held here is
  one no start tried has lost, and day eight's one and two seconds pass all of
  four starts and lose one of ten. **Read at every start, one book takes one
  spacing away, not three.** `book-grid-phase-across` runs those starts on
  every book at once. A seventh book, day eleven's (queue -0.699 on the ask,
  kept at every spacing and every start), still leaves the half second held,
  and at every start too, so `held_spacings` and
  `first_phase_held_spacings` are both 1. But `held_without`, read at the first
  start, is `[2, 1, 4, 1, 1, 1, 1]`; at every start it is
  `[1, 1, 2, 1, 1, 1, 1]`. Day seven alone takes one spacing away, not three,
  and leaving out day five frees nothing: what each book was blamed for above
  was partly where the grid began. **A split is mostly held, not a coin
  toss.** `kept_starts` counts, per spacing, the book-and-start pairs that keep
  the side, out of `starts_run`. An eighth book, the first recorded in the
  evening (day twelve, queue -0.039, nearly level, one flip at five seconds),
  splits four spacings and takes none away: the half second is still the one
  held, and `held_without` is `[1, 1, 2, 1, 1, 1, 1, 1]`. Of 80 pairs per
  spacing, the half second keeps all 80 and the least kept, ten seconds, still
  keeps 64 (`[70, 80, 68, 67, 65, 64]`). Every split here is four fifths held or
  more. **But a mostly kept total can hide one book that mostly loses.**
  `most_missed` reports, per spacing, the most starts any one book loses the
  side at, and `most_missed_book` the first book losing that many. A ninth
  book (day thirteen, queue -0.425 on the ask, never flipped) keeps its side
  at every spacing and start, so the pairs read `[80, 90, 78, 77, 75, 74]` of
  90. `most_missed` is `[10, 0, 6, 7, 4, 4]`, though, and day seven is the
  weakest book at four of the five split spacings: at two seconds it keeps
  only 3 of its 10 starts. **Nor does the weakest book miss alone.**
  `next_most_missed` is the most starts any other book loses the side at. On
  these nine books, and on ten with a tenth (day fourteen, queue +0.072 on the
  bid, kept at every first start, split from two seconds), it is
  `[0, 0, 5, 5, 4, 4]`. Day seven stands alone only at a quarter second, where
  it loses every start; at one and two seconds a runner-up misses five, and at
  five and ten seconds one ties. **Nor would leaving the weakest book out make
  a wide grid safe.** `kept_without_weakest` of `run_without_weakest` is the
  pair count with `most_missed_book` set aside. On ten books the rest keep
  `[90, 90, 84, 83, 78, 74]` of 90. An eleventh book (day fifteen, a Monday,
  queue +0.143 on the bid, kept at every first start, split from two seconds)
  brings the misses to `[10, 0, 12, 16, 19, 24]`, and the weakest book's share
  falls as the spacing widens: all of them at a quarter second, half at one
  second, a sixth at ten. **A wide grid loses the side on many books a little,
  not on one book a lot.** `half_missed_by` is the fewest books whose misses
  make up at least half of the total, taking the books with the most first. A
  twelfth book (day sixteen, the next morning, queue +0.144 on the bid, kept at
  every first start, split from two seconds) brings the misses to
  `[10, 0, 12, 17, 22, 28]` and `half_missed_by` to `[1, 0, 1, 2, 3, 4]`: one
  book holds half the misses at a quarter second and at one second, four do at
  ten. **And a wide grid loses only the fainter sides.**
  `strongest_side_missed` is the clearest full-rate queue imbalance of any book
  that loses its side at some start. A thirteenth book (day seventeen, a
  Wednesday morning, queue +0.637 on the bid, kept at every spacing from every
  start) adds no misses, and on thirteen books it reads
  `[0.017, 0, 0.114, 0.144, 0.170, 0.297]`: it grows with the spacing, and the
  five books whose side is clearer than 0.297 (0.425 and up) never lose it. A
  grid can be trusted for the side of a book that leans hard; how hard is enough
  is measured on thirteen books, not proven. **Side strength alone nearly
  separates the books a grid keeps from those it loses.** `faintest_side_held`
  is the faintest full-rate queue imbalance of any book that keeps its side at
  every start. A fourteenth book (day eighteen, a Thursday morning, queue
  +0.536 on the bid, kept at every spacing from every start) adds no misses,
  and on fourteen books at ten starts it reads
  `[0.039, 0.017, 0.072, 0.170, 0.297, 0.425]`. That is above
  `strongest_side_missed` at every spacing but one second, where day fourteen
  (0.072) keeps its side and day eight (0.114) loses it at some start. From two
  seconds up, each spacing's faintest kept side is the next one's strongest
  lost. At four starts the two overlap at one, two and five seconds, so fewer
  starts blur the line. It is measured on fourteen books, not proven.
  `held_no_clearer` counts the books in that overlap: the books kept at every
  start whose side is no clearer than `strongest_side_missed`, 0 exactly when
  side strength separates. A fifteenth book (day nineteen, a Friday morning,
  queue -0.328 on the ask) keeps its side everywhere but ten seconds, where two
  of ten starts lose it. That lifts the strongest side lost there to 0.328,
  still under the faintest kept (0.425). On fifteen books at ten starts
  `held_no_clearer` reads `[0, 0, 1, 0, 0, 0]`, so the one-second overlap is a
  single book, day fourteen. At four starts it reads `[0, 0, 3, 2, 1, 0]`. It is
  measured on fifteen books, not proven. **A side lost can be clearer than
  sides kept.** `missed_no_fainter` counts the other side of the same overlap:
  the books lost at some start whose side is at least as clear as
  `faintest_side_held` (0 when no book holds). A sixteenth book (day twenty, a
  Monday morning, queue -0.630 on the ask, the third-clearest side of any
  book) keeps its side everywhere but ten seconds, where one of ten starts
  loses it. That lifts the strongest side lost there from 0.328 to 0.630, above
  four books kept at every start: on sixteen books at ten starts
  `held_no_clearer` reads `[0, 0, 1, 0, 0, 4]` and `missed_no_fainter`
  `[0, 0, 1, 0, 0, 1]`. The ten-second overlap is one clear book lost once, the
  one-second overlap one book on each side (day fourteen kept, day eight lost).
  So no side strength makes a ten-second grid safe on these books: what the
  last three releases read as a threshold was a gap no book had yet fallen
  into. At four starts the two counts are `[0, 0, 3, 2, 1, 0]` and
  `[0, 0, 1, 2, 4, 0]`. It is measured on sixteen books, not proven. **The
  clearest side lost is not one book.** `strongest_missed_book` names which
  book `strongest_side_missed` comes from (null when no book misses a start).
  A seventeenth book (day twenty-one, a Tuesday evening and by far the busiest
  run, 45,718 trades and 315.5 BTC; queue -0.387 on the ask) also loses its side
  at one of ten starts at ten seconds and nowhere else, but its side is fainter
  than every side kept there, so the overlap does not grow. On seventeen books
  at ten starts `strongest_missed_book` reads `[2, null, 3, 11, 0, 15]`: days
  seven, eight, sixteen, five and twenty, a different book at every spacing
  that loses any. At four starts it reads `[2, null, 11, 11, 0, 14]`. A clear
  lost side is not the habit of one weak book, so dropping a book would not
  save a wide grid. It is measured on seventeen books, not proven. **The
  faintest side kept is not one book either.** `faintest_held_book` names which
  book `faintest_side_held` comes from (null when no book holds every start),
  so both edges of the comparison are named. An eighteenth book (day
  twenty-two, a Wednesday early afternoon, 9,193 trades and 71.7 BTC; queue
  -0.575 on the ask) keeps its side at every start of every spacing. On
  eighteen books at ten starts `faintest_held_book` reads `[7, 2, 9, 0, 1, 8]`:
  days twelve, seven, fourteen, five, six and thirteen, again a different book
  at every spacing. Two books sit on both edges at neighbouring spacings: day
  seven is the clearest side lost at a quarter second and the faintest kept at
  half a second, day five the faintest kept at two seconds and the clearest
  lost at five. Day twenty-two is kept at ten seconds on a side (0.575) fainter
  than the clearest one lost there (0.630), so `held_no_clearer` at ten
  seconds goes from four books to five. At four starts `faintest_held_book`
  reads `[7, 2, 9, 9, 9, 16]`. The edge books trade places as the spacing
  widens, so neither edge is a fixed property of a book. It is measured on
  eighteen books, not proven. **The book losing the most starts is a faint
  one.** `most_missed_side` reads the full-rate side of `most_missed_book`
  (null when no book misses a start), so the weakest book reads as a faint
  side or a clear one. A nineteenth book (day twenty-three, a Thursday
  lunchtime, 7,636 trades and 16.8 BTC; queue +0.098 on the bid) loses its
  side at some starts of 2, 5 and 10 seconds. On nineteen books at ten starts
  the book losing most is day seven at every split spacing up to five seconds,
  and day seven's side (0.017) is the faintest of all nineteen; at ten seconds
  it is day five (0.170), under a third of the clearest side lost there
  (0.630). At four starts day twenty-three, itself faint, is the book losing
  most at ten seconds. So the starts lost pile up on faint books while the
  clearest losses are scattered across others: the two edges measure
  different things. Day twenty-three is kept at one second on a side fainter
  than the clearest lost, so `held_no_clearer` there goes from one to two.
  It is measured on nineteen books, not proven. **The faintest side lost is
  one book.** `faintest_side_missed` is the smallest full-rate side of any book
  missing a start (null when none does), the other end of
  `strongest_side_missed`, so the sides lost read as a range. A twentieth book
  (day twenty-four, a Friday morning, 6,272 trades and 18.7 BTC; queue -0.442
  on the ask) keeps its side at all ten starts at every spacing, but misses
  one of four at ten seconds. On twenty books, at ten starts and at four, the
  faintest side lost is day seven's (0.017, the faintest of all twenty) at
  every split spacing. Up to five seconds at ten starts it is also the book
  losing the most; at ten seconds the sides lost run from 0.017 to 0.630,
  more than thirty times as clear, so a wide grid loses faint and clear sides
  alike. At four starts day twenty-four's one ten-second miss becomes the
  clearest side lost there (0.442), above the faintest kept (0.387), so side
  strength stops separating kept from lost at ten seconds and four starts;
  at ten starts it is kept on a side fainter than the clearest lost, so
  `held_no_clearer` at ten seconds goes from five to six. It is measured on
  twenty books, not proven. **The strongest side kept is one book.**
  `strongest_side_held` is the largest full-rate side of any book held at
  every start (null when none is), the other end of `faintest_side_held`, so
  the sides kept read as a range beside the sides lost. A twenty-first book
  (day twenty-five, a Monday morning, 5,121 trades and 55.6 BTC; queue -0.297
  on the ask) keeps its side at all ten starts at every spacing, but misses
  one of four at ten seconds. On twenty-one books, at ten starts and at four,
  the strongest side kept is day eleven's (0.699, the clearest of all) at
  every spacing: the clearest book never loses its side, so only the faint end
  of the kept range moves. At ten starts day twenty-five becomes that faint end
  at five and ten seconds. At five seconds it is still clearer than every side
  lost (0.170), so kept and lost stay apart; at ten seconds the faintest kept
  side drops from 0.425 to 0.297, `held_no_clearer` goes from six to seven and
  `missed_no_fainter` from one to four. It is measured on twenty-one books,
  not proven. **The faintest side lost is one named book.**
  `faintest_missed_book` says which book `faintest_side_missed` comes from
  (the first of a tie; null when nothing is missed), the faint end of the
  sides lost named the way `strongest_missed_book` names the clear end. A
  twenty-second book (day twenty-six, a Tuesday lunchtime, 9,841 trades and
  91.7 BTC; queue +0.089, a faint lean to the bid and the fourth-faintest of
  all) never flips on its first start but loses starts at every spacing from
  one second at ten starts. On twenty-two books, at ten starts and at four, the
  faintest side lost is day seven's at every spacing where a book misses, so
  the faint end of the lost range is as fixed as the clear end of the kept
  range. At four starts day twenty-six keeps its side at ten seconds and
  becomes the faintest side kept there: that side drops from 0.387 to 0.089,
  `held_no_clearer` goes from two to three and `missed_no_fainter` from one to
  nine. It is measured on twenty-two books, not proven. **The clearest side
  kept is one named book too.** `strongest_held_book` says which book
  `strongest_side_held` comes from (the first of a tie; null when no book is
  held), completing the four named ends: the faint and clear ends of the sides
  kept and of the sides lost. A twenty-third book (day twenty-seven, a
  Wednesday late afternoon, 25,400 trades and 290.8 BTC; queue +0.247, a lean
  to the bid) never flips on its first start and at ten starts loses starts
  only at two and ten seconds. On twenty-three books, at ten starts and at
  four, the clearest side kept is day eleven's at every spacing, so the two
  outer ends never move and only the two inner ends (`faintest_held_book`,
  `strongest_missed_book`) carry the story. Day twenty-seven moves both: at two
  seconds its one lost start (0.247) is clearer than the faintest side kept (0.170), so
  that spacing, separated on twenty-two books, no longer is; at five seconds it
  is held and becomes the faintest side kept. It is measured on twenty-three
  books, not proven. **The gap between kept and lost is one number.**
  `side_margin` is `faintest_side_held` minus `strongest_side_missed` (null
  unless some book is held and some book misses): above zero, side strength
  alone separates the books kept from those lost, and by how much; at or below
  zero, how deep the overlap runs. A twenty-fourth book (day twenty-eight, the
  first run after midnight UTC, a Thursday, 13,311 trades and 99.0 BTC; queue
  +0.141, a lean to the bid) flips twice on its first start and at ten starts
  loses starts from one second on. On twenty-four books at ten starts the
  margin is positive only at a quarter second (0.023) and at five seconds
  (0.077): the widest separation is not at the finest spacing. Two seconds is
  the exact mirror of five (-0.077), because days five and twenty-seven swap
  ends, and at ten seconds the overlap runs 0.333 deep. Day twenty-eight,
  lost once at one second, becomes the clearest side lost there and deepens
  that overlap (-0.042 to -0.069). At four starts only the quarter second is
  separated. It is measured on twenty-four books, not proven. **Where the gap
  is widest depends on the starts.** `widest_margin_spacing` names the first
  spacing with the largest `side_margin` (null when no spacing has one). A
  twenty-fifth book (day twenty-nine, Friday just after midnight UTC, 5,287
  trades and 39.9 BTC; queue -0.951, the hardest lean to the ask yet) never
  flips and is kept at every spacing from every start. On twenty-five books
  the widest margin is at five seconds with ten starts but at a quarter second
  with four. Day twenty-nine takes the strongest kept end from day eleven at
  every spacing, which it had held in every count until now, and moves no
  margin: a book kept everywhere and clearer than all the rest cannot.
  **Separation is not the same as being held.** `separated_spacings` lists, in
  grid order, every spacing whose `side_margin` is positive. On twenty-six
  books it is 0.25 s and 5 s at ten starts — two spacings that are not
  neighbours — and 0.25 s alone at four. The half second, the only spacing
  held on every book, is never on the list: nothing is lost there, so there is
  nothing to separate. A twenty-sixth book (day thirty, Saturday just after
  midnight UTC, 4,095 trades and 23.2 BTC; queue -0.790, second only to day
  twenty-nine) never flips, is kept at every spacing from every start, and
  changes neither list nor any margin.
  **Separation can rest on one book.** `separated_without[i]` is how many
  spacings would be separated with book `i` left out. Unlike `held_without`,
  which never falls below `held_spacings`, it can move either way. On
  twenty-seven books, day seven is the only book lost at 0.25 s, so leaving it
  out leaves nothing to separate there. At four starts that was the only separated spacing, so the count falls
  from one to zero; at ten it falls from two to one. Both times, leaving it out
  raises the held count from one to two. Leaving out day fourteen (adds 5 s) or
  day sixteen (adds 1 s) at four starts, or day five or twenty-seven (each adds
  2 s) at ten, gains one. The other books change nothing. A twenty-seventh book
  (day thirty-one, Sunday just after midnight UTC, 4,333 trades and 18.0 BTC;
  queue -0.473) never flips, is kept at every spacing from every start, and
  changes none of these counts.
  **Surviving any one book is not surviving the starts.**
  `separated_throughout` lists the separated spacings that stay separated
  whichever one book is left out. A count cannot show this: one spacing may go
  as another comes. On twenty-eight books at ten starts it is 5 s alone. At four it is empty: 0.25 s
  rests on day seven, and 5 s is not separated at all. So 5 s survives losing
  any one book, but not a change in the number of starts. It says nothing about
  leaving out two books. A twenty-eighth book (day thirty-two, Monday just after
  midnight UTC, 7,322 trades and 106.7 BTC; queue -0.454) never flips from the
  first start, but at 10 s it loses its side from one start in four and two in
  ten. At four starts that makes it the clearest side lost at 10 s, and the
  margin there goes from -0.354 to -0.365. It changes neither list.
  **Surviving any one book left out is not surviving one more.** A twenty-ninth
  book (day thirty-three, a Tuesday morning, 4,561 trades and 25.4 BTC; queue
  -0.273) keeps its side from the first start at 5 s but loses it from two
  starts in ten. Its side is clearer than day twenty-seven's (0.247), which is
  kept there. So at ten starts the 5 s margin goes from +0.077 to -0.027, and
  the one spacing that had survived leaving out any one book is no longer
  separated. Only 0.25 s still is, now the widest margin at ten starts as well
  as at four, and `separated_throughout` is empty at both.
  `separated_only_without` names, for each spacing that is not separated, the
  books any one of which, left out, would separate it. On twenty-nine books at
  ten starts these are days five and twenty-seven at 2 s, and days twenty-seven
  and thirty-three at 5 s. They are alternatives, not pairs. At four starts it
  is day sixteen at 1 s alone; day fourteen was enough at 5 s until day
  thirty-three. At 10 s no single book is, at either number of starts. It shows
  what the result rests on, and is no reason to leave a book out.
  **An overlap can be two books or twenty-two.** `overlap_books` names, for
  each spacing that is not separated, the books inside the overlap: each kept
  book whose side is no clearer than the clearest lost one, and each lost book
  whose side is no fainter than the faintest kept one. They are the books
  `held_no_clearer` and `missed_no_fainter` count. A thirtieth book (day
  thirty-four, Wednesday just after midnight UTC, 6,252 trades and 39.0 BTC;
  queue +0.582) is kept from every start up to 5 s and lost at 10 s from two
  starts in four and one in ten. On thirty books at ten starts, 2 s and 5 s
  each miss by two books, one at each end: the same two that
  `separated_only_without` names. 1 s misses by five and 10 s by fourteen. At
  four starts the new book is the clearest side lost at 10 s (0.582, against
  day thirty-two's 0.454), so the overlap there grows from sixteen books to
  twenty-two and the margin goes from -0.365 to -0.493. At ten starts day
  twenty's lost side (0.630) is still clearer, so that margin does not move;
  the new book only joins the overlap, thirteen books to fourteen.
  **No book is inside every overlap at ten starts.** `overlap_throughout`
  names the books listed in `overlap_books` at every spacing that is not
  separated. A thirty-first book (day thirty-five, Wednesday late evening UTC,
  7,995 trades and 50.3 BTC; queue -0.382) never flips from the first start but
  is lost from one start in ten at 5 s and two in ten at 10 s. At ten starts
  the 1 s overlap (five books) and the 2 s overlap (days five and twenty-seven)
  share no book, so the list is empty, on thirty books and on thirty-one. At
  four starts six books are inside all four overlaps (days 8, 15, 16, 23, 26
  and 28), and the new book does not change them. At ten starts it is the
  clearest side lost at 5 s (0.382, against day thirty-three's 0.273), so the
  overlap there grows from two books to six, the margin goes from -0.027 to
  -0.135, and no single book left out would separate 5 s any more.
  **No book is inside more than two of the four overlaps at ten starts.**
  `overlap_count` says, for each book, how many of the spacings that are not
  separated list it in `overlap_books`. At ten starts those are 1, 2, 5 and
  10 s, and five books (days 6, 19, 25, 27 and 35) are inside two; none is
  inside three. The six books inside all four at four starts are inside one or
  none at ten: days fifteen and sixteen are inside none. A thirty-second book
  (day thirty-six, Thursday late evening UTC, 13,258 trades and 202.5 BTC; queue
  +0.158) never flips from the first start. At four starts it is lost at 5 s and
  10 s with a side clear enough to join both overlaps, which grow to fifteen and
  twenty-four books. At ten starts it is lost at 2, 5 and 10 s, but more faintly
  than every side kept there, so it is inside none. No other book's count and no
  margin moves.
  **The most overlapped books go from five to fifteen at ten starts.**
  `most_overlapped` names the books with the highest `overlap_count`: the books
  inside every overlap when there are any, and otherwise the ones that come
  nearest. At four starts it is the same six books as `overlap_throughout`. At
  ten starts no book is inside every overlap, and five were inside two. A
  thirty-third book (day thirty-seven, Friday night UTC into Saturday, 106,103
  trades and 1,039.92 BTC, the most of both of any day; queue +0.579) never
  flips from the first start, but two starts in ten lose it at 5 s. Its side is
  clearer than any side lost there before (0.579 against 0.382), so the 5 s
  margin falls from -0.135 to -0.332 and the 5 s overlap widens from six books
  to sixteen. Nine more books and day thirty-seven itself are then inside two,
  so fifteen are most overlapped.
  **The books outside every overlap include both ends of the side range.**
  `never_overlapped` names the books whose `overlap_count` is zero: books whose
  side never falls between the faintest kept and the clearest lost. On
  thirty-three books that is seven at four starts and nine at ten, and the two
  faintest sides and the two clearest are always among them. A thirty-fourth
  book (day thirty-eight, Monday morning UTC, 9,960 trades and 150.04 BTC;
  queue +0.024, the second faintest recorded) is split at 1, 2, 5 and 10 s, but
  every side lost there is fainter than every side kept, so it joins
  `never_overlapped` at both numbers of starts. At 0.25 s it is kept, as the
  faintest side kept, and the one separated margin narrows from 0.023 to
  0.0075. No other margin moves.
  **Every overlap count is taken over four spacings.** `overlapped_spacings`
  lists the spacings whose `side_margin` is not positive, the overlaps that
  `overlap_count`, `overlap_throughout`, `most_overlapped` and
  `never_overlapped` are counted over. On thirty-four books it is 1, 2, 5 and
  10 s at both four starts and ten: every spacing but 0.25 s, which separates,
  and 0.5 s, which loses no book and so has no margin. No count can exceed
  four. At four starts six books reach it; at ten none passes two. A
  thirty-fifth book (day thirty-nine, late the same Monday UTC, 15,790 trades
  and 208.62 BTC; queue -0.283, never flipping) joins the 5 s overlap at both
  numbers of starts and the 10 s one at four. At ten starts it is lost at 10 s
  but stays outside that overlap, its side fainter than every side kept there.
  It changes no list and no margin.
  **Every spacing is separated, overlapped or marginless.**
  `marginless_spacings` lists the spacings whose `side_margin` is null: no
  book missed a start there, or no book kept every start, so there is nothing
  to separate. With `separated_spacings` and `overlapped_spacings` it puts
  every spacing in exactly one list. On thirty-five books it is 0.5 s alone at
  both four starts and ten, the one spacing every book keeps at every start:
  one separated, four overlapped, one marginless. A thirty-sixth book (day
  forty, late on Tuesday UTC, 8,725 trades and 48.01 BTC; queue +0.199,
  flipping at 10 s) leaves that split as it is. At ten starts it is kept at
  2 s with a side no clearer than the clearest lost there, so it joins that
  overlap, and leaving out the first book (day five) no longer separates 2 s.
  At four starts it joins the 5 s and 10 s overlaps. No margin moves. Only
  0.25 s is separated.
  **The deepest overlap.** `narrowest_margin_spacing` is the mirror of
  `widest_margin_spacing`: the first spacing with the smallest `side_margin`,
  where the kept and lost sides overlap most deeply (or separate least, if
  every margin is positive). It is null only when no spacing has a margin. On
  thirty-six books it is 10 s at both four starts and ten, while the widest
  stays at 0.25 s. At four starts 10 s is clearly deepest (-0.493 against
  -0.310 at 5 s); at ten starts 5 s trails it by under a thousandth (-0.3319
  against -0.3325), so the two widest spacings overlap almost equally and the
  name could change with one book. A thirty-seventh book (day forty-one, early
  on Thursday UTC, 8,291 trades and 67.56 BTC; queue -0.270, never flipping)
  does not change it. It joins the 5 s and 10 s overlaps at four starts and only
  the 5 s one at ten. No margin and no list moves.
  **How firm the deepest overlap is.** `narrowest_margin_lead` is the
  second-smallest `side_margin` minus the smallest: how far the runner-up sits
  above the deepest overlap. It is null when fewer than two spacings have a
  margin, and 0 on a tie. On thirty-seven books 10 s leads 5 s by 0.183 at four
  starts but by only 0.00066 at ten, under a two-hundredth of that: at ten
  starts the name is a near-tie, and one more book could move it. A
  thirty-eighth book (day forty-two, Friday morning UTC, 5,065 trades and 52.50
  BTC; queue -0.507, never flipping) is kept by every start at every spacing,
  moves no margin and so leaves both leads where they were. It joins the 10 s
  overlap at four starts and both the 5 s and 10 s overlaps at ten, which puts
  it among the most overlapped books there (15 -> 16).
  **How firm the clearest separation is.** `widest_margin_lead` is the mirror:
  the largest `side_margin` minus the second-largest, null when fewer than two
  spacings have a margin and 0 on a tie. On thirty-eight books 0.25 s is the
  only spacing that separates, by +0.0075, and it leads the runner-up, 1 s, by
  0.080 at four starts (where 1 s and 2 s tie) and 0.077 at ten. That is ten
  times the width it leads with: 0.25 s is firmly first, but because the next
  spacing overlaps by about 0.07, not because it separates widely. A
  thirty-ninth book (day forty-three, just after midnight into Saturday UTC,
  5,701 trades and 28.78 BTC; queue +0.294, never flipping) is kept by every
  start at four starts, and at ten loses 10 s on two starts without entering
  that overlap. It moves no margin, so neither lead moves. It joins the 5 s
  overlap at ten starts and both the 5 s and 10 s overlaps at four.
  **How far the margins spread.** `margin_span` is the largest `side_margin`
  minus the smallest, null when fewer than two spacings have a margin. It runs
  from the clearest separation to the deepest overlap, so it is never less than
  either lead. On thirty-nine books it runs from 0.25 s (+0.0075) to 10 s:
  0.501 at four starts and 0.340 at ten. Over 97% of it is overlap, so the
  spread of the grid's margins measures how deeply its worst spacing overlaps,
  not how far its best one separates. A fortieth book (day forty-four, late on
  Saturday night UTC, 4,907 trades and 26.41 BTC; queue -0.092, flipping at 1 s
  and 2 s) splits every spacing from 1 s out and moves no margin, so the span
  stays where it was. At four starts that faint book is inside all four
  overlaps, so it joins `overlap_throughout` and `most_overlapped` (six books
  to seven). It also closes the one leave-out that would have separated 1 s at
  four starts.
  **How much of the spread is overlap.** `overlap_share` is the part of
  `margin_span` lying at or below zero, as a fraction of it: 0 when every
  margin separates, 1 when none does, null when the span is null or 0. On
  forty books it is 0.985 at four starts and 0.978 at ten, so the one
  separated spacing (0.25 s) accounts for less than a fortieth of the spread.
  A forty-first book (day forty-five, in the small hours of Monday UTC, 7,466
  trades and 65.32 BTC; queue -0.087, flipping only at 2 s) moves no margin,
  so the share stays where it was. Every start keeps that book to 1 s, yet its
  side is fainter than the clearest one lost at 1 s, so it joins the 1 s
  overlap at both start counts; at four starts it is inside three of the four
  overlaps, one short of `overlap_throughout`.
  **How many spacings overlap.** `overlapped_spacing_share` counts where
  `overlap_share` measures: the number of overlapped spacings over the number
  with a margin, null when none has one. On forty-one books it is 0.8 at both
  start counts (four of five), below the 0.985 and 0.978 of the span, so the
  grid overlaps at most spacings and deeply at them. A forty-second book (day
  forty-six, in the small hours of Tuesday UTC, 7,063 trades and 51.84 BTC;
  queue -0.102, flipping only at 10 s) changes neither share. At ten starts it
  is the faintest side kept at 2 s, so the 2 s margin nearly doubles in depth
  (-0.077 to -0.145) and leaving out day twenty-seven no longer separates 2 s;
  at four starts it joins all four overlaps and so `overlap_throughout`.
  **How deep the overlaps go.** `mean_overlap_depth` is the mean of minus the
  margin over the overlapped spacings, null when none overlaps: the typical
  overlap's depth, where `margin_span` ends at the deepest one. On forty-two
  books it is 0.237 at four starts and 0.220 at ten, about half and two
  thirds of the deepest margin. A forty-third book (day forty-seven, just
  after midnight on Wednesday UTC, 14,130 trades and 103.75 BTC; queue
  +0.061, flipping from 2 s) moves nothing at four starts. At ten starts it
  is the first book any start loses at 0.5 s (8 of 10 starts keep it). So
  for the first time no spacing is held by every book at every start: 0.5 s
  goes from marginless to a shallow overlap (-0.044), five of six margins
  overlap, and the mean depth falls to 0.184.
  **The overlap nearest to separating.** `shallowest_overlap_spacing` is the
  first overlapped spacing with the largest margin, null when none overlaps:
  the other end from `narrowest_margin_spacing`, the deepest. On forty-three
  books it is a tie at four starts: 1 s and 2 s have the same margin
  (-0.072, the same clearest lost and faintest kept sides), so the first,
  1 s, is named. At ten starts it is 0.5 s (-0.044), under a seventh as deep
  as 10 s. A forty-fourth book (day forty-eight, Thursday early morning UTC,
  8,460 trades and 38.49 BTC; queue +0.133, flipping only at 5 s) moves no
  margin and so neither name; at four starts it joins all four overlaps.
  **How far it is from separating.** `shallowest_overlap_margin` is that
  overlap's own `side_margin`, null when none overlaps: -0.072 at four
  starts, -0.044 at ten. The one separated spacing, 0.25 s, clears zero by
  +0.0075, so the nearest overlap is over five times further below zero than
  the separation is above it at both start counts. A forty-fifth book (day
  forty-nine, Friday afternoon UTC, 23,775 trades and 290.62 BTC, the busiest
  day since day thirty-seven; queue +0.336, flipping only at 5 s) moves no
  margin; it joins the 5 s and 10 s overlaps at both start counts. It is
  measured on forty-five books, not proven. No start and no spacing is named
  best.
- L2 depth is **reconstructed** from Coinbase's `level2_batch` channel (a
  snapshot plus batched deltas) and recorded to the top-N levels per side —
  enough for resting-depth, depth-imbalance, spread, and **top-of-book queue-size**
  analytics. The `queue` metrics report the size resting at the touch, the
  quantity that governs passive fill priority — but as a session average of that
  size, **not** an order-by-order queue-position simulation (tracking one order's
  place in the queue as it decays). The `sweep` cost walks the levels captured in
  each snapshot and prices the fill against a **static** book: it does not model
  the book replenishing, or other participants reacting, while the order executes,
  so it is the cost of taking the visible liquidity, not a full execution
  simulation. It is not a microsecond, full-precision book.
- **`xexeclab curve` fits the impact coefficient from the book alone** — the
  ladder of sweep costs regressed onto `sqrt(participation)` — which is what you
  reach for when a venue or product has no realised fills to calibrate against.
  It inherits every limitation of the sweep above: it is the *visible, static*
  book's cost, so it measures what liquidity is showing, not what would actually
  refill during a real execution. Sizes the capture cannot fill are reported with
  their short `fill_ratio` and **excluded from the fit** rather than dragging the
  coefficient down, and `r_squared` with the per-point `residual_bps` says
  plainly how well the square-root law describes that book — a low `r_squared`
  means the coefficient is a poor summary of it, not that the book is wrong.
- **`xexeclab schedule` chooses a trajectory, it does not simulate one.** It
  searches an exponential front-load over a fixed urgency grid (0.0 to 4.0 in
  steps of 0.1) and returns the cheapest candidate under this repo's own cost
  model — the two-term impact law plus the Almgren-Chriss timing-risk term. It is
  a grid search, not a closed form: the classic Almgren-Chriss solution assumes
  *linear* temporary impact, which the measured cost curve above contradicts, so
  importing it would price the schedule under an assumption the book does not
  honour. The answer is therefore only as good as the three inputs you feed it —
  `coef_bps`, `perm_coef_bps` and `sigma_bps` — and the volume available per
  interval is taken as a constant you supply, not forecast from the replay. A
  reported urgency of 4.0 means the optimum is at the edge of the grid, not that
  4.0 is optimal.
- **`xexeclab shortfall` attributes cost, it does not audit fills.** It takes the
  parent quantity and the arrival price as inputs, because a fill file records
  what was done, not what was asked for or when the decision was made — feed it a
  benchmark price of your own choosing and the attribution moves with it. The
  split into `modelled_bps` and `residual_bps` is only as meaningful as the
  `coef_bps` / `perm_coef_bps` you supply (`calibrate` or `curve` is where those
  come from), and the residual is a bucket, not a diagnosis: timing, venue
  selection, spread capture, adverse selection and luck all land in it together.
  `opportunity_bps` charges the unfilled remainder the drift to the *last fill's*
  price, which is the last price this file can see, not a live mark.
- **`xexeclab counterfactual` holds the price path fixed.** The benchmarks are
  re-priced on the prices and traded volumes that actually happened, so they are
  answering "what would this allocation have paid into *that* tape" — not "what
  would the tape have looked like if a different schedule had run". A real TWAP
  would have moved the market itself, and no replay can show you that. The
  comparison also fixes the quantity at what actually filled, so it says nothing
  about whether finishing the parent was the right call — that is what
  `shortfall`'s `opportunity_bps` is for. Only TWAP and volume-following are
  offered; they are reference points, not the best schedule available.
- **`xexeclab sensitivity` sweeps one axis, not the plane.** It varies `coef_bps`
  across a grid you supply while holding `perm_coef_bps`, the price path, the
  traded volumes and the allocation rules fixed, so it answers "would this
  verdict change if the temporary coefficient were different" and nothing wider.
  A `verdict_stable: true` therefore means stable *over the grid you chose*: pick
  a narrow enough range and any verdict looks robust, so the range should come
  from what `calibrate` or `curve` actually says the coefficient could be. The
  `breakeven_coef_bps` is exact rather than interpolated — the edge is affine in
  `coef_bps` — but it is the breakeven *under this cost model*, not a market
  observable.
- **`xexeclab pov-plan` follows the volume the capture already traded, which is
  not the volume the future will trade.** The allocation is derived from a
  historical profile, so using it as a forward schedule assumes tomorrow's shape
  resembles the captured one; it is a planning aid and a benchmark, not a
  forecast. The clock-uniform comparison is priced with the same square-root
  law, and where that benchmark breaches the participation cap the output says
  so (`twap_feasible: false`) rather than quietly clipping it.
- **`xexeclab pov-backtest` measures one forecast against one session.** Its
  plan is the previous capture's profile used unchanged — a naive forecast, not
  a model — and the bundled pair is three seconds each, so its numbers
  illustrate the mechanism rather than estimate how well volume profiles carry
  over in a real market. The oracle is the cheapest plan *under this cost
  model*; a `forecast_cost_bps` of zero means the forecast matched the session,
  not that execution was free. Sessions are aligned by bucket position, so two
  captures must trade in the same buckets or the comparison is refused.
  Both capped executions cap each bucket against the volume that bucket
  *actually* traded, which a live algorithm only approximates while the bucket
  is still open. The `capped` replay carries excess forward only — never back —
  so its `unfilled_qty` is an upper bound on what a real desk would leave
  behind. The `spread` is the other bound: it re-shapes the plan over every
  bucket at once, which needs the whole session's volume up front, so its
  `unfilled_qty` is the least any capped execution could miss. A live desk sits
  between the two, and neither is the *cheap* plan — pinning a bucket at the cap
  moves participation away from the oracle, so read either `impact_bps` against
  `oracle_impact_bps` as usual.
- **`xexeclab pov-forecast` is a weighted average, not a volume model.** It pools
  the share profiles of the sessions you pass, with no seasonality and no regime
  detection, and the bundled history is two three-second sessions — enough to
  show the mechanism, not to say how much pooling helps in a real market.
  `--half-life` is the one shape knob: it decays the older sessions' weight
  geometrically, and it is **a parameter you supply, not one the engine fits**.
  Nothing here estimates the right half-life, or tests whether the profile is
  drifting at all; `improvement_bps` is the number to search it with, and it
  compares the pool only with the most recent session used alone. It can be
  negative: a session that repeats the last one is forecast worse by any pool.
  It is also an **uncapped** comparison, so it can credit a pool for volume the
  cap would never have let it take: `forecast_capped` and `naive_capped` report
  both plans held inside the cap, deferred and re-shaped, and are where that
  credit has to survive. `capped_improvement` asks the same question inside the
  cap, once per execution, comparing each plan's `filled_impact_bps` — impact per
  unit *filled*, so an execution the cap left short cannot look cheap for having
  traded less — and reporting the quantity it missed as a separate
  `shortfall_qty` rather than netting the two into one number. On the bundled
  history the cap is slack and the two executions are inert; tighten it to
  `--cap 0.14` and the naive plan starts breaching while the pooled one does not,
  so the 0.39 bps `improvement_bps` becomes **0.02 bps under the replay and 0.11
  under the reshape**, both `like_for_like` because everything still filled. That
  the two disagree by a factor of five on what the same pooling was worth is the
  reason both executions are reported and neither is called the answer. Under
  the reshape the shortfall stops
  depending on the forecast at all -- water-filling fills the whole parent
  whenever the session traded `parent_qty / cap`, whatever shape the plan had.
  Ranking the two executions on one number needs a price for the quantity a plan
  misses, and **nothing in a volume capture contains one** — the cost of an
  unfilled remainder belongs to the order and the mandate behind it. So the
  engine does not guess: pass `--shortfall-bps` and each comparison also reports
  `net_bps`, the improvement with the shortfall charged at that rate; omit it and
  `net_bps` is `null`. A rate of zero is a different statement from no rate at
  all, and the report distinguishes them. This makes the two capped executions
  comparable *under an assumption you supplied*, which is the only basis on which
  they can be compared at all. A desk that cannot name a rate is not left with
  nothing, though: `breakeven_bps` is the rate at which the gain and the
  shortfall cancel, and it is **derived, not assumed** — it says what a missed
  unit would have to be worth for the verdict to flip, which is a question a desk
  can answer about its own mandate even when it cannot price the remainder
  outright. It is `null` when the question does not arise: nothing was missed, or
  one plan is both cheaper per unit filled and missed less, so no non-negative
  rate could reverse it.
  **`data/sample_ticks_thin.ndjson` is the session that makes this visible.** Its
  volume collapses after the first second, so the deferral has nowhere later to
  put what the cap held back. Against the pooled history at `--cap 0.25` the
  pooled plan comes out **0.406 bps cheaper per unit filled while missing 0.0228
  more** of a 0.2 parent, and `breakeven_bps` is **3.57**: price a missed unit
  below that and the pooled plan wins, above it the naive one does. Under the
  reshape the same comparison is exactly flat — water-filling pins both thin
  buckets at the cap whatever shape the plan had, so the two plans become the
  same plan and `improvement_bps` is zero. On the other bundled sessions the cap
  never binds hard enough to leave a remainder at all, and the fields say so
  rather than going quiet.
  **That 3.57 is quoted at one cap, and the cap is yours, not the market's.**
  `xexeclab pov-sweep` re-runs the whole comparison across a grid of caps so the
  threshold can be read as a shape: on the same session it runs from **3.57 bps at
  a 25% cap up to 7.73 at 10%**, so a desk that reads only the loosest point
  understates its own bar by more than a factor of two. The sweep takes no
  `--shortfall-bps` — a desk that *has* a rate wants `net_bps` at its own cap, not
  a ladder. It also counts what it could not price: `dominated_points` is the caps
  at which a shortfall exists and yet **no** non-negative rate reverses the
  verdict, because under the forward carry a plan that gets more away early both
  misses less *and* pays less per unit filled. That is a property of the carry,
  not a gap in the report, and the three counts partition the grid so a reader can
  see at a glance how much of it a rate actually decides. Halve the parent to 0.1
  on the same history and capture and **three of those five caps become
  dominated**: the pooled plan is dearer per unit filled *and* misses more, and no
  rate rescues it. The size of the order decides which regime you are in.
- **Every number above is also quoted at a half-life, and that one is a guess.**
  `--half-life` sets how fast an older session's weight decays in the pool.
  Nothing in this repo fits it, nothing outside it measures it, and it defaults to
  `0` — equal weights — because something had to. `xexeclab pov-hl-sweep` sweeps it
  the way `pov-sweep` sweeps the cap, and on the same session as the `3.57`
  example above the result is worth stating plainly: the pooled plan is **+0.41
  bps at the default, and −0.05 bps at a half-life of 0.25 sessions**. The sign
  flips inside the grid, so `sign_stable` is `false` and `improvement_span_bps` is
  **0.42** — wider than the headline itself. The report names both limits rather
  than leaving them to be inferred: a short half-life puts all the weight on the
  most recent session, which *is* the naive plan, so `improvement_bps` goes to
  zero; a long one converges on the equal-weight pool, reported beside the grid as
  `flat_improvement_bps`. `best_half_life` is reported as the shape of the grid
  and **not** as a recommendation — it is fitted on the very session being scored,
  so trading it would be choosing the parameter with the answer already in hand.
  A run that never mentions `--half-life` now says so: `pov-forecast` and
  `pov-sweep` report **`half_life_defaulted: true`** when the flag was omitted, so
  a reader who never runs a sweep can still see that every figure beside it was
  quoted at a value nobody chose. It is `false` whenever a half-life is passed —
  including an explicit `0` — and always `false` from the library, which cannot
  know who chose its arguments.
  `xexeclab pov-stability` asks the question of the whole cap ladder at once, one
  half-life sweep per cap. On the same session **three of the five caps keep their
  sign at every half-life, one is inert, and the one that flips is 0.25** — the
  cap the headline was quoted at, so the one unstable point on the ladder is the
  one the numbers above happened to pick. The inert cap is 5%: it binds both plans
  alike, every cell is exactly zero, and pooling does nothing there at all. Such a
  row is sign-stable only because it has no sign, so `pov-hl-sweep` and every grid
  row flag it **`inert`**, and `pov-stability` counts it in **`inert_caps`** rather
  than `stable_caps` — the three counts partition the grid, and a cap at which
  pooling did nothing never vouches for pooling. Halve the parent to 0.1 and every row is stable,
  but not every row agrees: pooling pays at the 5% and 10% caps and costs at 15%
  and above, at every half-life. Stable is not the same as positive, and there the
  cap decides the sign rather than the guess. The grid has **no best cell**, by
  design and pinned by a test: picking the largest gain over a cap *and* a
  half-life on the session being scored is fitting with twice the freedom
  `best_half_life` already warns about, and it would read as a recommendation
  however it was labelled.
  **Every figure above was read off one held-out session, and that was a choice
  too.** `xexeclab pov-holdout` runs the same grid once per session, each taking a
  turn as the input while the others are the history, and reduces every cap in
  every fold to one verdict: `inert`, `gain`, `loss` or `unstable`. The direction
  is in the verdict because two folds can both be sign-stable and still disagree
  on the sign. On the three captures used above, **only three of the five caps
  read the same whichever one is held out, and one of those is the inert 5% cap**:
  15% and 20% are a gain in every fold, while the gain at 10% and the instability
  at 0.25 both belong to the single fold these numbers were quoted from — hold out
  either other capture and 10% is inert and 0.25 is a plain gain. Rotate the
  fourth bundled capture in as well and nothing but the inert cap agrees: held
  out, the thin session reads pooling as a loss at every cap that binds. So the
  defensible reading of this data is narrower than any single run suggested.
  **This is a rotation, not a backtest**: a fold that holds out an early session
  forecasts it from sessions that came after it, which no desk could do, so the
  report says how much a verdict depends on the session it was read from and
  nothing about what a plan would have earned. It reports a `consensus` per cap —
  the shared verdict, or `mixed` — and deliberately **no pooled figure and no best
  fold**: three or four sessions averaged into one number would read as an
  estimate, and it is not one. It needs at least three sessions, and the order
  they are given in matters, because the half-life weights the history by
  recency.
  **The backtest the rotation is not.** `xexeclab pov-walkforward` runs the same
  grid on each session from the third on, with only the sessions before it as
  the history, so no step reads a capture later than the one it scores. The
  captures must be given oldest first and must not overlap, and that is checked
  against their timestamps instead of taken on trust. Over the four bundled
  captures that is two steps, and **the only verdict they share is the inert 5%
  cap**: the third capture reads 20% and 25% as a gain and 15% as unstable, the
  thin one reads every binding cap as a loss. It also shows what the rotation
  borrowed. Scoring that same third capture, the rotation called 15% a gain —
  with the *later* thin session pooled into its history. From its own past that
  cap is unstable. **The steps are not like for like**: each pools one more
  session than the one before, so a verdict that changes along the walk may be
  the history growing and not the input differing, and the report does not
  claim to tell the two apart. **`--window N` takes that difference away** by
  holding every step to the `N` captures immediately before its input, so two
  steps differ in which sessions they read and not in how many; each step
  reports `history_from`, and the report repeats `window`, `null` when the
  history grows. On the bundled captures at `--window 2` every cap keeps the
  verdict it had, and the size does not survive: read from the two captures
  before it, the thin session loses 0.40 bps at the 10% cap where the growing
  history said 0.05, and the other binding caps move as far. The oldest capture
  had been diluting that loss by a factor of eight to twelve, so the sign was
  the session's and most of the magnitude was how far back the history went.
  **Nothing chooses a window.** A wider one costs a step (`N + 2` captures is
  the minimum, so with four bundled captures two is the only window there is),
  and the tests pin five sessions that agree on two caps with a growing
  history, on none at a window of two and on all three at a window of three.
  **`xexeclab pov-window-sweep` runs that comparison instead of leaving it to a
  reader with two outputs.** It walks with a growing history and then at every
  window from 2 to `sessions - 2`, and per cap reports three things.
  `consensus_stable` is whether every walk's consensus was the same, and
  `settled_caps` counts the ones that matched on a verdict, because two walks
  that both read `mixed` match without either having settled.
  `last_fold_stable` and `last_fold_span_bps` compare the one session every
  walk scores, the newest: the same input forecast from histories of different
  depth. On the bundled captures all five caps are `consensus_stable` and one
  is settled, the inert one, so sweeping the window settles nothing the walk
  had not. The newest session keeps its verdict at every cap and moves by
  0.24 to 0.39 bps at the four that bind, against a growing-walk loss of 0.02
  to 0.05: the span is several times the figure it sits under. The walks are
  listed in the order they ran and none is preferred. A window picked for the
  verdict it gives is a verdict picked.

  **The walks overlap, and the sweep says by how much.** A window of `w` starts
  on session `w` with sessions `0..w` behind it, which is the fold the growing
  walk already ran there: one calculation, listed under two walks. `folds_run`
  is the folds as listed and `distinct_folds` is what is left once each window
  gives one back. `inputs` then sets every scored session, not only the newest,
  against the walks that scored it: how many `walks`, how many different
  `histories` among them, and `verdict_stable` and `span_bps` per cap.
  `compared_inputs` counts the sessions forecast from more than one history.
  On the bundled captures the two walks list four folds and three are distinct.
  The third capture is scored twice from the same two sessions, so its span is
  exactly zero at every cap and it was compared with nothing. That leaves one
  compared session, the thin one, which means the five `consensus_stable` caps
  above and the newest-session figures are one comparison read two ways and
  not two findings. With five sessions a middle session is compared as well,
  and it can change verdict at a cap where the newest one holds.

  **The newest session is one row of that table, and the sweep reads all of
  them.** `last_fold_stable` and `last_fold_span_bps` are the last entry of
  `inputs`. `every_input_stable` asks the same question of every entry,
  `widest_span_bps` and `widest_span_input` report how far a cap's size moved
  and on which session, and `newest_only_caps` counts the caps the walks agreed
  on at the newest session and split on at an earlier one. On the bundled
  captures these add nothing, and the report says so: one session was compared,
  so `every_input_stable` equals `last_fold_stable`, every widest span is the
  newest session's, and `newest_only_caps` is 0. They separate from six
  sessions on. The test suite pins six where the newest session keeps its
  verdict at all three caps, two of those caps change verdict on an earlier
  session, and the widest span is 4.33 bps on the fifth session against 0.30 on
  the newest. Earlier sessions are scored by fewer walks than the newest, so
  this is the rest of the comparisons the sweep made and not a stricter test.
  The sweep also computes each shared fold once now, `distinct_folds` grids
  instead of `folds_run`, with no change to any figure it reports.
  **On recorded trades those fields are not inert.** Over the six sessions in
  `data/real` (10-second buckets, a 0.2 BTC parent) three sessions are
  compared instead of one. The newest reads the same at every window at all
  five caps, and the 20% cap changes verdict on the fourth session, so
  `every_input_stable` is false there and `newest_only_caps` is 1. The widest
  span at that cap is 0.51 bps on the fifth session against 0.42 on the newest.
  One cap is settled and, for the first time, it is not the inert one: 25%
  gains at every step of every walk, between 0.20 and 0.96 bps. The other four
  are `mixed`: the two tightest are inert until the newest session and a loss
  on it, of up to 0.93 bps. This is ten minutes of one product cut into 100-second slices
  that sit next to each other in time. It shows the commands separating things
  on real prices and sizes; it is not evidence that a 25% cap is a good one.
  **A second day says so.** Six more sessions recorded thirty-one hours later
  (`data/real/btc_usd_d2_*`, same feed, cut and parameters) settle no cap. The
  25% cap is `unstable` on two of their four folds, though every session there
  reads the same at every window, so the disagreement is between days and not
  between windows. Walked as one twelve-session history the 25% cap gains on
  nine folds of ten and the newest session is `unstable` at every cap; scored
  from exactly six sessions, so that day two's first fold sees only day one,
  it gains on five of six. Every consensus is `mixed`. Day two also traded 6.3
  times day one's volume, so a 0.2 BTC parent stops binding: on its last two
  folds all five caps are the same plan and the cap grid measures nothing. A
  result that held on every step of one morning did not survive the next
  afternoon, and two days cannot say which of the two is typical.
  **Sized to the session, the first morning does not say it either.** Day
  one's sessions traded between 0.83 and 5.73 BTC, so a fixed 0.2 BTC parent
  was 3.5% of one and 24% of another, and the cap grid was reading the size of
  the order as much as the forecast. `--parent-share F` on `pov-walkforward`
  and `pov-window-sweep` sizes each step's parent as `F` of its history's mean
  session volume. That is a figure a desk has before the session opens, never
  the volume of the session being scored; changing the scored session leaves
  its parent where it was, and the tests check that. Each step reports the
  `parent_qty` it came to, and the report's own `parent_qty` is then `null`
  beside `parent_share`. At 0.085, which is 0.2 BTC against day one's mean
  session, day one settles no cap and the 25% cap reads `inert`, `unstable`,
  `gain`, `gain` along the walk. On day two the same share comes to 1.25 to
  1.42 BTC, so the caps bind again: its last two steps give five different
  figures at five caps where the fixed parent gave one. Nothing settles there
  either, and the 25% cap loses on one step. The one settled result on
  recorded trades depended on the size of the order. The share is no more
  fitted than the half-life or the window, and nothing reports a best one.
  **Swept across shares, no cap settles at any of them.** `xexeclab
  pov-share-sweep` runs the window sweep at every share on `--share-grid` and
  reports, per cap, the verdict it settled on at each share, or `null`. A cap
  is `share_stable` only when it settled at every share on one verdict, and
  `last_share_stable` asks the smaller question of the newest session. From 5%
  to 60%, day one settles nothing, and the newest session's 25% verdict goes
  `gain`, `gain`, `unstable`, `loss`, `loss` as the share rises. Day two and the
  two days taken together settle nothing either. As the share grows their
  verdicts turn `inert` from the tightest cap upward, until a parent that large
  binds both plans alike at every cap. That makes fifteen sweeps of recorded
  trades with no settled cap. The rows come in grid order and none is ranked
  as best. **A third day, the quietest, settles nothing either.** A Saturday
  morning (`data/real/btc_usd_d3_*`) traded 2.76 BTC in ten minutes, and its
  newest session 0.067 BTC. Swept over the same shares it settles no cap, and
  neither do all eighteen sessions as one history. There `last_share_stable` is
  true at every cap, but only because the newest session is `inert` at every
  share: so little traded that every half-life gives the same figure. A
  verdict that does not move is not a verdict of gain or loss. **A fourth day
  shows it.** On the Sunday morning after (`data/real/btc_usd_d4_*`, 4.52 BTC)
  the newest session traded over a bitcoin and is inert at no cap and no share.
  Day four settles nothing, and `last_share_stable` is false at every cap: the
  newest session's verdict at the 25% cap runs `loss`, `unstable`, `unstable`,
  `gain`, `unstable` as the share rises. All twenty-four sessions as one
  history settle nothing either. **A fifth day, the busiest since day two,
  repeats it.** On the Monday morning (`data/real/btc_usd_d5_*`, 22.73 BTC) the
  only newest-session verdict that holds across shares is at the 5% cap, which
  is inert there at every share. The other four caps move with the share, and
  no cap settles.
  Two steps are also not a sample — four captures
  is the minimum the command accepts, and it reports the same `consensus` with
  the same refusal of a pooled figure or a best step.
  Every history session must trade in the same buckets as the execution session,
  so sessions with a gap are refused rather than filled in.
- **`xexeclab stream` is bounded memory, not a distributed engine, and it only
  streams ticks.** It folds an NDJSON capture in chunks and never holds more than
  `chunk_rows` ticks plus one carried tick — `peak_rows_in_memory` reports that
  bound — but it is a single-process, single-pass fold over a local file: no
  parallelism, no spill-to-disk, no cluster. It reads NDJSON only; Parquet is a
  columnar sink rather than a line-oriented stream and is refused by extension.
  Because a streamed pass cannot sort what it has not read, the capture must
  already be in time order — one that is not is refused rather than priced as if
  its gaps were real, which is a stricter contract than the in-memory readers,
  which sort for you. Only the session aggregates (`vwap`, `twap`, volume,
  notional, order flow) are streamed; every other command in this project still
  reads its whole replay into memory.
- **Both engines run the Polars 2.0 engine, and the version numbers do not
  say so.** The Python package requires `polars>=2,<3`; the Rust crate pins
  `polars` 0.55. Those are the same engine: Polars numbers its Python package
  and its Rust crate independently, and the source tag `py-2.0.0` declares
  crate version 0.55.1 for the workspace it is built from. Until v0.41.0 this
  project waited for a `2.x` crate before moving the Python half, on the
  reading that 2.0 and 0.55 were different generations. That reading was wrong,
  and the earlier pairing was the mismatched one: Python 1.43.2 is built from
  crate 0.54.4, a line behind the Rust half. On Polars 2.0.0 every Python test
  passes unchanged, including all the cross-language equivalence tests against
  a binary built on crate 0.55.2, and a 400,000-tick capture fingerprints bit
  for bit the same as under 1.44.2 (`python -m xexeclab.compat`). Polars 1.x is
  no longer tested or supported. The crate on crates.io (0.55.2) is a patch
  ahead of the one the Python wheel is built from (0.55.1), so "the same line"
  is the claim, not "the same commit". A weekly `upstream` workflow
  (`python python/xexeclab/upstream.py`) reads the newest stable Python
  release, looks up the crate version its tag declares, and goes red when that
  line differs from the one `Cargo.toml` pins — the signal to move the Rust
  pin, which is what keeps the equivalence tests comparing one engine.
- **"8 decimal places" is a rounding rule, not a precision guarantee at every
  magnitude.** Both engines round every reported value to 8 *absolute*
  decimals, but a 64-bit float's spacing grows with the size of the number.
  Below about 67 million (2^26) that spacing is finer than 1e-8, so every 8th
  decimal is real. Above it, neighbouring 8-decimal values can collapse onto the
  same float, and the effective resolution keeps coarsening — roughly 1.2e-7 for
  a value near 1e9, which is where a busy session's `notional` sits. Prices,
  sizes, basis points and ratios stay far below the ceiling; volume and notional
  totals are the fields that can cross it. The two engines still agree bit for
  bit above the ceiling — the equivalence tests prove agreement, not resolution.
  `python/tests/test_precision.py` pins where the ceiling is.

## License

MIT — see [LICENSE](LICENSE).
