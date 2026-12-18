"""The six sessions under `data/real` are one unbroken ten-minute run of BTC-USD
trades from Coinbase's public feed, cut into consecutive 100-second slices.
Every other capture in `data/` was written by hand to make a point; these were
not, so what the engine reports on them is a measurement.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from xexeclab.engine import (
    book_grid_across,
    book_grid_phase,
    book_grid_phase_across,
    book_grid_sweep,
    read_book,
    read_ticks,
    share_sweep,
    walk_forward,
    window_sweep,
)

REAL = Path(__file__).parents[2] / "data" / "real"
# Ten seconds per bucket: the widest five-second gap in the run is empty, and a
# bucket with no trade has no price to execute at.
BUCKET = 10_000_000_000
BUCKETS = 10
CAPS = [0.05, 0.1, 0.15, 0.2, 0.25]
HALF_LIVES = [0.25, 0.5, 1.0, 2.0, 4.0]
ARGS = (BUCKET, 0.2, CAPS, HALF_LIVES, 25.0, 5.0)


@pytest.fixture(scope="module")
def sessions():
    return [read_ticks(REAL / f"btc_usd_{i}.ndjson") for i in range(1, 7)]


@pytest.fixture(scope="module")
def sweep(sessions):
    return window_sweep(sessions, *ARGS)


def test_the_six_sessions_are_one_unbroken_run_of_trades(sessions):
    # What makes the files a recording and not a fixture: the exchange numbers
    # its trades, and no number is missing from the first tick to the last. A
    # session trimmed or reordered to improve a result would show here.
    ids = [i for s in sessions for i in s["trade_id"].to_list()]
    ts = [t for s in sessions for t in s["ts_ns"].to_list()]
    assert len(ids) == 1916
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    # The exchange stamps whole microseconds; a tick that is not one was
    # rounded through a float on the way to disk.
    assert all(t % 1_000 == 0 for t in ts)

    start = ts[0] // BUCKET
    for i, s in enumerate(sessions):
        first = start + i * BUCKETS
        assert sorted({t // BUCKET for t in s["ts_ns"].to_list()}) == list(
            range(first, first + BUCKETS)
        )


def test_one_binding_cap_gains_at_every_real_step(sessions, sweep):
    # On the written captures the only cap every walk settles is the inert one.
    # Here a cap that binds gains at every step of every walk, and the other
    # four change sign from one session to the next.
    walk = walk_forward(sessions, *ARGS)
    assert walk["consensus"] == ["mixed", "mixed", "mixed", "mixed", "gain"]
    for fold in walk["folds"]:
        assert fold["verdicts"][4] == "gain"
        assert fold["flat_improvement_bps"][4] > 0.0
    assert walk["folds"][2]["verdicts"][:2] == ["inert", "inert"]
    assert walk["folds"][3]["verdicts"][:2] == ["loss", "loss"]

    assert sweep["settled_caps"] == 1
    assert not sweep["all_settled"]
    assert all(w["consensus"][4] == "gain" for w in sweep["walks"])


def test_the_newest_real_session_holds_where_an_earlier_one_split(sweep):
    # v0.40.0 could only show `every_input_stable` on sessions written for the
    # purpose. On recorded ones the newest session reads the same at every
    # window and every cap, and an earlier session does not.
    assert (sweep["folds_run"], sweep["distinct_folds"], sweep["compared_inputs"]) == (13, 10, 3)
    assert sweep["last_fold_stable"] == [True] * 5
    assert sweep["every_input_stable"] == [True, True, True, False, True]
    assert sweep["newest_only_caps"] == 1
    assert not sweep["inputs"][1]["verdict_stable"][3]


def test_the_widest_real_span_at_one_cap_is_on_an_earlier_session(sweep):
    # Reading the last row alone understates that cap by a fifth.
    assert sweep["widest_span_input"] == [5, 5, 5, 4, 5]
    assert sweep["last_fold_span_bps"] == [
        0.21014988,
        0.39667092,
        0.41470266,
        0.42218023,
        0.76405639,
    ]
    assert sweep["widest_span_bps"] == [
        0.21014988,
        0.39667092,
        0.41470266,
        0.51403291,
        0.76405639,
    ]


# Day two: the same feed, collector and cut, thirty-one hours later.
@pytest.fixture(scope="module")
def day_two():
    return [read_ticks(REAL / f"btc_usd_d2_{i}.ndjson") for i in range(1, 7)]


def test_day_two_is_its_own_unbroken_run_a_day_and_more_later(sessions, day_two):
    # Six more whole sessions, contiguous among themselves; the gap between the
    # two runs is the point of having them.
    ids = [i for s in day_two for i in s["trade_id"].to_list()]
    ts = [t for s in day_two for t in s["ts_ns"].to_list()]
    assert len(ids) == 5248
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts) and all(t % 1_000 == 0 for t in ts)
    assert ts[0] - sessions[-1]["ts_ns"].max() > 24 * 3600 * 10**9
    start = ts[0] // BUCKET
    for i, s in enumerate(day_two):
        first = start + i * BUCKETS
        assert sorted({t // BUCKET for t in s["ts_ns"].to_list()}) == list(
            range(first, first + BUCKETS)
        )
    # Over six times the volume of day one: 89 BTC against 14.
    assert 85 < sum(s["size"].sum() for s in day_two) < 95


def test_the_cap_day_one_settled_does_not_settle_on_day_two(day_two):
    # Day one's one settled cap was the first result in this project that was
    # not inert. A second day is the first chance to see whether it repeats,
    # and it does not: the 25% cap is unstable on two of day two's four folds,
    # and no cap settles. Every session reads the same at every window, so the
    # disagreement is between days, not between windows.
    walk = walk_forward(day_two, *ARGS)
    assert [f["verdicts"][4] for f in walk["folds"]] == ["unstable", "gain", "gain", "unstable"]
    sweep = window_sweep(day_two, *ARGS)
    assert sweep["settled_caps"] == 0
    assert all(w["consensus"] == ["mixed"] * 5 for w in sweep["walks"])
    assert sweep["every_input_stable"] == [True] * 5
    assert sweep["newest_only_caps"] == 0


def test_a_parent_small_against_the_day_stops_telling_the_caps_apart(day_two):
    # 0.2 BTC is up to a quarter of a day-one session (0.83 to 5.73 BTC) and
    # under 2.5% of every day-two session (8.2 to 24.2), so on the later folds
    # no cap binds and all five are one plan. The grid is only as wide as the
    # parent is large.
    walk = walk_forward(day_two, *ARGS)
    for fold in walk["folds"][2:]:
        assert len(set(fold["flat_improvement_bps"])) == 1
    assert len(set(walk["folds"][0]["flat_improvement_bps"])) == 5


def test_across_two_days_no_cap_settles(sessions, day_two):
    # Walked as one history the 25% cap gains on nine folds out of ten, and the
    # tenth -- the newest session -- is unstable at every cap. Scored from
    # exactly six sessions, so that day two's first fold sees only day one,
    # it gains on five of six. Neither is a settled cap.
    both = sessions + day_two
    walk = walk_forward(both, *ARGS)
    assert walk["consensus"] == ["mixed"] * 5
    assert [f["verdicts"][4] for f in walk["folds"]] == ["gain"] * 9 + ["unstable"]
    assert walk["folds"][-1]["verdicts"] == ["unstable"] * 5
    window = walk_forward(both, *ARGS, window=6)
    assert [f["verdicts"][4] for f in window["folds"]] == ["gain"] * 5 + ["unstable"]
    assert window["consensus"] == ["mixed"] * 5


def test_recorded_quotes_are_the_book_at_each_trade_of_their_session():
    # Coinbase's ticker fires once per trade with that trade's time, so the
    # quote file and the first day-two session are the same 776 instants: a
    # quote here is the book a trade left behind, not a sample on a clock.
    # It never crosses, and half the time it is one cent wide.
    from xexeclab.engine import quote_metrics, read_quotes

    quotes = read_quotes(REAL / "btc_usd_d2_1_quotes.ndjson")
    trades = read_ticks(REAL / "btc_usd_d2_1.ndjson")
    assert quotes["ts_ns"].to_list() == trades["ts_ns"].to_list()
    spread = (quotes["ask"] - quotes["bid"]).round(2)
    assert spread.min() == 0.01 and spread.max() == 18.0
    assert (spread == 0.01).sum() == 371
    metrics = quote_metrics(quotes, "BTC-USD")
    assert metrics["quotes"] == 776
    assert metrics["avg_spread"] == 2.21742268


def test_sized_to_its_own_history_day_one_settles_no_cap(sessions, sweep):
    """Day one's one settled cap was the fixed parent's doing. Its sessions
    traded from 0.83 to 5.73 BTC, so 0.2 BTC was 3.5% of one and 24% of
    another. A share of 0.085 is the same 0.2 against day one's mean session,
    taken from each fold's history alone, and with it nothing settles."""
    sized = window_sweep(sessions, BUCKET, None, CAPS, HALF_LIVES, 25.0, 5.0, parent_share=0.085)
    assert sweep["settled_caps"] == 1
    assert sized["settled_caps"] == 0
    assert sized["walks"][0]["consensus"] == ["mixed"] * 5
    grown = walk_forward(sessions, BUCKET, None, CAPS, HALF_LIVES, 25.0, 5.0, parent_share=0.085)
    parents = [f["parent_qty"] for f in grown["folds"]]
    assert parents == [0.35185609, 0.25819891, 0.21457672, 0.19137286]
    assert [f["verdicts"][4] for f in grown["folds"]] == ["inert", "unstable", "gain", "gain"]


def test_sized_to_the_day_the_parent_grows_with_it_and_still_settles_nothing(day_two):
    """On day two the same share is six to seven times day one's parent, so
    the caps bind again where a fixed 0.2 BTC let them all give one plan. They
    still disagree along the walk, and the 25% cap now loses on a fold."""
    walk = walk_forward(day_two, BUCKET, None, CAPS, HALF_LIVES, 25.0, 5.0, parent_share=0.085)
    parents = [f["parent_qty"] for f in walk["folds"]]
    assert parents == [1.37807173, 1.41895757, 1.25205563, 1.3017328]
    assert [f["verdicts"][4] for f in walk["folds"]] == ["gain", "loss", "gain", "unstable"]
    assert walk["consensus"] == ["mixed"] * 5


def test_across_shares_day_one_settles_nothing_and_the_newest_session_flips(sessions):
    """Sizing by share moved the question from the size to the share, and the
    share is a number nobody fits either. Swept from 5% to 60% of each fold's
    history, day one settles no cap at any share, and the newest session's
    verdict changes with the share at every cap: at 25% it gains at the two
    smallest shares and loses at the two largest."""
    report = share_sweep(
        sessions, BUCKET, [0.05, 0.085, 0.15, 0.3, 0.6], CAPS, HALF_LIVES, 25.0, 5.0
    )
    assert report["settled_at"] == [0] * 5
    assert report["held_caps"] == 0
    assert report["last_share_stable"] == [False] * 5
    at_25 = [r["last_verdicts"][4] for r in report["shares"]]
    assert at_25 == ["gain", "gain", "unstable", "loss", "loss"]


@pytest.fixture(scope="module")
def day_three():
    return [read_ticks(REAL / f"btc_usd_d3_{i}.ndjson") for i in range(1, 7)]


def test_day_three_is_its_own_unbroken_run_and_the_quietest(day_two, day_three):
    # A third unbroken run, two and a half days after the second, and the
    # quietest of the three: under 3 BTC against 14 and 89, with a last session
    # that traded less than a tenth of one.
    ids = [i for s in day_three for i in s["trade_id"].to_list()]
    ts = [t for s in day_three for t in s["ts_ns"].to_list()]
    assert len(ids) == 1986
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    assert ts[0] - max(s["ts_ns"].max() for s in day_two) > 48 * 3600 * 10**9
    assert 2.5 < sum(s["size"].sum() for s in day_three) < 3.0
    assert day_three[5]["size"].sum() < 0.1


def test_on_the_quietest_day_what_holds_across_shares_is_only_inert(day_three):
    """What holds across every share is the newest session's reading at four
    caps, and it holds because that session is inert there: a 0.067 BTC session
    gives every half-life the same figure. `last_share_stable` is a verdict that
    did not move, not one that says gain or loss."""
    report = share_sweep(
        day_three, BUCKET, [0.05, 0.085, 0.15, 0.3, 0.6], CAPS, HALF_LIVES, 25.0, 5.0
    )
    assert report["settled_at"] == [0] * 5
    assert report["held_caps"] == 0
    assert report["last_share_stable"] == [True, True, True, True, False]
    assert all(r["last_verdicts"][:4] == ["inert"] * 4 for r in report["shares"])
    at_25 = [r["last_verdicts"][4] for r in report["shares"]]
    assert at_25 == ["unstable", "inert", "inert", "inert", "inert"]


def test_the_recorded_book_covers_its_session_and_runs_out_of_levels(day_three):
    """The first recorded book: the top ten levels of each side after every
    `level2_batch` update, over the same 100 seconds as the first day-three
    session. Ten levels of BTC-USD hold well under one bitcoin, so the README's
    0.2 BTC parent swept at once does not always fit, and two never does."""
    from xexeclab.engine import depth_metrics, read_book, sweep_cost, sweep_curve

    book = read_book(REAL / "btc_usd_d3_1_book.ndjson")
    session = day_three[0]
    assert book["ts_ns"].min() // BUCKET == session["ts_ns"].min() // BUCKET
    assert book["ts_ns"].max() // BUCKET == session["ts_ns"].max() // BUCKET

    depth = depth_metrics(book, "BTC-USD")
    assert depth["snapshots"] == 1431
    assert depth["avg_ask_depth"] == 0.66147753
    assert depth["avg_bid_depth"] == 0.73534154
    assert depth["avg_spread"] < 0.015

    parent = sweep_cost(book, "BTC-USD", "buy", 0.2)
    assert parent["filled_snapshots"] == 1279
    assert sweep_cost(book, "BTC-USD", "buy", 2.0)["filled_snapshots"] == 0
    # The bid holds more size and still costs more to hit: it sits further out.
    sell = sweep_cost(book, "BTC-USD", "sell", 0.2)
    assert sell["avg_slippage_bps"] > 7.0 * parent["avg_slippage_bps"]

    curve = sweep_curve(book, "BTC-USD", "buy", [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0])
    assert curve["fitted_points"] == 3
    assert curve["coef_bps"] == 0.0848413


@pytest.fixture(scope="module")
def day_four():
    return [read_ticks(REAL / f"btc_usd_d4_{i}.ndjson") for i in range(1, 7)]


def test_day_four_is_its_own_unbroken_run_the_morning_after(day_three, day_four):
    # A fourth unbroken run, the morning after the third: 938 trades and about
    # four and a half BTC, with no session so quiet that it goes inert.
    ids = [i for s in day_four for i in s["trade_id"].to_list()]
    ts = [t for s in day_four for t in s["ts_ns"].to_list()]
    assert len(ids) == 938
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    assert ts[0] - max(s["ts_ns"].max() for s in day_three) > 20 * 3600 * 10**9
    assert 4.5 < sum(s["size"].sum() for s in day_four) < 4.6
    assert day_four[5]["size"].sum() > 1.0


def test_when_the_newest_session_trades_nothing_holds_across_shares(day_four):
    """Day three's `last_share_stable` held only where its newest session was
    inert. Day four's newest session traded over a bitcoin, and the reading
    moves with the share at every cap: nothing holds once nothing is inert."""
    report = share_sweep(
        day_four, BUCKET, [0.05, 0.085, 0.15, 0.3, 0.6], CAPS, HALF_LIVES, 25.0, 5.0
    )
    assert report["settled_at"] == [0] * 5
    assert report["held_caps"] == 0
    assert report["last_share_stable"] == [False] * 5
    assert all("inert" not in r["last_verdicts"] for r in report["shares"])
    at_25 = [r["last_verdicts"][4] for r in report["shares"]]
    assert at_25 == ["loss", "unstable", "unstable", "gain", "unstable"]


def test_fifty_levels_fill_what_ten_levels_of_the_same_book_could_not(day_four):
    """The deep book: fifty levels a side, one snapshot every five seconds, over
    all six day-four sessions. Every size to 5 BTC fills in every snapshot. Cut
    to its own top ten levels, the same snapshots fill 2 BTC in 32 of 119 and
    5 BTC in none, and the curve fits three points to a coefficient under a
    third of the deep one: a shallow recording sets a floor, not a measurement."""
    import polars as pl

    from xexeclab.engine import depth_metrics, read_book, sweep_cost, sweep_curve

    book = read_book(REAL / "btc_usd_d4_book.ndjson")
    start = day_four[0]["ts_ns"].min() // BUCKET
    assert book["ts_ns"].min() // BUCKET == start
    assert book["ts_ns"].max() < (start + 60) * BUCKET
    assert book["level"].max() == 49

    depth = depth_metrics(book, "BTC-USD")
    assert depth["snapshots"] == 119
    assert depth["avg_ask_depth"] == 9.67633378
    for side in ("buy", "sell"):
        assert sweep_cost(book, "BTC-USD", side, 5.0)["filled_snapshots"] == 119
    top = book.filter(pl.col("level") < 10)
    assert sweep_cost(top, "BTC-USD", "buy", 2.0)["filled_snapshots"] == 32
    assert sweep_cost(top, "BTC-USD", "buy", 5.0)["filled_snapshots"] == 0

    sizes = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0]
    deep = sweep_curve(book, "BTC-USD", "buy", sizes)
    assert deep["fitted_points"] == 8
    assert deep["coef_bps"] == 1.74400041
    shallow = sweep_curve(top, "BTC-USD", "buy", sizes)
    assert shallow["fitted_points"] == 3
    assert shallow["coef_bps"] == 0.48342117


@pytest.fixture(scope="module")
def day_five():
    return [read_ticks(REAL / f"btc_usd_d5_{i}.ndjson") for i in range(1, 7)]


def test_day_five_is_its_own_unbroken_run_on_a_weekday(day_four, day_five):
    # A fifth unbroken run, the weekday after the weekend: 2,425 trades and five
    # times day four's volume, the busiest run since day two.
    ids = [i for s in day_five for i in s["trade_id"].to_list()]
    ts = [t for s in day_five for t in s["ts_ns"].to_list()]
    assert len(ids) == 2425
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    assert ts[0] - max(s["ts_ns"].max() for s in day_four) > 20 * 3600 * 10**9
    assert 22.7 < sum(s["size"].sum() for s in day_five) < 22.8


def test_on_day_five_only_the_inert_cap_holds_across_shares(day_five):
    """Day five's newest session is inert at the tightest cap at every share, so
    that cap reads the same at every share's newest step; the other four move
    with the share. One share settles the inert cap, and none settles the rest."""
    report = share_sweep(
        day_five, BUCKET, [0.05, 0.085, 0.15, 0.3, 0.6], CAPS, HALF_LIVES, 25.0, 5.0
    )
    assert report["held_caps"] == 0
    assert report["settled_at"] == [1, 0, 0, 0, 0]
    assert report["last_share_stable"] == [True, False, False, False, False]
    assert all(r["last_verdicts"][0] == "inert" for r in report["shares"])


def test_a_five_second_grid_keeps_the_curve_and_loses_the_top_of_book():
    """Thirty seconds of the fifty-level book at the full update rate, with
    copies of the previous snapshot left out, beside the five-second grid
    `--every 5` would have kept from it. The grid keeps the depth and the curve:
    the coefficient moves under 4%. It loses the top of book, which moves faster
    than five seconds: the spread averages a quarter of the full-rate figure,
    and the queue imbalance changes sign."""
    import polars as pl

    from xexeclab.engine import (
        depth_metrics,
        queue_metrics,
        read_book,
        sweep_cost,
        sweep_curve,
    )

    book = read_book(REAL / "btc_usd_d5_book_full.ndjson")
    snapshots = [
        g.select("side", "level", "price", "size").rows()
        for _, g in book.group_by("ts_ns", maintain_order=True)
    ]
    assert len(snapshots) == 330
    assert all(a != b for a, b in zip(snapshots, snapshots[1:], strict=False))

    kept: list[int] = []
    for ts in book["ts_ns"].unique().sort().to_list():
        if not kept or ts - kept[-1] >= 5 * 10**9:
            kept.append(ts)
    grid = book.filter(pl.col("ts_ns").is_in(kept))
    assert len(kept) == 6

    sizes = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0]
    full = sweep_curve(book, "BTC-USD", "buy", sizes)
    thin = sweep_curve(grid, "BTC-USD", "buy", sizes)
    assert (full["fitted_points"], thin["fitted_points"]) == (7, 7)
    assert full["coef_bps"] == 1.9721695
    assert thin["coef_bps"] == 2.03941096
    assert abs(thin["coef_bps"] / full["coef_bps"] - 1.0) < 0.04

    full_depth = depth_metrics(book, "BTC-USD")
    assert full_depth["avg_spread"] == 0.0400303
    assert full_depth["avg_spread"] > 4 * depth_metrics(grid, "BTC-USD")["avg_spread"]
    assert queue_metrics(book, "BTC-USD")["avg_queue_imbalance"] == 0.17003025
    assert queue_metrics(grid, "BTC-USD")["avg_queue_imbalance"] < 0

    # Monday's ask is thinner than Sunday's: 5 BTC lifts all fifty levels and
    # does not fill, while the deeper bid takes it in every snapshot.
    assert sweep_cost(book, "BTC-USD", "buy", 5.0)["filled_snapshots"] == 0
    assert sweep_cost(book, "BTC-USD", "sell", 5.0)["filled_snapshots"] == 330


