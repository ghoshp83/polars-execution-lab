"""Execution-analytics core, computed with Polars.

Every function here has a byte-for-byte counterpart in the Rust crate
(`src/execution.rs`). The two are held identical by `test_equivalence.py`,
which runs the compiled Rust binary and this module on the same replay and
asserts the summaries match exactly.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import polars as pl

TICK_COLUMNS = ("ts_ns", "product", "price", "size", "side", "trade_id")
QUOTE_COLUMNS = ("ts_ns", "product", "bid", "bid_size", "ask", "ask_size")
BOOK_LEVEL_COLUMNS = ("ts_ns", "product", "side", "level", "price", "size")
IMPACT_SLICE_COLUMNS = ("ts_ns", "product", "participation")
CALIBRATION_SAMPLE_COLUMNS = ("ts_ns", "product", "participation", "realised_bps")


def _r8(x: float) -> float:
    """Round to 8 dp, half away from zero -- matches the Rust `r8` exactly."""
    x = float(x)
    if x >= 0:
        return math.floor(x * 1e8 + 0.5) / 1e8
    return -(math.floor(-x * 1e8 + 0.5) / 1e8)


def _filled_impact(impact: float, parent_qty: float, filled: float) -> float:
    """Re-base a parent-weighted impact onto the quantity that actually filled.

    The capped executions weight each slot by ``fill / parent_qty``, so a slot
    the cap kept empty contributes nothing and the total falls with the
    shortfall. Dividing by the filled fraction undoes exactly that. ``0`` when
    nothing filled, rather than a NaN the two engines would serialise
    differently. Mirrors the Rust ``filled_impact``.
    """
    if filled > 0.0:
        return _r8(impact * parent_qty / filled)
    return 0.0


def read_ticks(path: str | Path) -> pl.DataFrame:
    """Read canonical ticks from a replay file, sorted by time.

    NDJSON (`.ndjson`/`.jsonl`) is the cross-language contract; Parquet is a
    columnar sink for large captures. The format is chosen by file extension.
    """
    p = str(path)
    df = pl.read_parquet(p) if p.endswith(".parquet") else pl.read_ndjson(p)
    return df.sort("ts_ns")


def read_quotes(path: str | Path) -> pl.DataFrame:
    """Read canonical top-of-book quotes from an NDJSON replay, sorted by time."""
    p = str(path)
    df = pl.read_parquet(p) if p.endswith(".parquet") else pl.read_ndjson(p)
    return df.sort("ts_ns")


def read_book(path: str | Path) -> pl.DataFrame:
    """Read canonical L2 order-book levels from an NDJSON depth replay."""
    p = str(path)
    df = pl.read_parquet(p) if p.endswith(".parquet") else pl.read_ndjson(p)
    return df.sort("ts_ns", "side", "level")


def read_impact(path: str | Path) -> pl.DataFrame:
    """Read canonical execution-schedule slices from an NDJSON impact replay."""
    p = str(path)
    df = pl.read_parquet(p) if p.endswith(".parquet") else pl.read_ndjson(p)
    return df.sort("ts_ns")


def read_calibration(path: str | Path) -> pl.DataFrame:
    """Read canonical realised-fill calibration samples from an NDJSON replay."""
    p = str(path)
    df = pl.read_parquet(p) if p.endswith(".parquet") else pl.read_ndjson(p)
    return df.sort("ts_ns")


def read_fills(path: str | Path) -> pl.DataFrame:
    """Read canonical realised child fills from an NDJSON fill replay."""
    p = str(path)
    df = pl.read_parquet(p) if p.endswith(".parquet") else pl.read_ndjson(p)
    return df.sort("ts_ns")


def write_ticks(df: pl.DataFrame, path: str | Path) -> int:
    """Persist canonical ticks as Parquet (`.parquet`) or NDJSON by extension.

    Parquet is a compact columnar sink for large captures; NDJSON stays the
    portable replay the Rust engine also reads. Returns the row count written.
    """
    p = str(path)
    Path(p).parent.mkdir(parents=True, exist_ok=True)
    if p.endswith(".parquet"):
        df.write_parquet(p)
    else:
        df.write_ndjson(p)
    return df.height


def bars(df: pl.DataFrame, bucket_ns: int) -> pl.DataFrame:
    """OHLCV + VWAP bars per fixed time bucket (full precision)."""
    bucketed = df.sort("ts_ns").with_columns(
        ((pl.col("ts_ns") // bucket_ns) * bucket_ns).alias("bucket_ns")
    )
    return (
        bucketed.group_by("bucket_ns")
        .agg(
            pl.col("price").first().alias("open"),
            pl.col("price").max().alias("high"),
            pl.col("price").min().alias("low"),
            pl.col("price").last().alias("close"),
            pl.col("size").sum().alias("volume"),
            (pl.col("price") * pl.col("size")).sum().alias("pv"),
        )
        .with_columns((pl.col("pv") / pl.col("volume")).alias("vwap"))
        .select("bucket_ns", "open", "high", "low", "close", "volume", "vwap")
        .sort("bucket_ns")
    )


def session_vwap(df: pl.DataFrame) -> float:
    """Size-weighted VWAP over all ticks."""
    row = df.select(
        (pl.col("price") * pl.col("size")).sum().alias("pv"),
        pl.col("size").sum().alias("v"),
    )
    v = row["v"][0]
    if v == 0:
        raise ValueError("zero total size")
    return _r8(row["pv"][0] / v)


def session_twap(df: pl.DataFrame) -> float:
    """Sample-and-hold TWAP: each price weighted by the gap to the next trade.

    The final trade has no following interval and is not weighted.
    """
    d = df.sort("ts_ns")
    ts = d["ts_ns"].to_list()
    px = d["price"].to_list()
    if len(ts) < 2:
        raise ValueError("need >= 2 ticks for twap")
    num = 0.0
    den = 0.0
    for i in range(len(ts) - 1):
        dt = float(ts[i + 1] - ts[i])
        num += px[i] * dt
        den += dt
    if den == 0:
        raise ValueError("zero elapsed time")
    return _r8(num / den)


def order_flow(df: pl.DataFrame) -> tuple[float, float, float]:
    """Buy volume, sell volume, and order-flow imbalance over all ticks.

    Imbalance is ``(buy - sell) / (buy + sell)`` in ``[-1, 1]``: positive means
    buy-initiated trades dominated the flow. Mirrors the Rust ``order_flow``.
    """
    row = df.select(
        pl.col("size").filter(pl.col("side") == "buy").sum().alias("buy"),
        pl.col("size").filter(pl.col("side") == "sell").sum().alias("sell"),
    )
    buy = row["buy"][0] or 0.0
    sell = row["sell"][0] or 0.0
    total = buy + sell
    imbalance = 0.0 if total == 0 else (buy - sell) / total
    return _r8(buy), _r8(sell), _r8(imbalance)


def _fold_chunk(rows: list[dict], acc: dict) -> None:
    """Reduce one chunk of ticks into the accumulator with the Polars engine.

    The price/size/side sums are the same expressions ``session_vwap`` and
    ``order_flow`` use over the whole frame; summing chunk sums is what makes
    the fold associative. Mirrors the Rust ``fold_chunk``.
    """
    chunk = pl.DataFrame(
        {
            "price": [float(r["price"]) for r in rows],
            "size": [float(r["size"]) for r in rows],
            "side": [str(r["side"]) for r in rows],
        }
    )
    out = chunk.lazy().select(
        (pl.col("price") * pl.col("size")).sum().alias("pv"),
        pl.col("size").sum().alias("v"),
        pl.col("size").filter(pl.col("side") == "buy").sum().alias("buy"),
        pl.col("size").filter(pl.col("side") == "sell").sum().alias("sell"),
    )
    row = out.collect()
    acc["pv"] += row["pv"][0] or 0.0
    acc["volume"] += row["v"][0] or 0.0
    acc["buy"] += row["buy"][0] or 0.0
    acc["sell"] += row["sell"][0] or 0.0


def stream_session(path: str | Path, chunk_rows: int) -> dict:
    """Fold a session's benchmarks out of an NDJSON capture in bounded memory.

    Every other reader in this module materialises the whole file. That is fine
    for a fixture and wrong for a real capture: a day of trades on a liquid
    product does not fit the machine that wants the VWAP of it. So the file is
    folded in chunks of ``chunk_rows`` -- each aggregated with Polars and
    reduced into a running accumulator -- and only one chunk plus one carried
    tick is ever resident. ``peak_rows_in_memory`` reports that bound.

    The result is the same session VWAP, TWAP and order flow the in-memory pass
    computes: the fold is a different route to the answer, not a different
    answer. A streamed pass cannot sort what it has not seen, so a capture that
    is not already in time order is refused rather than silently mis-priced.

    Mirrors the Rust ``stream_session`` operation for operation.
    """
    if chunk_rows < 1:
        raise ValueError("chunk_rows must be >= 1")
    name = str(path)
    if not (name.endswith(".ndjson") or name.endswith(".jsonl")):
        raise ValueError(f"streaming reads NDJSON only, got {name}")

    acc = {"pv": 0.0, "volume": 0.0, "buy": 0.0, "sell": 0.0}
    twap_num = 0.0
    twap_den = 0.0
    buf: list[dict] = []
    rows = 0
    chunks = 0
    product = ""
    first_ts = 0
    # The last tick of the previous chunk: its sample-and-hold interval runs
    # into the next chunk, so it is carried across the boundary rather than
    # dropped. Without it a chunked TWAP would silently lose one interval per
    # boundary and drift away from the in-memory answer.
    carry: dict | None = None

    with open(name, encoding="utf-8") as fh:
        for i, line in enumerate(fh):
            trimmed = line.strip()
            if not trimmed:
                continue
            try:
                tick = json.loads(trimmed)
            except json.JSONDecodeError as exc:
                raise ValueError(f"parsing record on line {i + 1}") from exc
            ts = int(tick["ts_ns"])
            if rows == 0:
                product = str(tick["product"])
                first_ts = ts
            if carry is not None:
                prev_ts = int(carry["ts_ns"])
                if ts < prev_ts:
                    raise ValueError(
                        f"replay is not in time order at row {rows + 1}: {ts} follows {prev_ts}"
                    )
                dt = float(ts - prev_ts)
                twap_num += float(carry["price"]) * dt
                twap_den += dt
            carry = tick
            buf.append(tick)
            rows += 1
            if len(buf) == chunk_rows:
                _fold_chunk(buf, acc)
                chunks += 1
                buf = []
    if buf:
        _fold_chunk(buf, acc)
        chunks += 1

    if rows == 0:
        raise ValueError(f"no ticks in {name}")
    if rows < 2:
        raise ValueError("need >= 2 ticks for twap")
    if acc["volume"] == 0:
        raise ValueError("zero total size")
    if twap_den == 0:
        raise ValueError("zero elapsed time")

    total = acc["buy"] + acc["sell"]
    imbalance = 0.0 if total == 0 else (acc["buy"] - acc["sell"]) / total
    last_ts = int(carry["ts_ns"]) if carry is not None else first_ts
    peak = min(chunk_rows, rows) + (1 if chunks > 1 else 0)
    return {
        "product": product,
        "rows": rows,
        "chunks": chunks,
        "chunk_rows": chunk_rows,
        "peak_rows_in_memory": peak,
        "first_ts_ns": first_ts,
        "last_ts_ns": last_ts,
        "volume": _r8(acc["volume"]),
        "notional": _r8(acc["pv"]),
        "vwap": _r8(acc["pv"] / acc["volume"]),
        "twap": _r8(twap_num / twap_den),
        "buy_volume": _r8(acc["buy"]),
        "sell_volume": _r8(acc["sell"]),
        "imbalance": _r8(imbalance),
    }


def quote_metrics(df: pl.DataFrame, product: str) -> dict:
    """Session top-of-book microstructure metrics, rounded to match Rust.

    Every field is the mean of a per-quote quantity (see the Rust
    ``QuoteSummary`` doc): average spread, mid, size-weighted microprice, and
    book imbalance ``(bid_size - ask_size) / (bid_size + ask_size)`` in
    ``[-1, 1]``. Mirrors the Rust ``quote_metrics`` expression for expression.
    """
    if df.height == 0:
        raise ValueError("no quotes")
    depth = pl.col("bid_size") + pl.col("ask_size")
    row = df.select(
        (pl.col("ask") - pl.col("bid")).mean().alias("avg_spread"),
        ((pl.col("bid") + pl.col("ask")) / 2.0).mean().alias("avg_mid"),
        ((pl.col("bid") * pl.col("ask_size") + pl.col("ask") * pl.col("bid_size")) / depth)
        .mean()
        .alias("avg_microprice"),
        ((pl.col("bid_size") - pl.col("ask_size")) / depth).mean().alias("avg_book_imbalance"),
    )
    return {
        "product": product,
        "quotes": df.height,
        "avg_spread": _r8(row["avg_spread"][0]),
        "avg_mid": _r8(row["avg_mid"][0]),
        "avg_microprice": _r8(row["avg_microprice"][0]),
        "avg_book_imbalance": _r8(row["avg_book_imbalance"][0]),
    }


def depth_metrics(df: pl.DataFrame, product: str) -> dict:
    """Session L2 depth microstructure metrics, rounded to match Rust.

    Stage 1 collapses each snapshot (rows sharing a ``ts_ns``) to its resting
    depth per side and its top-of-book spread; stage 2 averages those over the
    window. Mirrors the Rust ``depth_metrics`` expression for expression -- the
    ``.sort("ts_ns")`` fixes the summation order so the means are bit-identical.
    See the Rust ``DepthSummary`` doc for the field meanings.
    """
    if df.height == 0:
        raise ValueError("no book levels")
    per_snap = (
        df.group_by("ts_ns")
        .agg(
            pl.col("size").filter(pl.col("side") == "bid").sum().alias("bid_depth"),
            pl.col("size").filter(pl.col("side") == "ask").sum().alias("ask_depth"),
            pl.col("price")
            .filter((pl.col("side") == "bid") & (pl.col("level") == 0))
            .first()
            .alias("best_bid"),
            pl.col("price")
            .filter((pl.col("side") == "ask") & (pl.col("level") == 0))
            .first()
            .alias("best_ask"),
        )
        .sort("ts_ns")
    )
    bid_depth = pl.col("bid_depth")
    ask_depth = pl.col("ask_depth")
    row = per_snap.select(
        bid_depth.mean().alias("avg_bid_depth"),
        ask_depth.mean().alias("avg_ask_depth"),
        ((bid_depth - ask_depth) / (bid_depth + ask_depth)).mean().alias("avg_depth_imbalance"),
        (pl.col("best_ask") - pl.col("best_bid")).mean().alias("avg_spread"),
    )
    return {
        "product": product,
        "snapshots": per_snap.height,
        "avg_bid_depth": _r8(row["avg_bid_depth"][0]),
        "avg_ask_depth": _r8(row["avg_ask_depth"][0]),
        "avg_depth_imbalance": _r8(row["avg_depth_imbalance"][0]),
        "avg_spread": _r8(row["avg_spread"][0]),
    }


def queue_metrics(df: pl.DataFrame, product: str) -> dict:
    """Session top-of-book queue-position metrics, rounded to match Rust.

    Reduces each snapshot to the resting size at the touch (``level == 0``) per
    side -- the queue a new passive order joins, which governs its fill priority
    -- then averages over the window. Deliberately distinct from
    :func:`depth_metrics`, which sums across *all* levels; this is the best level
    alone. Mirrors the Rust ``queue_metrics`` expression for expression -- the
    ``.sort("ts_ns")`` fixes the summation order so the means are bit-identical.
    See the Rust ``QueueSummary`` doc for the field meanings.
    """
    if df.height == 0:
        raise ValueError("no book levels")
    per_snap = (
        df.group_by("ts_ns")
        .agg(
            pl.col("size")
            .filter((pl.col("side") == "bid") & (pl.col("level") == 0))
            .first()
            .alias("bid_queue"),
            pl.col("size")
            .filter((pl.col("side") == "ask") & (pl.col("level") == 0))
            .first()
            .alias("ask_queue"),
        )
        .sort("ts_ns")
    )
    bid_queue = pl.col("bid_queue")
    ask_queue = pl.col("ask_queue")
    row = per_snap.select(
        bid_queue.mean().alias("avg_bid_queue"),
        ask_queue.mean().alias("avg_ask_queue"),
        ((bid_queue - ask_queue) / (bid_queue + ask_queue)).mean().alias("avg_queue_imbalance"),
    )
    return {
        "product": product,
        "snapshots": per_snap.height,
        "avg_bid_queue": _r8(row["avg_bid_queue"][0]),
        "avg_ask_queue": _r8(row["avg_ask_queue"][0]),
        "avg_queue_imbalance": _r8(row["avg_queue_imbalance"][0]),
    }


def _thin_book(df: pl.DataFrame, every_ns: int, offset_ns: int = 0) -> pl.DataFrame:
    """The snapshots a grid of ``every_ns`` keeps: the first at least
    ``offset_ns`` into the book, then each one at least ``every_ns`` after the
    last kept. Mirrors the Rust ``thin``."""
    ts = df["ts_ns"].unique().sort().to_list()
    start = ts[0] + offset_ns if ts else 0
    kept: list[int] = []
    for t in ts:
        if t >= start and (not kept or t - kept[-1] >= every_ns):
            kept.append(t)
    return df.filter(pl.col("ts_ns").is_in(kept))


def _grid_row(df: pl.DataFrame, product: str, every_s: float, full: dict | None) -> dict:
    depth = depth_metrics(df, product)
    queue = queue_metrics(df, product)
    if full is None:
        spread_ratio, queue_sign_kept = 1.0, True
    else:
        spread_ratio = _r8(depth["avg_spread"] / full["avg_spread"])
        queue_sign_kept = queue["avg_queue_imbalance"] * full["avg_queue_imbalance"] > 0.0
    return {
        "every_s": every_s,
        "snapshots": depth["snapshots"],
        "avg_bid_depth": depth["avg_bid_depth"],
        "avg_ask_depth": depth["avg_ask_depth"],
        "avg_depth_imbalance": depth["avg_depth_imbalance"],
        "avg_spread": depth["avg_spread"],
        "avg_bid_queue": queue["avg_bid_queue"],
        "avg_ask_queue": queue["avg_ask_queue"],
        "avg_queue_imbalance": queue["avg_queue_imbalance"],
        "spread_ratio": spread_ratio,
        "queue_sign_kept": queue_sign_kept,
    }


def _check_every_grid(every_grid: list[float]) -> None:
    """Positive, finite spacings, none twice: a spacing listed twice would count
    twice in every held figure read over the grid. Mirrors the Rust
    ``check_every_grid``."""
    if not every_grid:
        raise ValueError("empty --every-grid")
    for s in every_grid:
        if not math.isfinite(s) or s <= 0.0:
            raise ValueError(f"--every-grid spacings must be finite and > 0, got {s}")
    for i, s in enumerate(every_grid):
        if s in every_grid[:i]:
            raise ValueError(f"--every-grid repeats {s}")


def _full_row(df: pl.DataFrame, product: str) -> dict:
    """The book as recorded, the row every spacing is read against."""
    full = _grid_row(df, product, 0.0, None)
    if not full["avg_spread"] > 0.0:
        raise ValueError(f"full-rate spread {full['avg_spread']} is not positive")
    return full


def book_grid_sweep(df: pl.DataFrame, product: str, every_grid: list[float]) -> dict:
    """A full-rate book thinned to each spacing on ``every_grid`` (seconds, each
    > 0), the way ``ingest-book --every`` thins its writes, and measured at
    each beside the book as recorded. No spacing is named best. Mirrors the
    Rust ``book_grid_sweep``; see its ``GridRow`` doc for the field meanings.
    """
    _check_every_grid(every_grid)
    full = _full_row(df, product)
    rows = [
        _grid_row(_thin_book(df, int(math.floor(s * 1e9 + 0.5))), product, s, full)
        for s in every_grid
    ]
    return {
        "product": product,
        "full": full,
        "rows": rows,
        "sign_flips": sum(1 for r in rows if not r["queue_sign_kept"]),
    }


def book_grid_across(books: list[pl.DataFrame], product: str, every_grid: list[float]) -> dict:
    """``book_grid_sweep`` on each book (two or more), then read per spacing:
    how many books keep their queue side, the ``spread_ratio`` range, and the
    widest depth-imbalance drift. No spacing is named best. Mirrors the Rust
    ``book_grid_across``; see its ``GridSpacing`` doc for the field meanings.
    """
    if len(books) < 2:
        raise ValueError(f"book-grid-across needs two or more books, got {len(books)}")
    sweeps = [book_grid_sweep(df, product, every_grid) for df in books]
    spacings = []
    for i, s in enumerate(every_grid):
        rows = [(b["rows"][i], b["full"]) for b in sweeps]
        spacings.append(
            {
                "every_s": s,
                "sign_kept_books": sum(1 for r, _ in rows if r["queue_sign_kept"]),
                "sign_lost_by": [j for j, (r, _) in enumerate(rows) if not r["queue_sign_kept"]],
                "spread_ratio_min": min(r["spread_ratio"] for r, _ in rows),
                "spread_ratio_max": max(r["spread_ratio"] for r, _ in rows),
                "imbalance_drift_max": max(
                    _r8(abs(r["avg_depth_imbalance"] - f["avg_depth_imbalance"])) for r, f in rows
                ),
            }
        )
    return {
        "books": sweeps,
        "spacings": spacings,
        "held_spacings": sum(1 for s in spacings if s["sign_kept_books"] == len(sweeps)),
        "held_without": [
            sum(
                1
                for i in range(len(every_grid))
                if all(b["rows"][i]["queue_sign_kept"] for j, b in enumerate(sweeps) if j != out)
            )
            for out in range(len(sweeps))
        ],
    }


def book_grid_phase(df: pl.DataFrame, product: str, every_grid: list[float], phases: int) -> dict:
    """The grid at ``phases`` starts (two or more): start ``k`` is ``k / phases``
    of a spacing after the first snapshot, and start 0 is the grid ``book-grid``
    runs. A spacing is held when every start keeps the queue side, lost when
    none does, split otherwise. Mirrors the Rust ``book_grid_phase``; see its
    ``PhaseSpacing`` doc for the field meanings.
    """
    _check_every_grid(every_grid)
    if phases < 2:
        raise ValueError(f"--phases must be 2 or more, got {phases}")
    full = _full_row(df, product)
    spacings = []
    for s in every_grid:
        every_ns = int(math.floor(s * 1e9 + 0.5))
        rows = []
        for k in range(phases):
            kept = _thin_book(df, every_ns, every_ns * k // phases)
            if kept.height:
                rows.append(_grid_row(kept, product, s, full))
        spacings.append(
            {
                "every_s": s,
                "phases_run": len(rows),
                "snapshots_min": min(r["snapshots"] for r in rows),
                "snapshots_max": max(r["snapshots"] for r in rows),
                "sign_kept_phases": sum(1 for r in rows if r["queue_sign_kept"]),
                "first_phase_kept": rows[0]["queue_sign_kept"],
                "spread_ratio_min": min(r["spread_ratio"] for r in rows),
                "spread_ratio_max": max(r["spread_ratio"] for r in rows),
                "queue_imbalance_min": min(r["avg_queue_imbalance"] for r in rows),
                "queue_imbalance_max": max(r["avg_queue_imbalance"] for r in rows),
            }
        )
    held = sum(1 for s in spacings if s["sign_kept_phases"] == s["phases_run"])
    lost = sum(1 for s in spacings if s["sign_kept_phases"] == 0)
    return {
        "product": product,
        "phases": phases,
        "full": full,
        "spacings": spacings,
        "held_spacings": held,
        "lost_spacings": lost,
        "split_spacings": len(spacings) - held - lost,
    }


def _half_missed_by(misses: list[int]) -> int:
    """The fewest of ``misses`` (largest first) totalling at least half their
    sum; 0 when the sum is 0. Mirrors the Rust ``half_missed_by``."""
    total = sum(misses)
    taken = 0
    for k, m in enumerate(sorted(misses, reverse=True)):
        if 2 * taken >= total:
            return k
        taken += m
    return len(misses)


def book_grid_phase_across(
    books: list[pl.DataFrame], product: str, every_grid: list[float], phases: int
) -> dict:
    """``book_grid_phase`` on each book (two or more), then read per spacing:
    the books held at every start, and those lost or split. A spacing counted in
    ``first_phase_held_spacings`` and not in ``held_spacings`` was held only
    because of where the grid began. Mirrors the Rust ``book_grid_phase_across``;
    see its ``PhaseAcrossSpacing`` doc for the field meanings.
    """
    if len(books) < 2:
        raise ValueError(f"book-grid-phase-across needs two or more books, got {len(books)}")
    runs = [book_grid_phase(df, product, every_grid, phases) for df in books]

    def held(b: dict, i: int) -> bool:
        return b["spacings"][i]["sign_kept_phases"] == b["spacings"][i]["phases_run"]

    def missed(b: dict, i: int) -> int:
        return b["spacings"][i]["phases_run"] - b["spacings"][i]["sign_kept_phases"]

    def separated_leaving(out: int, i: int) -> bool:
        rest = [*runs[:out], *runs[out + 1 :]]
        kept = [abs(b["full"]["avg_queue_imbalance"]) for b in rest if held(b, i)]
        lost = [abs(b["full"]["avg_queue_imbalance"]) for b in rest if not held(b, i)]
        return bool(kept and lost) and min(kept) - max(lost) > 0

    spacings = []
    for i, s in enumerate(every_grid):
        # max() keeps the first of a tie, as the Rust strict-greater loop does.
        most_missed_book = max(range(len(runs)), key=lambda j: missed(runs[j], i))
        strongest_side_missed = max(
            (abs(b["full"]["avg_queue_imbalance"]) for b in runs if missed(b, i) > 0),
            default=0.0,
        )
        faintest_side_held = min(
            (abs(b["full"]["avg_queue_imbalance"]) for b in runs if held(b, i)),
            default=None,
        )
        # First missing book with the clearest side, as the Rust strict-greater loop.
        strongest_missed_book = None
        for j, b in enumerate(runs):
            if missed(b, i) > 0 and (
                strongest_missed_book is None
                or abs(b["full"]["avg_queue_imbalance"])
                > abs(runs[strongest_missed_book]["full"]["avg_queue_imbalance"])
            ):
                strongest_missed_book = j
        # First held book with the faintest side, as the Rust strict-smaller loop.
        faintest_held_book = None
        for j, b in enumerate(runs):
            if held(b, i) and (
                faintest_held_book is None
                or abs(b["full"]["avg_queue_imbalance"])
                < abs(runs[faintest_held_book]["full"]["avg_queue_imbalance"])
            ):
                faintest_held_book = j
        # First missing book with the faintest side, as the Rust strict-smaller loop.
        faintest_missed_book = None
        for j, b in enumerate(runs):
            if missed(b, i) > 0 and (
                faintest_missed_book is None
                or abs(b["full"]["avg_queue_imbalance"])
                < abs(runs[faintest_missed_book]["full"]["avg_queue_imbalance"])
            ):
                faintest_missed_book = j
        # First held book with the clearest side, as the Rust strict-greater loop.
        strongest_held_book = None
        for j, b in enumerate(runs):
            if held(b, i) and (
                strongest_held_book is None
                or abs(b["full"]["avg_queue_imbalance"])
                > abs(runs[strongest_held_book]["full"]["avg_queue_imbalance"])
            ):
                strongest_held_book = j
        side_margin = (
            None
            if faintest_side_held is None or strongest_missed_book is None
            else faintest_side_held
            - abs(runs[strongest_missed_book]["full"]["avg_queue_imbalance"])
        )
        spacings.append(
            {
                "every_s": s,
                "held_books": sum(1 for b in runs if held(b, i)),
                "lost_by": [
                    j for j, b in enumerate(runs) if b["spacings"][i]["sign_kept_phases"] == 0
                ],
                "split_by": [
                    j
                    for j, b in enumerate(runs)
                    if not held(b, i) and b["spacings"][i]["sign_kept_phases"] > 0
                ],
                "first_phase_books": sum(1 for b in runs if b["spacings"][i]["first_phase_kept"]),
                "kept_starts": sum(b["spacings"][i]["sign_kept_phases"] for b in runs),
                "starts_run": sum(b["spacings"][i]["phases_run"] for b in runs),
                "most_missed": missed(runs[most_missed_book], i),
                "most_missed_book": most_missed_book,
                "next_most_missed": max(
                    missed(runs[j], i) for j in range(len(runs)) if j != most_missed_book
                ),
                "kept_without_weakest": sum(
                    b["spacings"][i]["sign_kept_phases"]
                    for j, b in enumerate(runs)
                    if j != most_missed_book
                ),
                "run_without_weakest": sum(
                    b["spacings"][i]["phases_run"]
                    for j, b in enumerate(runs)
                    if j != most_missed_book
                ),
                "half_missed_by": _half_missed_by([missed(b, i) for b in runs]),
                "strongest_side_missed": strongest_side_missed,
                "faintest_side_held": 0.0 if faintest_side_held is None else faintest_side_held,
                "held_no_clearer": sum(
                    1
                    for b in runs
                    if held(b, i) and abs(b["full"]["avg_queue_imbalance"]) <= strongest_side_missed
                ),
                "missed_no_fainter": 0
                if faintest_side_held is None
                else sum(
                    1
                    for b in runs
                    if missed(b, i) > 0
                    and abs(b["full"]["avg_queue_imbalance"]) >= faintest_side_held
                ),
                "strongest_missed_book": strongest_missed_book,
                "faintest_held_book": faintest_held_book,
                "most_missed_side": abs(runs[most_missed_book]["full"]["avg_queue_imbalance"])
                if missed(runs[most_missed_book], i) > 0
                else None,
                "faintest_side_missed": min(
                    (abs(b["full"]["avg_queue_imbalance"]) for b in runs if missed(b, i) > 0),
                    default=None,
                ),
                "strongest_side_held": max(
                    (abs(b["full"]["avg_queue_imbalance"]) for b in runs if held(b, i)),
                    default=None,
                ),
                "faintest_missed_book": faintest_missed_book,
                "strongest_held_book": strongest_held_book,
                "side_margin": side_margin,
                "separated_only_without": [
                    out
                    for out in range(len(runs))
                    if side_margin is not None and side_margin <= 0 and separated_leaving(out, i)
                ],
                "overlap_books": [
                    j
                    for j, b in enumerate(runs)
                    if side_margin is not None
                    and side_margin <= 0
                    and (
                        abs(b["full"]["avg_queue_imbalance"]) <= strongest_side_missed
                        if held(b, i)
                        else abs(b["full"]["avg_queue_imbalance"]) >= faintest_side_held
                    )
                ],
            }
        )
    overlapping = [s for s in spacings if s["side_margin"] is not None and s["side_margin"] <= 0]
    overlap_count = [sum(j in s["overlap_books"] for s in overlapping) for j in range(len(runs))]
    top = max(overlap_count, default=0)
    return {
        "books": runs,
        "spacings": spacings,
        "held_spacings": sum(1 for s in spacings if s["held_books"] == len(runs)),
        "first_phase_held_spacings": sum(
            1 for s in spacings if s["first_phase_books"] == len(runs)
        ),
        "held_without": [
            sum(
                1
                for i in range(len(every_grid))
                if all(held(b, i) for j, b in enumerate(runs) if j != out)
            )
            for out in range(len(runs))
        ],
        "widest_margin_spacing": _widest_margin_spacing(spacings),
        "separated_spacings": [
            s["every_s"] for s in spacings if s["side_margin"] is not None and s["side_margin"] > 0
        ],
        "separated_without": [
            sum(1 for i in range(len(every_grid)) if separated_leaving(out, i))
            for out in range(len(runs))
        ],
        "separated_throughout": [
            s["every_s"]
            for s in spacings
            if s["side_margin"] is not None
            and s["side_margin"] > 0
            and s["held_books"] >= 2
            and len(runs) - s["held_books"] >= 2
        ],
        "overlap_throughout": [
            j
            for j in range(len(runs))
            if overlapping and all(j in s["overlap_books"] for s in overlapping)
        ],
        "overlap_count": overlap_count,
        "most_overlapped": [j for j in range(len(runs)) if top > 0 and overlap_count[j] == top],
        "never_overlapped": [j for j in range(len(runs)) if overlap_count[j] == 0],
        "overlapped_spacings": [s["every_s"] for s in overlapping],
        "marginless_spacings": [s["every_s"] for s in spacings if s["side_margin"] is None],
        "narrowest_margin_spacing": _narrowest_margin_spacing(spacings),
        "narrowest_margin_lead": _narrowest_margin_lead(spacings),
        "widest_margin_lead": _widest_margin_lead(spacings),
        "margin_span": _margin_span(spacings),
        "overlap_share": _overlap_share(spacings),
        "overlapped_spacing_share": _overlapped_spacing_share(spacings),
        "mean_overlap_depth": _mean_overlap_depth(spacings),
        "shallowest_overlap_spacing": _shallowest_overlap_spacing(spacings),
        "shallowest_overlap_margin": _shallowest_overlap_margin(spacings),
    }


def _widest_margin_spacing(spacings: list[dict]) -> float | None:
    """``every_s`` of the first spacing with the largest ``side_margin``; None
    when no spacing has one."""
    best = None
    for s in spacings:
        m = s["side_margin"]
        if m is not None and (best is None or m > best["side_margin"]):
            best = s
    return None if best is None else best["every_s"]


def _narrowest_margin_spacing(spacings: list[dict]) -> float | None:
    """``every_s`` of the first spacing with the smallest ``side_margin``; None
    when no spacing has one."""
    least = None
    for s in spacings:
        m = s["side_margin"]
        if m is not None and (least is None or m < least["side_margin"]):
            least = s
    return None if least is None else least["every_s"]


def _narrowest_margin_lead(spacings: list[dict]) -> float | None:
    """Second-smallest ``side_margin`` minus the smallest; None when fewer than
    two spacings have one, 0 on a tie."""
    least = None
    runner_up = None
    for s in spacings:
        m = s["side_margin"]
        if m is None:
            continue
        if least is None or m < least:
            runner_up = least
            least = m
        elif runner_up is None or m < runner_up:
            runner_up = m
    return None if least is None or runner_up is None else runner_up - least


def _widest_margin_lead(spacings: list[dict]) -> float | None:
    """Largest ``side_margin`` minus the second-largest; None when fewer than
    two spacings have one, 0 on a tie."""
    most = None
    second = None
    for s in spacings:
        m = s["side_margin"]
        if m is None:
            continue
        if most is None or m > most:
            second = most
            most = m
        elif second is None or m > second:
            second = m
    return None if most is None or second is None else most - second


def _margin_span(spacings: list[dict]) -> float | None:
    """Largest ``side_margin`` minus the smallest; None when fewer than two
    spacings have one."""
    margins = [s["side_margin"] for s in spacings if s["side_margin"] is not None]
    return None if len(margins) < 2 else max(margins) - min(margins)


def _overlap_share(spacings: list[dict]) -> float | None:
    """Part of ``margin_span`` at or below zero, as a fraction of it; None when
    the span is None or 0."""
    span = _margin_span(spacings)
    if span is None or span <= 0.0:
        return None
    margins = [s["side_margin"] for s in spacings if s["side_margin"] is not None]
    return (min(max(margins), 0.0) - min(min(margins), 0.0)) / span


def _overlapped_spacing_share(spacings: list[dict]) -> float | None:
    """Overlapped spacings (``side_margin`` <= 0) over spacings with a
    ``side_margin``; None when none has one."""
    margins = [s["side_margin"] for s in spacings if s["side_margin"] is not None]
    if not margins:
        return None
    return sum(1 for m in margins if m <= 0) / len(margins)


def _mean_overlap_depth(spacings: list[dict]) -> float | None:
    """Mean of minus ``side_margin`` over the overlapped spacings (``side_margin``
    <= 0); None when none overlaps. A plain loop, not ``sum()``, to match Rust."""
    depths = [
        s["side_margin"] for s in spacings if s["side_margin"] is not None and s["side_margin"] <= 0
    ]
    if not depths:
        return None
    total = 0.0
    for m in depths:
        total += m
    return -total / len(depths)


def _shallowest_overlap_spacing(spacings: list[dict]) -> float | None:
    """``every_s`` of the first overlapped spacing (``side_margin`` <= 0) with
    the largest ``side_margin``; None when none overlaps."""
    best = None
    for s in spacings:
        m = s["side_margin"]
        if m is not None and m <= 0 and (best is None or m > best["side_margin"]):
            best = s
    return None if best is None else best["every_s"]


def _shallowest_overlap_margin(spacings: list[dict]) -> float | None:
    """``side_margin`` of the overlapped spacing nearest to separating -- the
    largest ``side_margin`` that is <= 0; None when none overlaps."""
    best = None
    for s in spacings:
        m = s["side_margin"]
        if m is not None and m <= 0 and (best is None or m > best):
            best = m
    return best


def sweep_cost(df: pl.DataFrame, product: str, side: str, order_size: float) -> dict:
    """Session book-sweep cost for a marketable order, rounded to match Rust.

    Stage 1 walks each snapshot's book in the order a taker meets it -- asks
    cheapest first for a ``buy``, bids dearest first for a ``sell`` -- allocating
    the order across levels via a running total of the size ahead of each level;
    stage 2 prices each sweep against the touch it started from and averages over
    the window. Mirrors the Rust ``sweep_cost`` expression for expression -- the
    sorts fix the consumption order so the means are bit-identical. See the Rust
    ``SweepSummary`` doc for the field meanings.
    """
    if df.height == 0:
        raise ValueError("no book levels")
    # NaN and infinity are rejected explicitly; the Rust side rejects the same set.
    if not math.isfinite(order_size) or order_size <= 0:
        raise ValueError("order_size must be a positive finite number")
    # The taker crosses the opposite side of the book.
    book_side = {"buy": "ask", "sell": "bid"}.get(side)
    if book_side is None:
        raise ValueError(f"side must be buy or sell, got {side}")

    cum_before = pl.col("size").cum_sum().over("ts_ns") - pl.col("size")
    remaining = order_size - cum_before
    alloc = (
        pl.when(remaining <= 0)
        .then(0.0)
        .otherwise(pl.when(remaining < pl.col("size")).then(remaining).otherwise(pl.col("size")))
        .alias("alloc")
    )
    per_snap = (
        df.filter(pl.col("side") == book_side)
        .sort(["ts_ns", "price"], descending=[False, side == "sell"])
        .with_columns(alloc)
        .group_by("ts_ns")
        .agg(
            (pl.col("alloc") * pl.col("price")).sum().alias("notional"),
            pl.col("alloc").sum().alias("filled"),
            (pl.col("alloc") > 0).sum().cast(pl.Float64).alias("levels_consumed"),
            pl.col("price").first().alias("touch"),
        )
        .sort("ts_ns")
    )
    vwap = pl.col("notional") / pl.col("filled")
    touch = pl.col("touch")
    # Signed so a larger number is always worse for the taker on either side.
    slippage_bps = (
        (vwap - touch) / touch * 10_000.0 if side == "buy" else (touch - vwap) / touch * 10_000.0
    )
    row = per_snap.select(
        vwap.mean().alias("avg_sweep_vwap"),
        slippage_bps.mean().alias("avg_slippage_bps"),
        pl.col("levels_consumed").mean().alias("avg_levels_consumed"),
        (pl.col("filled") / order_size).mean().alias("avg_fill_ratio"),
        # 1e-9 absorbs float-sum noise: a book that exactly covers the order
        # must count as filled, not miss by an ulp.
        (pl.col("filled") >= order_size - 1e-9).sum().alias("filled_snapshots"),
    )
    return {
        "product": product,
        "side": side,
        "order_size": order_size,
        "snapshots": per_snap.height,
        "filled_snapshots": int(row["filled_snapshots"][0]),
        "avg_sweep_vwap": _r8(row["avg_sweep_vwap"][0]),
        "avg_slippage_bps": _r8(row["avg_slippage_bps"][0]),
        "avg_levels_consumed": _r8(row["avg_levels_consumed"][0]),
        "avg_fill_ratio": _r8(row["avg_fill_ratio"][0]),
    }


def sweep_curve(df: pl.DataFrame, product: str, side: str, sizes: list[float]) -> dict:
    """Fit the square-root impact law to the book's own sweep costs.

    ``calibrate_impact`` recovers the impact coefficients from a desk's realised
    fills; this recovers the temporary coefficient from an L2 capture alone, for
    the venue or product where no fills exist yet. Each size in the ladder is
    swept through the book by :func:`sweep_cost`, expressed against the mean
    resting depth as a participation rate, and the concave law
    ``measured_bps = coef_bps * sqrt(participation)`` is fitted through the
    origin over the fully-filled points. A size the book cannot fill has an
    understated cost, so it is reported with its short ``fill_ratio`` but
    excluded from the fit. Mirrors the Rust ``sweep_curve`` operation for
    operation -- the sort fixes the summation order so the recovered
    coefficients are bit-identical. See the Rust ``SweepCurveSummary`` doc for
    the field meanings.
    """
    if df.height == 0:
        raise ValueError("no book levels")
    if len(sizes) < 2:
        raise ValueError("need at least two order sizes to fit a curve")
    # The taker crosses the opposite side of the book; sweep_cost validates the
    # side too, but the depth denominator below needs it up front.
    book_side = {"buy": "ask", "sell": "bid"}.get(side)
    if book_side is None:
        raise ValueError(f"side must be buy or sell, got {side}")
    # Validate before sorting: a NaN has no order, so it must be rejected here
    # rather than corrupting the ladder. sweep_cost rejects the same set.
    for q in sizes:
        if not math.isfinite(q) or q <= 0:
            raise ValueError(f"order sizes must be positive finite numbers, got {q}")
    ladder = sorted(float(q) for q in sizes)
    for a, b in zip(ladder, ladder[1:], strict=False):
        if a == b:
            raise ValueError(f"duplicate order size {a}")

    # Mean resting size per snapshot on the swept side: the denominator that
    # turns an absolute order size into a participation rate.
    depth = (
        df.filter(pl.col("side") == book_side)
        .group_by("ts_ns")
        .agg(pl.col("size").sum().alias("depth"))
        .sort("ts_ns")
        .select(
            pl.col("depth").mean().alias("avg_depth"),
            pl.col("depth").count().alias("snapshots"),
        )
    )
    avg_depth = depth["avg_depth"][0]
    if avg_depth is None:
        raise ValueError(f"no levels on the {book_side} side")
    snapshots = int(depth["snapshots"][0])

    # Sweep the book once per ladder rung. Each rung is a full walk of every
    # snapshot, so the measured cost is the book's own answer, not a model's.
    swept = [sweep_cost(df, product, side, q) for q in ladder]
    participation = [q / avg_depth for q in ladder]
    measured_bps = [m["avg_slippage_bps"] for m in swept]
    fill_ratio = [m["avg_fill_ratio"] for m in swept]

    # Sufficient statistics for the origin-through fit of y on the single
    # regressor x = sqrt(participation), over the fully-filled points only. The
    # 1e-9 matches the fill tolerance sweep_cost uses.
    stats = (
        pl.DataFrame(
            {
                "order_size": ladder,
                "participation": participation,
                "measured_bps": measured_bps,
                "fill_ratio": fill_ratio,
            }
        )
        .sort("order_size")
        .filter(pl.col("fill_ratio") >= 1.0 - 1e-9)
        .with_columns(pl.col("participation").sqrt().alias("x"))
        .select(
            (pl.col("x") * pl.col("x")).sum().alias("sxx"),
            (pl.col("x") * pl.col("measured_bps")).sum().alias("sxy"),
            (pl.col("measured_bps") * pl.col("measured_bps")).sum().alias("syy"),
            pl.col("measured_bps").sum().alias("sy"),
            pl.col("measured_bps").count().alias("n"),
        )
    )
    fitted_points = int(stats["n"][0])
    if fitted_points < 2:
        raise ValueError(
            "need at least two fully-filled order sizes to fit the curve; "
            "the book is too thin for this ladder"
        )
    sxx = stats["sxx"][0]
    sxy = stats["sxy"][0]
    syy = stats["syy"][0]
    sy = stats["sy"][0]
    n = float(fitted_points)
    if sxx <= 0:
        raise ValueError("degenerate ladder: every participation rate is zero")
    coef = sxy / sxx

    ss_res_raw = syy - 2.0 * coef * sxy + coef * coef * sxx
    ss_res = ss_res_raw if ss_res_raw > 0 else 0.0
    ybar = sy / n
    ss_tot = syy - n * ybar * ybar
    rmse = math.sqrt(ss_res / n)
    r_squared = 0.0 if ss_tot == 0 else 1.0 - ss_res / ss_tot

    curve = []
    for q, part, meas, fill in zip(ladder, participation, measured_bps, fill_ratio, strict=True):
        modelled = coef * math.sqrt(part)
        curve.append(
            {
                "order_size": q,
                "participation": _r8(part),
                "measured_bps": _r8(meas),
                "modelled_bps": _r8(modelled),
                "residual_bps": _r8(meas - modelled),
                "fill_ratio": _r8(fill),
                "fitted": fill >= 1.0 - 1e-9,
            }
        )
    return {
        "product": product,
        "side": side,
        "snapshots": snapshots,
        "avg_depth": _r8(avg_depth),
        "points": len(ladder),
        "fitted_points": fitted_points,
        "coef_bps": _r8(coef),
        "rmse_bps": _r8(rmse),
        "r_squared": _r8(r_squared),
        "curve": curve,
    }


# The urgency grid the optimiser searches: 0.0 to 4.0 in steps of 0.1, so index
# 0 is exactly a TWAP. Fixed rather than adaptive because the chosen point must
# be identical in both engines.
_URGENCY_STEPS = 41


def _plan_schedule(
    slices: int,
    total_size: float,
    per_slice_volume: float,
    coef_bps: float,
    perm_coef_bps: float,
    sigma_bps: float,
    urgency: float,
) -> dict:
    """Build and price the exponential-front-load trajectory for one urgency.

    Mirrors the Rust ``plan`` in ``src/schedule.rs`` operation for operation,
    including the sort that fixes the summation order.
    """
    n = float(slices)
    idx = list(range(slices))
    # Polars gates the Rust-side `exp` behind a feature the crate does not pull
    # in, so the decay itself is evaluated in the host and handed to the engine
    # as a column. Both languages call the platform ``exp``, so the weights stay
    # bit-identical.
    raw = [math.exp(-urgency * i / n) for i in idx]
    frame = (
        pl.DataFrame({"slice": idx, "raw": raw}, schema={"slice": pl.Int64, "raw": pl.Float64})
        .sort("slice")
        .with_columns((pl.col("raw") / pl.col("raw").sum()).alias("weight"))
        .with_columns((pl.col("weight") * total_size).alias("size"))
        .with_columns((pl.col("size") / per_slice_volume).alias("participation"))
        .with_columns(
            (pl.col("participation").sqrt() * coef_bps * pl.col("weight")).alias("temp_bps"),
            (pl.col("participation") * perm_coef_bps * pl.col("weight")).alias("perm_bps"),
            (1.0 - pl.col("weight").cum_sum()).alias("remaining"),
        )
    )
    totals = frame.select(
        pl.col("temp_bps").sum().alias("temp"),
        pl.col("perm_bps").sum().alias("perm"),
        (pl.col("remaining") * pl.col("remaining")).sum().alias("var"),
        pl.col("participation").max().alias("max_participation"),
    )
    impact_bps = totals["temp"][0] + totals["perm"][0]
    risk_bps = sigma_bps * math.sqrt(totals["var"][0] / n)
    return {
        "weight": frame["weight"].to_list(),
        "size": frame["size"].to_list(),
        "participation": frame["participation"].to_list(),
        "temp_bps": frame["temp_bps"].to_list(),
        "perm_bps": frame["perm_bps"].to_list(),
        "remaining": frame["remaining"].to_list(),
        "impact_bps": impact_bps,
        "risk_bps": risk_bps,
        "total_bps": impact_bps + risk_bps,
        "max_participation": totals["max_participation"][0],
    }


def optimal_schedule(
    product: str,
    slices: int,
    total_size: float,
    per_slice_volume: float,
    coef_bps: float,
    perm_coef_bps: float = 0.0,
    sigma_bps: float = 0.0,
) -> dict:
    """Search the urgency grid for the cheapest execution trajectory.

    The rest of the engine measures, calibrates and prices a schedule someone
    else chose; this one chooses it. A candidate is an exponential front-load
    with urgency ``k`` -- slice ``i`` of ``n`` weighted by ``exp(-k * i / n)``,
    normalised to sum to one, so ``k = 0`` is exactly a TWAP. Each is priced
    with the same two-term impact model the rest of the repo uses plus the
    Almgren-Chriss timing-risk term ``sigma_bps * sqrt(mean(remaining^2))``, and
    the urgency minimising the sum wins. Mirrors the Rust ``optimal_schedule``
    operation for operation, including the rounding of the objective and the
    first-wins tie-break. See the Rust ``ScheduleSummary`` doc for the field
    meanings.
    """
    if slices < 1:
        raise ValueError("need at least one slice")
    for name, v in (("total_size", total_size), ("per_slice_volume", per_slice_volume)):
        if not math.isfinite(v) or v <= 0:
            raise ValueError(f"{name} must be a positive finite number, got {v}")
    for name, v in (
        ("coef_bps", coef_bps),
        ("perm_coef_bps", perm_coef_bps),
        ("sigma_bps", sigma_bps),
    ):
        if not math.isfinite(v) or v < 0:
            raise ValueError(f"{name} must be a non-negative finite number, got {v}")

    args = (slices, total_size, per_slice_volume, coef_bps, perm_coef_bps, sigma_bps)
    twap = _plan_schedule(*args, 0.0)
    # A schedule that cannot be traded is not a cheap schedule. The TWAP is the
    # flattest candidate on the grid, so if even it overruns the interval's
    # volume no urgency can fit and the caller must reslice.
    if twap["max_participation"] > 1.0:
        raise ValueError(
            f"a uniform schedule takes {twap['max_participation']:.4f} of the volume "
            "available per slice; use more slices or a smaller order"
        )

    # First-wins on a tie over an ascending grid, so the least urgent schedule
    # is preferred when two are priced the same to 8dp.
    best = twap
    best_urgency = 0.0
    best_score = _r8(best["total_bps"])
    for step in range(1, _URGENCY_STEPS):
        urgency = step / 10.0
        cand = _plan_schedule(*args, urgency)
        # Front-loading past what the interval can absorb is infeasible, not
        # free: such candidates are skipped rather than silently clipped.
        if cand["max_participation"] > 1.0:
            continue
        score = _r8(cand["total_bps"])
        if score < best_score:
            best_score = score
            best_urgency = urgency
            best = cand

    schedule = [
        {
            "slice": i,
            "weight": _r8(best["weight"][i]),
            "size": _r8(best["size"][i]),
            "participation": _r8(best["participation"][i]),
            "temp_bps": _r8(best["temp_bps"][i]),
            "perm_bps": _r8(best["perm_bps"][i]),
            "remaining": _r8(best["remaining"][i]),
        }
        for i in range(slices)
    ]
    return {
        "product": product,
        "slices": slices,
        "total_size": _r8(total_size),
        "per_slice_volume": _r8(per_slice_volume),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "sigma_bps": _r8(sigma_bps),
        "urgency": _r8(best_urgency),
        "impact_bps": _r8(best["impact_bps"]),
        "risk_bps": _r8(best["risk_bps"]),
        "total_bps": _r8(best["total_bps"]),
        "twap_impact_bps": _r8(twap["impact_bps"]),
        "twap_risk_bps": _r8(twap["risk_bps"]),
        "twap_total_bps": _r8(twap["total_bps"]),
        "saving_bps": _r8(twap["total_bps"] - best["total_bps"]),
        "schedule": schedule,
    }


def _volume_profile(df: pl.DataFrame, bucket_ns: int) -> pl.DataFrame:
    """Per-bucket volume and VWAP, ascending by bucket.

    The ticks are sorted first, exactly as ``bars`` does, so the within-bucket
    summation order does not depend on the order the capture arrived in.
    Mirrors the Rust ``volume_profile`` in ``src/pov.rs``.
    """
    return (
        df.sort("ts_ns")
        .with_columns(((pl.col("ts_ns") // bucket_ns) * bucket_ns).alias("bucket_ns"))
        .group_by("bucket_ns")
        .agg(
            pl.col("size").sum().alias("volume"),
            (pl.col("price") * pl.col("size")).sum().alias("pv"),
        )
        .sort("bucket_ns")
        .with_columns((pl.col("pv") / pl.col("volume")).alias("vwap"))
    )


def _validate_pov(
    bucket_ns: int, parent_qty: float, cap: float, coef_bps: float, perm_coef_bps: float
) -> None:
    """The argument checks every volume plan shares; mirrors the Rust ``validate``."""
    if bucket_ns < 1:
        raise ValueError(f"bucket_ns must be >= 1, got {bucket_ns}")
    if not math.isfinite(parent_qty) or parent_qty <= 0:
        raise ValueError(f"parent_qty must be a positive finite number, got {parent_qty}")
    if not math.isfinite(cap) or cap <= 0 or cap > 1:
        raise ValueError(f"cap must be in (0, 1], got {cap}")
    for name, v in (("coef_bps", coef_bps), ("perm_coef_bps", perm_coef_bps)):
        if not math.isfinite(v) or v < 0:
            raise ValueError(f"{name} must be a non-negative finite number, got {v}")


def _measured(df: pl.DataFrame, bucket_ns: int) -> tuple[pl.DataFrame, list[float], float]:
    """A capture's profile, per-bucket volumes and total, refusing one no plan
    can be priced on. Mirrors the Rust ``measured``."""
    if df.height == 0:
        raise ValueError("no ticks")
    profile = _volume_profile(df, bucket_ns)
    volume = profile["volume"].to_list()
    # Summed in an explicit loop, not with the built-in ``sum``: from Python 3.12
    # that compensates float error and Rust's plain running sum does not, so the
    # two engines' totals could differ in the last bit.
    total_volume = 0.0
    for v in volume:
        total_volume += v
    if total_volume <= 0:
        raise ValueError("zero traded volume")
    # A bucket that traded nothing has no VWAP to execute at. Buckets only exist
    # where trades landed, so this means one whose trades all had zero size.
    for i, v in enumerate(volume):
        if v <= 0:
            raise ValueError(
                f"bucket {profile['bucket_ns'][i]} traded no volume and cannot be priced"
            )
    return profile, volume, total_volume


def _slots(profile: pl.DataFrame, bucket_ns: int) -> list[int]:
    """Bucket positions from the capture's first bucket: captures from different
    sessions line up by time into the session, not by wall clock."""
    bucket = profile["bucket_ns"].to_list()
    return [(b - bucket[0]) // bucket_ns for b in bucket]


def pov_schedule(
    df: pl.DataFrame,
    product: str,
    bucket_ns: int,
    parent_qty: float,
    cap: float,
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """The schedule the capture's own volume implies.

    ``optimal_schedule`` chooses a trajectory against a single assumed
    ``per_slice_volume``. Real volume is not flat, and a clock-uniform slice
    dropped into a thin interval is a large share of a small market. This plan
    is derived from measured volume instead: the capture is bucketed, and each
    bucket gets the parent order in proportion to the volume it actually traded.

    Two properties follow from that allocation, and both are reported rather
    than assumed -- participation is ``parent_qty / total_volume`` in *every*
    bucket by construction, so the cap is a single scalar check with nothing to
    redistribute; and the achieved price is the volume-weighted mean of the
    bucket VWAPs, which is the session VWAP itself, so ``pov_tracking_bps`` is
    zero up to rounding.

    The clock-uniform allocation of the same quantity over the same buckets is
    priced alongside it as the benchmark, and has neither property. Mirrors the
    Rust ``pov_schedule`` operation for operation; see the Rust ``PovPlan`` doc
    for the field meanings.
    """
    _validate_pov(bucket_ns, parent_qty, cap, coef_bps, perm_coef_bps)
    profile, volume, total_volume = _measured(df, bucket_ns)

    participation = parent_qty / total_volume
    if participation > cap:
        raise ValueError(
            f"a volume-proportional schedule takes {participation:.4f} of the traded "
            f"volume, above the cap {cap:.4f}; use a smaller order or raise the cap"
        )

    n = profile.height
    priced = (
        profile.with_columns((pl.col("volume") / total_volume).alias("share"))
        .with_columns(
            (pl.col("share") * parent_qty).alias("size"),
            (parent_qty / n / pl.col("volume")).alias("twap_participation"),
        )
        .with_columns(
            (pl.col("share") * (coef_bps * math.sqrt(participation))).alias("temp_bps"),
            (pl.col("share") * (perm_coef_bps * participation)).alias("perm_bps"),
            (pl.col("share") * pl.col("vwap")).alias("pov_pv"),
            (pl.col("vwap") / n).alias("twap_pv"),
        )
        .with_columns(
            (pl.col("twap_participation").sqrt() * (coef_bps / n)).alias("twap_temp_bps"),
            (pl.col("twap_participation") * (perm_coef_bps / n)).alias("twap_perm_bps"),
        )
    )
    totals = priced.select(
        pl.col("temp_bps").sum().alias("temp"),
        pl.col("perm_bps").sum().alias("perm"),
        pl.col("pov_pv").sum().alias("pov_price"),
        pl.col("twap_pv").sum().alias("twap_price"),
        pl.col("twap_temp_bps").sum().alias("twap_temp"),
        pl.col("twap_perm_bps").sum().alias("twap_perm"),
        pl.col("twap_participation").max().alias("twap_max"),
    )

    session = session_vwap(df)
    pov_price = totals["pov_price"][0]
    twap_price = totals["twap_price"][0]
    pov_impact = totals["temp"][0] + totals["perm"][0]
    twap_impact = totals["twap_temp"][0] + totals["twap_perm"][0]
    twap_max = totals["twap_max"][0]

    schedule = [
        {
            "bucket_ns": priced["bucket_ns"][i],
            "volume": _r8(volume[i]),
            "volume_share": _r8(priced["share"][i]),
            "vwap": _r8(priced["vwap"][i]),
            "size": _r8(priced["size"][i]),
            "participation": _r8(participation),
            "temp_bps": _r8(priced["temp_bps"][i]),
            "perm_bps": _r8(priced["perm_bps"][i]),
        }
        for i in range(n)
    ]
    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "buckets": n,
        "parent_qty": _r8(parent_qty),
        "cap": _r8(cap),
        "total_volume": _r8(total_volume),
        "participation": _r8(participation),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "session_vwap": session,
        "pov_price": _r8(pov_price),
        "pov_tracking_bps": _r8((pov_price - session) / session * 1e4),
        "pov_impact_bps": _r8(pov_impact),
        "twap_price": _r8(twap_price),
        "twap_tracking_bps": _r8((twap_price - session) / session * 1e4),
        "twap_impact_bps": _r8(twap_impact),
        "twap_max_participation": _r8(twap_max),
        "twap_feasible": _r8(twap_max) <= _r8(cap),
        "edge_bps": _r8(twap_impact - pov_impact),
        "schedule": schedule,
    }


def pov_backtest(
    plan_df: pl.DataFrame,
    exec_df: pl.DataFrame,
    bucket_ns: int,
    parent_qty: float,
    cap: float,
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """A volume plan, judged out of sample.

    ``pov_schedule``'s two properties -- constant participation and exact VWAP
    tracking -- hold only in the capture the plan was built from. This replays
    the allocation derived from ``plan_df`` against ``exec_df``, aligned by time
    into the session, and reports what the forecast error did.

    The comparison point is the oracle: the volume-following plan built on the
    execution capture itself. Under the two-term law, equal participation in
    every bucket minimises impact per unit of parent, so ``forecast_cost_bps`` is
    never negative -- reported, not assumed. A cap breach is reported
    (``feasible: False``) rather than refused. Mirrors the Rust ``pov_backtest``
    operation for operation; see the Rust ``PovBacktest`` doc for the fields.
    """
    _validate_pov(bucket_ns, parent_qty, cap, coef_bps, perm_coef_bps)
    try:
        plan_profile, plan_volume, plan_total = _measured(plan_df, bucket_ns)
    except ValueError as e:
        raise ValueError(f"plan capture: {e}") from e
    try:
        exec_profile, _, exec_total = _measured(exec_df, bucket_ns)
    except ValueError as e:
        raise ValueError(f"execution capture: {e}") from e

    product = exec_df["product"][0]
    if plan_df["product"][0] != product:
        raise ValueError(
            f"the plan capture is {plan_df['product'][0]} but the execution capture is {product}"
        )
    plan_slots = _slots(plan_profile, bucket_ns)
    exec_slots = _slots(exec_profile, bucket_ns)
    if plan_slots != exec_slots:
        raise ValueError(
            f"the captures cover different buckets: the plan traded in slots {plan_slots}, "
            f"the execution in {exec_slots}"
        )

    plan_share = [v / plan_total for v in plan_volume]
    session = session_vwap(exec_df)
    oracle_participation, oracle_impact = _oracle(parent_qty, exec_total, coef_bps, perm_coef_bps)
    exec_bucket_volume = exec_profile["volume"].to_list()
    exec_bucket_vwap = exec_profile["vwap"].to_list()
    executed = _capped_execution(
        plan_share,
        exec_bucket_volume,
        exec_bucket_vwap,
        parent_qty,
        cap,
        coef_bps,
        perm_coef_bps,
        session,
    )
    priced = _price_plan(
        plan_share, exec_slots, exec_profile, exec_total, parent_qty, coef_bps, perm_coef_bps
    )
    score = _score(priced, session, cap, oracle_impact)
    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "buckets": len(exec_slots),
        "parent_qty": _r8(parent_qty),
        "cap": _r8(cap),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "plan_volume": _r8(plan_total),
        "exec_volume": _r8(exec_total),
        "profile_distance": score["profile_distance"],
        "session_vwap": session,
        "price": score["price"],
        "tracking_bps": score["tracking_bps"],
        "impact_bps": score["impact_bps"],
        "max_participation": score["max_participation"],
        "feasible": score["feasible"],
        "oracle_participation": _r8(oracle_participation),
        "oracle_impact_bps": _r8(oracle_impact),
        "oracle_feasible": _r8(oracle_participation) <= _r8(cap),
        "forecast_cost_bps": score["forecast_cost_bps"],
        "capped": executed["capped"],
        "spread": executed["spread"],
        "schedule": priced["schedule"],
    }


def _capped_replay(
    plan_share: list[float],
    volume: list[float],
    vwap: list[float],
    parent_qty: float,
    cap: float,
    coef_bps: float,
    perm_coef_bps: float,
    session: float,
) -> dict:
    """The plan executed under the cap with forward carry: each slot takes its
    planned size plus the earlier shortfall, up to ``cap`` times its traded
    volume, and defers the rest. Plain loops in slot order; mirrors the Rust
    ``capped_replay`` (see ``CappedReplay`` for the fields)."""
    carry = 0.0
    filled = pv = impact = max_p = 0.0
    capped_slots = 0
    sizes = []
    for share, vol, px in zip(plan_share, volume, vwap, strict=True):
        want = share * parent_qty + carry
        fill = min(want, cap * vol)
        if fill < want:
            capped_slots += 1
        carry = want - fill
        p = fill / vol
        w = fill / parent_qty
        filled += fill
        pv += fill * px
        impact += w * math.sqrt(p) * coef_bps + w * p * perm_coef_bps
        max_p = max(max_p, p)
        sizes.append(_r8(fill))
    price = pv / filled
    return {
        "filled_qty": _r8(filled),
        "unfilled_qty": _r8(carry),
        "completed": _r8(carry) == 0.0,
        "capped_slots": capped_slots,
        "price": _r8(price),
        "tracking_bps": _r8((price - session) / session * 1e4),
        "impact_bps": _r8(impact),
        "filled_impact_bps": _filled_impact(impact, parent_qty, filled),
        "max_participation": _r8(max_p),
        "sizes": sizes,
    }


def _spread_plan(
    plan_share: list[float],
    volume: list[float],
    vwap: list[float],
    parent_qty: float,
    cap: float,
    coef_bps: float,
    perm_coef_bps: float,
    session: float,
) -> dict:
    """The plan reshaped to fit the cap: each pass scales the shares of the
    still-free slots to the quantity left, pins every slot that scaling would
    push past its cap, and repeats. Water-filling, so it defers nothing and
    fills the whole parent whenever the session had the volume. Plain loops in
    slot order; mirrors the Rust ``spread_plan`` (see ``SpreadPlan`` for the
    fields)."""
    n = len(plan_share)
    sizes = [0.0] * n
    pinned = [False] * n
    remaining = parent_qty
    capped_slots = 0
    while True:
        free_share = 0.0
        for i in range(n):
            if not pinned[i]:
                free_share += plan_share[i]
        # Every slot is pinned: the session had no room for the rest.
        if free_share == 0.0:
            break
        scale = remaining / free_share
        newly_pinned = 0
        for i in range(n):
            if not pinned[i] and scale * plan_share[i] > cap * volume[i]:
                pinned[i] = True
                sizes[i] = cap * volume[i]
                remaining -= sizes[i]
                newly_pinned += 1
        if newly_pinned == 0:
            for i in range(n):
                if not pinned[i]:
                    sizes[i] = scale * plan_share[i]
            remaining = 0.0
            break
        capped_slots += newly_pinned

    filled = pv = impact = max_p = 0.0
    reported = []
    for size, vol, px in zip(sizes, volume, vwap, strict=True):
        p = size / vol
        w = size / parent_qty
        filled += size
        pv += size * px
        impact += w * math.sqrt(p) * coef_bps + w * p * perm_coef_bps
        max_p = max(max_p, p)
        reported.append(_r8(size))
    price = pv / filled
    return {
        "filled_qty": _r8(filled),
        "unfilled_qty": _r8(remaining),
        "completed": _r8(remaining) == 0.0,
        "capped_slots": capped_slots,
        "price": _r8(price),
        "tracking_bps": _r8((price - session) / session * 1e4),
        "impact_bps": _r8(impact),
        "filled_impact_bps": _filled_impact(impact, parent_qty, filled),
        "max_participation": _r8(max_p),
        "sizes": reported,
    }


def _capped_execution(
    plan_share: list[float],
    volume: list[float],
    vwap: list[float],
    parent_qty: float,
    cap: float,
    coef_bps: float,
    perm_coef_bps: float,
    session: float,
) -> dict:
    """Both ways of staying inside the cap, over one allocation: the deferring
    replay and the re-shaping spread. Their ``unfilled_qty`` bracket what a
    capped desk must miss, so neither is reported without the other. Mirrors the
    Rust ``capped_execution`` (see ``CappedExecution`` for the fields)."""
    args = (plan_share, volume, vwap, parent_qty, cap, coef_bps, perm_coef_bps, session)
    return {"capped": _capped_replay(*args), "spread": _spread_plan(*args)}


def _capped_gain(
    forecast: dict, naive: dict, parent_qty: float, shortfall_bps: float | None
) -> dict:
    """What pooling was worth under one capped execution: the improvement per
    unit *filled*, and the quantity the pooled plan missed that the naive one
    did not, kept separate.

    ``shortfall_bps`` is the caller's price for missing one unit of the parent.
    Given one, ``net_bps`` charges the shortfall at it; without one the field is
    ``None``, because the engine has no exchange rate of its own between basis
    points and quantity. ``breakeven_bps`` is the rate at which the two would
    cancel, which the engine *can* derive. Mirrors the Rust ``capped_gain``."""
    improvement = _r8(naive["filled_impact_bps"] - forecast["filled_impact_bps"])
    shortfall = _r8(forecast["unfilled_qty"] - naive["unfilled_qty"])
    net = None
    if shortfall_bps is not None:
        net = _r8(improvement - shortfall / parent_qty * shortfall_bps)
    return {
        "improvement_bps": improvement,
        "shortfall_qty": shortfall,
        "like_for_like": shortfall == 0.0,
        "net_bps": net,
        "breakeven_bps": _breakeven(improvement, shortfall, parent_qty),
    }


def _breakeven(improvement: float, shortfall: float, parent_qty: float) -> float | None:
    """The rate at which the gain and the shortfall cancel, or ``None`` when no
    non-negative rate can make them cancel -- one plan is then both cheaper per
    unit filled and missed less, so there is nothing to trade off. Mirrors the
    Rust ``breakeven``."""
    if shortfall == 0.0:
        return None
    rate = _r8(improvement * parent_qty / shortfall)
    return rate if rate > 0.0 else None


def _capped_improvement(
    forecast: dict, naive: dict, parent_qty: float, shortfall_bps: float | None
) -> dict:
    """Compare the pooled and naive plans under each capped execution. Mirrors
    the Rust ``capped_improvement``."""
    return {
        "capped": _capped_gain(forecast["capped"], naive["capped"], parent_qty, shortfall_bps),
        "spread": _capped_gain(forecast["spread"], naive["spread"], parent_qty, shortfall_bps),
    }


def pov_forecast(
    history: list[pl.DataFrame],
    exec_df: pl.DataFrame,
    bucket_ns: int,
    parent_qty: float,
    cap: float,
    coef_bps: float,
    perm_coef_bps: float = 0.0,
    half_life: float = 0.0,
    shortfall_bps: float | None = None,
) -> dict:
    """A volume forecast pooled from several sessions, scored out of sample.

    ``pov_backtest`` judges the naive forecast -- one earlier session's profile,
    used unchanged, noise and all. This plans on the weighted mean share profile
    of every ``history`` session instead (oldest first, weighted by session and
    never by volume, so a busy day cannot outvote a quiet one) and prices it
    against ``exec_df`` beside the naive forecast (the last history session
    alone) and the oracle.

    ``half_life`` is the decay of that weighting, in sessions: a capture ``age``
    sessions back is weighted ``0.5 ** (age / half_life)``, normalised over the
    history. It is the dial between the two forecasts already priced here --
    ``0`` disables the decay and pools every session equally, and a half-life far
    below one drives the weight onto the last session, where the forecast is the
    naive one.

    Both plans are also reported as a capped desk would have run them, through
    the same pair of executions ``pov_backtest`` uses. ``improvement_bps``
    compares the *uncapped* allocations, so it can credit a forecast for volume
    the cap would never have let it take; the capped executions are what that
    credit survives. The spread fills the whole parent whenever
    ``parent_qty <= cap * exec_volume`` whatever shape the forecast has, so under
    the reshape the shortfall belongs to the session, not to the forecast.

    ``capped_improvement`` asks the ``improvement_bps`` question again inside the
    cap, once per execution. It cannot be the same subtraction: the executions'
    ``impact_bps`` is per unit of parent, so an execution the cap left short
    looks cheaper for having traded less. It compares ``filled_impact_bps``
    instead and reports ``shortfall_qty`` beside it, because a plan that is
    cheaper per unit only because it missed more of the order is not better.

    ``shortfall_bps`` is the one way to collapse that pair into a single number:
    the price, in basis points of the parent, of missing one unit of it. Supply
    it and each gain also reports ``net_bps``; leave it out and the field is
    ``None``. The engine cannot supply it -- nothing in a volume capture says
    what the unfilled remainder costs. What it can supply is ``breakeven_bps``:
    the rate at which the gain and the shortfall cancel, so a caller with no
    rate still gets the threshold its own would have to clear.

    ``improvement_bps`` (``naive - forecast`` impact) has no sign guarantee:
    when the session repeats the last one, pooling only adds error. The shares
    are summed in an explicit loop, session by session, because the built-in
    ``sum`` compensates float error on recent Pythons and Rust does not. Mirrors
    the Rust ``pov_forecast`` operation for operation; see the Rust
    ``PovForecast`` doc for the fields.
    """
    _validate_pov(bucket_ns, parent_qty, cap, coef_bps, perm_coef_bps)
    if not math.isfinite(half_life) or half_life < 0:
        raise ValueError(f"half_life must be a non-negative finite number, got {half_life}")
    if shortfall_bps is not None and (not math.isfinite(shortfall_bps) or shortfall_bps < 0):
        raise ValueError(f"shortfall_bps must be a non-negative finite number, got {shortfall_bps}")
    if not history:
        raise ValueError("need at least one history capture")
    profiles = []
    shares = []
    for i, df in enumerate(history):
        try:
            profile, volume, total = _measured(df, bucket_ns)
        except ValueError as e:
            raise ValueError(f"history capture {i + 1}: {e}") from e
        shares.append([v / total for v in volume])
        profiles.append(profile)
    try:
        exec_profile, _, exec_total = _measured(exec_df, bucket_ns)
    except ValueError as e:
        raise ValueError(f"execution capture: {e}") from e

    product = exec_df["product"][0]
    exec_slots = _slots(exec_profile, bucket_ns)
    for i, (df, profile) in enumerate(zip(history, profiles, strict=True)):
        if df["product"][0] != product:
            raise ValueError(
                f"history capture {i + 1} is {df['product'][0]} "
                f"but the execution capture is {product}"
            )
        history_slots = _slots(profile, bucket_ns)
        if history_slots != exec_slots:
            raise ValueError(
                f"history capture {i + 1} covers different buckets: it traded in slots "
                f"{history_slots}, the execution in {exec_slots}"
            )

    n = len(exec_slots)
    weights = _pooling_weights(len(history), half_life)
    forecast_share = []
    for j in range(n):
        acc = 0.0
        for w, s in zip(weights, shares, strict=True):
            acc += w * s[j]
        forecast_share.append(acc)
    naive_share = list(shares[-1])

    session = session_vwap(exec_df)
    oracle_participation, oracle_impact = _oracle(parent_qty, exec_total, coef_bps, perm_coef_bps)
    args = (exec_slots, exec_profile, exec_total, parent_qty, coef_bps, perm_coef_bps)
    forecast = _price_plan(forecast_share, *args)
    naive = _price_plan(naive_share, *args)
    capped_args = (
        exec_profile["volume"].to_list(),
        exec_profile["vwap"].to_list(),
        parent_qty,
        cap,
        coef_bps,
        perm_coef_bps,
        session,
    )
    forecast_capped = _capped_execution(forecast_share, *capped_args)
    naive_capped = _capped_execution(naive_share, *capped_args)
    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "buckets": n,
        "sessions": len(history),
        "half_life": _r8(half_life),
        # Always False here: only the CLI knows whether --half-life was given.
        "half_life_defaulted": False,
        "weights": [_r8(w) for w in weights],
        "parent_qty": _r8(parent_qty),
        "cap": _r8(cap),
        "shortfall_bps": None if shortfall_bps is None else _r8(shortfall_bps),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "exec_volume": _r8(exec_total),
        "session_vwap": session,
        "forecast": _score(forecast, session, cap, oracle_impact),
        "naive": _score(naive, session, cap, oracle_impact),
        "forecast_capped": forecast_capped,
        "naive_capped": naive_capped,
        "capped_improvement": _capped_improvement(
            forecast_capped, naive_capped, parent_qty, shortfall_bps
        ),
        "oracle_participation": _r8(oracle_participation),
        "oracle_impact_bps": _r8(oracle_impact),
        "oracle_feasible": _r8(oracle_participation) <= _r8(cap),
        "improvement_bps": _r8(naive["impact"] - forecast["impact"]),
        "schedule": forecast["schedule"],
    }


def cap_sweep(
    history: list[pl.DataFrame],
    exec_df: pl.DataFrame,
    bucket_ns: int,
    parent_qty: float,
    cap_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
    half_life: float = 0.0,
) -> dict:
    """The shape of the breakeven rate, not one number.

    ``pov_forecast`` reports ``breakeven_bps`` -- what a missed unit would have
    to be worth for the verdict to flip -- but only at the one cap it was run
    with. The cap is a desk's own risk parameter, not a property of the market,
    so a threshold quoted at a single cap is quoted at an arbitrary point: a desk
    running at 15% of volume and one running at 30% ask the same question of the
    same session and get answers that are not comparable. Re-running across a
    grid of caps is what makes the number readable, exactly as ``sensitivity``
    does for the impact coefficient.

    Two things fall out that a single run cannot show.

    1. **Where the cap stops mattering.** ``like_for_like_from_cap`` is the
       smallest grid cap at or above which every point leaves the same quantity
       unfilled. Above it the pooled and naive plans are directly comparable and
       ``improvement_bps`` is the whole story; below it they are not.
    2. **Where there is no trade-off to price at all.** ``dominated_points``
       counts the caps at which a shortfall exists and yet no non-negative rate
       reverses the verdict. That is a property of the forward carry, not a
       degenerate case: a plan that gets more away early both misses less *and*
       pays less per unit filled, because the extra fill lands in the
       low-participation slots and raises their weight in the average. Where
       only a thin tail binds, one plan dominates outright and a rate has
       nothing to trade off; a genuine trade-off needs the cap to bind in the
       *even* buckets too, which is what the low end of a grid reaches.

    The three counts partition the grid: every point is ``like_for_like``,
    ``dominated``, or has a ``breakeven_bps``, and never two at once.

    There is deliberately no ``shortfall_bps``. The sweep exists for the caller
    who has no rate -- one who had a rate would read ``net_bps`` at their own cap
    and be done -- so accepting one would answer a question nobody holding this
    report is asking.

    Every point is the ``capped`` (forward-carry) arm. The ``spread`` arm fills
    the whole parent whenever ``parent_qty <= cap * exec_volume`` whatever shape
    the forecast has, so under the reshape the shortfall is a property of the
    session and not of the forecast.

    Mirrors ``cap_sweep`` in ``src/capsweep.rs`` operation for operation.
    """
    # One point is not a sweep, and an unsorted grid would make
    # ``like_for_like_from_cap`` meaningless -- it reads the grid as an ordering.
    if len(cap_grid) < 2:
        raise ValueError(f"cap_grid needs at least 2 points, got {len(cap_grid)}")
    for v in cap_grid:
        if not math.isfinite(v) or v <= 0.0 or v > 1.0:
            raise ValueError(f"cap_grid values must be in (0, 1], got {v}")
    for a, b in zip(cap_grid, cap_grid[1:], strict=False):
        if b <= a:
            raise ValueError(f"cap_grid must be strictly increasing, got {a} then {b}")

    points: list[dict] = []
    product = ""
    buckets = 0
    sessions = 0
    for c in cap_grid:
        # No ``shortfall_bps``: the sweep is for the caller who has no rate.
        r = pov_forecast(
            history,
            exec_df,
            bucket_ns,
            parent_qty,
            c,
            coef_bps,
            perm_coef_bps,
            half_life,
            None,
        )
        gain = r["capped_improvement"]["capped"]
        product = r["product"]
        buckets = r["buckets"]
        sessions = r["sessions"]
        points.append(
            {
                "cap": _r8(c),
                "forecast_unfilled_qty": r["forecast_capped"]["capped"]["unfilled_qty"],
                "naive_unfilled_qty": r["naive_capped"]["capped"]["unfilled_qty"],
                "improvement_bps": gain["improvement_bps"],
                "shortfall_qty": gain["shortfall_qty"],
                "like_for_like": gain["like_for_like"],
                "breakeven_bps": gain["breakeven_bps"],
                "dominated": not gain["like_for_like"] and gain["breakeven_bps"] is None,
            }
        )

    like_for_like_points = sum(1 for p in points if p["like_for_like"])
    dominated_points = sum(1 for p in points if p["dominated"])
    traded_off_points = sum(1 for p in points if p["breakeven_bps"] is not None)

    # The smallest cap from which the tail of the grid is like-for-like all the
    # way up. Scanning backwards is what makes it a threshold rather than the
    # first of several disconnected stretches.
    like_for_like_from_cap: float | None = None
    for p in reversed(points):
        if not p["like_for_like"]:
            break
        like_for_like_from_cap = p["cap"]

    rates = [p["breakeven_bps"] for p in points if p["breakeven_bps"] is not None]
    if rates:
        agg = pl.DataFrame({"breakeven_bps": rates}).select(
            pl.col("breakeven_bps").min().alias("lo"),
            pl.col("breakeven_bps").max().alias("hi"),
        )
        breakeven_min: float | None = _r8(float(agg["lo"][0]))
        breakeven_max: float | None = _r8(float(agg["hi"][0]))
    else:
        breakeven_min = None
        breakeven_max = None

    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "buckets": buckets,
        "sessions": sessions,
        "half_life": _r8(half_life),
        "half_life_defaulted": False,
        "parent_qty": _r8(parent_qty),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "points": points,
        "like_for_like_points": like_for_like_points,
        "dominated_points": dominated_points,
        "traded_off_points": traded_off_points,
        "like_for_like_from_cap": like_for_like_from_cap,
        "breakeven_min_bps": breakeven_min,
        "breakeven_max_bps": breakeven_max,
    }


def hl_sweep(
    history: list[pl.DataFrame],
    exec_df: pl.DataFrame,
    bucket_ns: int,
    parent_qty: float,
    cap: float,
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """Is the gain from pooling a property of the sessions, or of a number I picked?

    ``cap_sweep`` sweeps the cap, which is a parameter the desk *owns*: a desk
    knows it runs at 15% of volume, it just has no way to compare that answer
    with another desk's. ``half_life`` is not like that. Nobody knows how fast a
    market forgets its own volume profile, nothing in this repo fits it, and it
    is passed in because it has to be passed in. A verdict quoted at one
    half-life is therefore quoted at a guess, and the only honest thing to do
    with a guess is to show what happens when it is wrong.

    The grid runs between two limits the report names rather than implies.

    1. **A short half-life is the naive plan.** As ``half_life`` falls the weight
       collapses onto the most recent session, ``newest_weight`` goes to one, the
       pooled forecast becomes the plan it is being compared against, and
       ``improvement_bps`` goes to zero. A sweep whose left-hand end is not near
       zero has not been run short enough to see its own floor.
    2. **A long half-life is the flat pool.** As ``half_life`` grows the weights
       even out and the forecast converges on the equal-weight pooling that
       ``half_life = 0`` computes directly. ``flat_improvement_bps`` is that
       limit, run once and reported beside the grid so the reader can see which
       end of it the grid is approaching.

    Between those limits the number that matters is ``sign_stable``: whether
    pooling was worth something at *every* half-life on the grid, or whether the
    grid holds both a half-life at which pooling paid and one at which it cost.
    A ``False`` there is not a defect in the sweep -- it is the finding. It says
    the sign of the headline ``improvement_bps`` was decided by the guess and not
    by the sessions, and a desk that read one run would have had no way to know.
    ``improvement_span_bps`` puts a size on it: the width of the range a caller
    would have landed anywhere inside, purely by choosing differently.

    Like ``cap_sweep`` this takes no ``shortfall_bps``, and every point is the
    ``capped`` (forward-carry) arm -- under the ``spread`` reshape the shortfall
    is a property of the session rather than of the forecast, so it would not
    respond to the parameter being swept.

    Mirrors ``hl_sweep`` in ``src/hlsweep.rs`` operation for operation.
    """
    # One point is not a sweep, and the grid is read as an ordering: the report
    # describes it as running from the naive end to the flat end.
    if len(half_life_grid) < 2:
        raise ValueError(f"half_life_grid needs at least 2 points, got {len(half_life_grid)}")
    for v in half_life_grid:
        # Zero is rejected rather than accepted as "no decay". ``pov_forecast``
        # reads 0 as the equal-weight pool, which is the limit the *long* end of
        # this grid approaches -- so admitting it would put the grid's right-hand
        # limit at its left-hand end and invert the ordering the rest of the
        # report depends on. It is reported as ``flat_improvement_bps`` instead.
        if not math.isfinite(v) or v <= 0.0:
            raise ValueError(
                f"half_life_grid values must be positive and finite, got {v} "
                "(0 means no decay and is reported as flat_improvement_bps)"
            )
    for a, b in zip(half_life_grid, half_life_grid[1:], strict=False):
        if b <= a:
            raise ValueError(f"half_life_grid must be strictly increasing, got {a} then {b}")

    def run(hl: float) -> dict:
        # No ``shortfall_bps``: the sweep is for the caller who has no rate.
        return pov_forecast(
            history, exec_df, bucket_ns, parent_qty, cap, coef_bps, perm_coef_bps, hl, None
        )

    points: list[dict] = []
    product = ""
    buckets = 0
    sessions = 0
    for hl in half_life_grid:
        r = run(hl)
        gain = r["capped_improvement"]["capped"]
        product = r["product"]
        buckets = r["buckets"]
        sessions = r["sessions"]
        points.append(
            {
                "half_life": _r8(hl),
                "newest_weight": _r8(r["weights"][-1] if r["weights"] else 0.0),
                "improvement_bps": gain["improvement_bps"],
                "shortfall_qty": gain["shortfall_qty"],
                "like_for_like": gain["like_for_like"],
                "breakeven_bps": gain["breakeven_bps"],
                "dominated": not gain["like_for_like"] and gain["breakeven_bps"] is None,
            }
        )

    # The equal-weight pool, run once. This is the grid's long-half-life limit,
    # not a grid point, so it is reported beside the points and not among them.
    flat_improvement_bps = run(0.0)["capped_improvement"]["capped"]["improvement_bps"]

    gains = [p["improvement_bps"] for p in points]
    agg = pl.DataFrame({"improvement_bps": gains}).select(
        pl.col("improvement_bps").min().alias("lo"),
        pl.col("improvement_bps").max().alias("hi"),
    )
    improvement_min = _r8(float(agg["lo"][0]))
    improvement_max = _r8(float(agg["hi"][0]))

    # A zero does not flip a verdict, so only a strict sign on both sides counts
    # as unstable.
    sign_stable = not (any(v > 0.0 for v in gains) and any(v < 0.0 for v in gains))
    # Stable for want of a sign is not the same finding as stable, so say so.
    inert = flat_improvement_bps == 0.0 and all(v == 0.0 for v in gains)

    # Smallest half-life first on a tie: the grid is increasing, so scanning
    # forward with a strict comparison keeps the earliest of equal points.
    def pick(want: float) -> float:
        for p in points:
            if p["improvement_bps"] == want:
                return p["half_life"]
        return 0.0

    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "buckets": buckets,
        "sessions": sessions,
        "parent_qty": _r8(parent_qty),
        "cap": _r8(cap),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "points": points,
        "flat_improvement_bps": flat_improvement_bps,
        "improvement_min_bps": improvement_min,
        "improvement_max_bps": improvement_max,
        "improvement_span_bps": _r8(improvement_max - improvement_min),
        "sign_stable": sign_stable,
        "inert": inert,
        "best_half_life": pick(improvement_max),
        "worst_half_life": pick(improvement_min),
    }


def stability(
    history: list[pl.DataFrame],
    exec_df: pl.DataFrame,
    bucket_ns: int,
    parent_qty: float,
    cap_grid: list[float],
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """Does the cap ladder survive the half-life?

    ``cap_sweep`` fixes the half-life and sweeps the cap; ``hl_sweep`` fixes the
    cap and sweeps the half-life. A reader who wants to know whether a verdict
    read off the cap ladder would hold at a different half-life has had to run
    one half-life sweep per cap by hand. This runs them all, one row per cap,
    every row exactly the ``hl_sweep`` report ``pov-hl-sweep`` would print at
    that cap.

    The question is the one ``sign_stable`` asks, asked of every cap at once:
    ``stable_caps`` counts the rows on which pooling paid at every half-life or
    cost at every half-life, ``unstable_caps`` the rows on which the half-life
    decided, and ``inert_caps`` the rows on which pooling changed nothing at
    all -- the cap bound both plans identically. The three partition the grid.
    ``all_sign_stable`` is the one-word answer: no row was decided by the
    half-life. An inert row does not make it false, but it is not counted as
    evidence for it either.

    **There is deliberately no best cell.** A two-parameter grid scored on the
    session it is fitted to is the place a report stops describing and starts
    fitting: the cell with the largest ``improvement_bps`` is a cap *and* a
    half-life chosen with the answer already in hand, with twice the freedom
    ``best_half_life`` already warns about. That field is a one-dimensional
    shape; its two-dimensional twin would read as a recommendation however it
    was documented, so it is not computed. A test pins its absence.

    Like both sweeps it takes no ``shortfall_bps``, and every cell is the
    ``capped`` (forward-carry) arm.

    Mirrors ``stability`` in ``src/stability.rs`` operation for operation.
    """
    # The same rules as ``cap_sweep``, so a grid one command accepts the other
    # does too. The half-life grid is validated by ``hl_sweep`` itself.
    if len(cap_grid) < 2:
        raise ValueError(f"cap_grid needs at least 2 points, got {len(cap_grid)}")
    for v in cap_grid:
        if not math.isfinite(v) or v <= 0.0 or v > 1.0:
            raise ValueError(f"cap_grid values must be in (0, 1], got {v}")
    for a, b in zip(cap_grid, cap_grid[1:], strict=False):
        if b <= a:
            raise ValueError(f"cap_grid must be strictly increasing, got {a} then {b}")

    rows: list[dict] = []
    product = ""
    buckets = 0
    sessions = 0
    for c in cap_grid:
        s = hl_sweep(
            history, exec_df, bucket_ns, parent_qty, c, half_life_grid, coef_bps, perm_coef_bps
        )
        product = s["product"]
        buckets = s["buckets"]
        sessions = s["sessions"]
        rows.append(
            {
                "cap": s["cap"],
                "improvement_bps": [p["improvement_bps"] for p in s["points"]],
                "flat_improvement_bps": s["flat_improvement_bps"],
                "improvement_span_bps": s["improvement_span_bps"],
                "sign_stable": s["sign_stable"],
                "inert": s["inert"],
            }
        )

    # The three counts partition the grid: an inert row is sign-stable only
    # because it has no sign, so it is counted on its own and not as stable.
    inert_caps = sum(1 for r in rows if r["inert"])
    stable_caps = sum(1 for r in rows if r["sign_stable"] and not r["inert"])
    unstable_caps = sum(1 for r in rows if not r["sign_stable"])
    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "buckets": buckets,
        "sessions": sessions,
        "parent_qty": _r8(parent_qty),
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "half_lives": [_r8(h) for h in half_life_grid],
        "rows": rows,
        "inert_caps": inert_caps,
        "stable_caps": stable_caps,
        "unstable_caps": unstable_caps,
        "all_sign_stable": unstable_caps == 0,
    }


def _verdict(row: dict) -> str:
    """What one cap's row says once its direction is read as well as its stability.

    ``sign_stable`` alone cannot tell a row on which pooling paid at every
    half-life from one on which it cost at every half-life: both are "stable".
    Across folds that difference is the whole question, so the verdict names it.
    """
    if row["inert"]:
        return "inert"
    if not row["sign_stable"]:
        return "unstable"
    if any(v > 0.0 for v in row["improvement_bps"]):
        return "gain"
    if any(v < 0.0 for v in row["improvement_bps"]):
        return "loss"
    # Every grid point is zero but the row is not inert, so the flat pool is
    # the only figure that moved and it carries the direction.
    return "gain" if row["flat_improvement_bps"] > 0.0 else "loss"


def holdout(
    sessions: list[pl.DataFrame],
    bucket_ns: int,
    parent_qty: float,
    cap_grid: list[float],
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """Does the verdict survive the choice of held-out session?

    ``stability`` asks whether a cap's verdict survives the half-life, but it
    asks it of one input session. Which session is held out is itself a choice
    nobody fitted, and the grid has never been run with a different one. This
    runs it once per session: each takes a turn as the input while the others,
    in the order given, are the history. The fold that holds out the last
    session is exactly the report ``pov-stability`` prints for the same
    arguments.

    Each fold reduces every cap to one verdict -- ``inert``, ``gain``, ``loss``
    or ``unstable`` -- because two folds that are both sign-stable can still
    disagree on which sign. ``consensus`` is the verdict a cap was given in
    every fold, or ``mixed`` when the folds disagree; ``agreeing_caps`` counts
    the caps that are not ``mixed``, and ``all_agree`` is the one-word answer. A
    consensus of ``inert`` is agreement that nothing was measured, which is why
    the verdict is reported and not just a flag.

    **This is a rotation, not a backtest.** A fold that holds out an early
    session forecasts it from sessions that came after it, which no desk could
    have done. The rotation says how much the verdict depends on the session it
    was read from; it does not say what any of these plans would have earned.

    **There is deliberately no pooled figure and no best fold.** Averaging
    ``improvement_bps`` across folds would turn a handful of sessions into one
    number that reads as an estimate, and picking the fold with the kindest
    verdict is the fitting ``stability`` already refuses. A test pins the
    absence of both.

    Mirrors ``holdout`` in ``src/holdout.rs`` operation for operation.
    """
    # Each fold pools the other sessions, and a pool of one is not a pool.
    if len(sessions) < 3:
        raise ValueError(f"holdout needs at least 3 sessions, got {len(sessions)}")

    folds: list[dict] = []
    grid: dict = {}
    for held_out in range(len(sessions)):
        history = [s for i, s in enumerate(sessions) if i != held_out]
        grid = stability(
            history,
            sessions[held_out],
            bucket_ns,
            parent_qty,
            cap_grid,
            half_life_grid,
            coef_bps,
            perm_coef_bps,
        )
        folds.append(
            {
                "held_out": held_out,
                "verdicts": [_verdict(r) for r in grid["rows"]],
                "flat_improvement_bps": [r["flat_improvement_bps"] for r in grid["rows"]],
                "inert_caps": grid["inert_caps"],
                "stable_caps": grid["stable_caps"],
                "unstable_caps": grid["unstable_caps"],
            }
        )

    caps = [r["cap"] for r in grid["rows"]]
    consensus = [
        folds[0]["verdicts"][c]
        if all(f["verdicts"][c] == folds[0]["verdicts"][c] for f in folds)
        else "mixed"
        for c in range(len(caps))
    ]
    agreeing_caps = sum(1 for v in consensus if v != "mixed")
    return {
        "product": grid["product"],
        "bucket_ns": bucket_ns,
        "buckets": grid["buckets"],
        "sessions": len(sessions),
        "parent_qty": grid["parent_qty"],
        "coef_bps": grid["coef_bps"],
        "perm_coef_bps": grid["perm_coef_bps"],
        "caps": caps,
        "half_lives": grid["half_lives"],
        "folds": folds,
        "consensus": consensus,
        "agreeing_caps": agreeing_caps,
        "all_agree": agreeing_caps == len(consensus),
    }


def walk_forward(
    sessions: list[pl.DataFrame],
    bucket_ns: int,
    parent_qty: float | None,
    cap_grid: list[float],
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
    window: int | None = None,
    parent_share: float | None = None,
) -> dict:
    """Does the verdict hold when each session is forecast only from its past?

    ``holdout`` rotates the held-out session, and says of itself that it is not
    a backtest: a fold that holds out an early session forecasts it from
    sessions that came after it. This is the version a desk could have run.
    Session ``i`` is the input and sessions ``0..i`` are the history, for every
    ``i`` from 2 up, so no fold reads a session later than the one it scores.
    The sessions must be given oldest first and must not overlap in time, and
    that is checked against their timestamps instead of taken on trust.

    The last fold is the report ``pov-stability`` prints for the same
    arguments, and the last fold of ``holdout`` on the same sessions. Every
    earlier fold differs from the rotation's, because the rotation hands it the
    future.

    **The folds are not like for like.** Each one pools one more session than
    the fold before it, so a verdict that changes along the walk may be the
    history growing and not the input differing. ``consensus`` is still the
    verdict every fold gave a cap, or ``mixed``; it says whether the reading
    was the same at every step, not why it was not.

    **A window makes them so, at a price.** With ``window`` set, every fold
    pools exactly that many sessions, the ones immediately before its input, so
    two folds differ in which sessions they read and not in how many. What it
    costs is the oldest sessions, which later folds no longer see, and one fold
    per session the window is wider than two. Nothing here chooses a window:
    the two walks are two questions, and a cap they read differently is a cap
    whose verdict depended on how far back the history went.

    **There is deliberately no pooled figure and no best fold**, for the reason
    ``holdout`` gives. With ``n`` sessions there are only ``n - 2`` folds, or
    ``n - window`` on a rolling walk, which is a count to read beside the
    consensus and not a sample to average over.

    **A fixed parent is a different order on a different day.** The same size
    is a large share of a quiet session and a sliver of a busy one, and a cap
    that never binds cannot tell plans apart. With ``parent_share`` set, and
    ``parent_qty`` then ``None``, each fold sizes its parent as that share of
    its history's mean session volume: a number the desk had before the session
    opened, never the volume of the session it scores. The fold's
    ``parent_qty`` says what it came to.

    Mirrors ``walk_forward`` / ``walk_forward_share`` in ``src/walkforward.rs``
    operation for operation.
    """
    _check_parent(parent_qty, parent_share)
    return _walk(
        sessions,
        bucket_ns,
        parent_qty,
        cap_grid,
        half_life_grid,
        coef_bps,
        perm_coef_bps,
        window,
        None,
        parent_share,
    )


def _check_parent(parent_qty: float | None, parent_share: float | None) -> None:
    """A walk sizes its parent one way or the other, never both or neither."""
    if (parent_qty is None) == (parent_share is None):
        raise ValueError("give exactly one of parent_qty and parent_share")


def _history_parent(history: list[pl.DataFrame], bucket_ns: int, share: float) -> float:
    """``share`` of the mean volume of the history sessions. Each session's
    volume is the total the forecast itself measures, added in an explicit loop,
    oldest first, as the Rust ``history_parent`` adds them."""
    total = 0.0
    for s in history:
        total += _measured(s, bucket_ns)[2]
    return share * (total / len(history))


def _walk(
    sessions: list[pl.DataFrame],
    bucket_ns: int,
    parent_qty: float,
    cap_grid: list[float],
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float,
    window: int | None,
    growing: dict | None,
    parent_share: float | None = None,
) -> dict:
    """``walk_forward``, given the growing walk of the same sessions when there
    is one. A window of ``w`` opens on session ``w`` with sessions ``0..w``
    behind it, which the growing walk has already scored, so that fold is taken
    from it and not worked out a second time. Mirrors the Rust ``walk``."""
    # A pool of one is not a pool, so the first fold is session 2; and one
    # fold has nothing to agree with, so the walk needs a second.
    if len(sessions) < 4:
        raise ValueError(f"walk-forward needs at least 4 sessions, got {len(sessions)}")
    if window is not None:
        if window < 2:
            raise ValueError(f"walk-forward window must be at least 2 sessions, got {window}")
        if len(sessions) < window + 2:
            raise ValueError(
                f"walk-forward with a window of {window} needs at least "
                f"{window + 2} sessions, got {len(sessions)}"
            )
    # A share above one asks for more than a whole session's volume, which no
    # cap in (0, 1] could fill.
    if parent_share is not None and not (math.isfinite(parent_share) and 0.0 < parent_share <= 1.0):
        raise ValueError(f"parent_share must be in (0, 1], got {parent_share}")
    prev_end = None
    for i, s in enumerate(sessions):
        if s.height == 0:
            raise ValueError(f"walk-forward session {i} is empty")
        start, end = s["ts_ns"].min(), s["ts_ns"].max()
        if prev_end is not None and start <= prev_end:
            raise ValueError(
                "walk-forward sessions must be in time order: "
                f"session {i} starts at or before session {i - 1} ends"
            )
        prev_end = end

    folds: list[dict] = []
    grid: dict = {}
    for i in range(2 if window is None else window, len(sessions)):
        history_from = 0 if window is None else i - window
        # Only a window's first fold starts at session 0, and it is never its
        # last, so ``grid`` is always set by the time it is read below.
        if growing is not None and history_from == 0:
            folds.append(growing["folds"][i - 2])
            continue
        history = sessions[history_from:i]
        fold_parent = (
            parent_qty
            if parent_share is None
            else _history_parent(history, bucket_ns, parent_share)
        )
        grid = stability(
            history,
            sessions[i],
            bucket_ns,
            fold_parent,
            cap_grid,
            half_life_grid,
            coef_bps,
            perm_coef_bps,
        )
        folds.append(
            {
                "input": i,
                "history_from": history_from,
                "parent_qty": grid["parent_qty"],
                "verdicts": [_verdict(r) for r in grid["rows"]],
                "flat_improvement_bps": [r["flat_improvement_bps"] for r in grid["rows"]],
                "inert_caps": grid["inert_caps"],
                "stable_caps": grid["stable_caps"],
                "unstable_caps": grid["unstable_caps"],
            }
        )

    caps = [r["cap"] for r in grid["rows"]]
    consensus = [
        folds[0]["verdicts"][c]
        if all(f["verdicts"][c] == folds[0]["verdicts"][c] for f in folds)
        else "mixed"
        for c in range(len(caps))
    ]
    agreeing_caps = sum(1 for v in consensus if v != "mixed")
    return {
        "product": grid["product"],
        "bucket_ns": bucket_ns,
        "buckets": grid["buckets"],
        "sessions": len(sessions),
        "window": window,
        "parent_qty": grid["parent_qty"] if parent_share is None else None,
        "parent_share": None if parent_share is None else _r8(parent_share),
        "coef_bps": grid["coef_bps"],
        "perm_coef_bps": grid["perm_coef_bps"],
        "caps": caps,
        "half_lives": grid["half_lives"],
        "folds": folds,
        "consensus": consensus,
        "agreeing_caps": agreeing_caps,
        "all_agree": agreeing_caps == len(consensus),
    }


def window_sweep(
    sessions: list[pl.DataFrame],
    bucket_ns: int,
    parent_qty: float | None,
    cap_grid: list[float],
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
    parent_share: float | None = None,
) -> dict:
    """Does the walk's answer depend on how far back its history goes?

    ``walk_forward`` takes a window and says nothing chooses one. That leaves
    the window where the half-life was before ``pov-hl-sweep``: a parameter
    nobody fits, quoted at whichever value was typed. This runs the walk at
    every window the sessions allow -- the growing history first, then ``2`` up
    to ``sessions - 2`` -- and reports what moved.

    Two things are compared, because the walks share only so much. A walk's
    ``consensus`` rests on its own folds, and a wider window has fewer of them,
    so ``consensus_stable`` says a cap read the same along every walk without
    the walks having scored the same sessions -- and ``mixed`` along every walk
    is the same reading too, which is why ``settled_caps`` counts only the caps
    that matched on a verdict. The newest session is the one
    input every walk scores, so ``last_fold_stable`` and ``last_fold_span_bps``
    compare like with like: the same session, forecast from histories of
    different depth. A span beside an unchanged verdict is a size that depended
    on the window under a sign that did not.

    **The walks overlap, and the sweep counts by how much.** A window of ``w``
    starts on session ``w`` with sessions ``0..w`` behind it, which is the fold
    the growing walk ran there: one calculation, reported by two walks. So each
    windowed walk brings one fold fewer than it lists, ``distinct_folds`` is
    what is left of ``folds_run``, and ``inputs`` sets every scored session
    against the walks that scored it. A session with one history under it was
    not compared with anything, whatever ``consensus_stable`` says of the walks
    it sits in; ``compared_inputs`` counts the sessions that were. The shared
    fold is worked out once: the sweep runs ``stability`` ``distinct_folds``
    times, not ``folds_run``.

    **The newest session is one row of several, and the sweep reads them all.**
    ``last_fold_stable`` and ``last_fold_span_bps`` are the last entry of
    ``inputs``. ``every_input_stable`` asks the same of every entry,
    ``widest_span_bps`` and ``widest_span_input`` say how far a cap's size
    moved and on which session, and ``newest_only_caps`` counts the caps that
    held on the newest session and split on an earlier one -- the ones the
    newest-session reading passes and the full table does not. Earlier sessions
    are scored by fewer walks, so this is not a stricter test of the same
    thing: it is the rest of the comparisons the sweep already made.

    **There is deliberately no best window.** The walks are listed in the order
    they were run, and nothing here ranks them: a window picked for the verdict
    it gives is a verdict picked.

    With ``parent_share`` each fold sizes its own parent, as in
    ``walk_forward``, so a deeper history is a different parent as well as a
    different forecast and ``span_bps`` holds both. The fold a window shares
    with the growing walk has the same history and so the same parent.

    Mirrors ``window_sweep`` / ``window_sweep_share`` in ``src/walkforward.rs``
    operation for operation.
    """
    _check_parent(parent_qty, parent_share)
    windows: list[int | None] = [None, *range(2, len(sessions) - 1)]
    reports: list[dict] = []
    for window in windows:
        reports.append(
            _walk(
                sessions,
                bucket_ns,
                parent_qty,
                cap_grid,
                half_life_grid,
                coef_bps,
                perm_coef_bps,
                window,
                reports[0] if reports else None,
                parent_share,
            )
        )
    walks = [
        {
            "window": r["window"],
            "folds": len(r["folds"]),
            "consensus": r["consensus"],
            "agreeing_caps": r["agreeing_caps"],
            # ``walk_forward`` refuses fewer than two folds, so there is a last.
            "last_verdicts": r["folds"][-1]["verdicts"],
            "last_flat_improvement_bps": r["folds"][-1]["flat_improvement_bps"],
        }
        for r in reports
    ]

    first = reports[0]
    caps = range(len(first["caps"]))
    consensus_stable = [
        all(w["consensus"][c] == walks[0]["consensus"][c] for w in walks) for c in caps
    ]
    last_fold_stable = [
        all(w["last_verdicts"][c] == walks[0]["last_verdicts"][c] for w in walks) for c in caps
    ]
    last_fold_span_bps = []
    for c in caps:
        values = [w["last_flat_improvement_bps"][c] for w in walks]
        last_fold_span_bps.append(_r8(max(values) - min(values)))
    # Two walks that are both ``mixed`` match without either having settled.
    settled_caps = sum(
        1 for c in caps if consensus_stable[c] and walks[0]["consensus"][c] != "mixed"
    )
    inputs = []
    for i in range(2, len(sessions)):
        # The growing walk scores every session from the third on, so there is
        # always a first.
        scored = [f for r in reports for f in r["folds"] if f["input"] == i]
        spans = []
        for c in caps:
            values = [f["flat_improvement_bps"][c] for f in scored]
            spans.append(_r8(max(values) - min(values)))
        inputs.append(
            {
                "input": i,
                "walks": len(scored),
                "histories": len({f["history_from"] for f in scored}),
                "verdict_stable": [
                    all(f["verdicts"][c] == scored[0]["verdicts"][c] for f in scored) for c in caps
                ],
                "span_bps": spans,
            }
        )
    every_input_stable = [all(i["verdict_stable"][c] for i in inputs) for c in caps]
    widest_span_bps = []
    widest_span_input = []
    for c in caps:
        widest = inputs[0]
        for i in inputs[1:]:
            if i["span_bps"][c] >= widest["span_bps"][c]:
                widest = i
        widest_span_bps.append(widest["span_bps"][c])
        widest_span_input.append(widest["input"])
    return {
        "product": first["product"],
        "bucket_ns": bucket_ns,
        "buckets": first["buckets"],
        "sessions": len(sessions),
        "parent_qty": first["parent_qty"],
        "parent_share": first["parent_share"],
        "coef_bps": first["coef_bps"],
        "perm_coef_bps": first["perm_coef_bps"],
        "caps": first["caps"],
        "half_lives": first["half_lives"],
        "walks": walks,
        "consensus_stable": consensus_stable,
        "last_fold_stable": last_fold_stable,
        "last_fold_span_bps": last_fold_span_bps,
        "settled_caps": settled_caps,
        "all_settled": settled_caps == len(consensus_stable),
        "inputs": inputs,
        "folds_run": sum(len(r["folds"]) for r in reports),
        "distinct_folds": sum(i["histories"] for i in inputs),
        "compared_inputs": sum(1 for i in inputs if i["histories"] > 1),
        "every_input_stable": every_input_stable,
        "widest_span_bps": widest_span_bps,
        "widest_span_input": widest_span_input,
        "newest_only_caps": sum(
            1 for c in caps if last_fold_stable[c] and not every_input_stable[c]
        ),
    }


def share_sweep(
    sessions: list[pl.DataFrame],
    bucket_ns: int,
    share_grid: list[float],
    cap_grid: list[float],
    half_life_grid: list[float],
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """Does a settled cap depend on the share the parent was sized at?

    ``parent_share`` replaced a size typed once for every day with a size the
    desk had before each session opened. It did not replace the typing: the
    share is a number too, and nothing here fits it. This runs ``window_sweep``
    at every share on a grid and reports, per cap, what it settled on at each.

    A cap is ``share_stable`` when it settled at every share, on the same
    verdict. One that settled at some shares and not at others settled because
    of the share, and ``settled_at`` says at how many. Every share is a fresh
    sweep: a different parent prices every fold differently, so no fold is
    shared across rows.

    **There is deliberately no best share.** The rows are listed in grid order
    and nothing here ranks them: a share picked for the verdict it gives is a
    verdict picked.

    Mirrors ``share_sweep`` in ``src/walkforward.rs`` operation for operation.
    """
    # One share is ``window_sweep(parent_share=...)``, not a sweep. Each share
    # is checked against (0, 1] by the walk itself.
    if len(share_grid) < 2:
        raise ValueError(f"share_grid needs at least 2 points, got {len(share_grid)}")
    for a, b in zip(share_grid, share_grid[1:], strict=False):
        if b <= a:
            raise ValueError(f"share_grid must be strictly increasing, got {a} then {b}")
    sweeps = [
        window_sweep(
            sessions,
            bucket_ns,
            None,
            cap_grid,
            half_life_grid,
            coef_bps,
            perm_coef_bps,
            share,
        )
        for share in share_grid
    ]
    first = sweeps[0]
    caps = range(len(first["caps"]))
    shares = [
        {
            "parent_share": _r8(share),
            "settled": [
                s["walks"][0]["consensus"][c]
                if s["consensus_stable"][c] and s["walks"][0]["consensus"][c] != "mixed"
                else None
                for c in caps
            ],
            "settled_caps": s["settled_caps"],
            "last_verdicts": s["walks"][0]["last_verdicts"],
        }
        for share, s in zip(share_grid, sweeps, strict=True)
    ]
    share_stable = [
        shares[0]["settled"][c] is not None
        and all(r["settled"][c] == shares[0]["settled"][c] for r in shares)
        for c in caps
    ]
    return {
        "product": first["product"],
        "bucket_ns": bucket_ns,
        "buckets": first["buckets"],
        "sessions": len(sessions),
        "coef_bps": first["coef_bps"],
        "perm_coef_bps": first["perm_coef_bps"],
        "caps": first["caps"],
        "half_lives": first["half_lives"],
        "shares": shares,
        "settled_at": [sum(1 for r in shares if r["settled"][c] is not None) for c in caps],
        "share_stable": share_stable,
        "held_caps": sum(1 for v in share_stable if v),
        # Where nothing settles this is the reading left, and a cap that gains
        # at one share and loses at another was decided by it.
        "last_share_stable": [
            all(r["last_verdicts"][c] == shares[0]["last_verdicts"][c] for r in shares)
            for c in caps
        ],
    }


def _pooling_weights(sessions: int, half_life: float) -> list[float]:
    """The weight each history session carries, oldest first, summing to one.

    A session ``age`` back is weighted ``0.5 ** (age / half_life)`` before
    normalising, so the most recent one always weighs the most. A ``half_life``
    of zero is the no-decay case and is returned directly rather than as a limit.
    Mirrors the Rust ``pooling_weights``, including the explicit summation of the
    normalising total.
    """
    if half_life == 0:
        return [1.0 / sessions] * sessions
    raw = [0.5 ** ((sessions - 1 - i) / half_life) for i in range(sessions)]
    total = 0.0
    for r in raw:
        total += r
    return [r / total for r in raw]


def _oracle(
    parent_qty: float, exec_total: float, coef_bps: float, perm_coef_bps: float
) -> tuple[float, float]:
    """The oracle's participation and impact, in closed form; mirrors the Rust ``oracle``."""
    participation = parent_qty / exec_total
    impact = coef_bps * math.sqrt(participation) + perm_coef_bps * participation
    return participation, impact


def _price_plan(
    plan_share: list[float],
    exec_slots: list[int],
    exec_profile: pl.DataFrame,
    exec_total: float,
    parent_qty: float,
    coef_bps: float,
    perm_coef_bps: float,
) -> dict:
    """Price an allocation -- a share of the parent per slot -- against the session
    it met. Every out-of-sample comparison goes through here, so no two of them
    can charge the same plan differently. Mirrors the Rust ``price_plan``."""
    n = len(exec_slots)
    priced = (
        pl.DataFrame(
            {
                "slot": pl.Series(exec_slots, dtype=pl.Int64),
                "plan_share": pl.Series(plan_share, dtype=pl.Float64),
                "exec_volume": exec_profile["volume"],
                "vwap": exec_profile["vwap"],
            }
        )
        .with_columns((pl.col("exec_volume") / exec_total).alias("exec_share"))
        .with_columns((pl.col("plan_share") * parent_qty).alias("size"))
        .with_columns((pl.col("size") / pl.col("exec_volume")).alias("participation"))
        .with_columns(
            (pl.col("plan_share") * pl.col("participation").sqrt() * coef_bps).alias("temp_bps"),
            (pl.col("plan_share") * pl.col("participation") * perm_coef_bps).alias("perm_bps"),
            (pl.col("plan_share") * pl.col("vwap")).alias("pv"),
            (pl.col("plan_share") - pl.col("exec_share")).alias("share_diff"),
        )
    )
    totals = priced.select(
        pl.col("temp_bps").sum().alias("temp"),
        pl.col("perm_bps").sum().alias("perm"),
        pl.col("pv").sum().alias("price"),
        pl.col("participation").max().alias("max_participation"),
        pl.col("share_diff").abs().sum().alias("share_gap"),
    )

    schedule = [
        {
            "slot": priced["slot"][i],
            "plan_share": _r8(priced["plan_share"][i]),
            "exec_share": _r8(priced["exec_share"][i]),
            "exec_volume": _r8(priced["exec_volume"][i]),
            "vwap": _r8(priced["vwap"][i]),
            "size": _r8(priced["size"][i]),
            "participation": _r8(priced["participation"][i]),
            "temp_bps": _r8(priced["temp_bps"][i]),
            "perm_bps": _r8(priced["perm_bps"][i]),
        }
        for i in range(n)
    ]
    return {
        "price": totals["price"][0],
        "impact": totals["temp"][0] + totals["perm"][0],
        "max_participation": totals["max_participation"][0],
        "share_gap": totals["share_gap"][0],
        "schedule": schedule,
    }