@pytest.fixture(scope="module")
def day_six():
    return [read_ticks(REAL / f"btc_usd_d6_{i}.ndjson") for i in range(1, 7)]


def test_day_six_is_its_own_unbroken_run(day_five, day_six):
    # A sixth unbroken run, the Tuesday after day five: 1,738 trades and under
    # sixteen BTC, quieter than Monday.
    ids = [i for s in day_six for i in s["trade_id"].to_list()]
    ts = [t for s in day_six for t in s["ts_ns"].to_list()]
    assert len(ids) == 1738
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    assert ts[0] - max(s["ts_ns"].max() for s in day_five) > 20 * 3600 * 10**9
    assert 15.97 < sum(s["size"].sum() for s in day_six) < 15.98


GRID = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]


@pytest.mark.parametrize("day", ["d5", "d6"])
def test_no_grid_spacing_keeps_the_touch_on_both_full_rate_books(day):
    """No spacing keeps the touch on both days: the spread a grid sees runs more
    than twice the book's at one spacing and under half of it at another, and it
    does not settle as the grid tightens. The depth imbalance stays within 0.035
    of full rate to five seconds on both days."""
    sweep = book_grid_sweep(read_book(REAL / f"btc_usd_{day}_book_full.ndjson"), "BTC-USD", GRID)
    ratios = [r["spread_ratio"] for r in sweep["rows"]]
    assert any(r > 2.0 for r in ratios), ratios
    assert any(r < 0.5 for r in ratios), ratios
    for r in sweep["rows"]:
        if r["every_s"] <= 5.0:
            drift = r["avg_depth_imbalance"] - sweep["full"]["avg_depth_imbalance"]
            assert abs(drift) < 0.035, (r["every_s"], drift)


def test_the_queue_keeps_its_side_on_one_day_and_loses_it_on_the_other():
    """Monday's bid-heavy queue (+0.170) reads ask-heavy from five seconds out;
    Tuesday's ask-heavy queue (-0.297) keeps its side at every spacing, but ten
    seconds reads it more than twice as heavy."""
    monday = book_grid_sweep(read_book(REAL / "btc_usd_d5_book_full.ndjson"), "BTC-USD", GRID)
    assert [r["snapshots"] for r in monday["rows"]] == [95, 53, 28, 15, 6, 3]
    assert [r["queue_sign_kept"] for r in monday["rows"]] == [True] * 4 + [False] * 2
    assert monday["sign_flips"] == 2
    # The five-second row is v0.47.0's hand-thinned grid, now the engine's.
    assert monday["rows"][4]["spread_ratio"] == pytest.approx(0.24981077, abs=1e-8)

    tuesday = book_grid_sweep(read_book(REAL / "btc_usd_d6_book_full.ndjson"), "BTC-USD", GRID)
    assert tuesday["full"]["snapshots"] == 440
    assert tuesday["sign_flips"] == 0
    assert tuesday["full"]["avg_queue_imbalance"] == pytest.approx(-0.29748286, abs=1e-8)
    assert tuesday["rows"][5]["avg_queue_imbalance"] < 2.0 * tuesday["full"]["avg_queue_imbalance"]
    # Two seconds and wider only ever land on a one-cent touch.
    for r in tuesday["rows"][3:]:
        assert r["avg_spread"] == pytest.approx(0.01, abs=1e-8)


@pytest.fixture(scope="module")
def day_seven():
    return [read_ticks(REAL / f"btc_usd_d7_{i}.ndjson") for i in range(1, 7)]


def test_day_seven_is_its_own_unbroken_run(day_six, day_seven):
    # A seventh unbroken run, the Wednesday after day six: 2,778 trades and over
    # forty-four BTC, most of it in the first three sessions.
    ids = [i for s in day_seven for i in s["trade_id"].to_list()]
    ts = [t for s in day_seven for t in s["ts_ns"].to_list()]
    assert len(ids) == 2778
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    assert ts[0] - max(s["ts_ns"].max() for s in day_six) > 20 * 3600 * 10**9
    assert 44.62 < sum(s["size"].sum() for s in day_seven) < 44.63


def _full_rate_books(days):
    return [read_book(REAL / f"btc_usd_{d}_book_full.ndjson") for d in days]


def test_a_near_level_queue_flips_at_a_quarter_second():
    """Wednesday's queue sits almost level (+0.017), so a grid flips it from a
    quarter second out -- and its depth imbalance drifts past 0.035 at five
    seconds, which neither earlier book did."""
    wednesday = book_grid_sweep(read_book(REAL / "btc_usd_d7_book_full.ndjson"), "BTC-USD", GRID)
    assert wednesday["full"]["snapshots"] == 490
    assert wednesday["full"]["avg_queue_imbalance"] == pytest.approx(0.01660519, abs=1e-8)
    sides = [r["queue_sign_kept"] for r in wednesday["rows"]]
    assert sides == [False, True, False, False, True, True]
    assert wednesday["sign_flips"] == 3
    drift = wednesday["rows"][4]["avg_depth_imbalance"] - wednesday["full"]["avg_depth_imbalance"]
    assert abs(drift) > 0.035, drift


def test_a_third_book_leaves_one_spacing_held_of_the_four_two_books_held():
    """Two books held four spacings out of six; the third holds one. A spacing
    that keeps the queue's side on every book recorded so far is not shown to
    keep it on the next."""
    two = book_grid_across(_full_rate_books(["d5", "d6"]), "BTC-USD", GRID)
    assert [s["sign_kept_books"] for s in two["spacings"]] == [2, 2, 2, 2, 1, 1]
    assert two["held_spacings"] == 4

    three = book_grid_across(_full_rate_books(["d5", "d6", "d7"]), "BTC-USD", GRID)
    assert [s["sign_kept_books"] for s in three["spacings"]] == [2, 3, 2, 2, 2, 2]
    assert three["held_spacings"] == 1
    # Even the one held spacing does not keep the touch: its spread runs high
    # on every book.
    assert three["spacings"][1]["spread_ratio_min"] > 1.0


@pytest.fixture(scope="module")
def day_eight():
    return [read_ticks(REAL / f"btc_usd_d8_{i}.ndjson") for i in range(1, 7)]