def _score(priced: dict, session: float, cap: float, oracle_impact: float) -> dict:
    """The reported, rounded verdict on one priced allocation; mirrors the Rust ``score``."""
    price = priced["price"]
    return {
        "profile_distance": _r8(priced["share_gap"] / 2.0),
        "price": _r8(price),
        "tracking_bps": _r8((price - session) / session * 1e4),
        "impact_bps": _r8(priced["impact"]),
        "max_participation": _r8(priced["max_participation"]),
        "feasible": _r8(priced["max_participation"]) <= _r8(cap),
        "forecast_cost_bps": _r8(priced["impact"] - oracle_impact),
    }


def shortfall(
    df: pl.DataFrame,
    product: str,
    parent_qty: float,
    arrival_price: float,
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """Post-trade attribution: what the execution paid, and what the model expected.

    ``optimal_schedule`` chooses a trajectory before the order goes out; this is
    the other half of that loop, run after the fills come back. The realised
    implementation shortfall of the filled quantity is measured against the
    arrival (decision) price, then each fill is priced *again* through the same
    two-term law the rest of this engine uses --
    ``coef_bps * sqrt(participation)`` temporary plus
    ``perm_coef_bps * participation`` permanent -- and the two are differenced.

    The difference is the number worth reading. ``modelled_bps`` is the cost the
    order was always going to pay for its size; ``residual_bps`` is what is left
    -- venue selection, timing, spread capture, adverse selection, luck. Judging
    an execution on ``realised_bps`` alone rewards whoever was given the small
    orders.

    Quantity that never filled is charged as ``opportunity_bps``, so an
    algorithm that improves its average price by simply not finishing does not
    come out ahead. ``realised_bps`` is quoted on the filled notional;
    ``total_bps`` is quoted on the parent, and is the honest headline.

    Mirrors ``shortfall`` in ``src/shortfall.rs`` operation for operation.
    """
    if df.height == 0:
        raise ValueError("no fills")
    for name, v in (("parent_qty", parent_qty), ("arrival_price", arrival_price)):
        if not math.isfinite(v) or v <= 0.0:
            raise ValueError(f"{name} must be a positive finite number, got {v}")
    for name, v in (("coef_bps", coef_bps), ("perm_coef_bps", perm_coef_bps)):
        if not math.isfinite(v) or v < 0.0:
            raise ValueError(f"{name} must be a non-negative finite number, got {v}")

    # A parent order has one side. Mixed sides in one file is a data error, not
    # a netting instruction -- signing the shortfall would be meaningless.
    side = str(df["side"][0])
    if side not in ("buy", "sell"):
        raise ValueError(f"side must be buy or sell, got {side}")
    for row in df.iter_rows(named=True):
        if row["side"] != side:
            raise ValueError(
                f"fills mix sides ({side} and {row['side']}); one parent order has one side"
            )
        if not math.isfinite(row["qty"]) or row["qty"] <= 0.0:
            raise ValueError(f"fill qty must be positive and finite, got {row['qty']}")
        if not math.isfinite(row["price"]) or row["price"] <= 0.0:
            raise ValueError(f"fill price must be positive and finite, got {row['price']}")
        if not math.isfinite(row["interval_volume"]) or row["interval_volume"] <= 0.0:
            raise ValueError(
                f"interval_volume must be positive and finite, got {row['interval_volume']}"
            )
        if row["qty"] > row["interval_volume"]:
            raise ValueError(
                f"a fill of {row['qty']} took more than the {row['interval_volume']} "
                "available in its interval"
            )

    sign = 1.0 if side == "buy" else -1.0
    frame = df.select("ts_ns", "qty", "price", "interval_volume").sort("ts_ns")
    filled_qty = float(frame.select(pl.col("qty").sum()).item())
    # Filling more than the parent is a reconciliation error upstream; reporting
    # a fill rate above 1 would hide it.
    if filled_qty > parent_qty:
        raise ValueError(f"fills total {filled_qty} against a parent of {parent_qty}")

    priced = (
        frame.with_columns(
            (pl.col("qty") / pl.col("interval_volume")).alias("participation"),
            (pl.col("qty") / pl.lit(filled_qty)).alias("weight"),
            (
                (pl.col("price") - pl.lit(arrival_price))
                / pl.lit(arrival_price)
                * pl.lit(1e4)
                * pl.lit(sign)
            ).alias("realised_bps"),
        )
        .with_columns(
            (
                pl.col("participation").sqrt() * pl.lit(coef_bps)
                + pl.col("participation") * pl.lit(perm_coef_bps)
            ).alias("modelled_bps")
        )
        .with_columns((pl.col("realised_bps") - pl.col("modelled_bps")).alias("residual_bps"))
    )

    totals = priced.select(
        (pl.col("weight") * pl.col("realised_bps")).sum().alias("realised"),
        (pl.col("weight") * pl.col("modelled_bps")).sum().alias("modelled"),
        (pl.col("weight") * pl.col("price")).sum().alias("avg_price"),
        pl.col("price").last().alias("final_price"),
    )
    realised_bps = float(totals["realised"][0])
    modelled_bps = float(totals["modelled"][0])
    avg_price = float(totals["avg_price"][0])
    final_price = float(totals["final_price"][0])

    unfilled_qty = parent_qty - filled_qty
    fill_rate = filled_qty / parent_qty
    # The remainder is charged the drift it walked away from, weighted by how
    # much of the parent it was. A fully-filled parent pays nothing here.
    opportunity_bps = (
        (unfilled_qty / parent_qty) * sign * (final_price - arrival_price) / arrival_price * 1e4
    )
    total_bps = fill_rate * realised_bps + opportunity_bps

    slices = [
        {
            "ts_ns": row["ts_ns"],
            "qty": _r8(row["qty"]),
            "price": _r8(row["price"]),
            "participation": _r8(row["participation"]),
            "weight": _r8(row["weight"]),
            "realised_bps": _r8(row["realised_bps"]),
            "modelled_bps": _r8(row["modelled_bps"]),
            "residual_bps": _r8(row["residual_bps"]),
        }
        for row in priced.iter_rows(named=True)
    ]
    return {
        "product": product,
        "side": side,
        "fills": df.height,
        "parent_qty": _r8(parent_qty),
        "filled_qty": _r8(filled_qty),
        "unfilled_qty": _r8(unfilled_qty),
        "fill_rate": _r8(fill_rate),
        "arrival_price": _r8(arrival_price),
        "avg_price": _r8(avg_price),
        "final_price": _r8(final_price),
        "realised_bps": _r8(realised_bps),
        "modelled_bps": _r8(modelled_bps),
        "residual_bps": _r8(realised_bps - modelled_bps),
        "opportunity_bps": _r8(opportunity_bps),
        "total_bps": _r8(total_bps),
        "slices": slices,
    }


def counterfactual(
    df: pl.DataFrame,
    product: str,
    arrival_price: float,
    coef_bps: float,
    perm_coef_bps: float = 0.0,
) -> dict:
    """Counterfactual scheduling: was the realised schedule itself worth anything?

    ``shortfall`` splits a realised execution into the cost its size always
    implied and the cost it did not. That residual is a bucket, and the obvious
    next question is how much of it the *schedule* earned: would a plain TWAP, or
    a volume-following participation, have paid more or less over the very same
    intervals?

    Each benchmark is handed the quantity that actually filled and spread across
    the same intervals, priced on the same prices and the same traded volumes,
    through the same two-term law. Holding quantity fixed is what makes the
    comparison fair: the unfilled remainder is identical under every strategy, so
    its opportunity cost cancels and is deliberately not reported here.

    ``edge_bps`` is the headline -- ``best_alternative - realised``, so a
    positive number means the realised schedule beat the best simple benchmark.

    Mirrors ``counterfactual`` in ``src/counterfactual.rs`` operation for
    operation.
    """
    if df.height == 0:
        raise ValueError("no fills")
    if not math.isfinite(arrival_price) or arrival_price <= 0.0:
        raise ValueError(f"arrival_price must be a positive finite number, got {arrival_price}")
    for name, v in (("coef_bps", coef_bps), ("perm_coef_bps", perm_coef_bps)):
        if not math.isfinite(v) or v < 0.0:
            raise ValueError(f"{name} must be a non-negative finite number, got {v}")

    # Same rule as post-trade attribution: one parent order has one side.
    side = str(df["side"][0])
    if side not in ("buy", "sell"):
        raise ValueError(f"side must be buy or sell, got {side}")
    for row in df.iter_rows(named=True):
        if row["side"] != side:
            raise ValueError(
                f"fills mix sides ({side} and {row['side']}); one parent order has one side"
            )
        if not math.isfinite(row["qty"]) or row["qty"] <= 0.0:
            raise ValueError(f"fill qty must be positive and finite, got {row['qty']}")
        if not math.isfinite(row["price"]) or row["price"] <= 0.0:
            raise ValueError(f"fill price must be positive and finite, got {row['price']}")
        if not math.isfinite(row["interval_volume"]) or row["interval_volume"] <= 0.0:
            raise ValueError(
                f"interval_volume must be positive and finite, got {row['interval_volume']}"
            )
        if row["qty"] > row["interval_volume"]:
            raise ValueError(
                f"a fill of {row['qty']} took more than the {row['interval_volume']} "
                "available in its interval"
            )

    sign = 1.0 if side == "buy" else -1.0
    base = df.select("ts_ns", "qty", "price", "interval_volume").sort("ts_ns")
    agg = base.select(
        pl.col("qty").sum().alias("filled_qty"),
        pl.col("interval_volume").sum().alias("total_volume"),
    )
    filled_qty = float(agg["filled_qty"][0])
    total_volume = float(agg["total_volume"][0])
    n = float(base.height)

    # Every strategy trades the same quantity over the same intervals. The
    # unfilled remainder is identical under all of them, so it cancels.
    frame = base.with_columns(
        pl.lit(filled_qty / n).alias("twap_qty"),
        (pl.col("interval_volume") / pl.lit(total_volume) * pl.lit(filled_qty)).alias("volume_qty"),
    )

    def price_strategy(qty_col: str, name: str) -> dict:
        priced = (
            frame.select(
                "ts_ns",
                pl.col(qty_col).alias("qty"),
                "price",
                "interval_volume",
            )
            .with_columns(
                (pl.col("qty") / pl.col("interval_volume")).alias("participation"),
                (pl.col("qty") / pl.lit(filled_qty)).alias("weight"),
                (
                    (pl.col("price") - pl.lit(arrival_price))
                    / pl.lit(arrival_price)
                    * pl.lit(1e4)
                    * pl.lit(sign)
                ).alias("drift_bps"),
            )
            .with_columns(
                (
                    pl.col("participation").sqrt() * pl.lit(coef_bps)
                    + pl.col("participation") * pl.lit(perm_coef_bps)
                ).alias("impact_bps")
            )
            .with_columns((pl.col("drift_bps") + pl.col("impact_bps")).alias("cost_bps"))
        )
        # Pricing a counterfactual that takes more than the interval ever traded
        # would be fiction: the impact law is not defined above full participation.
        max_participation = float(priced.select(pl.col("participation").max()).item())
        if max_participation > 1.0:
            raise ValueError(
                f"the {name} allocation would take {max_participation} of an interval's "
                "volume; refusing to price a counterfactual the market could not have filled"
            )
        totals = priced.select(
            (pl.col("weight") * pl.col("drift_bps")).sum().alias("drift"),
            (pl.col("weight") * pl.col("impact_bps")).sum().alias("impact"),
            pl.col("qty").sum().alias("qty"),
        )
        drift_bps = float(totals["drift"][0])
        impact_bps = float(totals["impact"][0])
        return {
            "name": name,
            "qty": _r8(float(totals["qty"][0])),
            "drift_bps": _r8(drift_bps),
            "impact_bps": _r8(impact_bps),
            "cost_bps": _r8(drift_bps + impact_bps),
            "legs": [
                {
                    "ts_ns": row["ts_ns"],
                    "qty": _r8(row["qty"]),
                    "price": _r8(row["price"]),
                    "interval_volume": _r8(row["interval_volume"]),
                    "participation": _r8(row["participation"]),
                    "weight": _r8(row["weight"]),
                    "drift_bps": _r8(row["drift_bps"]),
                    "impact_bps": _r8(row["impact_bps"]),
                    "cost_bps": _r8(row["cost_bps"]),
                }
                for row in priced.iter_rows(named=True)
            ],
        }

    realised = price_strategy("qty", "realised")
    alternatives = [price_strategy("twap_qty", "twap"), price_strategy("volume_qty", "volume")]
    best = min(alternatives, key=lambda a: a["cost_bps"])
    return {
        "product": product,
        "side": side,
        "intervals": df.height,
        "filled_qty": _r8(filled_qty),
        "arrival_price": _r8(arrival_price),
        "realised": realised,
        "alternatives": alternatives,
        "best_alternative": best["name"],
        "edge_bps": _r8(best["cost_bps"] - realised["cost_bps"]),
    }


def sensitivity(
    df: pl.DataFrame,
    product: str,
    arrival_price: float,
    coef_grid: list[float],
    perm_coef_bps: float = 0.0,
) -> dict:
    """Does the counterfactual verdict survive the coefficient it was priced with?

    ``counterfactual`` reports ``edge_bps`` as though the temporary-impact
    coefficient were known. It is not: it is fitted, by ``calibrate_impact`` or
    ``sweep_curve``, from noisy data. A desk told "your schedule lost 0.8bps to
    volume-following" should be able to ask whether that verdict is a property of
    the execution or of the number that was fed in.

    So the same comparison is re-run across a grid of ``coef_bps`` and the
    answers are lined up. ``verdict_stable`` is the headline: it is true only
    when every point in the grid picks the same best alternative *and* agrees on
    the sign of the edge. When the sign does flip, ``breakeven_coef_bps`` is the
    coefficient at which it does -- and because the edge is affine in
    ``coef_bps`` (drift does not depend on it, and both impact terms are linear
    in their coefficients), interpolating between the two bracketing grid points
    is exact rather than approximate.

    ``perm_coef_bps`` is held fixed: this sweeps one axis, not the plane.

    Mirrors ``sensitivity`` in ``src/sensitivity.rs`` operation for operation.
    """
    # One point is not a sensitivity, and an unsorted grid would make the
    # bracketing interpolation meaningless.
    if len(coef_grid) < 2:
        raise ValueError(f"coef_grid needs at least 2 points, got {len(coef_grid)}")
    for v in coef_grid:
        if not math.isfinite(v) or v < 0.0:
            raise ValueError(f"coef_grid values must be non-negative and finite, got {v}")
    for a, b in zip(coef_grid, coef_grid[1:], strict=False):
        if b <= a:
            raise ValueError(f"coef_grid must be strictly increasing, got {a} then {b}")

    reports = [counterfactual(df, product, arrival_price, c, perm_coef_bps) for c in coef_grid]
    points = [
        {
            "coef_bps": _r8(c),
            "realised_cost_bps": r["realised"]["cost_bps"],
            "best_alternative": r["best_alternative"],
            "best_cost_bps": min(a["cost_bps"] for a in r["alternatives"]),
            "edge_bps": r["edge_bps"],
        }
        for c, r in zip(coef_grid, reports, strict=True)
    ]

    grid = pl.DataFrame(
        {
            "coef_bps": [p["coef_bps"] for p in points],
            "edge_bps": [p["edge_bps"] for p in points],
        }
    )
    agg = grid.select(
        pl.col("edge_bps").min().alias("edge_min"),
        pl.col("edge_bps").max().alias("edge_max"),
    )
    edge_min = float(agg["edge_min"][0])
    edge_max = float(agg["edge_max"][0])

    # A sign flip between adjacent points is where the verdict changes hands.
    # An edge of exactly zero is a tie, and a tie is not a stable verdict either.
    sign_flips = 0
    breakeven: float | None = None
    for a, b in zip(points, points[1:], strict=False):
        if a["edge_bps"] * b["edge_bps"] < 0.0:
            sign_flips += 1
            if breakeven is None:
                span = b["coef_bps"] - a["coef_bps"]
                breakeven = a["coef_bps"] + span * (-a["edge_bps"]) / (
                    b["edge_bps"] - a["edge_bps"]
                )
    for p in points:
        if p["edge_bps"] == 0.0 and breakeven is None:
            breakeven = p["coef_bps"]

    names = {p["best_alternative"] for p in points}
    stable = len(names) == 1 and (edge_min > 0.0 or edge_max < 0.0)

    return {
        "product": product,
        "side": str(df["side"][0]),
        "intervals": df.height,
        "arrival_price": _r8(arrival_price),
        "perm_coef_bps": _r8(perm_coef_bps),
        "points": points,
        "edge_min_bps": _r8(edge_min),
        "edge_max_bps": _r8(edge_max),
        "sign_flips": sign_flips,
        "verdict_stable": stable,
        "breakeven_coef_bps": None if breakeven is None else _r8(breakeven),
    }


def impact_curve(
    df: pl.DataFrame, product: str, coef_bps: float, perm_coef_bps: float = 0.0
) -> dict:
    """Session market-impact cost curve, priced under two-term Almgren-Chriss.

    Each slice pays a **temporary** cost following the concave square-root law
    ``temp_bps = coef_bps * sqrt(participation)`` (transient, dissipates after
    the slice) and a **permanent** cost linear in size,
    ``perm_bps = perm_coef_bps * participation`` (a lasting shift of the mid the
    schedule leaves behind). ``participation`` is the fraction of available
    volume the slice consumes; both coefficients are externally-calibrated
    constants. With ``perm_coef_bps == 0`` the permanent fields are zero and
    ``total_cost_bps`` collapses to ``total_impact_bps``. Mirrors the Rust
    ``impact_curve`` expression for expression -- the ``.sort("ts_ns")`` fixes
    the summation order so the means and totals are bit-identical across the two
    engines. See the Rust ``ImpactSummary`` doc for the field meanings.
    """
    if df.height == 0:
        raise ValueError("no impact slices")
    per_slice = df.sort("ts_ns").with_columns(
        (pl.col("participation").sqrt() * coef_bps).alias("impact_bps"),
        (pl.col("participation") * perm_coef_bps).alias("perm_impact_bps"),
    )
    row = per_slice.select(
        pl.col("impact_bps").mean().alias("avg_impact_bps"),
        pl.col("impact_bps").max().alias("max_impact_bps"),
        pl.col("impact_bps").sum().alias("total_impact_bps"),
        pl.col("perm_impact_bps").mean().alias("avg_perm_impact_bps"),
        pl.col("perm_impact_bps").sum().alias("total_perm_impact_bps"),
    )
    total_impact = row["total_impact_bps"][0]
    total_perm = row["total_perm_impact_bps"][0]
    return {
        "product": product,
        "slices": df.height,
        "coef_bps": _r8(coef_bps),
        "perm_coef_bps": _r8(perm_coef_bps),
        "avg_impact_bps": _r8(row["avg_impact_bps"][0]),
        "max_impact_bps": _r8(row["max_impact_bps"][0]),
        "total_impact_bps": _r8(total_impact),
        "avg_perm_impact_bps": _r8(row["avg_perm_impact_bps"][0]),
        "total_perm_impact_bps": _r8(total_perm),
        "total_cost_bps": _r8(total_impact + total_perm),
    }


def calibrate_impact(df: pl.DataFrame, product: str) -> dict:
    """Fit the two-term Almgren-Chriss coefficients from realised fills.

    ``impact_curve`` takes the two coefficients as inputs; this is where they
    come from. Each row is a realised fill: the fraction of volume it took and
    the cost it actually paid (bps vs the pre-trade benchmark). The model says
    that cost is ``coef_bps * sqrt(participation) + perm_coef_bps *
    participation``, so treating ``sqrt(participation)`` and ``participation`` as
    two regressors, the coefficients are the ordinary-least-squares fit through
    the origin (a zero-size fill costs nothing, so there is no intercept). Every
    quantity the normal equations need is a sum, so the fit is a Polars
    aggregation followed by a 2x2 solve. Mirrors the Rust ``calibrate_impact``
    sum for sum and operation for operation -- the ``.sort("ts_ns")`` fixes the
    summation order -- so both engines recover bit-identical coefficients. See
    the Rust ``CalibrationSummary`` doc for the field meanings.
    """
    if df.height == 0:
        raise ValueError("no calibration samples")
    sums = (
        df.sort("ts_ns")
        .with_columns(pl.col("participation").sqrt().alias("x1"))
        .select(
            pl.col("participation").sum().alias("s11"),
            (pl.col("x1") * pl.col("participation")).sum().alias("s12"),
            (pl.col("participation") * pl.col("participation")).sum().alias("s22"),
            (pl.col("x1") * pl.col("realised_bps")).sum().alias("b1"),
            (pl.col("participation") * pl.col("realised_bps")).sum().alias("b2"),
            (pl.col("realised_bps") * pl.col("realised_bps")).sum().alias("syy"),
            pl.col("realised_bps").sum().alias("sy"),
        )
    )
    s11 = sums["s11"][0]
    s12 = sums["s12"][0]
    s22 = sums["s22"][0]
    b1 = sums["b1"][0]
    b2 = sums["b2"][0]
    syy = sums["syy"][0]
    sy = sums["sy"][0]
    n = float(df.height)

    scale = s11 * s22
    det = scale - s12 * s12
    if abs(det) <= 1e-12 * scale:
        raise ValueError(
            "singular design: need at least two distinct participation levels to fit both terms"
        )
    coef = (s22 * b1 - s12 * b2) / det
    perm = (s11 * b2 - s12 * b1) / det

    ss_res_raw = (
        syy
        - 2.0 * coef * b1
        - 2.0 * perm * b2
        + coef * coef * s11
        + 2.0 * coef * perm * s12
        + perm * perm * s22
    )
    ss_res = ss_res_raw if ss_res_raw > 0.0 else 0.0
    ybar = sy / n
    ss_tot = syy - n * ybar * ybar
    rmse = math.sqrt(ss_res / n)
    r_squared = 0.0 if ss_tot == 0.0 else 1.0 - ss_res / ss_tot
    return {
        "product": product,
        "samples": df.height,
        "coef_bps": _r8(coef),
        "perm_coef_bps": _r8(perm),
        "rmse_bps": _r8(rmse),
        "r_squared": _r8(r_squared),
    }


def calibrate_impact_robust(
    df: pl.DataFrame,
    product: str,
    huber_delta: float | None = None,
    ridge_lambda: float = 0.0,
    max_iters: int = 8,
) -> dict:
    """Fit the coefficients robustly, down-weighting outliers and/or shrinking.

    ``calibrate_impact`` is plain least squares: one bad print pulls both
    coefficients toward itself, and a design clustered at one participation level
    barely separates the two basis functions. This variant adds the two standard
    defences, both as the same Polars sums so the fit stays bit-identical to the
    Rust ``calibrate_impact_robust``:

    - ``huber_delta`` -- iteratively reweighted least squares. Each pass solves
      the weighted normal equations, then re-weights every sample by
      ``min(1, delta / |residual|)`` (``delta`` in bps). ``None`` leaves every
      weight at 1 (ordinary least squares).
    - ``ridge_lambda`` -- adds ``ridge_lambda`` to the diagonal of the normal
      matrix, shrinking toward zero and making a single-participation-level
      design solvable. ``0.0`` leaves the fit unregularised.

    With ``huber_delta=None`` and ``ridge_lambda=0.0`` this reproduces
    ``calibrate_impact`` exactly. The reported ``rmse_bps`` / ``r_squared`` are
    always the unweighted fit quality against every sample.
    """
    if df.height == 0:
        raise ValueError("no calibration samples")
    work = df.sort("ts_ns").with_columns(
        pl.col("participation").sqrt().alias("x1"),
        pl.lit(1.0).alias("w"),
    )

    # Unweighted sufficient statistics, computed once (reported fit quality is
    # always against every sample, not the reweighted ones).
    udf = work.select(
        pl.col("participation").sum().alias("s11"),
        (pl.col("x1") * pl.col("participation")).sum().alias("s12"),
        (pl.col("participation") * pl.col("participation")).sum().alias("s22"),
        (pl.col("x1") * pl.col("realised_bps")).sum().alias("b1"),
        (pl.col("participation") * pl.col("realised_bps")).sum().alias("b2"),
        (pl.col("realised_bps") * pl.col("realised_bps")).sum().alias("syy"),
        pl.col("realised_bps").sum().alias("sy"),
    )
    s11u = udf["s11"][0]
    s12u = udf["s12"][0]
    s22u = udf["s22"][0]
    b1u = udf["b1"][0]
    b2u = udf["b2"][0]
    syy = udf["syy"][0]
    sy = udf["sy"][0]
    n = float(df.height)

    passes = max_iters if huber_delta is not None else 1
    coef = 0.0
    perm = 0.0
    for _ in range(passes):
        wsums = work.select(
            (pl.col("w") * pl.col("participation")).sum().alias("s11"),
            (pl.col("w") * pl.col("x1") * pl.col("participation")).sum().alias("s12"),
            (pl.col("w") * pl.col("participation") * pl.col("participation")).sum().alias("s22"),
            (pl.col("w") * pl.col("x1") * pl.col("realised_bps")).sum().alias("b1"),
            (pl.col("w") * pl.col("participation") * pl.col("realised_bps")).sum().alias("b2"),
        )
        s11 = wsums["s11"][0] + ridge_lambda
        s12 = wsums["s12"][0]
        s22 = wsums["s22"][0] + ridge_lambda
        b1 = wsums["b1"][0]
        b2 = wsums["b2"][0]

        scale = s11 * s22
        det = scale - s12 * s12
        if abs(det) <= 1e-12 * scale:
            raise ValueError(
                "singular design: need at least two distinct participation levels, "
                "or a non-zero ridge_lambda, to fit both terms"
            )
        coef = (s22 * b1 - s12 * b2) / det
        perm = (s11 * b2 - s12 * b1) / det

        if huber_delta is None:
            break
        resid = (
            pl.col("realised_bps")
            - (pl.lit(coef) * pl.col("x1") + pl.lit(perm) * pl.col("participation"))
        ).abs()
        work = work.with_columns(
            pl.when(resid <= pl.lit(huber_delta))
            .then(pl.lit(1.0))
            .otherwise(pl.lit(huber_delta) / resid)
            .alias("w")
        )

    ss_res_raw = (
        syy
        - 2.0 * coef * b1u
        - 2.0 * perm * b2u
        + coef * coef * s11u
        + 2.0 * coef * perm * s12u
        + perm * perm * s22u
    )
    ss_res = ss_res_raw if ss_res_raw > 0.0 else 0.0
    ybar = sy / n
    ss_tot = syy - n * ybar * ybar
    rmse = math.sqrt(ss_res / n)
    r_squared = 0.0 if ss_tot == 0.0 else 1.0 - ss_res / ss_tot
    return {
        "product": product,
        "samples": df.height,
        "coef_bps": _r8(coef),
        "perm_coef_bps": _r8(perm),
        "rmse_bps": _r8(rmse),
        "r_squared": _r8(r_squared),
    }


def summary(df: pl.DataFrame, product: str, bucket_ns: int) -> dict:
    """Full summary: session VWAP + TWAP + order-flow imbalance + per-bucket
    bars, rounded to match Rust."""
    raw = bars(df, bucket_ns).to_dicts()
    bar_rows = [
        {
            "bucket_ns": r["bucket_ns"],
            "open": _r8(r["open"]),
            "high": _r8(r["high"]),
            "low": _r8(r["low"]),
            "close": _r8(r["close"]),
            "volume": _r8(r["volume"]),
            "vwap": _r8(r["vwap"]),
        }
        for r in raw
    ]
    buy_volume, sell_volume, imbalance = order_flow(df)
    return {
        "product": product,
        "bucket_ns": bucket_ns,
        "ticks": df.height,
        "vwap": session_vwap(df),
        "twap": session_twap(df),
        "buy_volume": buy_volume,
        "sell_volume": sell_volume,
        "imbalance": imbalance,
        "bars": bar_rows,
    }