def test_day_eight_is_its_own_unbroken_run(day_seven, day_eight):
    # An eighth unbroken run, the Thursday after day seven: 2,987 trades and
    # over thirty-three BTC, most of it in the third and fourth sessions.
    ids = [i for s in day_eight for i in s["trade_id"].to_list()]
    ts = [t for s in day_eight for t in s["ts_ns"].to_list()]
    assert len(ids) == 2987
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_seven = max(t for s in day_seven for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_seven > 20 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_eight:
        for size in s["size"].to_list():
            volume += size
    assert 33.19 < volume < 33.20


def test_a_fourth_book_takes_nothing_away_and_one_book_takes_three():
    """Thursday's queue rests firmly on the bid (+0.114) and keeps its side to
    five seconds, so a fourth book takes no held spacing away. Leaving each
    book out in turn shows where the losses came from: without Wednesday four
    spacings hold, without any other book one or two."""
    thursday = book_grid_sweep(read_book(REAL / "btc_usd_d8_book_full.ndjson"), "BTC-USD", GRID)
    assert thursday["full"]["snapshots"] == 470
    assert [r["queue_sign_kept"] for r in thursday["rows"]] == [True, True, True, True, True, False]
    assert thursday["sign_flips"] == 1
    # Thursday's depth imbalance drifts past 0.035 at five seconds too.
    drift = thursday["rows"][4]["avg_depth_imbalance"] - thursday["full"]["avg_depth_imbalance"]
    assert abs(drift) > 0.035, drift

    three = book_grid_across(_full_rate_books(["d5", "d6", "d7"]), "BTC-USD", GRID)
    assert three["held_without"] == [3, 1, 4]
    four = book_grid_across(_full_rate_books(["d5", "d6", "d7", "d8"]), "BTC-USD", GRID)
    assert [s["sign_kept_books"] for s in four["spacings"]] == [3, 4, 3, 3, 3, 2]
    assert four["held_spacings"] == three["held_spacings"]
    assert four["held_without"] == [2, 1, 4, 1]


@pytest.fixture(scope="module")
def day_nine():
    return [read_ticks(REAL / f"btc_usd_d9_{i}.ndjson") for i in range(1, 7)]


def test_day_nine_is_its_own_unbroken_run(day_eight, day_nine):
    # A ninth unbroken run, a week after day eight: 2,355 trades and over thirty
    # BTC, more than half of it in the last session alone.
    ids = [i for s in day_nine for i in s["trade_id"].to_list()]
    ts = [t for s in day_nine for t in s["ts_ns"].to_list()]
    assert len(ids) == 2355
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_eight = max(t for s in day_eight for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_eight > 6 * 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_nine:
        for size in s["size"].to_list():
            volume += size
    assert 30.73 < volume < 30.74
    last = 0.0
    for size in day_nine[5]["size"].to_list():
        last += size
    assert last > volume / 2


def test_a_book_that_never_flips_still_holds_one_spacing_and_the_losers_are_named():
    """The second Thursday's queue rests deep on the ask (-0.536) and is the
    first book to keep its side at every spacing, so a fifth book takes nothing
    away: one spacing still holds. ``sign_lost_by`` names who breaks the rest --
    the Wednesday book alone at 0.25, 1 and 2 s, the Monday book alone at 5 s,
    and two books at 10 s, which is why no single absence frees that one."""
    book = read_book(REAL / "btc_usd_d9_book_full.ndjson")
    second_thursday = book_grid_sweep(book, "BTC-USD", GRID)
    assert second_thursday["full"]["snapshots"] == 393
    assert second_thursday["full"]["avg_queue_imbalance"] < -0.5
    assert all(r["queue_sign_kept"] for r in second_thursday["rows"])
    assert second_thursday["sign_flips"] == 0
    # A one-tick spread throughout, so every grid keeps the touch here.
    assert all(r["spread_ratio"] == 1.0 for r in second_thursday["rows"])

    five = book_grid_across(_full_rate_books(["d5", "d6", "d7", "d8", "d9"]), "BTC-USD", GRID)
    assert [s["sign_lost_by"] for s in five["spacings"]] == [[2], [], [2], [2], [0], [0, 3]]
    assert five["held_spacings"] == 1
    assert five["held_without"] == [2, 1, 4, 1, 1]


@pytest.fixture(scope="module")
def day_ten():
    return [read_ticks(REAL / f"btc_usd_d10_{i}.ndjson") for i in range(1, 7)]


def test_day_ten_is_its_own_unbroken_run(day_nine, day_ten):
    # A tenth unbroken run, the morning after day nine: 3,042 trades and the same
    # thirty BTC, but spread out -- no session holds a third of it, where day
    # nine's last session held more than half.
    ids = [i for s in day_ten for i in s["trade_id"].to_list()]
    ts = [t for s in day_ten for t in s["ts_ns"].to_list()]
    assert len(ids) == 3042
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_nine = max(t for s in day_nine for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_nine > 23 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_ten:
        for size in s["size"].to_list():
            volume += size
    assert 30.63 < volume < 30.65
    for s in day_ten:
        v = 0.0
        for size in s["size"].to_list():
            v += size
        assert v < volume / 3


def test_a_sixth_book_keeps_its_side_and_loses_its_touch():
    """The Friday's queue rests on the bid (+0.489) and keeps its side at every
    spacing, the second book in a row to do so, but unlike day nine it loses the
    touch: five seconds lands on one-cent spreads against 0.13 at full rate. A
    sixth book takes nothing away."""
    friday = book_grid_sweep(read_book(REAL / "btc_usd_d10_book_full.ndjson"), "BTC-USD", GRID)
    assert friday["full"]["snapshots"] == 356
    assert friday["full"]["avg_queue_imbalance"] > 0.4
    assert friday["sign_flips"] == 0
    assert friday["rows"][4]["spread_ratio"] < 0.1

    six = book_grid_across(_full_rate_books(["d5", "d6", "d7", "d8", "d9", "d10"]), "BTC-USD", GRID)
    assert six["held_spacings"] == 1
    assert six["held_without"] == [2, 1, 4, 1, 1, 1]


def test_where_a_grid_starts_decides_eleven_of_thirty_six_verdicts():
    """Each book at ten starts per spacing. Eleven of the thirty-six
    book-and-spacing verdicts depend on where the grid began, and three that
    ``book-grid`` reports as flips are kept by most starts. Only the half second
    holds at every start on every book. Day seven's quarter second is the one
    thing the start cannot move."""
    names = ["d5", "d6", "d7", "d8", "d9", "d10"]
    runs = [book_grid_phase(b, "BTC-USD", GRID, 10) for b in _full_rate_books(names)]
    assert [[s["sign_kept_phases"] for s in p["spacings"]] for p in runs] == [
        [10, 10, 10, 10, 7, 6],
        [10, 10, 10, 10, 10, 8],
        [0, 10, 4, 3, 6, 7],
        [10, 10, 9, 9, 6, 7],
        [10] * 6,
        [10] * 6,
    ]
    assert [(p["held_spacings"], p["lost_spacings"], p["split_spacings"]) for p in runs] == [
        (4, 0, 2),
        (5, 0, 1),
        (1, 1, 4),
        (2, 0, 4),
        (6, 0, 0),
        (6, 0, 0),
    ]
    # Flipped at start 0, kept by most starts: day five at 5 s and 10 s, day
    # eight at 10 s.
    misread = [
        (n, s["every_s"])
        for n, p in zip(names, runs, strict=True)
        for s in p["spacings"]
        if not s["first_phase_kept"] and s["sign_kept_phases"] * 2 > s["phases_run"]
    ]
    assert misread == [("d5", 5.0), ("d5", 10.0), ("d8", 10.0)]
    held_everywhere = [
        g
        for i, g in enumerate(GRID)
        if all(p["spacings"][i]["sign_kept_phases"] == 10 for p in runs)
    ]
    assert held_everywhere == [0.5]


@pytest.fixture(scope="module")
def day_eleven():
    return [read_ticks(REAL / f"btc_usd_d11_{i}.ndjson") for i in range(1, 7)]


def test_day_eleven_is_its_own_unbroken_run_after_a_weekend(day_ten, day_eleven):
    # An eleventh unbroken run, the Monday after day ten's Friday: 1,882 trades
    # and under half day ten's volume, with one session holding more than a third.
    ids = [i for s in day_eleven for i in s["trade_id"].to_list()]
    ts = [t for s in day_eleven for t in s["ts_ns"].to_list()]
    assert len(ids) == 1882
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_ten = max(t for s in day_ten for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_ten > 72 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_eleven:
        for size in s["size"].to_list():
            volume += size
    assert 12.72 < volume < 12.73
    fifth = 0.0
    for size in day_eleven[4]["size"].to_list():
        fifth += size
    assert fifth > volume / 3


def test_a_seventh_book_keeps_its_side_and_sees_a_tighter_touch():
    """The Monday's queue rests on the ask (-0.699) and keeps its side at every
    spacing, the third book in a row to do so. Its grids see a tighter touch than
    the book had: from half a second on, the spread is 0.58 of the full-rate one.
    A seventh book takes nothing away."""
    monday = book_grid_sweep(read_book(REAL / "btc_usd_d11_book_full.ndjson"), "BTC-USD", GRID)
    assert monday["full"]["snapshots"] == 270
    assert monday["full"]["avg_queue_imbalance"] < -0.6
    assert monday["sign_flips"] == 0
    for r in monday["rows"][1:]:
        assert r["spread_ratio"] == pytest.approx(0.58064524, abs=1e-8)

    seven = book_grid_across(
        _full_rate_books(["d5", "d6", "d7", "d8", "d9", "d10", "d11"]), "BTC-USD", GRID
    )
    assert seven["held_spacings"] == 1
    assert seven["held_without"] == [2, 1, 4, 1, 1, 1, 1]


def test_read_at_every_start_one_book_takes_one_spacing_away_not_three():
    """Seven books at ten starts. The half second still holds on all of them, so
    the count ``book-grid-across`` gives survives. What it says about each book
    does not: read at every start, day seven alone takes one spacing away, not
    three, and day five none. Six book-and-spacing verdicts held at start 0
    split elsewhere."""
    books = _full_rate_books(["d5", "d6", "d7", "d8", "d9", "d10", "d11"])
    first = book_grid_across(books, "BTC-USD", GRID)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert every["held_spacings"] == 1
    assert every["first_phase_held_spacings"] == first["held_spacings"]
    assert first["held_without"] == [2, 1, 4, 1, 1, 1, 1]
    assert every["held_without"] == [1, 1, 2, 1, 1, 1, 1]
    assert [s["held_books"] for s in every["spacings"]] == [6, 7, 5, 5, 4, 3]
    assert [s["first_phase_books"] for s in every["spacings"]] == [6, 7, 6, 6, 6, 5]
    assert [s["lost_by"] for s in every["spacings"]] == [[2], [], [], [], [], []]
    assert [s["split_by"] for s in every["spacings"]] == [
        [],
        [],
        [2, 3],
        [2, 3],
        [0, 2, 3],
        [0, 1, 2, 3],
    ]


@pytest.fixture(scope="module")
def day_twelve():
    return [read_ticks(REAL / f"btc_usd_d12_{i}.ndjson") for i in range(1, 7)]


def test_day_twelve_is_its_own_unbroken_run_in_an_evening(day_eleven, day_twelve):
    # A twelfth unbroken run and the first recorded in the evening, the day after
    # day eleven's morning: 3,049 trades, three and a half times day eleven's
    # volume, with the first session holding more than a third.
    ids = [i for s in day_twelve for i in s["trade_id"].to_list()]
    ts = [t for s in day_twelve for t in s["ts_ns"].to_list()]
    assert len(ids) == 3049
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_eleven = max(t for s in day_eleven for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_eleven > 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twelve:
        for size in s["size"].to_list():
            volume += size
    assert 44.22 < volume < 44.23
    first = 0.0
    for size in day_twelve[0]["size"].to_list():
        first += size
    assert first > volume / 3


def test_an_eighth_book_with_a_flat_queue_flips_once_and_takes_nothing_away():
    """The evening queue is nearly flat (-0.039) and flips once, at 5 s. An
    eighth book still leaves the half second held, and takes nothing away on
    its own."""
    evening = book_grid_sweep(read_book(REAL / "btc_usd_d12_book_full.ndjson"), "BTC-USD", GRID)
    assert evening["full"]["snapshots"] == 445
    assert abs(evening["full"]["avg_queue_imbalance"]) < 0.05
    assert evening["sign_flips"] == 1

    eight = book_grid_across(
        _full_rate_books(["d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12"]), "BTC-USD", GRID
    )
    assert eight["held_spacings"] == 1
    assert eight["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1]


def test_every_split_spacing_is_kept_by_most_book_and_start_pairs():
    """Eight books at ten starts, counted in (book, start) pairs. Only the half
    second keeps the side at all 80, but no split spacing is near lost: the
    least kept, 10 s, still keeps it at 64. A split verdict here reads as mostly
    held, not as a coin toss."""
    books = _full_rate_books(["d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12"])
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert every["held_spacings"] == 1
    assert every["held_without"] == [1, 1, 2, 1, 1, 1, 1, 1]
    assert [s["kept_starts"] for s in every["spacings"]] == [70, 80, 68, 67, 65, 64]
    for s in every["spacings"]:
        assert s["starts_run"] == 80
        assert s["kept_starts"] * 5 >= s["starts_run"] * 4
    assert every["spacings"][5]["split_by"] == [0, 1, 2, 3, 7]


@pytest.fixture(scope="module")
def day_thirteen():
    return [read_ticks(REAL / f"btc_usd_d13_{i}.ndjson") for i in range(1, 7)]


NINE = ["d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13"]


def test_day_thirteen_is_its_own_unbroken_run_with_the_most_volume_yet(day_twelve, day_thirteen):
    # A thirteenth unbroken run, the next late afternoon: 5,228 trades, more than
    # double day twelve's volume and just above day two's, the most so far.
    ids = [i for s in day_thirteen for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirteen for t in s["ts_ns"].to_list()]
    assert len(ids) == 5228
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twelve = max(t for s in day_twelve for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_twelve > 20 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirteen:
        for size in s["size"].to_list():
            volume += size
    assert 89.84 < volume < 89.85
    twelve = 0.0
    for s in day_twelve:
        for size in s["size"].to_list():
            twelve += size
    assert volume > 2 * twelve


def test_a_ninth_book_keeps_its_side_at_every_spacing_and_every_start():
    """The ninth book leans firmly to the ask side (-0.43) and never flips: every
    spacing at every start keeps its side, so it takes nothing away."""
    book = read_book(REAL / "btc_usd_d13_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 475
    assert sweep["full"]["avg_queue_imbalance"] < -0.4
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert all(s["sign_kept_phases"] == s["phases_run"] == 10 for s in phase["spacings"])

    nine = book_grid_across(_full_rate_books(NINE), "BTC-USD", GRID)
    assert nine["held_spacings"] == 1
    assert nine["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1]


def test_the_weakest_book_behind_a_mostly_kept_spacing_is_day_seven():
    """Nine books at ten starts. The totals read every split as mostly kept, but
    day seven (book 2) misses the most starts at four of the five split
    spacings, and at 2 s keeps only 3 of its 10. Whether it misses alone is
    `next_most_missed`'s to say (below): mostly it does not."""
    every = book_grid_phase_across(_full_rate_books(NINE), "BTC-USD", GRID, 10)
    assert every["held_spacings"] == 1
    assert every["held_without"] == [1, 1, 2, 1, 1, 1, 1, 1, 1]
    assert [s["kept_starts"] for s in every["spacings"]] == [80, 90, 78, 77, 75, 74]
    most = [(s["most_missed"], s["most_missed_book"]) for s in every["spacings"]]
    assert most == [(10, 2), (0, 0), (6, 2), (7, 2), (4, 2), (4, 0)]
    # Mostly kept in total, yet one book loses the side at most of its starts.
    two = every["spacings"][3]
    assert two["kept_starts"] * 5 >= two["starts_run"] * 4
    assert two["most_missed"] * 2 > every["books"][2]["spacings"][3]["phases_run"]


@pytest.fixture(scope="module")
def day_fourteen():
    return [read_ticks(REAL / f"btc_usd_d14_{i}.ndjson") for i in range(1, 7)]


TEN = [*NINE, "d14"]


def test_day_fourteen_is_its_own_unbroken_run_in_a_late_morning(day_thirteen, day_fourteen):
    # A fourteenth unbroken run, the first late morning: 3,288 trades, the next
    # day, at under a third of day thirteen's volume.
    ids = [i for s in day_fourteen for i in s["trade_id"].to_list()]
    ts = [t for s in day_fourteen for t in s["ts_ns"].to_list()]
    assert len(ids) == 3288
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirteen = max(t for s in day_thirteen for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_thirteen > 18 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_fourteen:
        for size in s["size"].to_list():
            volume += size
    assert 26.95 < volume < 26.96
    thirteen = 0.0
    for s in day_thirteen:
        for size in s["size"].to_list():
            thirteen += size
    assert volume * 3 < thirteen


def test_a_tenth_book_leans_to_the_bid_and_splits_only_from_two_seconds():
    """The tenth book leans to the bid (+0.07), where the ninth leaned to the ask,
    and its first-start grid never flips. Started ten ways it still loses the
    side at some starts from 2 s, yet takes no spacing away from the rest."""
    book = read_book(REAL / "btc_usd_d14_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 362
    assert sweep["full"]["avg_queue_imbalance"] > 0.05
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 9, 9, 6]

    ten = book_grid_across(_full_rate_books(TEN), "BTC-USD", GRID)
    assert ten["held_spacings"] == 1
    assert ten["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1]


def test_the_weakest_book_stands_alone_only_where_it_loses_every_start():
    """The weakest book stands alone only where it loses every start. On nine
    books day seven misses all ten at 0.25 s and no other book misses one, but
    at 1 s and 2 s a runner-up misses five, and at 5 s and 10 s it ties. A
    tenth book changes none of that."""

    def read(days):
        every = book_grid_phase_across(_full_rate_books(days), "BTC-USD", GRID, 10)
        return every, [
            (s["most_missed"], s["most_missed_book"], s["next_most_missed"])
            for s in every["spacings"]
        ]

    expected = [(10, 2, 0), (0, 0, 0), (6, 2, 5), (7, 2, 5), (4, 2, 4), (4, 0, 4)]
    assert read(NINE)[1] == expected
    every, most = read(TEN)
    assert most == expected
    assert every["held_spacings"] == 1
    assert every["held_without"] == [1, 1, 2, 1, 1, 1, 1, 1, 1, 1]
    assert [s["kept_starts"] for s in every["spacings"]] == [90, 100, 88, 86, 84, 80]
    # Alone at 0.25 s: every miss there is the weakest book's.
    quarter = every["spacings"][0]
    assert quarter["starts_run"] - quarter["kept_starts"] == quarter["most_missed"]
    assert quarter["lost_by"] == [2]


@pytest.fixture(scope="module")
def day_fifteen():
    return [read_ticks(REAL / f"btc_usd_d15_{i}.ndjson") for i in range(1, 7)]


ELEVEN = [*TEN, "d15"]


def test_day_fifteen_is_its_own_unbroken_run_after_a_weekend(day_fourteen, day_fifteen):
    # A fifteenth unbroken run, the Monday after: 2,794 trades, more than three
    # days after day fourteen, at about the same volume.
    ids = [i for s in day_fifteen for i in s["trade_id"].to_list()]
    ts = [t for s in day_fifteen for t in s["ts_ns"].to_list()]
    assert len(ids) == 2794
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_fourteen = max(t for s in day_fourteen for t in s["ts_ns"].to_list())
    assert ts[0] - last_day_fourteen > 90 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_fifteen:
        for size in s["size"].to_list():
            volume += size
    assert 27.29 < volume < 27.30
    fourteen = 0.0
    for s in day_fourteen:
        for size in s["size"].to_list():
            fourteen += size
    assert abs(volume - fourteen) < 0.5


def test_an_eleventh_book_leans_to_the_bid_and_takes_nothing_away():
    """The eleventh book leans to the bid (+0.14), as the tenth did, and its
    first-start grid never flips. Started ten ways it loses the side at some
    starts from 2 s, yet the half second still holds on every book."""
    book = read_book(REAL / "btc_usd_d15_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 463
    assert sweep["full"]["avg_queue_imbalance"] > 0.1
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 8, 7, 6]

    eleven = book_grid_across(_full_rate_books(ELEVEN), "BTC-USD", GRID)
    assert eleven["held_spacings"] == 1
    assert eleven["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1]


def test_the_weakest_book_takes_a_shrinking_share_of_the_misses():
    """Set the weakest book aside and the rest still miss starts at every split
    spacing. Its share of the misses falls as the spacing widens: all of them at
    0.25 s, half or less from 1 s, a sixth at 10 s on eleven books. Leaving it
    out of the recording would not make a wide grid safe."""

    def read(days):
        every = book_grid_phase_across(_full_rate_books(days), "BTC-USD", GRID, 10)
        rest = [(s["kept_without_weakest"], s["run_without_weakest"]) for s in every["spacings"]]
        return every, rest

    _, rest = read(TEN)
    assert rest == [(90, 90), (90, 90), (84, 90), (83, 90), (78, 90), (74, 90)]
    every, rest = read(ELEVEN)
    assert rest == [(100, 100), (100, 100), (94, 100), (91, 100), (85, 100), (80, 100)]
    assert every["held_spacings"] == 1
    assert every["held_without"] == [1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1]
    missed = [s["starts_run"] - s["kept_starts"] for s in every["spacings"]]
    assert missed == [10, 0, 12, 16, 19, 24]
    assert [s["most_missed"] for s in every["spacings"]] == [10, 0, 6, 7, 4, 4]
    for s, m in zip(every["spacings"], missed, strict=True):
        assert m - (s["run_without_weakest"] - s["kept_without_weakest"]) == s["most_missed"]
    # Alone at 0.25 s; a sixth of the misses at 10 s.
    assert missed[0] == every["spacings"][0]["most_missed"]
    assert every["spacings"][5]["most_missed"] * 6 == missed[5]


@pytest.fixture(scope="module")
def day_sixteen():
    return [read_ticks(REAL / f"btc_usd_d16_{i}.ndjson") for i in range(1, 7)]


TWELVE = [*ELEVEN, "d16"]


def test_day_sixteen_is_its_own_unbroken_run_the_next_morning(day_fifteen, day_sixteen):
    # A sixteenth unbroken run, the next morning: 2,963 trades, under a day after
    # day fifteen, at under three fifths of its volume.
    ids = [i for s in day_sixteen for i in s["trade_id"].to_list()]
    ts = [t for s in day_sixteen for t in s["ts_ns"].to_list()]
    assert len(ids) == 2963
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_fifteen = max(t for s in day_fifteen for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_fifteen < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_sixteen:
        for size in s["size"].to_list():
            volume += size
    assert 16.11 < volume < 16.12
    fifteen = 0.0
    for s in day_fifteen:
        for size in s["size"].to_list():
            fifteen += size
    assert volume < 0.6 * fifteen


def test_a_twelfth_book_leans_to_the_bid_and_takes_nothing_away():
    """The twelfth book leans to the bid (+0.14), as the two before it did, and
    its first-start grid never flips. Started ten ways it loses the side at some
    starts from 2 s, and the half second still holds on every book."""
    book = read_book(REAL / "btc_usd_d16_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 466
    assert sweep["full"]["avg_queue_imbalance"] > 0.1
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 9, 7, 6]

    twelve = book_grid_across(_full_rate_books(TWELVE), "BTC-USD", GRID)
    assert twelve["held_spacings"] == 1
    assert twelve["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1]


def test_half_the_wide_grid_misses_take_several_books():
    """Half the misses come from one book at 0.25 s and 1 s, and from four of
    twelve at 10 s: a wide grid loses the side on many books a little, not on
    one book a lot."""

    def half(days):
        every = book_grid_phase_across(_full_rate_books(days), "BTC-USD", GRID, 10)
        return every, [s["half_missed_by"] for s in every["spacings"]]

    assert half(ELEVEN)[1] == [1, 0, 1, 2, 3, 3]
    every, by = half(TWELVE)
    assert by == [1, 0, 1, 2, 3, 4]
    assert every["held_spacings"] == 1
    assert every["held_without"] == [1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    missed = [s["starts_run"] - s["kept_starts"] for s in every["spacings"]]
    assert missed == [10, 0, 12, 17, 22, 28]
    assert [s["most_missed"] for s in every["spacings"]] == [10, 0, 6, 7, 4, 4]
    # At 10 s even three books at the most anyone misses fall short of half.
    assert 2 * 3 * every["spacings"][5]["most_missed"] < missed[5]


@pytest.fixture(scope="module")
def day_seventeen():
    return [read_ticks(REAL / f"btc_usd_d17_{i}.ndjson") for i in range(1, 7)]


THIRTEEN = [*TWELVE, "d17"]


def test_day_seventeen_is_its_own_unbroken_run_the_next_morning(day_sixteen, day_seventeen):
    # A seventeenth unbroken run, earlier the next morning: 3,092 trades, under a
    # day after day sixteen, at nearly twice its volume.
    ids = [i for s in day_seventeen for i in s["trade_id"].to_list()]
    ts = [t for s in day_seventeen for t in s["ts_ns"].to_list()]
    assert len(ids) == 3092
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_sixteen = max(t for s in day_sixteen for t in s["ts_ns"].to_list())
    assert 22 * 3600 * 1_000_000_000 < ts[0] - last_day_sixteen < 23 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_seventeen:
        for size in s["size"].to_list():
            volume += size
    assert 31.32 < volume < 31.33
    sixteen = 0.0
    for s in day_sixteen:
        for size in s["size"].to_list():
            sixteen += size
    assert volume > 1.9 * sixteen


def test_a_thirteenth_book_leans_hard_to_the_bid_and_misses_nothing():
    """The thirteenth book leans hard to the bid (+0.64) and keeps that side at
    every spacing from every start: it adds books and starts, not misses."""
    book = read_book(REAL / "btc_usd_d17_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 345
    assert sweep["full"]["avg_queue_imbalance"] > 0.6
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert all(s["sign_kept_phases"] == 10 for s in phase["spacings"])

    thirteen = book_grid_across(_full_rate_books(THIRTEEN), "BTC-USD", GRID)
    assert thirteen["held_spacings"] == 1
    assert thirteen["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]


def test_a_wide_grid_loses_only_the_fainter_sides():
    """The clearest full-rate side any book loses at some start grows with the
    spacing, to 0.30 at 10 s; the five books whose side is clearer than that
    (0.43 and up) keep it at every spacing from every start."""
    every = book_grid_phase_across(_full_rate_books(THIRTEEN), "BTC-USD", GRID, 10)
    strongest = [s["strongest_side_missed"] for s in every["spacings"]]
    assert strongest == [0.01660519, 0.0, 0.11377945, 0.14396846, 0.17003025, 0.29748286]
    assert strongest[1:] == sorted(strongest[1:])
    missed = [s["starts_run"] - s["kept_starts"] for s in every["spacings"]]
    assert missed == [10, 0, 12, 17, 22, 28]
    clear = [
        j
        for j, b in enumerate(every["books"])
        if abs(b["full"]["avg_queue_imbalance"]) > strongest[5]
    ]
    assert clear == [4, 5, 6, 8, 12]
    for j in clear:
        b = every["books"][j]
        assert abs(b["full"]["avg_queue_imbalance"]) > 0.42
        assert all(s["sign_kept_phases"] == s["phases_run"] for s in b["spacings"])


@pytest.fixture(scope="module")
def day_eighteen():
    return [read_ticks(REAL / f"btc_usd_d18_{i}.ndjson") for i in range(1, 7)]


FOURTEEN = [*THIRTEEN, "d18"]


def test_day_eighteen_is_its_own_unbroken_run_the_next_morning(day_seventeen, day_eighteen):
    # An eighteenth unbroken run, a little earlier the next morning: 3,003
    # trades, under a day after day seventeen, at well under half its volume.
    ids = [i for s in day_eighteen for i in s["trade_id"].to_list()]
    ts = [t for s in day_eighteen for t in s["ts_ns"].to_list()]
    assert len(ids) == 3003
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_seventeen = max(t for s in day_seventeen for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_seventeen < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_eighteen:
        for size in s["size"].to_list():
            volume += size
    assert 12.80 < volume < 12.81
    seventeen = 0.0
    for s in day_seventeen:
        for size in s["size"].to_list():
            seventeen += size
    assert volume < 0.5 * seventeen


def test_a_fourteenth_book_leans_to_the_bid_and_misses_nothing():
    """The fourteenth book leans to the bid too (+0.54) and, like the thirteenth,
    keeps that side at every spacing from every start."""
    book = read_book(REAL / "btc_usd_d18_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 307
    assert sweep["full"]["avg_queue_imbalance"] > 0.5
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert all(s["sign_kept_phases"] == 10 for s in phase["spacings"])

    fourteen = book_grid_across(_full_rate_books(FOURTEEN), "BTC-USD", GRID)
    assert fourteen["held_spacings"] == 1
    assert fourteen["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]


def test_side_strength_separates_held_from_missed_at_all_but_one_spacing():
    """At ten starts the faintest side any book keeps is clearer than the
    strongest any book loses at every spacing but 1 s, where day fourteen
    (0.07) holds and day eight (0.11) does not. From 2 s each spacing's
    faintest kept side is the next one's strongest lost. Four starts blur it."""
    books = _full_rate_books(FOURTEEN)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    faintest = [s["faintest_side_held"] for s in every["spacings"]]
    assert faintest == [0.03946719, 0.01660519, 0.07168341, 0.17003025, 0.29748286, 0.42541018]
    strongest = [s["strongest_side_missed"] for s in every["spacings"]]
    assert strongest == [0.01660519, 0.0, 0.11377945, 0.14396846, 0.17003025, 0.29748286]
    blurred = [g for g, f, s in zip(GRID, faintest, strongest, strict=True) if f <= s]
    assert blurred == [1.0]
    assert 3 in every["spacings"][2]["split_by"]
    assert 9 not in every["spacings"][2]["split_by"]
    assert faintest[3] == strongest[4]
    assert faintest[4] == strongest[5]

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    blurred_at_four = [
        s["every_s"]
        for s in four["spacings"]
        if s["faintest_side_held"] <= s["strongest_side_missed"]
    ]
    assert blurred_at_four == [1.0, 2.0, 5.0]


@pytest.fixture(scope="module")
def day_nineteen():
    return [read_ticks(REAL / f"btc_usd_d19_{i}.ndjson") for i in range(1, 7)]


FIFTEEN = [*FOURTEEN, "d19"]


def test_day_nineteen_is_its_own_unbroken_run_the_next_morning(day_eighteen, day_nineteen):
    """A nineteenth unbroken run, a little earlier again the next morning (a
    Friday): 6,548 trades, under a day after day eighteen, at over six times its
    volume -- 87.40 BTC, second only to day thirteen's 89.85."""
    ids = [i for s in day_nineteen for i in s["trade_id"].to_list()]
    ts = [t for s in day_nineteen for t in s["ts_ns"].to_list()]
    assert len(ids) == 6548
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_eighteen = max(t for s in day_eighteen for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_eighteen < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_nineteen:
        for size in s["size"].to_list():
            volume += size
    assert 87.39 < volume < 87.40
    eighteen = 0.0
    for s in day_eighteen:
        for size in s["size"].to_list():
            eighteen += size
    assert volume > 6 * eighteen


def test_a_fifteenth_book_leans_to_the_ask_and_misses_only_at_ten_seconds():
    """The fifteenth book leans to the ask (-0.33), keeps that side at every
    spacing from every start but 10 s, where two of ten starts lose it."""
    book = read_book(REAL / "btc_usd_d19_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 406
    assert -0.33 < sweep["full"]["avg_queue_imbalance"] < -0.32
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 10, 10, 8]

    fifteen = book_grid_across(_full_rate_books(FIFTEEN), "BTC-USD", GRID)
    assert fifteen["held_spacings"] == 1
    assert fifteen["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]


def test_held_no_clearer_puts_one_book_in_the_one_second_overlap():
    """At ten starts the 1 s overlap is one book, day fourteen; the fifteenth
    book's 10 s miss raises the strongest side lost there to 0.33, still under
    the faintest kept (0.43). Four starts blur three spacings by 3, 2 and 1 books."""
    books = _full_rate_books(FIFTEEN)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert [s["held_no_clearer"] for s in every["spacings"]] == [0, 0, 1, 0, 0, 0]
    one_s = every["spacings"][2]
    d14 = every["books"][9]
    assert d14["spacings"][2]["sign_kept_phases"] == d14["spacings"][2]["phases_run"]
    assert abs(d14["full"]["avg_queue_imbalance"]) <= one_s["strongest_side_missed"]
    assert 14 in every["spacings"][5]["split_by"]
    assert every["spacings"][5]["strongest_side_missed"] == 0.3276542
    assert every["spacings"][5]["faintest_side_held"] == 0.42541018

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["held_no_clearer"] for s in four["spacings"]] == [0, 0, 3, 2, 1, 0]


@pytest.fixture(scope="module")
def day_twenty():
    return [read_ticks(REAL / f"btc_usd_d20_{i}.ndjson") for i in range(1, 7)]


SIXTEEN = [*FIFTEEN, "d20"]


def test_day_twenty_is_its_own_unbroken_run_after_the_weekend(day_nineteen, day_twenty):
    """A twentieth unbroken run, the Monday morning after day nineteen, across the
    weekend: 9,128 trades and 97.46 BTC, the most of either on any day so far."""
    ids = [i for s in day_twenty for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty for t in s["ts_ns"].to_list()]
    assert len(ids) == 9128
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_nineteen = max(t for s in day_nineteen for t in s["ts_ns"].to_list())
    assert 71 * 3600 * 1_000_000_000 < ts[0] - last_day_nineteen < 72 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty:
        for size in s["size"].to_list():
            volume += size
    assert 97.46 < volume < 97.47
    nineteen = 0.0
    for s in day_nineteen:
        for size in s["size"].to_list():
            nineteen += size
    assert volume > nineteen


def test_a_sixteenth_book_leans_hard_to_the_ask_and_still_misses_at_ten_seconds():
    """The sixteenth book leans hard to the ask (-0.63, the third-clearest side of
    any book, after days eleven and seventeen) and still loses that side at one
    of ten 10 s starts."""
    book = read_book(REAL / "btc_usd_d20_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 429
    assert -0.63 < sweep["full"]["avg_queue_imbalance"] < -0.62
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 10, 10, 9]

    sixteen = book_grid_across(_full_rate_books(SIXTEEN), "BTC-USD", GRID)
    assert sixteen["held_spacings"] == 1
    assert sixteen["held_without"] == [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]


def test_a_clear_side_lost_at_ten_seconds_outshines_four_kept_books():
    """Side strength no longer separates at 10 s: day twenty, lost at one start,
    is clearer (0.63) than four books kept at every start. missed_no_fainter
    names that side of the overlap: one lost book there, one at 1 s (day eight
    against day fourteen). At four starts it is 4 lost books at 5 s against 1 kept."""
    books = _full_rate_books(SIXTEEN)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert [s["held_no_clearer"] for s in every["spacings"]] == [0, 0, 1, 0, 0, 4]
    assert [s["missed_no_fainter"] for s in every["spacings"]] == [0, 0, 1, 0, 0, 1]
    ten_s = every["spacings"][5]
    assert 15 in ten_s["split_by"]
    assert ten_s["strongest_side_missed"] == 0.62972122
    assert ten_s["faintest_side_held"] == 0.42541018

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["held_no_clearer"] for s in four["spacings"]] == [0, 0, 3, 2, 1, 0]
    assert [s["missed_no_fainter"] for s in four["spacings"]] == [0, 0, 1, 2, 4, 0]


@pytest.fixture(scope="module")
def day_twenty_one():
    return [read_ticks(REAL / f"btc_usd_d21_{i}.ndjson") for i in range(1, 7)]


SEVENTEEN = [*SIXTEEN, "d21"]


def test_day_twenty_one_is_an_evening_run_far_busier_than_any_before_it(day_twenty, day_twenty_one):
    """A twenty-first unbroken run, the Tuesday evening after day twenty: 45,718
    trades and 315.53 BTC, about five times day twenty's trades and three times
    its volume, the most of either on any day so far by far."""
    ids = [i for s in day_twenty_one for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_one for t in s["ts_ns"].to_list()]
    assert len(ids) == 45718
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty = max(t for s in day_twenty for t in s["ts_ns"].to_list())
    assert 32 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty < 33 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_one:
        for size in s["size"].to_list():
            volume += size
    assert 315.52 < volume < 315.53
    twenty = 0.0
    for s in day_twenty:
        for size in s["size"].to_list():
            twenty += size
    assert volume > 3.0 * twenty


def test_a_seventeenth_book_leans_to_the_ask_and_misses_once_at_ten_seconds():
    """The seventeenth book leans to the ask (-0.387), never flips on its first
    start, and loses its side at one of ten 10 s starts, as day twenty does."""
    book = read_book(REAL / "btc_usd_d21_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 478
    assert -0.39 < sweep["full"]["avg_queue_imbalance"] < -0.38
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 10, 10, 9]

    seventeen = book_grid_across(_full_rate_books(SEVENTEEN), "BTC-USD", GRID)
    assert seventeen["held_spacings"] == 1
    assert seventeen["held_without"] == [1, 1, 4, *[1] * 14]


def test_the_clearest_side_lost_is_a_different_book_at_every_spacing():
    """At ten starts the clearest side lost is a different book at every spacing
    that loses one: day seven at 0.25 s, eight at 1 s, sixteen at 2 s, five at 5 s, twenty at
    10 s. Day twenty-one's 10 s miss (0.387) is fainter than every kept side, so
    the 10 s overlap is still day twenty alone."""
    books = _full_rate_books(SEVENTEEN)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert [s["strongest_missed_book"] for s in every["spacings"]] == [2, None, 3, 11, 0, 15]
    ten_s = every["spacings"][5]
    assert 16 in ten_s["split_by"]
    assert ten_s["held_no_clearer"] == 4
    assert ten_s["missed_no_fainter"] == 1

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["strongest_missed_book"] for s in four["spacings"]] == [2, None, 11, 11, 0, 14]
    # Held at all four 10 s starts, day twenty-one is now the faintest side kept.
    assert four["spacings"][5]["faintest_side_held"] == 0.38676146


@pytest.fixture(scope="module")
def day_twenty_two():
    return [read_ticks(REAL / f"btc_usd_d22_{i}.ndjson") for i in range(1, 7)]


EIGHTEEN = [*SEVENTEEN, "d22"]


def test_day_twenty_two_is_an_afternoon_run_back_near_the_usual_volume(
    day_twenty, day_twenty_one, day_twenty_two
):
    """A twenty-second unbroken run, the Wednesday early afternoon after day
    twenty-one: 9,193 trades and 71.73 BTC, more trades than day twenty, the
    busiest before twenty-one, on under a quarter of twenty-one's volume."""
    ids = [i for s in day_twenty_two for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_two for t in s["ts_ns"].to_list()]
    assert len(ids) == 9193
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_one = max(t for s in day_twenty_one for t in s["ts_ns"].to_list())
    assert 20 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_one < 21 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_two:
        for size in s["size"].to_list():
            volume += size
    assert 71.72 < volume < 71.73
    assert len(ids) > sum(s.height for s in day_twenty)
    twenty_one = 0.0
    for s in day_twenty_one:
        for size in s["size"].to_list():
            twenty_one += size
    assert volume < 0.25 * twenty_one


def test_an_eighteenth_book_leans_to_the_ask_and_keeps_every_start():
    """The eighteenth book leans to the ask (-0.575), never flips at the first
    start, and keeps its side at all ten starts of every spacing."""
    book = read_book(REAL / "btc_usd_d22_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 244
    assert -0.58 < sweep["full"]["avg_queue_imbalance"] < -0.57
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10] * 6

    eighteen = book_grid_across(_full_rate_books(EIGHTEEN), "BTC-USD", GRID)
    assert eighteen["held_spacings"] == 1
    assert eighteen["held_without"] == [1, 1, 4, *[1] * 15]


def test_the_faintest_side_kept_is_a_different_book_at_every_spacing():
    """The faintest side kept is a different book at every spacing too: at ten
    starts day twelve at 0.25 s, seven at 0.5 s, fourteen at 1 s, five at 2 s,
    six at 5 s, thirteen at 10 s. Days seven and five sit on both edges at
    neighbouring spacings, and day twenty-two, kept at 10 s on a side fainter
    than the clearest lost, makes the 10 s overlap five held books, not four."""
    books = _full_rate_books(EIGHTEEN)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert [s["faintest_held_book"] for s in every["spacings"]] == [7, 2, 9, 0, 1, 8]
    # Day seven: clearest lost at 0.25 s, faintest kept at 0.5 s.
    assert every["spacings"][0]["strongest_missed_book"] == 2
    # Day five: faintest kept at 2 s, clearest lost at 5 s.
    assert every["spacings"][4]["strongest_missed_book"] == 0
    ten_s = every["spacings"][5]
    assert ten_s["held_books"] == 7
    assert ten_s["held_no_clearer"] == 5
    assert ten_s["missed_no_fainter"] == 1

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["faintest_held_book"] for s in four["spacings"]] == [7, 2, 9, 9, 9, 16]


@pytest.fixture(scope="module")
def day_twenty_three():
    return [read_ticks(REAL / f"btc_usd_d23_{i}.ndjson") for i in range(1, 7)]


NINETEEN = [*EIGHTEEN, "d23"]


def test_day_twenty_three_is_a_lunchtime_run_on_a_quarter_of_the_volume(
    day_twenty_two, day_twenty_three
):
    """A twenty-third unbroken run, the Thursday lunchtime after day twenty-two:
    7,636 trades and 16.81 BTC, fewer trades than day twenty-two on under a
    quarter of its volume."""
    ids = [i for s in day_twenty_three for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_three for t in s["ts_ns"].to_list()]
    assert len(ids) == 7636
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_two = max(t for s in day_twenty_two for t in s["ts_ns"].to_list())
    assert 22 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_two < 23 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_three:
        for size in s["size"].to_list():
            volume += size
    assert 16.80 < volume < 16.81
    assert len(ids) < sum(s.height for s in day_twenty_two)
    twenty_two = 0.0
    for s in day_twenty_two:
        for size in s["size"].to_list():
            twenty_two += size
    assert volume < 0.25 * twenty_two


def test_a_nineteenth_book_leans_faintly_to_the_bid_and_splits_three_spacings():
    """The nineteenth book leans faintly to the bid (+0.098), flips twice at the
    first start, and loses its side at some starts of 2, 5 and 10 s."""
    book = read_book(REAL / "btc_usd_d23_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 439
    assert 0.09 < sweep["full"]["avg_queue_imbalance"] < 0.10
    assert sweep["sign_flips"] == 2
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 8, 8, 7]

    nineteen = book_grid_across(_full_rate_books(NINETEEN), "BTC-USD", GRID)
    assert nineteen["held_spacings"] == 1
    assert nineteen["held_without"] == [1, 1, 3, *[1] * 16]


def test_the_book_losing_the_most_starts_has_one_of_the_faintest_sides():
    """The book losing the most starts is a faint one: at ten starts day seven,
    the faintest side of all nineteen, at every split spacing to 5 s, and day
    five (0.170) at 10 s, where the clearest side lost is 0.630. At four starts
    day twenty-three, itself faint, is the one losing most at 10 s."""
    books = _full_rate_books(NINETEEN)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)

    def side(j):
        return abs(every["books"][j]["full"]["avg_queue_imbalance"])

    faintest = min(side(j) for j in range(len(books)))
    assert side(2) == faintest
    assert [s["most_missed_side"] for s in every["spacings"]] == [
        faintest,
        None,
        faintest,
        faintest,
        faintest,
        side(0),
    ]
    ten_s = every["spacings"][5]
    assert ten_s["most_missed_side"] < ten_s["strongest_side_missed"] / 3.0
    # Day twenty-three, kept at 1 s on a side fainter than the clearest lost.
    assert every["spacings"][2]["held_no_clearer"] == 2
    assert ten_s["half_missed_by"] == 5

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert four["spacings"][5]["most_missed_book"] == 18
    assert four["spacings"][5]["most_missed_side"] == side(18)


@pytest.fixture(scope="module")
def day_twenty_four():
    return [read_ticks(REAL / f"btc_usd_d24_{i}.ndjson") for i in range(1, 7)]


TWENTY = [*NINETEEN, "d24"]


def test_day_twenty_four_is_a_friday_morning_run_on_fewer_trades_and_more_volume(
    day_twenty_three, day_twenty_four
):
    """A twenty-fourth unbroken run, the Friday morning after day twenty-three:
    6,272 trades and 18.72 BTC, fewer trades than day twenty-three on more
    volume."""
    ids = [i for s in day_twenty_four for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_four for t in s["ts_ns"].to_list()]
    assert len(ids) == 6272
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_three = max(t for s in day_twenty_three for t in s["ts_ns"].to_list())
    assert 20 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_three < 21 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_four:
        for size in s["size"].to_list():
            volume += size
    assert 18.71 < volume < 18.72
    assert len(ids) < sum(s.height for s in day_twenty_three)
    twenty_three = 0.0
    for s in day_twenty_three:
        for size in s["size"].to_list():
            twenty_three += size
    assert volume > twenty_three


def test_a_twentieth_book_leans_to_the_ask_and_is_kept_at_ten_starts():
    """The twentieth book leans to the ask (-0.442), never flips at the first
    start, and keeps its side at every one of ten starts at every spacing."""
    book = read_book(REAL / "btc_usd_d24_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 319
    assert -0.45 < sweep["full"]["avg_queue_imbalance"] < -0.44
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10] * 6
    phase = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [4, 4, 4, 4, 4, 3]

    twenty = book_grid_across(_full_rate_books(TWENTY), "BTC-USD", GRID)
    assert twenty["held_spacings"] == 1
    assert twenty["held_without"] == [1, 1, 3, *[1] * 17]


def test_the_faintest_side_lost_is_day_seven_at_every_split_spacing():
    """The faintest side lost is one book at every split spacing: day seven, the
    faintest of all twenty. It is also the book losing most up to 5 s; at 10 s
    the sides lost run from it to 0.630, over thirty times as clear. At four
    starts day twenty-four's one 10 s miss is the clearest side lost there."""
    books = _full_rate_books(TWENTY)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)

    def side(j):
        return abs(every["books"][j]["full"]["avg_queue_imbalance"])

    faintest = min(side(j) for j in range(len(books)))
    assert side(2) == faintest
    expected = [faintest, None, faintest, faintest, faintest, faintest]
    assert [s["faintest_side_missed"] for s in every["spacings"]] == expected
    for s in every["spacings"][:5]:
        assert s["faintest_side_missed"] == s["most_missed_side"]
    ten_s = every["spacings"][5]
    assert ten_s["faintest_side_missed"] < ten_s["most_missed_side"]
    assert ten_s["strongest_side_missed"] > 30.0 * faintest
    # Day twenty-four, kept at 10 s on a side fainter than the clearest lost.
    assert ten_s["held_no_clearer"] == 6

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["faintest_side_missed"] for s in four["spacings"]] == expected
    ten_s = four["spacings"][5]
    assert ten_s["strongest_missed_book"] == 19
    assert ten_s["faintest_side_held"] < ten_s["strongest_side_missed"]
    assert ten_s["held_no_clearer"] == 2


@pytest.fixture(scope="module")
def day_twenty_five():
    return [read_ticks(REAL / f"btc_usd_d25_{i}.ndjson") for i in range(1, 7)]


TWENTY_ONE = [*TWENTY, "d25"]


def test_day_twenty_five_is_a_monday_morning_run_on_fewer_trades_and_more_volume(
    day_twenty_four, day_twenty_five
):
    """A twenty-fifth unbroken run, the Monday morning after day twenty-four:
    5,121 trades and 55.56 BTC, fewer trades than day twenty-four on nearly
    three times the volume."""
    ids = [i for s in day_twenty_five for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_five for t in s["ts_ns"].to_list()]
    assert len(ids) == 5121
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_four = max(t for s in day_twenty_four for t in s["ts_ns"].to_list())
    assert 70 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_four < 71 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_five:
        for size in s["size"].to_list():
            volume += size
    assert 55.55 < volume < 55.56
    assert len(ids) < sum(s.height for s in day_twenty_four)
    twenty_four = 0.0
    for s in day_twenty_four:
        for size in s["size"].to_list():
            twenty_four += size
    assert volume > 2.9 * twenty_four


def test_a_twenty_first_book_leans_to_the_ask_and_is_kept_at_ten_starts():
    """The twenty-first book leans to the ask (-0.297), never flips at the first
    start, and keeps its side at every one of ten starts at every spacing."""
    book = read_book(REAL / "btc_usd_d25_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 396
    assert -0.30 < sweep["full"]["avg_queue_imbalance"] < -0.29
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10] * 6
    phase = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [4, 4, 4, 4, 4, 3]

    twenty_one = book_grid_across(_full_rate_books(TWENTY_ONE), "BTC-USD", GRID)
    assert twenty_one["held_spacings"] == 1
    assert twenty_one["held_without"] == [1, 1, 3, *[1] * 18]


def test_the_strongest_side_held_is_day_eleven_at_every_spacing():
    """The strongest side kept is one book at every spacing: day eleven, the
    clearest of all twenty-one, never loses its side, so only the faint end of
    the kept range moves. Day twenty-five becomes that faint end at 5 s and
    10 s at ten starts, which leaves 5 s separated but widens the 10 s overlap."""
    books = _full_rate_books(TWENTY_ONE)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)

    def side(j):
        return abs(every["books"][j]["full"]["avg_queue_imbalance"])

    clearest = max(side(j) for j in range(len(books)))
    assert side(6) == clearest
    for s in every["spacings"]:
        assert s["strongest_side_held"] == clearest
        assert s["strongest_side_held"] >= s["faintest_side_held"]
    five_s = every["spacings"][4]
    assert five_s["faintest_held_book"] == 20
    assert five_s["faintest_side_held"] > five_s["strongest_side_missed"]
    ten_s = every["spacings"][5]
    assert ten_s["faintest_held_book"] == 20
    assert ten_s["faintest_side_held"] == side(20)
    assert ten_s["held_no_clearer"] == 7
    assert ten_s["missed_no_fainter"] == 4

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["strongest_side_held"] for s in four["spacings"]] == [clearest] * 6
    ten_s = four["spacings"][5]
    assert 20 in ten_s["split_by"]
    assert ten_s["faintest_held_book"] == 16
    assert ten_s["held_no_clearer"] == 2


@pytest.fixture(scope="module")
def day_twenty_six():
    return [read_ticks(REAL / f"btc_usd_d26_{i}.ndjson") for i in range(1, 7)]


TWENTY_TWO = [*TWENTY_ONE, "d26"]


def test_day_twenty_six_is_a_tuesday_lunchtime_run_busier_than_day_twenty_five(
    day_twenty_five, day_twenty_six
):
    """A twenty-sixth unbroken run, Tuesday lunchtime the day after day
    twenty-five: 9,841 trades and 91.75 BTC, more of both than day twenty-five."""
    ids = [i for s in day_twenty_six for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_six for t in s["ts_ns"].to_list()]
    assert len(ids) == 9841
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_five = max(t for s in day_twenty_five for t in s["ts_ns"].to_list())
    assert 28 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_five < 30 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_six:
        for size in s["size"].to_list():
            volume += size
    assert 91.74 < volume < 91.75
    twenty_five = 0.0
    for s in day_twenty_five:
        for size in s["size"].to_list():
            twenty_five += size
    assert volume > 1.6 * twenty_five


def test_a_twenty_second_book_leans_faintly_to_the_bid_and_splits_from_one_second():
    """The twenty-second book leans faintly to the bid (+0.089), never flips at the
    first start, and still loses starts at every spacing from 1 s at ten starts."""
    book = read_book(REAL / "btc_usd_d26_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 486
    assert 0.08 < sweep["full"]["avg_queue_imbalance"] < 0.09
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 9, 7, 7, 6]
    phase = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [4, 4, 4, 3, 2, 4]

    twenty_two = book_grid_across(_full_rate_books(TWENTY_TWO), "BTC-USD", GRID)
    assert twenty_two["held_spacings"] == 1
    assert twenty_two["held_without"] == [1, 1, 3, *[1] * 19]


def test_the_faintest_side_lost_is_named_day_seven_at_every_split_spacing():
    """The faintest side lost is one named book: day seven, the faintest of all
    twenty-two, at every spacing where a book misses, at ten starts and at four.
    Day twenty-six, the fourth-faintest, misses from 1 s at ten starts; at four
    starts it is held at 10 s, where it becomes the faintest side kept and
    leaves nine lost sides at least as clear."""
    books = _full_rate_books(TWENTY_TWO)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)

    def side(j):
        return abs(every["books"][j]["full"]["avg_queue_imbalance"])

    faintest = min(side(j) for j in range(len(books)))
    assert side(2) == faintest
    assert sorted(side(j) for j in range(len(books)))[3] == side(21)
    expected = [2, None, 2, 2, 2, 2]
    assert [s["faintest_missed_book"] for s in every["spacings"]] == expected
    for s in every["spacings"]:
        if s["faintest_missed_book"] is not None:
            assert s["faintest_side_missed"] == faintest
    for s in every["spacings"][2:]:
        assert 21 in s["split_by"]

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["faintest_missed_book"] for s in four["spacings"]] == expected
    ten_s = four["spacings"][5]
    assert ten_s["faintest_held_book"] == 21
    assert ten_s["faintest_side_held"] == side(21)
    assert ten_s["held_no_clearer"] == 3
    assert ten_s["missed_no_fainter"] == 9


@pytest.fixture(scope="module")
def day_twenty_seven():
    return [read_ticks(REAL / f"btc_usd_d27_{i}.ndjson") for i in range(1, 7)]


TWENTY_THREE = [*TWENTY_TWO, "d27"]


def test_day_twenty_seven_is_a_wednesday_late_afternoon_run_three_times_day_twenty_six(
    day_twenty_six, day_twenty_seven
):
    """A twenty-seventh unbroken run, Wednesday late afternoon the day after day
    twenty-six: 25,400 trades and 290.77 BTC, more than three times its volume
    and second only to day twenty-one's evening."""
    ids = [i for s in day_twenty_seven for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_seven for t in s["ts_ns"].to_list()]
    assert len(ids) == 25400
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_six = max(t for s in day_twenty_six for t in s["ts_ns"].to_list())
    assert 28 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_six < 30 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_seven:
        for size in s["size"].to_list():
            volume += size
    assert 290.76 < volume < 290.77
    twenty_six = 0.0
    for s in day_twenty_six:
        for size in s["size"].to_list():
            twenty_six += size
    assert volume > 3.0 * twenty_six


def test_a_twenty_third_book_leans_to_the_bid_and_splits_at_two_and_ten_seconds():
    """The twenty-third book leans to the bid (+0.247), never flips at the first
    start, and at ten starts loses starts only at 2 s and 10 s."""
    book = read_book(REAL / "btc_usd_d27_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 491
    assert 0.24 < sweep["full"]["avg_queue_imbalance"] < 0.25
    assert sweep["sign_flips"] == 0
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 10, 9, 10, 8]
    phase = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [4, 4, 4, 4, 4, 3]

    twenty_three = book_grid_across(_full_rate_books(TWENTY_THREE), "BTC-USD", GRID)
    assert twenty_three["held_spacings"] == 1
    assert twenty_three["held_without"] == [1, 1, 3, *[1] * 20]


def test_the_strongest_side_kept_is_named_day_eleven_at_every_spacing():
    """The clearest side kept is one named book: day eleven, the clearest of all
    twenty-three, at every spacing, at ten starts and at four -- so of the four
    named ends, the two outer ones never move. Day twenty-seven, missing one
    start at 2 s, is clearer than the faintest side kept there and ends the
    separation that spacing had; at 5 s it is held and is the faintest kept."""
    books = _full_rate_books(TWENTY_THREE)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)

    def side(j):
        return abs(every["books"][j]["full"]["avg_queue_imbalance"])

    clearest = max(side(j) for j in range(len(books)))
    assert side(6) == clearest
    for s in every["spacings"]:
        assert s["strongest_held_book"] == 6
        assert s["strongest_side_held"] == clearest
    two_s = every["spacings"][3]
    assert 22 in two_s["split_by"]
    assert two_s["strongest_missed_book"] == 22
    assert two_s["strongest_side_missed"] > two_s["faintest_side_held"]
    assert two_s["held_no_clearer"] == 1
    assert two_s["missed_no_fainter"] == 1
    five_s = every["spacings"][4]
    assert five_s["faintest_held_book"] == 22
    assert five_s["faintest_side_held"] > five_s["strongest_side_missed"]

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [s["strongest_held_book"] for s in four["spacings"]] == [6] * 6


@pytest.fixture(scope="module")
def day_twenty_eight():
    return [read_ticks(REAL / f"btc_usd_d28_{i}.ndjson") for i in range(1, 7)]


TWENTY_FOUR = [*TWENTY_THREE, "d28"]


def test_day_twenty_eight_is_a_thursday_after_midnight_run_a_third_of_day_twenty_seven(
    day_twenty_seven, day_twenty_eight
):
    """A twenty-eighth unbroken run and the first after midnight UTC, Thursday
    seven hours after day twenty-seven: 13,311 trades and 99.02 BTC, about a
    third of that late afternoon's volume."""
    ids = [i for s in day_twenty_eight for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_eight for t in s["ts_ns"].to_list()]
    assert len(ids) == 13311
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_seven = max(t for s in day_twenty_seven for t in s["ts_ns"].to_list())
    assert 7 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_seven < 8 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_eight:
        for size in s["size"].to_list():
            volume += size
    assert 99.02 < volume < 99.03
    twenty_seven = 0.0
    for s in day_twenty_seven:
        for size in s["size"].to_list():
            twenty_seven += size
    assert volume < 0.35 * twenty_seven


def test_a_twenty_fourth_book_leans_to_the_bid_and_splits_from_one_second():
    """The twenty-fourth book leans to the bid (+0.141), flips twice at the first
    start, and at ten starts loses starts from 1 s on."""
    book = read_book(REAL / "btc_usd_d28_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 485
    assert 0.14 < sweep["full"]["avg_queue_imbalance"] < 0.15
    assert sweep["sign_flips"] == 2
    phase = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [10, 10, 9, 9, 5, 7]
    phase = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in phase["spacings"]] == [4, 4, 4, 4, 2, 2]

    twenty_four = book_grid_across(_full_rate_books(TWENTY_FOUR), "BTC-USD", GRID)
    assert twenty_four["held_spacings"] == 1
    assert twenty_four["held_without"] == [1, 1, 3, *[1] * 21]


def test_the_side_margin_is_widest_at_five_seconds_and_mirrors_two():
    """The gap between the sides kept and lost is widest at 5 s, not at the finest
    spacing: at ten starts it is positive only at 0.25 s (0.023) and 5 s
    (0.077), and 2 s is the exact mirror of 5 s because days five and
    twenty-seven swap ends. At 10 s the overlap runs a third of the way down
    the scale. Day twenty-eight, lost once at 1 s, becomes the clearest side
    lost there and deepens that overlap."""
    books = _full_rate_books(TWENTY_FOUR)
    every = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    for s in every["spacings"]:
        if s["side_margin"] is not None:
            assert (s["side_margin"] > 0) == (s["held_no_clearer"] == 0)
    m = [s["side_margin"] for s in every["spacings"]]
    assert m[1] is None
    assert [i for i, x in enumerate(m) if x is not None and x > 0] == [0, 4]
    assert m[4] > m[0]
    assert m[3] == -m[4]
    assert every["spacings"][3]["faintest_held_book"] == 0
    assert every["spacings"][4]["faintest_held_book"] == 22
    assert m[5] < -0.33

    assert every["spacings"][2]["strongest_missed_book"] == 23
    before = book_grid_phase_across(books[:23], "BTC-USD", GRID, 10)
    assert m[2] < before["spacings"][2]["side_margin"]

    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert [
        i
        for i, s in enumerate(four["spacings"])
        if s["side_margin"] is not None and s["side_margin"] > 0
    ] == [0]


@pytest.fixture(scope="module")
def day_twenty_nine():
    return [read_ticks(REAL / f"btc_usd_d29_{i}.ndjson") for i in range(1, 7)]


TWENTY_FIVE = [*TWENTY_FOUR, "d29"]


def test_day_twenty_nine_is_a_friday_after_midnight_run_two_fifths_of_day_twenty_eight(
    day_twenty_eight, day_twenty_nine
):
    """A twenty-ninth unbroken run, Friday just after midnight UTC and a day after
    day twenty-eight: 5,287 trades and 39.91 BTC, two fifths of that night's."""
    ids = [i for s in day_twenty_nine for i in s["trade_id"].to_list()]
    ts = [t for s in day_twenty_nine for t in s["ts_ns"].to_list()]
    assert len(ids) == 5287
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_eight = max(t for s in day_twenty_eight for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_eight < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_twenty_nine:
        for size in s["size"].to_list():
            volume += size
    assert 39.91 < volume < 39.92
    twenty_eight = 0.0
    for s in day_twenty_eight:
        for size in s["size"].to_list():
            twenty_eight += size
    assert volume < 0.45 * twenty_eight


def test_a_twenty_fifth_book_leans_hardest_to_the_ask_and_is_kept_everywhere():
    """The twenty-fifth book leans harder to the ask (-0.951) than any before it,
    never flips, and is kept at every spacing from every start."""
    book = read_book(REAL / "btc_usd_d29_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 291
    assert -0.96 < sweep["full"]["avg_queue_imbalance"] < -0.95
    assert sweep["sign_flips"] == 0
    for phases in (4, 10):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert all(s["sign_kept_phases"] == phases for s in phase["spacings"])

    twenty_five = book_grid_across(_full_rate_books(TWENTY_FIVE), "BTC-USD", GRID)
    assert twenty_five["held_spacings"] == 1
    assert twenty_five["held_without"] == [1, 1, 3, *[1] * 22]


def test_the_widest_margin_moves_with_the_starts_and_day_twenty_nine_takes_the_clear_end():
    """Where side strength separates kept from lost most clearly depends on how
    many starts are tried: 5 s at ten starts, 0.25 s at four. Day twenty-nine,
    kept everywhere and clearer than every other book, takes the strongest kept
    end from day eleven at every spacing and moves no margin."""
    books = _full_rate_books(TWENTY_FIVE)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert ten["widest_margin_spacing"] == 5.0
    four = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert four["widest_margin_spacing"] == 0.25

    before = book_grid_phase_across(books[:24], "BTC-USD", GRID, 10)
    assert before["widest_margin_spacing"] == 5.0
    for s, b in zip(ten["spacings"], before["spacings"], strict=True):
        assert b["strongest_held_book"] == 6
        assert s["strongest_held_book"] == 24
        assert s["side_margin"] == b["side_margin"]


@pytest.fixture(scope="module")
def day_thirty():
    return [read_ticks(REAL / f"btc_usd_d30_{i}.ndjson") for i in range(1, 7)]


TWENTY_SIX = [*TWENTY_FIVE, "d30"]


def test_day_thirty_is_a_saturday_after_midnight_run_under_three_fifths_of_day_twenty_nine(
    day_twenty_nine, day_thirty
):
    """A thirtieth unbroken run, Saturday just after midnight UTC and a day after
    day twenty-nine: 4,095 trades and 23.24 BTC, under three fifths of its."""
    ids = [i for s in day_thirty for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty for t in s["ts_ns"].to_list()]
    assert len(ids) == 4095
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_twenty_nine = max(t for s in day_twenty_nine for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_twenty_nine < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty:
        for size in s["size"].to_list():
            volume += size
    assert 23.23 < volume < 23.24
    twenty_nine = 0.0
    for s in day_twenty_nine:
        for size in s["size"].to_list():
            twenty_nine += size
    assert volume < 0.6 * twenty_nine


def test_a_twenty_sixth_book_leans_second_hardest_to_the_ask_and_is_kept_everywhere():
    """The twenty-sixth book leans to the ask (-0.790), second only to day
    twenty-nine, never flips, and is kept at every spacing from every start."""
    book = read_book(REAL / "btc_usd_d30_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 317
    assert -0.80 < sweep["full"]["avg_queue_imbalance"] < -0.78
    assert sweep["sign_flips"] == 0
    for phases in (4, 10):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert all(s["sign_kept_phases"] == phases for s in phase["spacings"])

    twenty_six = book_grid_across(_full_rate_books(TWENTY_SIX), "BTC-USD", GRID)
    assert twenty_six["held_spacings"] == 1
    assert twenty_six["held_without"] == [1, 1, 3, *[1] * 23]


@pytest.mark.parametrize("phases, expected", [(10, [0.25, 5.0]), (4, [0.25])])
def test_separation_holds_at_two_spacings_apart_and_never_at_the_one_held_everywhere(
    phases, expected
):
    """Side strength separates kept from lost at two spacings that are not
    neighbours at ten starts (0.25 s and 5 s) and at one at four (0.25 s). The
    half second, held on every book, is never separated: nothing is lost there
    to separate from. Day thirty, kept everywhere, changes neither list."""
    books = _full_rate_books(TWENTY_SIX)
    full = book_grid_phase_across(books, "BTC-USD", GRID, phases)
    assert full["separated_spacings"] == expected
    before = book_grid_phase_across(books[:25], "BTC-USD", GRID, phases)
    assert before["separated_spacings"] == expected
    half = full["spacings"][1]
    assert half["every_s"] == 0.5
    assert half["held_books"] == 26
    assert half["side_margin"] is None
    for s, b in zip(full["spacings"], before["spacings"], strict=True):
        assert s["side_margin"] == b["side_margin"]
        assert s["strongest_held_book"] == 24


@pytest.fixture(scope="module")
def day_thirty_one():
    return [read_ticks(REAL / f"btc_usd_d31_{i}.ndjson") for i in range(1, 7)]


TWENTY_SEVEN = [*TWENTY_SIX, "d31"]


def test_day_thirty_one_is_a_sunday_after_midnight_run_of_more_trades_in_less_volume(
    day_thirty, day_thirty_one
):
    """A thirty-first unbroken run, Sunday just after midnight UTC and a day
    after day thirty: 4,333 trades, more than its 4,095, in under four fifths of
    its volume (17.99 BTC)."""
    ids = [i for s in day_thirty_one for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_one for t in s["ts_ns"].to_list()]
    assert len(ids) == 4333
    assert len(ids) > sum(s.height for s in day_thirty)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty = max(t for s in day_thirty for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_one:
        for size in s["size"].to_list():
            volume += size
    assert 17.99 < volume < 18.0
    thirty = 0.0
    for s in day_thirty:
        for size in s["size"].to_list():
            thirty += size
    assert volume < 0.8 * thirty


def test_a_twenty_seventh_book_leans_to_the_ask_and_is_kept_everywhere():
    """The twenty-seventh book leans to the ask (-0.473), never flips, and is
    kept at every spacing from every start."""
    book = read_book(REAL / "btc_usd_d31_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 279
    assert -0.48 < sweep["full"]["avg_queue_imbalance"] < -0.47
    assert sweep["sign_flips"] == 0
    for phases in (4, 10):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert all(s["sign_kept_phases"] == phases for s in phase["spacings"])

    twenty_seven = book_grid_across(_full_rate_books(TWENTY_SEVEN), "BTC-USD", GRID)
    assert twenty_seven["held_spacings"] == 1
    assert twenty_seven["held_without"] == [1, 1, 3, *[1] * 24]


@pytest.mark.parametrize(
    "phases, listed, changed",
    [(10, [0.25, 5.0], {0: 3, 2: 1, 22: 3}), (4, [0.25], {2: 0, 9: 2, 11: 2})],
)
def test_leaving_out_day_seven_gains_a_held_spacing_and_loses_a_separated_one(
    phases, listed, changed
):
    """Day seven is the only book lost at 0.25 s, so leaving it out leaves
    nothing to separate there: at four starts no separated spacing is left,
    while the held count rises. Leaving out other books adds one: day fourteen
    or sixteen at four starts, day five or twenty-seven at ten. Day thirty-one
    changes none of it."""
    books = _full_rate_books(TWENTY_SEVEN)
    full = book_grid_phase_across(books, "BTC-USD", GRID, phases)
    assert full["separated_spacings"] == listed
    without = [changed.get(out, len(listed)) for out in range(27)]
    assert full["separated_without"] == without
    assert (full["held_spacings"], full["held_without"][2]) == (1, 2)
    before = book_grid_phase_across(books[:26], "BTC-USD", GRID, phases)
    assert before["separated_spacings"] == listed
    assert before["separated_without"] == without[:26]
    # Checked against the sweep rerun without day seven.
    rerun = book_grid_phase_across([*books[:2], *books[3:]], "BTC-USD", GRID, phases)
    assert rerun["separated_spacings"] == listed[1:]
    assert rerun["spacings"][0]["side_margin"] is None


@pytest.fixture(scope="module")
def day_thirty_two():
    return [read_ticks(REAL / f"btc_usd_d32_{i}.ndjson") for i in range(1, 7)]


TWENTY_EIGHT = [*TWENTY_SEVEN, "d32"]


def test_day_thirty_two_is_a_monday_after_midnight_run_of_over_five_times_the_volume(
    day_thirty_one, day_thirty_two
):
    """A thirty-second unbroken run, Monday just after midnight UTC and a day
    after day thirty-one: 7,322 trades, under twice its 4,333, in over five
    times its volume (106.71 BTC)."""
    ids = [i for s in day_thirty_two for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_two for t in s["ts_ns"].to_list()]
    assert len(ids) == 7322
    assert len(ids) < 2 * sum(s.height for s in day_thirty_one)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_one = max(t for s in day_thirty_one for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_one < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_two:
        for size in s["size"].to_list():
            volume += size
    assert 106.7 < volume < 106.72
    thirty_one = 0.0
    for s in day_thirty_one:
        for size in s["size"].to_list():
            thirty_one += size
    assert volume > 5.0 * thirty_one


def test_a_twenty_eighth_book_never_flips_from_the_first_start_but_splits_at_ten_seconds():
    """The twenty-eighth book (-0.454) never flips from the first start, yet at
    10 s it loses its side from one start in four and two in ten: a sweep from
    one start would call it held everywhere."""
    book = read_book(REAL / "btc_usd_d32_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 411
    assert -0.46 < sweep["full"]["avg_queue_imbalance"] < -0.45
    assert sweep["sign_flips"] == 0
    for phases, kept_at_ten in ((4, 3), (10, 8)):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        kept = [s["sign_kept_phases"] for s in phase["spacings"]]
        assert kept == [*[phases] * 5, kept_at_ten]
        assert phase["spacings"][5]["first_phase_kept"]

    twenty_eight = book_grid_across(_full_rate_books(TWENTY_EIGHT), "BTC-USD", GRID)
    assert twenty_eight["held_spacings"] == 1
    assert twenty_eight["held_without"] == [1, 1, 3, *[1] * 25]


@pytest.mark.parametrize(
    "phases, listed, throughout, clearest_lost",
    [(10, [0.25, 5.0], [5.0], 15), (4, [0.25], [], 27)],
)
def test_only_five_seconds_at_ten_starts_stays_separated_whichever_book_is_left_out(
    phases, listed, throughout, clearest_lost
):
    """At ten starts only 5 s stays separated whichever book is left out; at
    four nothing does, as 0.25 s rests on day seven and 5 s is not separated at
    all. So 5 s survives any one book but not the number of starts. Day
    thirty-two changes neither list, but at four starts it is the clearest side
    lost at 10 s."""
    books = _full_rate_books(TWENTY_EIGHT)
    full = book_grid_phase_across(books, "BTC-USD", GRID, phases)
    assert full["separated_spacings"] == listed
    assert full["separated_throughout"] == throughout
    # The one book lost at 0.25 s, and the two at the edges of 5 s's margin at
    # ten starts (day five, clearest lost, and day twenty-seven, faintest kept),
    # each left out of a rerun.
    for out in (0, 2, 22):
        rest = [*books[:out], *books[out + 1 :]]
        rerun = book_grid_phase_across(rest, "BTC-USD", GRID, phases)["separated_spacings"]
        assert all(s in rerun for s in throughout)
        assert (0.25 in rerun) == (out != 2)
    before = book_grid_phase_across(books[:27], "BTC-USD", GRID, phases)
    assert before["separated_spacings"] == listed
    assert before["separated_throughout"] == throughout
    assert full["spacings"][5]["strongest_missed_book"] == clearest_lost


@pytest.fixture(scope="module")
def day_thirty_three():
    return [read_ticks(REAL / f"btc_usd_d33_{i}.ndjson") for i in range(1, 7)]


TWENTY_NINE = [*TWENTY_EIGHT, "d33"]


def test_day_thirty_three_is_a_tuesday_morning_run_of_under_a_quarter_of_the_volume(
    day_thirty_two, day_thirty_three
):
    """A thirty-third unbroken run, a Tuesday morning a day and a half after day
    thirty-two: 4,561 trades, under two thirds of its 7,322, in under a quarter
    of its volume (25.36 BTC)."""
    ids = [i for s in day_thirty_three for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_three for t in s["ts_ns"].to_list()]
    assert len(ids) == 4561
    assert 3 * len(ids) < 2 * sum(s.height for s in day_thirty_two)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_two = max(t for s in day_thirty_two for t in s["ts_ns"].to_list())
    assert 33 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_two < 34 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_three:
        for size in s["size"].to_list():
            volume += size
    assert 25.35 < volume < 25.37
    thirty_two = 0.0
    for s in day_thirty_two:
        for size in s["size"].to_list():
            thirty_two += size
    assert volume < 0.25 * thirty_two


def test_a_twenty_ninth_book_flips_at_ten_seconds_and_splits_at_five():
    """The twenty-ninth book (-0.273) flips once from the first start, at 10 s.
    At 5 s the first start keeps its side and other starts lose it."""
    book = read_book(REAL / "btc_usd_d33_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 456
    assert -0.28 < sweep["full"]["avg_queue_imbalance"] < -0.27
    assert sweep["sign_flips"] == 1
    assert not sweep["rows"][5]["queue_sign_kept"]
    for phases, kept_wide in ((4, [3, 3]), (10, [8, 7])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        kept = [s["sign_kept_phases"] for s in phase["spacings"]]
        assert kept == [*[phases] * 4, *kept_wide]
        assert phase["spacings"][4]["first_phase_kept"]

    twenty_nine = book_grid_across(_full_rate_books(TWENTY_NINE), "BTC-USD", GRID)
    assert twenty_nine["held_spacings"] == 1
    assert twenty_nine["held_without"] == [1, 1, 3, *[1] * 26]


@pytest.mark.parametrize(
    "phases, listed, throughout, before_without, after_without",
    [
        (10, [0.25, 5.0], [5.0], [[], [0, 22], []], [[], [0, 22], [22, 28]]),
        (4, [0.25], [], [[11], [], [9]], [[11], [], []]),
    ],
)
def test_a_twenty_ninth_book_ends_the_separation_that_survived_leaving_any_one_out(
    phases, listed, throughout, before_without, after_without
):
    """5 s at ten starts stayed separated whichever of twenty-eight books was
    left out, and one more book ends it: leaving books out says nothing about
    adding one. Day thirty-three is lost there with a side clearer than day
    twenty-seven's, which is kept, so leaving out either one separates it
    again."""
    books = _full_rate_books(TWENTY_NINE)
    before = book_grid_phase_across(books[:28], "BTC-USD", GRID, phases)
    assert before["separated_spacings"] == listed
    assert before["separated_throughout"] == throughout
    after = book_grid_phase_across(books, "BTC-USD", GRID, phases)
    assert after["separated_spacings"] == [0.25]
    assert after["separated_throughout"] == []
    assert after["widest_margin_spacing"] == 0.25
    for across, at_one_two_five in ((before, before_without), (after, after_without)):
        got = [s["separated_only_without"] for s in across["spacings"][2:5]]
        assert got == at_one_two_five
        # At 10 s no single book is the whole overlap.
        assert across["spacings"][5]["side_margin"] < 0
        assert across["spacings"][5]["separated_only_without"] == []


@pytest.fixture(scope="module")
def day_thirty_four():
    return [read_ticks(REAL / f"btc_usd_d34_{i}.ndjson") for i in range(1, 7)]


THIRTY = [*TWENTY_NINE, "d34"]


def test_day_thirty_four_is_a_wednesday_after_midnight_with_half_again_the_volume(
    day_thirty_three, day_thirty_four
):
    """A thirty-fourth unbroken run, the Wednesday just after midnight, fourteen
    hours after day thirty-three's morning: 6,252 trades, over a third more
    than its 4,561, in half as much again of its volume (39.03 BTC)."""
    ids = [i for s in day_thirty_four for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_four for t in s["ts_ns"].to_list()]
    assert len(ids) == 6252
    assert 3 * len(ids) > 4 * sum(s.height for s in day_thirty_three)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_three = max(t for s in day_thirty_three for t in s["ts_ns"].to_list())
    assert 14 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_three < 15 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_four:
        for size in s["size"].to_list():
            volume += size
    assert 39.02 < volume < 39.04
    thirty_three = 0.0
    for s in day_thirty_three:
        for size in s["size"].to_list():
            thirty_three += size
    assert volume > 1.5 * thirty_three


def test_a_thirtieth_book_is_kept_to_five_seconds_and_split_at_ten():
    """The thirtieth book (+0.582) keeps its side from every start up to 5 s
    and flips once from the first start, at 10 s, where it is lost from two of
    four starts and one of ten."""
    book = read_book(REAL / "btc_usd_d34_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 391
    assert 0.58 < sweep["full"]["avg_queue_imbalance"] < 0.59
    assert sweep["sign_flips"] == 1
    assert not sweep["rows"][5]["queue_sign_kept"]
    for phases, kept_ten in ((4, 2), (10, 9)):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        kept = [s["sign_kept_phases"] for s in phase["spacings"]]
        assert kept == [*[phases] * 5, kept_ten]
        assert not phase["spacings"][5]["first_phase_kept"]

    thirty = book_grid_across(_full_rate_books(THIRTY), "BTC-USD", GRID)
    assert thirty["held_spacings"] == 1
    assert thirty["held_without"] == [1, 1, 3, *[1] * 27]


def test_a_thirtieth_book_widens_the_ten_second_overlap_from_sixteen_books_to_twenty_two():
    """Where side strength does not separate kept from lost, `overlap_books`
    says by how many books. At ten starts 2 s and 5 s miss by one book at each
    end, the two `separated_only_without` names, and 10 s by thirteen or more.
    The thirtieth book is lost at 10 s from two of four starts with a clearer
    side than any book lost there before (0.582 against 0.454), so at four
    starts the 10 s overlap grows from sixteen books to twenty-two."""
    books = _full_rate_books(THIRTY)
    ten_before = book_grid_phase_across(books[:29], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert ten["spacings"][2]["overlap_books"] == [3, 9, 18, 21, 23]
    for s in ten["spacings"][3:5]:
        assert len(s["overlap_books"]) == 2
        assert s["overlap_books"] == s["separated_only_without"]
    assert len(ten_before["spacings"][5]["overlap_books"]) == 13
    assert ten["spacings"][5]["overlap_books"] == [
        1,
        4,
        5,
        8,
        13,
        14,
        15,
        16,
        17,
        19,
        20,
        26,
        27,
        29,
    ]
    # Day twenty's lost side (0.630) is still the clearest: the margin is unmoved.
    assert ten["spacings"][5]["side_margin"] == ten_before["spacings"][5]["side_margin"]

    before = book_grid_phase_across(books[:29], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert before["spacings"][5]["strongest_missed_book"] == 27
    assert after["spacings"][5]["strongest_missed_book"] == 29
    assert len(before["spacings"][5]["overlap_books"]) == 16
    assert after["spacings"][5]["overlap_books"] == [
        *[0, 1, 3, 4, 5, 8, 10, 11, 13, 14, 16, 17],
        *[18, 19, 20, 21, 22, 23, 26, 27, 28, 29],
    ]
    # Below 10 s the thirtieth book is kept from every start, so no other
    # overlap moves, and 0.25 s is still the only separated spacing.
    for b, a in zip(before["spacings"][:5], after["spacings"][:5], strict=True):
        assert b["overlap_books"] == a["overlap_books"]
    for across in (ten, after):
        assert across["separated_spacings"] == [0.25]
        for s in across["spacings"]:
            margin = s["side_margin"]
            inside = s["held_no_clearer"] + s["missed_no_fainter"]
            assert len(s["overlap_books"]) == (inside if margin is not None and margin <= 0 else 0)


@pytest.fixture(scope="module")
def day_thirty_five():
    return [read_ticks(REAL / f"btc_usd_d35_{i}.ndjson") for i in range(1, 7)]


THIRTY_ONE = [*THIRTY, "d35"]


def test_day_thirty_five_is_a_wednesday_evening_with_a_quarter_more_of_both(
    day_thirty_four, day_thirty_five
):
    """A thirty-fifth unbroken run, late on the same Wednesday, twenty-two and a
    half hours after day thirty-four: 7,995 trades, over a quarter more than
    its 6,252, in over a quarter more of its volume (50.28 BTC)."""
    ids = [i for s in day_thirty_five for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_five for t in s["ts_ns"].to_list()]
    assert len(ids) == 7995
    assert 4 * len(ids) > 5 * sum(s.height for s in day_thirty_four)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_four = max(t for s in day_thirty_four for t in s["ts_ns"].to_list())
    assert 22 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_four < 23 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_five:
        for size in s["size"].to_list():
            volume += size
    assert 50.27 < volume < 50.29
    thirty_four = 0.0
    for s in day_thirty_four:
        for size in s["size"].to_list():
            thirty_four += size
    assert volume > 1.25 * thirty_four


def test_a_thirty_first_book_is_kept_from_the_first_start_and_split_from_others():
    """The thirty-first book (-0.382) never flips from the first start, but
    other starts lose its side from 5 s: one of four at 5 s and 10 s, one of
    ten at 5 s and two of ten at 10 s."""
    book = read_book(REAL / "btc_usd_d35_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 479
    assert -0.39 < sweep["full"]["avg_queue_imbalance"] < -0.38
    assert sweep["sign_flips"] == 0
    for phases, kept_wide in ((4, [3, 3]), (10, [9, 8])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        kept = [s["sign_kept_phases"] for s in phase["spacings"]]
        assert kept == [*[phases] * 4, *kept_wide]
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_one = book_grid_across(_full_rate_books(THIRTY_ONE), "BTC-USD", GRID)
    assert thirty_one["held_spacings"] == 1
    assert thirty_one["held_without"] == [1, 1, 3, *[1] * 28]


def test_a_thirty_first_book_widens_the_five_second_overlap_from_two_books_to_six():
    """`overlap_throughout` names the books inside every overlap. At four
    starts six are (days 8, 15, 16, 23, 26 and 28), with thirty books and with
    thirty-one. At ten starts none is: 1 s and 2 s overlap on different books.
    The thirty-first book is lost at 5 s from one start in ten with a clearer
    side than any book lost there before (0.382 against day thirty-three's
    0.273), so at ten starts the 5 s overlap grows from two books to six and no
    single book left out separates it any more."""
    books = _full_rate_books(THIRTY_ONE)
    ten_before = book_grid_phase_across(books[:30], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    assert ten_before["spacings"][4]["overlap_books"] == [22, 28]
    assert ten_before["spacings"][4]["separated_only_without"] == [22, 28]
    assert ten["spacings"][4]["strongest_missed_book"] == 30
    assert ten["spacings"][4]["overlap_books"] == [1, 14, 20, 22, 28, 30]
    assert ten["spacings"][4]["separated_only_without"] == []
    assert ten["spacings"][4]["side_margin"] < ten_before["spacings"][4]["side_margin"]
    # Day twenty's lost side (0.630) is still the clearest at 10 s.
    assert ten["spacings"][5]["side_margin"] == ten_before["spacings"][5]["side_margin"]
    assert len(ten["spacings"][5]["overlap_books"]) == 15
    # 1 s and 2 s share no book, so no book is inside every overlap.
    assert ten["spacings"][2]["overlap_books"] == [3, 9, 18, 21, 23]
    assert ten["spacings"][3]["overlap_books"] == [0, 22]
    assert ten_before["overlap_throughout"] == []
    assert ten["overlap_throughout"] == []

    before = book_grid_phase_across(books[:30], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    assert len(before["spacings"][4]["overlap_books"]) == 10
    assert after["spacings"][4]["strongest_missed_book"] == 30
    assert len(after["spacings"][4]["overlap_books"]) == 14
    for across in (ten_before, ten, before, after):
        assert across["separated_spacings"] == [0.25]
        overlapping = [
            s for s in across["spacings"] if s["side_margin"] is not None and s["side_margin"] <= 0
        ]
        assert len(overlapping) == 4
        for j in range(len(across["books"])):
            inside = all(j in s["overlap_books"] for s in overlapping)
            assert (j in across["overlap_throughout"]) == inside
    # The new book widens one overlap but leaves the six inside every one.
    assert before["overlap_throughout"] == [3, 10, 11, 18, 21, 23]
    assert after["overlap_throughout"] == before["overlap_throughout"]


@pytest.fixture(scope="module")
def day_thirty_six():
    return [read_ticks(REAL / f"btc_usd_d36_{i}.ndjson") for i in range(1, 7)]


THIRTY_TWO = [*THIRTY_ONE, "d36"]


def test_day_thirty_six_is_a_thursday_evening_with_four_times_the_volume(
    day_thirty_five, day_thirty_six
):
    """A thirty-sixth unbroken run, late on the Thursday, a day after day
    thirty-five: 13,258 trades, half as many again as its 7,995, in four times
    its volume (202.50 BTC)."""
    ids = [i for s in day_thirty_six for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_six for t in s["ts_ns"].to_list()]
    assert len(ids) == 13258
    assert 2 * len(ids) > 3 * sum(s.height for s in day_thirty_five)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_five = max(t for s in day_thirty_five for t in s["ts_ns"].to_list())
    assert 24 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_five < 25 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_six:
        for size in s["size"].to_list():
            volume += size
    assert 202.49 < volume < 202.51
    thirty_five = 0.0
    for s in day_thirty_five:
        for size in s["size"].to_list():
            thirty_five += size
    assert volume > 4 * thirty_five


def test_a_thirty_second_book_is_kept_from_the_first_start_and_split_from_others():
    """The thirty-second book (+0.158) never flips from the first start, but
    other starts lose its side: one of four at 5 s and 10 s, and two, three and
    four of ten at 2 s, 5 s and 10 s."""
    book = read_book(REAL / "btc_usd_d36_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 475
    assert 0.15 < sweep["full"]["avg_queue_imbalance"] < 0.16
    assert sweep["sign_flips"] == 0
    for phases, kept in ((4, [4, 4, 4, 4, 3, 3]), (10, [10, 10, 10, 8, 7, 6])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert [s["sign_kept_phases"] for s in phase["spacings"]] == kept
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_two = book_grid_across(_full_rate_books(THIRTY_TWO), "BTC-USD", GRID)
    assert thirty_two["held_spacings"] == 1
    assert thirty_two["held_without"] == [1, 1, 3, *[1] * 29]


def test_no_book_is_inside_more_than_two_of_the_four_overlaps_at_ten_starts():
    """`overlap_count` says how many overlaps each book is inside. At ten
    starts there are four (1, 2, 5 and 10 s) and no book is inside more than
    two: days 6, 19, 25, 27 and 35 are in two. The six inside all four at four
    starts are in one or none at ten. The thirty-second book is lost at 5 s and
    10 s at four starts with a side clear enough to join both overlaps there; at
    ten starts it is lost at 2, 5 and 10 s but fainter than every side kept, so
    it is in none. No other count and no margin moves."""
    books = _full_rate_books(THIRTY_TWO)
    ten_before = book_grid_phase_across(books[:31], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:31], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        overlapping = [
            s for s in across["spacings"] if s["side_margin"] is not None and s["side_margin"] <= 0
        ]
        assert len(overlapping) == 4
        for j in range(len(across["books"])):
            inside = sum(j in s["overlap_books"] for s in overlapping)
            assert across["overlap_count"][j] == inside
            assert (j in across["overlap_throughout"]) == (inside == 4)
    assert max(ten["overlap_count"]) == 2
    assert [j for j, c in enumerate(ten["overlap_count"]) if c == 2] == [1, 14, 20, 22, 30]
    assert after["overlap_throughout"] == [3, 10, 11, 18, 21, 23]
    assert [ten["overlap_count"][j] for j in after["overlap_throughout"]] == [1, 0, 0, 1, 1, 1]

    for s in ten["spacings"][3:]:
        assert 31 in s["split_by"]
    assert ten["overlap_count"][31] == 0
    assert after["overlap_count"][31] == 2
    assert len(after["spacings"][4]["overlap_books"]) == 15
    assert len(after["spacings"][5]["overlap_books"]) == 24
    assert ten["overlap_count"][:31] == ten_before["overlap_count"]
    assert after["overlap_count"][:31] == before["overlap_count"]
    for new, old in ((ten, ten_before), (after, before)):
        assert [s["side_margin"] for s in new["spacings"]] == [
            s["side_margin"] for s in old["spacings"]
        ]
        assert new["separated_spacings"] == [0.25]


@pytest.fixture(scope="module")
def day_thirty_seven():
    return [read_ticks(REAL / f"btc_usd_d37_{i}.ndjson") for i in range(1, 7)]


THIRTY_THREE = [*THIRTY_TWO, "d37"]


def test_day_thirty_seven_is_a_friday_night_with_eight_times_the_trades(
    day_thirty_six, day_thirty_seven
):
    """A thirty-seventh unbroken run, late on the Friday and into the Saturday,
    just under a day after day thirty-six: 106,103 trades, eight times its
    13,258, in five times its volume (1,039.92 BTC), the most of both of any
    day."""
    ids = [i for s in day_thirty_seven for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_seven for t in s["ts_ns"].to_list()]
    assert len(ids) == 106103
    assert len(ids) > 8 * sum(s.height for s in day_thirty_six)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_six = max(t for s in day_thirty_six for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_six < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_seven:
        for size in s["size"].to_list():
            volume += size
    assert 1039.91 < volume < 1039.93
    thirty_six = 0.0
    for s in day_thirty_six:
        for size in s["size"].to_list():
            thirty_six += size
    assert volume > 5 * thirty_six


def test_a_thirty_third_book_is_kept_from_the_first_start_and_lost_by_few_others():
    """The thirty-third book (+0.579) never flips from the first start, and
    other starts lose its side only once in four at 10 s and twice in ten at
    5 s."""
    book = read_book(REAL / "btc_usd_d37_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 499
    assert 0.57 < sweep["full"]["avg_queue_imbalance"] < 0.58
    assert sweep["sign_flips"] == 0
    for phases, kept in ((4, [4, 4, 4, 4, 4, 3]), (10, [10, 10, 10, 10, 8, 10])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert [s["sign_kept_phases"] for s in phase["spacings"]] == kept
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_three = book_grid_across(_full_rate_books(THIRTY_THREE), "BTC-USD", GRID)
    assert thirty_three["held_spacings"] == 1
    assert thirty_three["held_without"] == [1, 1, 3, *[1] * 30]


def test_the_most_overlapped_books_go_from_five_to_fifteen_at_ten_starts():
    """`most_overlapped` names the books with the highest `overlap_count`. At
    four starts it is the six inside every overlap, before and after the
    thirty-third book. At ten starts no book is inside every overlap, and the
    five inside two become fifteen: the thirty-third book is lost at 5 s from
    two starts with a side clearer than any lost there before (0.579 against
    0.382), so the 5 s margin falls from -0.135 to -0.332 and its overlap widens
    from 6 books to 16. It is kept at 10 s with a side inside that overlap too,
    so it is in two."""
    books = _full_rate_books(THIRTY_THREE)
    ten_before = book_grid_phase_across(books[:32], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:32], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        top = max(across["overlap_count"])
        named = [j for j, c in enumerate(across["overlap_count"]) if top > 0 and c == top]
        assert across["most_overlapped"] == named
    for across in (before, after):
        assert across["most_overlapped"] == [3, 10, 11, 18, 21, 23]
        assert across["most_overlapped"] == across["overlap_throughout"]
    assert ten_before["overlap_throughout"] == [] and ten["overlap_throughout"] == []
    assert ten_before["most_overlapped"] == [1, 14, 20, 22, 30]
    assert ten["most_overlapped"] == [1, 4, 5, 8, 13, 14, 16, 17, 19, 20, 22, 26, 27, 30, 32]
    assert ten["overlap_count"][ten["most_overlapped"][0]] == 2

    was, now = ten_before["spacings"][4], ten["spacings"][4]
    assert now["strongest_missed_book"] == 32
    assert was["strongest_side_missed"] < 0.39 and now["strongest_side_missed"] > 0.57
    assert was["side_margin"] > -0.14 and now["side_margin"] < -0.33
    assert (len(was["overlap_books"]), len(now["overlap_books"])) == (6, 16)
    assert ten["overlap_count"][32] == 2
    assert after["overlap_count"][32] == 1
    for i, (a, b) in enumerate(zip(ten["spacings"], ten_before["spacings"], strict=True)):
        if i != 4:
            assert a["side_margin"] == b["side_margin"]
    assert [s["side_margin"] for s in after["spacings"]] == [
        s["side_margin"] for s in before["spacings"]
    ]
    for across in (ten, after):
        assert across["separated_spacings"] == [0.25]


@pytest.fixture(scope="module")
def day_thirty_eight():
    return [read_ticks(REAL / f"btc_usd_d38_{i}.ndjson") for i in range(1, 7)]


THIRTY_FOUR = [*THIRTY_THREE, "d38"]


def test_day_thirty_eight_is_a_monday_morning_after_the_weekend(day_thirty_seven, day_thirty_eight):
    """A thirty-eighth unbroken run, on the Monday morning after the weekend,
    two and a third days after day thirty-seven: 9,960 trades in 150.04 BTC,
    under a tenth of the Friday night's trades."""
    ids = [i for s in day_thirty_eight for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_eight for t in s["ts_ns"].to_list()]
    assert len(ids) == 9960
    assert 10 * len(ids) < sum(s.height for s in day_thirty_seven)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_seven = max(t for s in day_thirty_seven for t in s["ts_ns"].to_list())
    assert 56 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_seven < 57 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_eight:
        for size in s["size"].to_list():
            volume += size
    assert 150.04 < volume < 150.05


def test_a_thirty_fourth_book_is_faint_and_kept_by_half_the_starts_from_one_second():
    """The thirty-fourth book (+0.024) is the second faintest recorded. It flips
    twice on one start, at 5 s and 10 s, and other starts keep it only half the
    time from 1 s up."""
    book = read_book(REAL / "btc_usd_d38_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 471
    assert 0.02 < sweep["full"]["avg_queue_imbalance"] < 0.03
    assert sweep["sign_flips"] == 2
    for phases, kept in ((4, [4, 4, 2, 2, 3, 2]), (10, [10, 10, 5, 5, 5, 5])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert [s["sign_kept_phases"] for s in phase["spacings"]] == kept
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, True, True, False, False]

    thirty_four = book_grid_across(_full_rate_books(THIRTY_FOUR), "BTC-USD", GRID)
    assert thirty_four["held_spacings"] == 1
    assert thirty_four["held_without"] == [1, 1, 3, *[1] * 31]


def test_the_books_outside_every_overlap_include_both_ends_and_the_thirty_fourth():
    """`never_overlapped` names the books whose `overlap_count` is zero. Before
    the thirty-fourth book that is seven at four starts and nine at ten, and
    both ends of the side range are always among them: the two faintest sides
    and the two clearest never fall inside an overlap. The
    thirty-fourth book joins at both start counts from the faint end: it is
    split at 1, 2, 5 and 10 s, but every side lost there is fainter than every
    side kept. At 0.25 s it is kept, as the faintest side kept, and the one
    margin that separates narrows from 0.023 to 0.0075. No other margin moves."""
    books = _full_rate_books(THIRTY_FOUR)
    ten_before = book_grid_phase_across(books[:33], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:33], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        zero = [j for j, c in enumerate(across["overlap_count"]) if c == 0]
        assert across["never_overlapped"] == zero
        assert not set(across["never_overlapped"]) & set(across["most_overlapped"])
        for end in (2, 7, 24, 25):
            assert end in across["never_overlapped"]
    assert before["never_overlapped"] == [2, 6, 7, 12, 15, 24, 25]
    assert after["never_overlapped"] == [2, 6, 7, 12, 15, 24, 25, 33]
    assert ten_before["never_overlapped"] == [2, 6, 7, 10, 11, 12, 24, 25, 31]
    assert ten["never_overlapped"] == [2, 6, 7, 10, 11, 12, 24, 25, 31, 33]

    for s in ten["spacings"][2:]:
        assert 33 in s["split_by"]
    for new, old in ((ten, ten_before), (after, before)):
        was, now = old["spacings"][0]["side_margin"], new["spacings"][0]["side_margin"]
        assert 0.022 < was < 0.023 and 0.0075 < now < 0.0076
        assert new["spacings"][0]["faintest_held_book"] == 33
        for a, b in zip(new["spacings"][1:], old["spacings"][1:], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["overlap_count"][:33] == old["overlap_count"]
        assert new["most_overlapped"] == old["most_overlapped"]
        assert new["separated_spacings"] == [0.25]


@pytest.fixture(scope="module")
def day_thirty_nine():
    return [read_ticks(REAL / f"btc_usd_d39_{i}.ndjson") for i in range(1, 7)]


THIRTY_FIVE = [*THIRTY_FOUR, "d39"]


def test_day_thirty_nine_is_late_on_the_same_monday(day_thirty_eight, day_thirty_nine):
    """A thirty-ninth unbroken run, late on the same Monday, under fifteen hours
    after day thirty-eight: 15,790 trades in 208.62 BTC, more of both than the
    morning."""
    ids = [i for s in day_thirty_nine for i in s["trade_id"].to_list()]
    ts = [t for s in day_thirty_nine for t in s["ts_ns"].to_list()]
    assert len(ids) == 15790
    assert len(ids) > sum(s.height for s in day_thirty_eight)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_eight = max(t for s in day_thirty_eight for t in s["ts_ns"].to_list())
    assert 14 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_eight < 15 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_thirty_nine:
        for size in s["size"].to_list():
            volume += size
    assert 208.62 < volume < 208.63


def test_a_thirty_fifth_book_never_flips_and_is_lost_only_on_the_widest_spacings():
    """The thirty-fifth book (-0.283) never flips. Every start keeps it to 2 s,
    and only the widest spacings lose it on some starts: one of four at 5 s and
    10 s, three of ten at 10 s alone."""
    book = read_book(REAL / "btc_usd_d39_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 452
    assert -0.29 < sweep["full"]["avg_queue_imbalance"] < -0.28
    assert sweep["sign_flips"] == 0
    for phases, kept in ((4, [4, 4, 4, 4, 3, 3]), (10, [10, 10, 10, 10, 10, 7])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert [s["sign_kept_phases"] for s in phase["spacings"]] == kept
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_five = book_grid_across(_full_rate_books(THIRTY_FIVE), "BTC-USD", GRID)
    assert thirty_five["held_spacings"] == 1
    assert thirty_five["held_without"] == [1, 1, 3, *[1] * 32]


def test_the_overlaps_are_four_spacings_and_the_thirty_fifth_joins_the_widest():
    """`overlapped_spacings` names the spacings every overlap count is taken
    over: 1, 2, 5 and 10 s at both start counts, everything but 0.25 s, which
    separates, and 0.5 s, which loses no book. At four starts six books are
    inside all four, the most any count can reach; at ten no book is inside
    more than two. The thirty-fifth book joins the 5 s overlap at both start
    counts and the 10 s one at four. At ten starts it is lost at 10 s yet stays
    outside that overlap, fainter than every side kept there. It changes no
    list and no margin."""
    books = _full_rate_books(THIRTY_FIVE)
    ten_before = book_grid_phase_across(books[:34], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:34], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["overlapped_spacings"] == [1.0, 2.0, 5.0, 10.0]
        n = len(across["overlapped_spacings"])
        full = [j for j, c in enumerate(across["overlap_count"]) if c == n]
        assert across["overlap_throughout"] == full
        assert all(c <= n for c in across["overlap_count"])
    for across in (before, after):
        assert across["overlap_throughout"] == [3, 10, 11, 18, 21, 23]
    for across in (ten_before, ten):
        assert across["overlap_throughout"] == []
        assert max(across["overlap_count"]) == 2

    assert after["overlap_count"][34] == 2
    assert 34 in after["spacings"][4]["overlap_books"]
    assert 34 in after["spacings"][5]["overlap_books"]
    assert ten["overlap_count"][34] == 1
    assert 34 in ten["spacings"][4]["overlap_books"]
    assert 34 in ten["spacings"][5]["split_by"]
    assert 34 not in ten["spacings"][5]["overlap_books"]
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["overlap_count"][:34] == old["overlap_count"]
        assert new["most_overlapped"] == old["most_overlapped"]
        assert new["never_overlapped"] == old["never_overlapped"]
        assert new["separated_spacings"] == [0.25]


@pytest.fixture(scope="module")
def day_forty():
    return [read_ticks(REAL / f"btc_usd_d40_{i}.ndjson") for i in range(1, 7)]


THIRTY_SIX = [*THIRTY_FIVE, "d40"]


def test_day_forty_is_late_on_tuesday_a_day_after_thirty_nine(day_thirty_nine, day_forty):
    """A fortieth unbroken run, late on Tuesday, between twenty-three and
    twenty-four hours after day thirty-nine: 8,725 trades in 48.01 BTC, fewer of
    both than the Monday evening."""
    ids = [i for s in day_forty for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty for t in s["ts_ns"].to_list()]
    assert len(ids) == 8725
    assert len(ids) < sum(s.height for s in day_thirty_nine)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_thirty_nine = max(t for s in day_thirty_nine for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_thirty_nine < 24 * 3600 * 1_000_000_000
    volume = 0.0
    for s in day_forty:
        for size in s["size"].to_list():
            volume += size
    assert 48.01 < volume < 48.02


def test_a_thirty_sixth_book_flips_at_ten_seconds_and_its_first_start_loses_it():
    """The thirty-sixth book (+0.199) flips once, at 10 s. Every start keeps it
    to 2 s; the first start loses it at 10 s, where two of four and two of ten
    starts miss it, and one of ten misses it at 5 s."""
    book = read_book(REAL / "btc_usd_d40_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 438
    assert 0.19 < sweep["full"]["avg_queue_imbalance"] < 0.20
    assert sweep["sign_flips"] == 1
    for phases, kept in ((4, [4, 4, 4, 4, 4, 2]), (10, [10, 10, 10, 10, 9, 8])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert [s["sign_kept_phases"] for s in phase["spacings"]] == kept
        assert [s["first_phase_kept"] for s in phase["spacings"]] == [True] * 5 + [False]

    thirty_six = book_grid_across(_full_rate_books(THIRTY_SIX), "BTC-USD", GRID)
    assert thirty_six["held_spacings"] == 1
    assert thirty_six["held_without"] == [1, 1, 3, *[1] * 33]


def test_only_half_a_second_has_no_margin_and_the_thirty_sixth_closes_a_way_out():
    """`marginless_spacings` names the spacings with no margin at all: only
    0.5 s, at both start counts, before and after the thirty-sixth book, because
    it is the one spacing every book keeps at every start. The grid splits one
    separated, four overlapped, one marginless. At ten starts the new book is
    kept at 2 s no clearer than the clearest side lost there, so it joins that
    overlap and leaving out the first book no longer separates 2 s. At four
    starts it joins the 5 s and 10 s overlaps. No margin moves."""
    books = _full_rate_books(THIRTY_SIX)
    ten_before = book_grid_phase_across(books[:35], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:35], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["marginless_spacings"] == [0.5]
        assert across["separated_spacings"] == [0.25]
        assert across["overlapped_spacings"] == [1.0, 2.0, 5.0, 10.0]
        s = across["spacings"][1]
        assert s["held_books"] == len(across["books"])
        assert s["side_margin"] is None

    assert ten["overlap_count"][35] == 1
    assert 35 in ten["spacings"][3]["overlap_books"]
    assert 35 not in ten["spacings"][3]["split_by"]
    assert ten_before["spacings"][3]["separated_only_without"] == [0, 22]
    assert ten["spacings"][3]["separated_only_without"] == [22]
    assert ten_before["separated_without"][0] == 2
    assert ten["separated_without"][0] == 1
    assert after["overlap_count"][35] == 2
    assert 35 in after["spacings"][4]["overlap_books"]
    assert 35 in after["spacings"][5]["overlap_books"]
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["overlap_count"][:35] == old["overlap_count"]
        assert new["most_overlapped"] == old["most_overlapped"]
        assert new["never_overlapped"] == old["never_overlapped"]


@pytest.fixture(scope="module")
def day_forty_one():
    return [read_ticks(REAL / f"btc_usd_d41_{i}.ndjson") for i in range(1, 7)]


THIRTY_SEVEN = [*THIRTY_SIX, "d41"]


def test_day_forty_one_is_early_on_thursday_fewer_trades_more_volume_than_forty(
    day_forty, day_forty_one
):
    """A forty-first unbroken run, early on Thursday morning, between thirty-one
    and thirty-two hours after day forty: 8,291 trades in 67.56 BTC, fewer
    trades than the Tuesday evening but more volume."""
    ids = [i for s in day_forty_one for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_one for t in s["ts_ns"].to_list()]
    assert len(ids) == 8291
    assert len(ids) < sum(s.height for s in day_forty)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty = max(t for s in day_forty for t in s["ts_ns"].to_list())
    assert 31 * 3600 * 1_000_000_000 < ts[0] - last_day_forty < 32 * 3600 * 1_000_000_000
    volume = forty = 0.0
    for s in day_forty_one:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty:
        for size in s["size"].to_list():
            forty += size
    assert 67.56 < volume < 67.57
    assert volume > forty


def test_a_thirty_seventh_book_never_flips_and_its_first_start_keeps_it():
    """The thirty-seventh book leans to the ask (-0.270) and never flips. Every
    start keeps it to 2 s; one of four loses it at 5 s and at 10 s, one of ten
    only at 10 s, and the first start keeps it everywhere."""
    book = read_book(REAL / "btc_usd_d41_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 443
    assert -0.28 < sweep["full"]["avg_queue_imbalance"] < -0.27
    assert sweep["sign_flips"] == 0
    for phases, kept in ((4, [4, 4, 4, 4, 3, 3]), (10, [10, 10, 10, 10, 10, 9])):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert [s["sign_kept_phases"] for s in phase["spacings"]] == kept
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_seven = book_grid_across(_full_rate_books(THIRTY_SEVEN), "BTC-USD", GRID)
    assert thirty_seven["held_spacings"] == 1
    assert thirty_seven["held_without"] == [1, 1, 3, *[1] * 34]


def test_ten_seconds_is_the_deepest_overlap_and_five_trails_it_by_a_thousandth():
    """`narrowest_margin_spacing` names the deepest overlap: 10 s at both start
    counts, before and after the thirty-seventh book, while the widest margin
    stays at 0.25 s. At four starts 10 s is clearly deepest; at ten starts 5 s
    trails it by under a thousandth, so the two widest spacings overlap almost
    equally. The new book joins the 5 s and 10 s overlaps at four starts and
    only the 5 s one at ten, where it is lost once at 10 s on a side fainter
    than every kept one. No margin and no list moves."""
    books = _full_rate_books(THIRTY_SEVEN)
    ten_before = book_grid_phase_across(books[:36], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:36], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["narrowest_margin_spacing"] == 10.0
        assert across["widest_margin_spacing"] == 0.25
        assert across["marginless_spacings"] == [0.5]
        assert across["overlapped_spacings"] == [1.0, 2.0, 5.0, 10.0]
    for across in (before, after):
        assert across["spacings"][5]["side_margin"] < -0.49
        assert across["spacings"][4]["side_margin"] > -0.32
    for across in (ten_before, ten):
        gap = across["spacings"][4]["side_margin"] - across["spacings"][5]["side_margin"]
        assert 0 < gap < 0.001

    assert after["overlap_count"][36] == 2
    assert 36 in after["spacings"][4]["overlap_books"]
    assert 36 in after["spacings"][5]["overlap_books"]
    assert ten["overlap_count"][36] == 1
    assert 36 in ten["spacings"][4]["overlap_books"]
    assert ten_before["spacings"][4]["held_no_clearer"] == 14
    assert ten["spacings"][4]["held_no_clearer"] == 15
    assert 36 in ten["spacings"][5]["split_by"]
    assert 36 not in ten["spacings"][5]["overlap_books"]
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["overlap_count"][:36] == old["overlap_count"]
        assert new["most_overlapped"] == old["most_overlapped"]
        assert new["never_overlapped"] == old["never_overlapped"]
        assert new["separated_spacings"] == old["separated_spacings"]


@pytest.fixture(scope="module")
def day_forty_two():
    return [read_ticks(REAL / f"btc_usd_d42_{i}.ndjson") for i in range(1, 7)]


THIRTY_EIGHT = [*THIRTY_SEVEN, "d42"]


def test_day_forty_two_is_friday_morning_fewer_trades_less_volume_than_forty_one(
    day_forty_one, day_forty_two
):
    """A forty-second unbroken run, on Friday morning, between twenty-six and
    twenty-seven hours after day forty-one: 5,065 trades in 52.50 BTC, fewer
    trades and less volume than the Thursday."""
    ids = [i for s in day_forty_two for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_two for t in s["ts_ns"].to_list()]
    assert len(ids) == 5065
    assert len(ids) < sum(s.height for s in day_forty_one)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_one = max(t for s in day_forty_one for t in s["ts_ns"].to_list())
    assert 26 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_one < 27 * 3600 * 1_000_000_000
    volume = forty_one = 0.0
    for s in day_forty_two:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_one:
        for size in s["size"].to_list():
            forty_one += size
    assert 52.49 < volume < 52.50
    assert volume < forty_one


def test_a_thirty_eighth_book_is_kept_by_every_start_at_every_spacing():
    """The thirty-eighth book leans to the ask (-0.507) and never flips, and
    every start keeps it at every spacing, at four starts and at ten."""
    book = read_book(REAL / "btc_usd_d42_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 417
    assert -0.51 < sweep["full"]["avg_queue_imbalance"] < -0.50
    assert sweep["sign_flips"] == 0
    for phases in (4, 10):
        phase = book_grid_phase(book, "BTC-USD", GRID, phases)
        assert all(s["sign_kept_phases"] == phases for s in phase["spacings"])
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_eight = book_grid_across(_full_rate_books(THIRTY_EIGHT), "BTC-USD", GRID)
    assert thirty_eight["held_spacings"] == 1
    assert thirty_eight["held_without"] == [1, 1, 3, *[1] * 35]


def test_ten_seconds_leads_by_a_fifth_at_four_starts_and_a_near_tie_at_ten():
    """`narrowest_margin_lead` says how firmly 10 s is the deepest overlap. At
    four starts the runner-up, 5 s, sits 0.18 above it; at ten starts only
    0.00066, under a two-hundredth of that, so the pick there is a near-tie.
    The thirty-eighth book is kept everywhere and moves no margin, so neither
    lead moves; it joins the 10 s overlap at four starts and both the 5 s and
    10 s overlaps at ten, which makes it one of the most overlapped books
    there."""
    books = _full_rate_books(THIRTY_EIGHT)
    ten_before = book_grid_phase_across(books[:37], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:37], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["narrowest_margin_spacing"] == 10.0
        margins = [s["side_margin"] for s in across["spacings"]]
        assert across["narrowest_margin_lead"] == margins[4] - margins[5]
    for across in (before, after):
        assert 0.1826 < across["narrowest_margin_lead"] < 0.1827
    for across in (ten_before, ten):
        assert 0.0006 < across["narrowest_margin_lead"] < 0.0007
    assert after["narrowest_margin_lead"] == before["narrowest_margin_lead"]
    assert ten["narrowest_margin_lead"] == ten_before["narrowest_margin_lead"]

    for across in (ten, after):
        assert all(37 not in s["split_by"] for s in across["spacings"])
        assert all(37 not in s["lost_by"] for s in across["spacings"])
    assert after["overlap_count"][37] == 1
    assert 37 in after["spacings"][5]["overlap_books"]
    assert ten["overlap_count"][37] == 2
    assert 37 in ten["spacings"][4]["overlap_books"]
    assert 37 in ten["spacings"][5]["overlap_books"]
    assert ten["most_overlapped"] == [*ten_before["most_overlapped"], 37]
    assert after["most_overlapped"] == before["most_overlapped"]
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
            assert a["held_books"] == b["held_books"] + 1
        assert new["overlap_count"][:37] == old["overlap_count"]
        assert new["never_overlapped"] == old["never_overlapped"]
        assert new["separated_spacings"] == old["separated_spacings"]


@pytest.fixture(scope="module")
def day_forty_three():
    return [read_ticks(REAL / f"btc_usd_d43_{i}.ndjson") for i in range(1, 7)]


THIRTY_NINE = [*THIRTY_EIGHT, "d43"]


def test_day_forty_three_is_saturday_after_midnight_more_trades_less_volume_than_forty_two(
    day_forty_two, day_forty_three
):
    """A forty-third unbroken run, just after midnight into Saturday, fifteen
    hours after day forty-two: 5,701 trades in 28.78 BTC, more trades than the
    Friday morning but little over half its volume."""
    ids = [i for s in day_forty_three for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_three for t in s["ts_ns"].to_list()]
    assert len(ids) == 5701
    assert len(ids) > sum(s.height for s in day_forty_two)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_two = max(t for s in day_forty_two for t in s["ts_ns"].to_list())
    assert 14 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_two < 16 * 3600 * 1_000_000_000
    volume = forty_two = 0.0
    for s in day_forty_three:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_two:
        for size in s["size"].to_list():
            forty_two += size
    assert 28.77 < volume < 28.78
    assert volume < forty_two


def test_a_thirty_ninth_book_loses_ten_seconds_at_two_of_ten_starts():
    """The thirty-ninth book leans to the bid (+0.294) and never flips. Four
    starts keep it everywhere; at ten starts two of them lose it at 10 s."""
    book = read_book(REAL / "btc_usd_d43_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 319
    assert 0.29 < sweep["full"]["avg_queue_imbalance"] < 0.30
    assert sweep["sign_flips"] == 0
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert all(s["sign_kept_phases"] == 4 for s in four["spacings"])
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 10, 10, 10, 10, 8]
    for phase in (four, ten):
        assert all(s["first_phase_kept"] for s in phase["spacings"])

    thirty_nine = book_grid_across(_full_rate_books(THIRTY_NINE), "BTC-USD", GRID)
    assert thirty_nine["held_spacings"] == 1
    assert thirty_nine["held_without"] == [1, 1, 3, *[1] * 36]


def test_a_quarter_second_leads_by_ten_times_its_own_margin():
    """`widest_margin_lead` says how firmly 0.25 s is the clearest separation.
    It is the only positive margin, +0.0075, and the runner-up, 1 s, overlaps
    by about 0.07, so the lead (0.080 at four starts, 0.077 at ten) is ten times
    the width it leads with: firmly first, but by the depth of the next
    overlap, not by a wide separation. At four starts 1 s and 2 s tie as that
    runner-up. The thirty-ninth book moves no margin: at ten starts it splits
    10 s without entering its overlap, and it joins the 5 s overlap at ten
    starts and both 5 s and 10 s at four."""
    books = _full_rate_books(THIRTY_NINE)
    ten_before = book_grid_phase_across(books[:38], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:38], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["widest_margin_spacing"] == 0.25
        assert across["separated_spacings"] == [0.25]
        margins = [s["side_margin"] for s in across["spacings"]]
        assert margins[1] is None
        lead = across["widest_margin_lead"]
        assert lead == margins[0] - margins[2]
        assert 10 * margins[0] < lead < 11 * margins[0]
    for across in (before, after):
        assert 0.0798 < across["widest_margin_lead"] < 0.0799
        assert across["spacings"][2]["side_margin"] == across["spacings"][3]["side_margin"]
    for across in (ten_before, ten):
        assert 0.0767 < across["widest_margin_lead"] < 0.0768
    assert after["widest_margin_lead"] == before["widest_margin_lead"]
    assert ten["widest_margin_lead"] == ten_before["widest_margin_lead"]

    assert 38 in ten["spacings"][5]["split_by"]
    assert 38 not in ten["spacings"][5]["overlap_books"]
    assert ten["spacings"][5]["held_books"] == ten_before["spacings"][5]["held_books"]
    assert all(38 not in s["split_by"] for s in after["spacings"])
    for across in (ten, after):
        assert all(38 not in s["lost_by"] for s in across["spacings"])
    assert ten["overlap_count"][38] == 1
    assert 38 in ten["spacings"][4]["overlap_books"]
    assert after["overlap_count"][38] == 2
    assert 38 in after["spacings"][4]["overlap_books"]
    assert 38 in after["spacings"][5]["overlap_books"]
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["narrowest_margin_lead"] == old["narrowest_margin_lead"]
        assert new["overlap_count"][:38] == old["overlap_count"]
        assert new["most_overlapped"] == old["most_overlapped"]
        assert new["never_overlapped"] == old["never_overlapped"]
    for a, b in zip(after["spacings"], before["spacings"], strict=True):
        assert a["held_books"] == b["held_books"] + 1


@pytest.fixture(scope="module")
def day_forty_four():
    return [read_ticks(REAL / f"btc_usd_d44_{i}.ndjson") for i in range(1, 7)]


FORTY = [*THIRTY_NINE, "d44"]


def test_day_forty_four_is_saturday_late_night_fewer_trades_less_volume_than_forty_three(
    day_forty_three, day_forty_four
):
    """A forty-fourth unbroken run, late on Saturday night, twenty-three hours
    after day forty-three: 4,907 trades in 26.41 BTC, fewer trades and less
    volume than the night before."""
    ids = [i for s in day_forty_four for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_four for t in s["ts_ns"].to_list()]
    assert len(ids) == 4907
    assert len(ids) < sum(s.height for s in day_forty_three)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_three = max(t for s in day_forty_three for t in s["ts_ns"].to_list())
    assert 22 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_three < 24 * 3600 * 1_000_000_000
    volume = forty_three = 0.0
    for s in day_forty_four:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_three:
        for size in s["size"].to_list():
            forty_three += size
    assert 26.40 < volume < 26.41
    assert volume < forty_three


def test_a_fortieth_book_flips_at_one_and_two_seconds():
    """The fortieth book leans faintly to the ask (-0.092) and flips twice, at
    1 s and 2 s. The first start loses it at both; the others lose 5 s and 10 s
    too."""
    book = read_book(REAL / "btc_usd_d44_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 279
    assert -0.10 < sweep["full"]["avg_queue_imbalance"] < -0.09
    assert sweep["sign_flips"] == 2
    assert [r["queue_sign_kept"] for r in sweep["rows"]] == [True, True, False, False, True, True]
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in four["spacings"]] == [4, 4, 2, 3, 3, 3]
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 10, 5, 7, 8, 8]
    for phase in (four, ten):
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, False, False, True, True]

    forty = book_grid_across(_full_rate_books(FORTY), "BTC-USD", GRID)
    assert forty["held_spacings"] == 1
    assert forty["held_without"] == [1, 1, 2, *[1] * 37]


def test_the_margin_span_is_almost_all_overlap():
    """`margin_span` is the distance from the clearest separation to the
    deepest overlap: 0.25 s at +0.0075 down to 10 s, so 0.501 at four starts
    and 0.340 at ten. Almost all of it, over 97%, is overlap: the grid's spread
    of margins measures how deep its worst spacing overlaps, not how far its
    best one separates. The fortieth book moves no margin. It splits every
    spacing from 1 s out, and at four starts it is inside all four overlaps, so
    it joins `overlap_throughout` and `most_overlapped`; it also closes the one
    leave-out that would have separated 1 s at four starts (d16's)."""
    books = _full_rate_books(FORTY)
    ten_before = book_grid_phase_across(books[:39], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:39], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["widest_margin_spacing"] == 0.25
        assert across["narrowest_margin_spacing"] == 10.0
        margins = [s["side_margin"] for s in across["spacings"]]
        span = across["margin_span"]
        assert span == margins[0] - margins[5]
        assert span > across["widest_margin_lead"]
        assert span > across["narrowest_margin_lead"]
        assert -margins[5] > 0.97 * span
    for across in (before, after):
        assert 0.5005 < across["margin_span"] < 0.5006
    for across in (ten_before, ten):
        assert 0.3400 < across["margin_span"] < 0.3401

    for new, old in ((ten, ten_before), (after, before)):
        assert new["margin_span"] == old["margin_span"]
        assert new["widest_margin_lead"] == old["widest_margin_lead"]
        assert new["narrowest_margin_lead"] == old["narrowest_margin_lead"]
        for i, (a, b) in enumerate(zip(new["spacings"], old["spacings"], strict=True)):
            assert a["side_margin"] == b["side_margin"]
            assert a["held_books"] == b["held_books"] + (1 if i < 2 else 0)
            assert (39 in a["split_by"]) == (i >= 2)
            assert 39 not in a["lost_by"]
        assert new["overlap_count"][:39] == old["overlap_count"]
    assert after["overlap_count"][39] == 4
    assert before["overlap_throughout"] == [3, 10, 11, 18, 21, 23]
    assert after["overlap_throughout"] == [3, 10, 11, 18, 21, 23, 39]
    assert after["most_overlapped"] == after["overlap_throughout"]
    assert ten["overlap_count"][39] == 1
    assert 39 in ten["spacings"][2]["overlap_books"]
    assert ten["most_overlapped"] == ten_before["most_overlapped"]
    assert ten["overlap_throughout"] == []

    assert before["spacings"][2]["separated_only_without"] == [11]
    assert after["spacings"][2]["separated_only_without"] == []
    assert before["separated_without"][11] == 2
    assert after["separated_without"][11] == 1


@pytest.fixture(scope="module")
def day_forty_five():
    return [read_ticks(REAL / f"btc_usd_d45_{i}.ndjson") for i in range(1, 7)]


FORTY_ONE = [*FORTY, "d45"]


def test_day_forty_five_is_monday_small_hours_more_trades_more_volume_than_forty_four(
    day_forty_four, day_forty_five
):
    """A forty-fifth unbroken run, early on Monday morning, twenty-five hours
    after day forty-four: 7,466 trades in 65.32 BTC, more trades and more than
    twice the volume of Saturday night."""
    ids = [i for s in day_forty_five for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_five for t in s["ts_ns"].to_list()]
    assert len(ids) == 7466
    assert len(ids) > sum(s.height for s in day_forty_four)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_four = max(t for s in day_forty_four for t in s["ts_ns"].to_list())
    assert 25 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_four < 26 * 3600 * 1_000_000_000
    volume = forty_four = 0.0
    for s in day_forty_five:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_four:
        for size in s["size"].to_list():
            forty_four += size
    assert 65.31 < volume < 65.32
    assert volume > 2.0 * forty_four


def test_a_forty_first_book_flips_only_at_two_seconds():
    """The forty-first book leans faintly to the ask (-0.087) and flips once,
    at 2 s. Every start keeps it to 1 s; from 2 s out only some do."""
    book = read_book(REAL / "btc_usd_d45_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 431
    assert -0.09 < sweep["full"]["avg_queue_imbalance"] < -0.08
    assert sweep["sign_flips"] == 1
    assert [r["queue_sign_kept"] for r in sweep["rows"]] == [True, True, True, False, True, True]
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in four["spacings"]] == [4, 4, 4, 3, 3, 2]
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 10, 10, 5, 5, 5]
    for phase in (four, ten):
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, True, False, True, True]

    forty_one = book_grid_across(_full_rate_books(FORTY_ONE), "BTC-USD", GRID)
    assert forty_one["held_spacings"] == 1
    assert forty_one["held_without"] == [1, 1, 2, *[1] * 38]


def test_the_overlap_share_is_almost_all_of_the_span():
    """`overlap_share` puts a number on v0.86.0's finding: of the span from the
    clearest separation to the deepest overlap, 98.5% lies at or below zero at
    four starts and 97.8% at ten. The one separated spacing, 0.25 s, is under a
    fortieth of the grid's spread. The forty-first book moves no margin, so no
    share: it is kept by every start to 1 s, and yet its side is fainter than
    the clearest one lost there, so it joins the 1 s overlap at both start
    counts. At four starts it is inside three of the four overlaps, one short
    of `overlap_throughout`."""
    books = _full_rate_books(FORTY_ONE)
    ten_before = book_grid_phase_across(books[:40], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:40], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        margins = [s["side_margin"] for s in across["spacings"]]
        assert margins[0] > 0.0
        share = across["overlap_share"]
        assert share == -margins[5] / across["margin_span"]
        assert 1.0 - share < 1.0 / 40.0
    for across in (before, after):
        assert 0.9849 < across["overlap_share"] < 0.9850
    for across in (ten_before, ten):
        assert 0.9778 < across["overlap_share"] < 0.9779

    for new, old in ((ten, ten_before), (after, before)):
        assert new["overlap_share"] == old["overlap_share"]
        assert new["margin_span"] == old["margin_span"]
        for i, (a, b) in enumerate(zip(new["spacings"], old["spacings"], strict=True)):
            assert a["side_margin"] == b["side_margin"]
            assert a["held_books"] == b["held_books"] + (1 if i < 3 else 0)
            assert (40 in a["split_by"]) == (i >= 3)
            assert 40 not in a["lost_by"]
        assert 40 in new["spacings"][2]["overlap_books"]
        assert new["spacings"][2]["held_no_clearer"] == old["spacings"][2]["held_no_clearer"] + 1
        assert new["overlap_count"][:40] == old["overlap_count"]
        assert new["overlap_throughout"] == old["overlap_throughout"]
        assert new["most_overlapped"] == old["most_overlapped"]
    assert after["overlap_count"][40] == 3
    assert 40 not in after["spacings"][5]["overlap_books"]
    assert ten["overlap_count"][40] == 1


@pytest.fixture(scope="module")
def day_forty_six():
    return [read_ticks(REAL / f"btc_usd_d46_{i}.ndjson") for i in range(1, 7)]


FORTY_TWO = [*FORTY_ONE, "d46"]


def test_day_forty_six_is_tuesday_small_hours_fewer_trades_less_volume_than_forty_five(
    day_forty_five, day_forty_six
):
    """A forty-sixth unbroken run, early on Tuesday morning, just under a day
    after day forty-five: 7,063 trades in 51.84 BTC, fewer trades and less
    volume than Monday at the same hour."""
    ids = [i for s in day_forty_six for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_six for t in s["ts_ns"].to_list()]
    assert len(ids) == 7063
    assert len(ids) < sum(s.height for s in day_forty_five)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_five = max(t for s in day_forty_five for t in s["ts_ns"].to_list())
    assert 23 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_five < 24 * 3600 * 1_000_000_000
    volume = forty_five = 0.0
    for s in day_forty_six:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_five:
        for size in s["size"].to_list():
            forty_five += size
    assert 51.84 < volume < 51.85
    assert volume < forty_five


def test_a_forty_second_book_flips_only_at_ten_seconds():
    """The forty-second book leans to the ask (-0.102) and flips once, at 10 s.
    Every start keeps it to 2 s; at 5 s and 10 s only some do."""
    book = read_book(REAL / "btc_usd_d46_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 443
    assert -0.11 < sweep["full"]["avg_queue_imbalance"] < -0.10
    assert sweep["sign_flips"] == 1
    assert [r["queue_sign_kept"] for r in sweep["rows"]] == [True, True, True, True, True, False]
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in four["spacings"]] == [4, 4, 4, 4, 3, 2]
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 10, 10, 10, 8, 4]
    for phase in (four, ten):
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, True, True, True, False]

    forty_two = book_grid_across(_full_rate_books(FORTY_TWO), "BTC-USD", GRID)
    assert forty_two["held_spacings"] == 1
    assert forty_two["held_without"] == [1, 1, 2, *[1] * 39]


def test_the_overlapped_spacing_share_is_four_fifths():
    """`overlapped_spacing_share` counts where `overlap_share` measures: four of
    the five spacings with a margin overlap, 0.8 at both start counts, while
    98.5% and 97.8% of the span lies at or below zero. The grid overlaps at
    most spacings and deeply at them. The forty-second book changes neither
    share, but at ten starts it is the faintest side kept at 2 s, so that
    margin nearly doubles in depth (-0.077 to -0.145) and leaving out d27
    (book 22) no longer separates 2 s. At four starts it joins all four
    overlaps and so `overlap_throughout`."""
    books = _full_rate_books(FORTY_TWO)
    ten_before = book_grid_phase_across(books[:41], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:41], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        assert across["overlapped_spacing_share"] == 4 / 5
        assert across["overlapped_spacings"] == [1.0, 2.0, 5.0, 10.0]
        assert across["separated_spacings"] == [0.25]
        assert across["overlap_share"] > across["overlapped_spacing_share"]

    for new, old in ((ten, ten_before), (after, before)):
        assert new["overlap_share"] == old["overlap_share"]
        assert new["margin_span"] == old["margin_span"]
        for i, (a, b) in enumerate(zip(new["spacings"], old["spacings"], strict=True)):
            assert a["held_books"] == b["held_books"] + (1 if i < 4 else 0)
            assert (41 in a["split_by"]) == (i >= 4)
            assert 41 not in a["lost_by"]
    for a, b in zip(after["spacings"], before["spacings"], strict=True):
        assert a["side_margin"] == b["side_margin"]
    assert after["overlap_throughout"] == [*before["overlap_throughout"], 41]
    assert after["overlap_count"][41] == 4

    for i, (a, b) in enumerate(zip(ten["spacings"], ten_before["spacings"], strict=True)):
        if i != 3:
            assert a["side_margin"] == b["side_margin"]
    assert -0.08 < ten_before["spacings"][3]["side_margin"] < -0.07
    assert -0.15 < ten["spacings"][3]["side_margin"] < -0.14
    assert ten["spacings"][3]["faintest_held_book"] == 41
    assert ten_before["separated_without"][22] == 2
    assert ten["separated_without"][22] == 1
    assert ten["overlap_count"][41] == 2


@pytest.fixture(scope="module")
def day_forty_seven():
    return [read_ticks(REAL / f"btc_usd_d47_{i}.ndjson") for i in range(1, 7)]


FORTY_THREE = [*FORTY_TWO, "d47"]


def test_day_forty_seven_is_wednesday_small_hours_twice_forty_six(day_forty_six, day_forty_seven):
    """A forty-seventh unbroken run, just after midnight on Wednesday, under a
    day after day forty-six: 14,130 trades in 103.75 BTC, twice Tuesday's
    count and volume at nearly the same hour."""
    ids = [i for s in day_forty_seven for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_seven for t in s["ts_ns"].to_list()]
    assert len(ids) == 14130
    assert len(ids) > 2 * sum(s.height for s in day_forty_six)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_six = max(t for s in day_forty_six for t in s["ts_ns"].to_list())
    assert 22 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_six < 23 * 3600 * 1_000_000_000
    volume = forty_six = 0.0
    for s in day_forty_seven:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_six:
        for size in s["size"].to_list():
            forty_six += size
    assert 103.75 < volume < 103.76
    assert volume > 2 * forty_six


def test_a_forty_third_book_flips_from_two_seconds():
    """The forty-third book leans faintly to the bid (+0.061) and flips from 2 s
    on. Some starts lose it at every spacing from 0.5 s, the first book that
    any start loses at 0.5 s."""
    book = read_book(REAL / "btc_usd_d47_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 464
    assert 0.06 < sweep["full"]["avg_queue_imbalance"] < 0.07
    assert sweep["sign_flips"] == 3
    assert [r["queue_sign_kept"] for r in sweep["rows"]] == [True, True, True, False, False, False]
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in four["spacings"]] == [4, 4, 3, 2, 2, 3]
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 8, 8, 6, 5, 7]
    for phase in (four, ten):
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, True, False, False, False]

    forty_three = book_grid_across(_full_rate_books(FORTY_THREE), "BTC-USD", GRID)
    assert forty_three["held_spacings"] == 1
    assert forty_three["held_without"] == [1, 1, 2, *[1] * 40]


def test_the_mean_overlap_depth_falls_as_half_a_second_overlaps():
    """`mean_overlap_depth` is how far below zero the typical overlap sits: 0.237
    at four starts and 0.220 at ten, each under the deepest margin. At four
    starts the forty-third book keeps 0.5 s at every start, moves no margin
    and joins no overlap. At ten starts it is the first book to split
    0.5 s, the spacing every earlier book held at every start: nothing is held
    everywhere any more, 0.5 s turns from marginless to a shallow overlap
    (-0.044), five of six margins overlap, and the mean depth falls to 0.184,
    since the new overlap is shallower than the others."""
    books = _full_rate_books(FORTY_THREE)
    ten_before = book_grid_phase_across(books[:42], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:42], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for across in (ten_before, ten, before, after):
        deepest = min(s["side_margin"] for s in across["spacings"] if s["side_margin"] is not None)
        assert 0.0 < across["mean_overlap_depth"] < -deepest
        assert across["separated_spacings"] == [0.25]

    # Four starts: the new book changes nothing that depends on the margins.
    assert 0.236 < after["mean_overlap_depth"] < 0.237
    assert after["mean_overlap_depth"] == before["mean_overlap_depth"]
    assert after["held_spacings"] == 1
    for a, b in zip(after["spacings"], before["spacings"], strict=True):
        assert a["side_margin"] == b["side_margin"]
    assert after["overlap_count"][42] == 0
    assert 42 in after["never_overlapped"]

    # Ten starts: 0.5 s is split for the first time.
    assert 0.219 < ten_before["mean_overlap_depth"] < 0.220
    assert 0.184 < ten["mean_overlap_depth"] < 0.185
    assert ten_before["held_spacings"] == 1
    assert ten_before["marginless_spacings"] == [0.5]
    assert ten_before["overlapped_spacing_share"] == 4 / 5
    assert ten["held_spacings"] == 0
    assert ten["first_phase_held_spacings"] == 1
    assert ten["held_without"] == [0, 0, 1, *[0] * 39, 1]
    assert ten["marginless_spacings"] == []
    assert ten["overlapped_spacings"] == [0.5, 1.0, 2.0, 5.0, 10.0]
    assert ten["overlapped_spacing_share"] == 5 / 6
    half = ten["spacings"][1]
    assert half["split_by"] == [42]
    assert half["lost_by"] == []
    assert half["strongest_missed_book"] == 42
    assert half["faintest_held_book"] == 2
    assert -0.045 < half["side_margin"] < -0.044
    for i, (a, b) in enumerate(zip(ten["spacings"], ten_before["spacings"], strict=True)):
        if i != 1:
            assert a["side_margin"] == b["side_margin"]
    assert ten["margin_span"] == ten_before["margin_span"]
    assert ten["overlap_share"] == ten_before["overlap_share"]


@pytest.fixture(scope="module")
def day_forty_eight():
    return [read_ticks(REAL / f"btc_usd_d48_{i}.ndjson") for i in range(1, 7)]


FORTY_FOUR = [*FORTY_THREE, "d48"]


def test_day_forty_eight_is_thursday_early_morning_quieter_than_forty_seven(
    day_forty_seven, day_forty_eight
):
    """A forty-eighth unbroken run, Thursday early morning, under thirty hours
    after day forty-seven: 8,460 trades in 38.49 BTC, fewer trades than
    Wednesday's small hours and under two fifths of the volume."""
    ids = [i for s in day_forty_eight for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_eight for t in s["ts_ns"].to_list()]
    assert len(ids) == 8460
    assert len(ids) < sum(s.height for s in day_forty_seven)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_seven = max(t for s in day_forty_seven for t in s["ts_ns"].to_list())
    assert 29 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_seven < 30 * 3600 * 1_000_000_000
    volume = forty_seven = 0.0
    for s in day_forty_eight:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_seven:
        for size in s["size"].to_list():
            forty_seven += size
    assert 38.48 < volume < 38.49
    assert volume < 0.4 * forty_seven


def test_a_forty_fourth_book_flips_only_at_five_seconds():
    """The forty-fourth book leans to the bid (+0.133) and flips only at 5 s,
    where two of four starts and three of ten lose it; one of ten
    also loses 10 s."""
    book = read_book(REAL / "btc_usd_d48_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 403
    assert 0.13 < sweep["full"]["avg_queue_imbalance"] < 0.14
    assert sweep["sign_flips"] == 1
    assert [r["queue_sign_kept"] for r in sweep["rows"]] == [True, True, True, True, False, True]
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in four["spacings"]] == [4, 4, 4, 4, 2, 4]
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 10, 10, 10, 7, 9]
    for phase in (four, ten):
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, True, True, False, True]

    forty_four = book_grid_across(_full_rate_books(FORTY_FOUR), "BTC-USD", GRID)
    assert forty_four["held_spacings"] == 1
    assert forty_four["held_without"] == [1, 1, 2, *[1] * 41]


def test_the_shallowest_overlap_is_a_tie_at_four_starts_and_half_a_second_at_ten():
    """`shallowest_overlap_spacing` names the overlap nearest to separating. At
    four starts that is a tie: 1 s and 2 s share the same margin (-0.072, the
    same clearest lost and faintest kept sides), and the first, 1 s, is named.
    At ten starts it is the 0.5 s overlap the forty-third book opened (-0.044),
    under a seventh as deep as 10 s, the deepest. The forty-fourth book moves no
    margin and so neither name; at four starts it joins every overlap."""
    books = _full_rate_books(FORTY_FOUR)
    ten_before = book_grid_phase_across(books[:43], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:43], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["shallowest_overlap_spacing"] == old["shallowest_overlap_spacing"]
        assert new["shallowest_overlap_spacing"] in new["overlapped_spacings"]
        assert new["narrowest_margin_spacing"] == 10.0

    # Four starts: a tie between 1 s and 2 s, the first named.
    assert after["shallowest_overlap_spacing"] == 1.0
    one = after["spacings"][2]["side_margin"]
    assert after["spacings"][3]["side_margin"] == one
    assert -0.073 < one < -0.072
    assert len(before["overlap_throughout"]) == 8
    assert len(after["overlap_throughout"]) == 9
    assert 43 in after["overlap_throughout"]
    assert after["overlap_count"][43] == 4

    # Ten starts: the shallow 0.5 s overlap, far from the deepest.
    assert ten["shallowest_overlap_spacing"] == 0.5
    half = ten["spacings"][1]["side_margin"]
    deepest = ten["spacings"][5]["side_margin"]
    assert -0.045 < half < -0.044
    assert 7 * half > deepest
    assert ten["held_spacings"] == 0
    assert ten["overlap_count"][43] == 2
    assert len(ten_before["most_overlapped"]) == 19
    assert len(ten["most_overlapped"]) == 20


@pytest.fixture(scope="module")
def day_forty_nine():
    return [read_ticks(REAL / f"btc_usd_d49_{i}.ndjson") for i in range(1, 7)]


FORTY_FIVE = [*FORTY_FOUR, "d49"]


def test_day_forty_nine_is_friday_afternoon_busier_than_forty_eight(
    day_forty_eight, day_forty_nine
):
    """A forty-ninth unbroken run, Friday afternoon, over thirty-three hours after
    day forty-eight: 23,775 trades in 290.62 BTC, nearly three times the trades
    of Thursday's early morning and over seven times the volume."""
    ids = [i for s in day_forty_nine for i in s["trade_id"].to_list()]
    ts = [t for s in day_forty_nine for t in s["ts_ns"].to_list()]
    assert len(ids) == 23775
    assert len(ids) > 2 * sum(s.height for s in day_forty_eight)
    assert ids == list(range(ids[0], ids[0] + len(ids)))
    assert ts == sorted(ts)
    last_day_forty_eight = max(t for s in day_forty_eight for t in s["ts_ns"].to_list())
    assert 33 * 3600 * 1_000_000_000 < ts[0] - last_day_forty_eight < 34 * 3600 * 1_000_000_000
    volume = forty_eight = 0.0
    for s in day_forty_nine:
        for size in s["size"].to_list():
            volume += size
    for s in day_forty_eight:
        for size in s["size"].to_list():
            forty_eight += size
    assert 290.61 < volume < 290.62
    assert volume > 7 * forty_eight


def test_a_forty_fifth_book_flips_only_at_five_seconds():
    """The forty-fifth book leans to the bid (+0.336) and flips only at 5 s,
    where two of four starts and three of ten lose it; two of four and two of
    ten also lose 10 s."""
    book = read_book(REAL / "btc_usd_d49_book_full.ndjson")
    sweep = book_grid_sweep(book, "BTC-USD", GRID)
    assert sweep["full"]["snapshots"] == 487
    assert 0.33 < sweep["full"]["avg_queue_imbalance"] < 0.34
    assert sweep["sign_flips"] == 1
    assert [r["queue_sign_kept"] for r in sweep["rows"]] == [True, True, True, True, False, True]
    four = book_grid_phase(book, "BTC-USD", GRID, 4)
    assert [s["sign_kept_phases"] for s in four["spacings"]] == [4, 4, 4, 4, 2, 2]
    ten = book_grid_phase(book, "BTC-USD", GRID, 10)
    assert [s["sign_kept_phases"] for s in ten["spacings"]] == [10, 10, 10, 10, 7, 8]
    for phase in (four, ten):
        first = [s["first_phase_kept"] for s in phase["spacings"]]
        assert first == [True, True, True, True, False, True]

    forty_five = book_grid_across(_full_rate_books(FORTY_FIVE), "BTC-USD", GRID)
    assert forty_five["held_spacings"] == 1
    assert forty_five["held_without"] == [1, 1, 2, *[1] * 42]


def test_the_nearest_overlap_is_over_five_times_further_from_separating_than_the_separation():
    """`shallowest_overlap_margin` says how far the overlap nearest to separating
    is from separating: -0.072 at four starts, -0.044 at ten. Both are over five
    times further below zero than the one separated spacing, 0.25 s, is above
    it (+0.0075), so no overlap is close to separating by that measure. The
    forty-fifth book moves no margin; it joins the 5 s and 10 s overlaps at
    both start counts."""
    books = _full_rate_books(FORTY_FIVE)
    ten_before = book_grid_phase_across(books[:44], "BTC-USD", GRID, 10)
    ten = book_grid_phase_across(books, "BTC-USD", GRID, 10)
    before = book_grid_phase_across(books[:44], "BTC-USD", GRID, 4)
    after = book_grid_phase_across(books, "BTC-USD", GRID, 4)
    for new, old in ((ten, ten_before), (after, before)):
        for a, b in zip(new["spacings"], old["spacings"], strict=True):
            assert a["side_margin"] == b["side_margin"]
        assert new["shallowest_overlap_margin"] == old["shallowest_overlap_margin"]
        shallowest = new["shallowest_overlap_margin"]
        margin = {s["every_s"]: s["side_margin"] for s in new["spacings"]}
        assert margin[new["shallowest_overlap_spacing"]] == shallowest
        assert new["separated_spacings"] == [0.25]
        separated = new["spacings"][0]["side_margin"]
        assert 0.0075 < separated < 0.0076
        assert -shallowest > 5 * separated
        joined = [s["every_s"] for s in new["spacings"] if 44 in s["overlap_books"]]
        assert joined == [5.0, 10.0]
        assert new["overlap_count"][44] == 2
    assert -0.073 < after["shallowest_overlap_margin"] < -0.072
    assert -0.045 < ten["shallowest_overlap_margin"] < -0.044
    assert len(after["overlap_throughout"]) == 9
    assert len(ten_before["most_overlapped"]) == 20
    assert len(ten["most_overlapped"]) == 21
