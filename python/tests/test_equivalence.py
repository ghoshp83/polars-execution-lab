"""The signature test: the Rust engine and the Python engine must produce
identical execution summaries on the same replay. This is what turns "one
engine, two languages" from a claim into a verified property.
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from xexeclab.cli import main
from xexeclab.engine import (
    book_grid_across,
    book_grid_phase,
    book_grid_phase_across,
    book_grid_sweep,
    calibrate_impact,
    calibrate_impact_robust,
    cap_sweep,
    counterfactual,
    depth_metrics,
    hl_sweep,
    holdout,
    impact_curve,
    optimal_schedule,
    pov_backtest,
    pov_forecast,
    pov_schedule,
    queue_metrics,
    quote_metrics,
    read_book,
    read_calibration,
    read_fills,
    read_impact,
    read_quotes,
    read_ticks,
    sensitivity,
    session_twap,
    session_vwap,
    share_sweep,
    shortfall,
    stability,
    stream_session,
    summary,
    sweep_cost,
    sweep_curve,
    walk_forward,
    window_sweep,
)

pytestmark = pytest.mark.equivalence

SAMPLE = "data/sample_ticks.ndjson"
# A later session of the same product, over the same three seconds of the clock
# but with a thin middle second: the session a plan built on SAMPLE has to meet.
NEXT_SAMPLE = "data/sample_ticks_next.ndjson"
# A third session whose shape sits between the first two: the one a forecast
# pooled from both has to meet.
THIRD_SAMPLE = "data/sample_ticks_third.ndjson"
# A fourth session whose volume collapses after the first second. Under a cap the
# forward carry can only push quantity into the two thin buckets, so the deferral
# leaves a remainder and the two plans leave *different* remainders -- the
# bundled capture the shortfall fields need to be visible outside the tests.
THIN_SAMPLE = "data/sample_ticks_thin.ndjson"
QUOTE_SAMPLE = "data/sample_quotes.ndjson"
BOOK_SAMPLE = "data/sample_book.ndjson"
IMPACT_SAMPLE = "data/sample_impact.ndjson"
CALIBRATION_SAMPLE = "data/sample_calibration.ndjson"
FILL_SAMPLE = "data/sample_fills.ndjson"
NOISY_CALIBRATION_SAMPLE = "data/sample_calibration_noisy.ndjson"
HUBER_DELTA = 3.0
SWEEP_SIZE = 2.0
CURVE_SIZES = [0.5, 1.0, 2.0, 3.0, 10.0]
SCHEDULE = dict(
    slices=6, total_size=3.0, per_slice_volume=2.0, coef_bps=25.0, perm_coef_bps=5.0, sigma_bps=8.0
)
SHORTFALL = dict(parent_qty=3.5, arrival_price=30000.0, coef_bps=25.0, perm_coef_bps=5.0)
COEF_GRID = [10.0, 15.0, 20.0, 25.0, 30.0]
# Deliberately smaller than the 13-row sample, so the fold really chunks.
STREAM_CHUNK_ROWS = 4
# 0.2 against the sample's 1.73 of traded volume: an eighth of the capture, well
# inside the cap, and small enough that the clock-uniform benchmark is feasible
# too -- so the comparison is between two tradeable plans, not against a fiction.
POV_PLAN = dict(parent_qty=0.2, cap=0.25, coef_bps=25.0, perm_coef_bps=5.0)
BUCKET_MS = 1000
# Parent shares for the recorded share sweep, either side of the 8.5% the
# sized window sweep is checked at.
SHARE_GRID = [0.05, 0.085, 0.15]
# The recorded book: 1,431 snapshots from the exchange, where the sample has
# five. The ladder runs past what ten levels hold, so the short-fill rule is
# compared on real depth too.
REAL_BOOK = "data/real/btc_usd_d3_1_book.ndjson"
REAL_CURVE_SIZES = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0]
DEEP_BOOK = "data/real/btc_usd_d4_book.ndjson"
DEEP_CURVE_SIZES = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0]
FULL_RATE_BOOK = "data/real/btc_usd_d5_book_full.ndjson"
FULL_RATE_BOOKS = (
    FULL_RATE_BOOK,
    "data/real/btc_usd_d6_book_full.ndjson",
    "data/real/btc_usd_d7_book_full.ndjson",
    "data/real/btc_usd_d8_book_full.ndjson",
    "data/real/btc_usd_d9_book_full.ndjson",
    "data/real/btc_usd_d10_book_full.ndjson",
    "data/real/btc_usd_d11_book_full.ndjson",
    "data/real/btc_usd_d12_book_full.ndjson",
    "data/real/btc_usd_d13_book_full.ndjson",
    "data/real/btc_usd_d14_book_full.ndjson",
    "data/real/btc_usd_d15_book_full.ndjson",
    "data/real/btc_usd_d16_book_full.ndjson",
    "data/real/btc_usd_d17_book_full.ndjson",
    "data/real/btc_usd_d18_book_full.ndjson",
    "data/real/btc_usd_d19_book_full.ndjson",
    "data/real/btc_usd_d20_book_full.ndjson",
    "data/real/btc_usd_d21_book_full.ndjson",
    "data/real/btc_usd_d22_book_full.ndjson",
    "data/real/btc_usd_d23_book_full.ndjson",
    "data/real/btc_usd_d24_book_full.ndjson",
    "data/real/btc_usd_d25_book_full.ndjson",
    "data/real/btc_usd_d26_book_full.ndjson",
    "data/real/btc_usd_d27_book_full.ndjson",
    "data/real/btc_usd_d28_book_full.ndjson",
    "data/real/btc_usd_d29_book_full.ndjson",
    "data/real/btc_usd_d30_book_full.ndjson",
    "data/real/btc_usd_d31_book_full.ndjson",
    "data/real/btc_usd_d32_book_full.ndjson",
    "data/real/btc_usd_d33_book_full.ndjson",
    "data/real/btc_usd_d34_book_full.ndjson",
    "data/real/btc_usd_d35_book_full.ndjson",
    "data/real/btc_usd_d36_book_full.ndjson",
    "data/real/btc_usd_d37_book_full.ndjson",
    "data/real/btc_usd_d38_book_full.ndjson",
    "data/real/btc_usd_d39_book_full.ndjson",
    "data/real/btc_usd_d40_book_full.ndjson",
    "data/real/btc_usd_d41_book_full.ndjson",
    "data/real/btc_usd_d42_book_full.ndjson",
    "data/real/btc_usd_d43_book_full.ndjson",
    "data/real/btc_usd_d44_book_full.ndjson",
    "data/real/btc_usd_d45_book_full.ndjson",
    "data/real/btc_usd_d46_book_full.ndjson",
    "data/real/btc_usd_d47_book_full.ndjson",
    "data/real/btc_usd_d48_book_full.ndjson",
    "data/real/btc_usd_d49_book_full.ndjson",
)
COEF_BPS = 12.5
PERM_COEF_BPS = 7.5


def _find_binary() -> str | None:
    env = os.environ.get("XEXEC_BIN")
    if env and Path(env).exists():
        return env
    for candidate in ("target/release/xexec", "target/debug/xexec"):
        if Path(candidate).exists():
            return candidate
    return shutil.which("xexec")


def _defaulted_by_the_cli_only(rust: dict, py: dict) -> None:
    """Strip the one key a binary run without ``--half-life`` and the engine must
    disagree on, after checking that they do.

    ``half_life_defaulted`` records whether a *caller* chose the half-life, which
    only the CLI can know; the engine is always handed one and always says
    ``False``. Asserting both values before dropping the key keeps the arithmetic
    comparison exact without letting the flag go untested.
    """
    assert rust.pop("half_life_defaulted") is True
    assert py.pop("half_life_defaulted") is False


def test_rust_and_python_summaries_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    proc = subprocess.run(
        [binary, "summary", "--input", SAMPLE, "--bucket-ms", str(BUCKET_MS)],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_ticks(SAMPLE)
    py = summary(df, df["product"][0], BUCKET_MS * 1_000_000)

    assert rust["ticks"] == py["ticks"]
    assert rust["vwap"] == py["vwap"]
    assert rust["twap"] == py["twap"]
    assert rust["buy_volume"] == py["buy_volume"]
    assert rust["sell_volume"] == py["sell_volume"]
    assert rust["imbalance"] == py["imbalance"]
    assert rust["bars"] == py["bars"]


def test_rust_and_python_quote_metrics_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    proc = subprocess.run(
        [binary, "book", "--input", QUOTE_SAMPLE],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_quotes(QUOTE_SAMPLE)
    py = quote_metrics(df, df["product"][0])

    assert rust["quotes"] == py["quotes"]
    assert rust["avg_spread"] == py["avg_spread"]
    assert rust["avg_mid"] == py["avg_mid"]
    assert rust["avg_microprice"] == py["avg_microprice"]
    assert rust["avg_book_imbalance"] == py["avg_book_imbalance"]


def test_rust_and_python_depth_metrics_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    proc = subprocess.run(
        [binary, "depth", "--input", BOOK_SAMPLE],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_book(BOOK_SAMPLE)
    py = depth_metrics(df, df["product"][0])

    assert rust["snapshots"] == py["snapshots"]
    assert rust["avg_bid_depth"] == py["avg_bid_depth"]
    assert rust["avg_ask_depth"] == py["avg_ask_depth"]
    assert rust["avg_depth_imbalance"] == py["avg_depth_imbalance"]
    assert rust["avg_spread"] == py["avg_spread"]


def test_rust_and_python_queue_metrics_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    proc = subprocess.run(
        [binary, "queue", "--input", BOOK_SAMPLE],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_book(BOOK_SAMPLE)
    py = queue_metrics(df, df["product"][0])

    assert rust["snapshots"] == py["snapshots"]
    assert rust["avg_bid_queue"] == py["avg_bid_queue"]
    assert rust["avg_ask_queue"] == py["avg_ask_queue"]
    assert rust["avg_queue_imbalance"] == py["avg_queue_imbalance"]


def test_rust_and_python_sweep_costs_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The sweep is the first metric that depends on a *within-snapshot* order:
    # a cumulative sum walking the levels the taker meets, so a divergence in
    # sort order or in the running total would change the allocation and the
    # realised price. Run a size that eats past the touch in every snapshot,
    # so the walk is actually exercised rather than stopping at level 0.
    proc = subprocess.run(
        [binary, "sweep", "--input", BOOK_SAMPLE, "--side", "buy", "--size", str(SWEEP_SIZE)],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_book(BOOK_SAMPLE)
    py = sweep_cost(df, df["product"][0], "buy", SWEEP_SIZE)

    assert rust["snapshots"] == py["snapshots"]
    assert rust["filled_snapshots"] == py["filled_snapshots"]
    assert rust["avg_sweep_vwap"] == py["avg_sweep_vwap"]
    assert rust["avg_slippage_bps"] == py["avg_slippage_bps"]
    assert rust["avg_levels_consumed"] == py["avg_levels_consumed"]
    assert rust["avg_fill_ratio"] == py["avg_fill_ratio"]

    # And the sell side too: it sorts the book the other way, so agreeing on a
    # buy alone would leave half the walk unverified.
    sell = json.loads(
        subprocess.run(
            [binary, "sweep", "--input", BOOK_SAMPLE, "--side", "sell", "--size", str(SWEEP_SIZE)],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    )
    py_sell = sweep_cost(df, df["product"][0], "sell", SWEEP_SIZE)
    assert sell["avg_sweep_vwap"] == py_sell["avg_sweep_vwap"]
    assert sell["avg_slippage_bps"] == py_sell["avg_slippage_bps"]


def test_rust_and_python_sweep_curves_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The deepest test of the shared engine so far: a ladder of sweeps (each a
    # full book walk), a participation denominator from a separate aggregation,
    # a filter that drops the short fills, and a least-squares solve on top. A
    # divergence anywhere in that chain -- one differently-ordered sum, one
    # point admitted to or dropped from the fit -- moves the coefficient. The
    # ladder deliberately includes sizes the fixture book cannot fill, so the
    # exclusion rule itself is compared, not just the arithmetic.
    proc = subprocess.run(
        [
            binary,
            "curve",
            "--input",
            BOOK_SAMPLE,
            "--side",
            "buy",
            "--sizes",
            ",".join(str(q) for q in CURVE_SIZES),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_book(BOOK_SAMPLE)
    py = sweep_curve(df, df["product"][0], "buy", CURVE_SIZES)

    assert rust["snapshots"] == py["snapshots"]
    assert rust["avg_depth"] == py["avg_depth"]
    assert rust["points"] == py["points"]
    assert rust["fitted_points"] == py["fitted_points"]
    assert rust["coef_bps"] == py["coef_bps"]
    assert rust["rmse_bps"] == py["rmse_bps"]
    assert rust["r_squared"] == py["r_squared"]
    assert rust["curve"] == py["curve"]

    # Some point in the ladder must have been excluded, or the exclusion rule
    # agreed only vacuously.
    assert rust["fitted_points"] < rust["points"]


def test_rust_and_python_schedules_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The first equivalence test over a *decision*, not a measurement. Both
    # engines price 41 candidate trajectories and pick one; agreeing means they
    # agree on every candidate's cost to 8dp and on the tie-break, because a
    # single candidate mispriced in the last place would hand back a different
    # urgency and a wholly different schedule.
    proc = subprocess.run(
        [
            binary,
            "schedule",
            "--slices",
            str(SCHEDULE["slices"]),
            "--total-size",
            str(SCHEDULE["total_size"]),
            "--slice-volume",
            str(SCHEDULE["per_slice_volume"]),
            "--coef-bps",
            str(SCHEDULE["coef_bps"]),
            "--perm-coef-bps",
            str(SCHEDULE["perm_coef_bps"]),
            "--sigma-bps",
            str(SCHEDULE["sigma_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = optimal_schedule("BTC-USD", **SCHEDULE)

    assert rust["urgency"] == py["urgency"]
    assert rust["impact_bps"] == py["impact_bps"]
    assert rust["risk_bps"] == py["risk_bps"]
    assert rust["total_bps"] == py["total_bps"]
    assert rust["twap_impact_bps"] == py["twap_impact_bps"]
    assert rust["twap_risk_bps"] == py["twap_risk_bps"]
    assert rust["twap_total_bps"] == py["twap_total_bps"]
    assert rust["saving_bps"] == py["saving_bps"]
    assert rust["schedule"] == py["schedule"]

    # The optimiser must have moved off the TWAP, or the two engines agreed
    # only on the trivial candidate and the search was never compared.
    assert rust["urgency"] > 0.0


def test_rust_and_python_shortfall_attributions_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The attribution is a difference of two numbers of similar size, so it is
    # the most fragile equivalence in the repo: a last-place disagreement in
    # either the realised or the modelled leg shows up whole in residual_bps.
    proc = subprocess.run(
        [
            binary,
            "shortfall",
            "--input",
            FILL_SAMPLE,
            "--parent-qty",
            str(SHORTFALL["parent_qty"]),
            "--arrival",
            str(SHORTFALL["arrival_price"]),
            "--coef-bps",
            str(SHORTFALL["coef_bps"]),
            "--perm-coef-bps",
            str(SHORTFALL["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = shortfall(read_fills(FILL_SAMPLE), "BTC-USD", **SHORTFALL)

    for field in (
        "side",
        "fills",
        "filled_qty",
        "unfilled_qty",
        "fill_rate",
        "avg_price",
        "final_price",
        "realised_bps",
        "modelled_bps",
        "residual_bps",
        "opportunity_bps",
        "total_bps",
    ):
        assert rust[field] == py[field], field
    assert rust["slices"] == py["slices"]

    # Both legs must be non-trivial, or the engines agreed only on zero.
    assert rust["modelled_bps"] != 0.0
    assert rust["opportunity_bps"] != 0.0


def test_rust_and_python_counterfactual_comparisons_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # Three strategies priced and then ranked against each other. A last-place
    # disagreement in any one of them can flip best_alternative outright, so
    # this test pins the ordering as well as the numbers.
    proc = subprocess.run(
        [
            binary,
            "counterfactual",
            "--input",
            FILL_SAMPLE,
            "--arrival",
            str(SHORTFALL["arrival_price"]),
            "--coef-bps",
            str(SHORTFALL["coef_bps"]),
            "--perm-coef-bps",
            str(SHORTFALL["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = counterfactual(
        read_fills(FILL_SAMPLE),
        "BTC-USD",
        SHORTFALL["arrival_price"],
        SHORTFALL["coef_bps"],
        SHORTFALL["perm_coef_bps"],
    )

    for field in ("side", "intervals", "filled_qty", "best_alternative", "edge_bps"):
        assert rust[field] == py[field], field
    assert rust["realised"] == py["realised"]
    assert rust["alternatives"] == py["alternatives"]

    # The benchmarks must actually differ from the realised schedule, or the
    # engines agreed only that everything cost the same.
    assert rust["edge_bps"] != 0.0
    assert rust["realised"]["impact_bps"] != 0.0


def test_rust_and_python_sensitivity_sweeps_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The whole grid is compared point by point, not just the summary: a
    # disagreement at a single coefficient can flip verdict_stable, change where
    # the sign flips, and invent or erase a breakeven the other engine never saw.
    proc = subprocess.run(
        [
            binary,
            "sensitivity",
            "--input",
            FILL_SAMPLE,
            "--arrival",
            str(SHORTFALL["arrival_price"]),
            "--coef-grid",
            ",".join(str(c) for c in COEF_GRID),
            "--perm-coef-bps",
            str(SHORTFALL["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = sensitivity(
        read_fills(FILL_SAMPLE),
        "BTC-USD",
        SHORTFALL["arrival_price"],
        COEF_GRID,
        SHORTFALL["perm_coef_bps"],
    )

    for field in (
        "side",
        "intervals",
        "edge_min_bps",
        "edge_max_bps",
        "sign_flips",
        "verdict_stable",
        "breakeven_coef_bps",
    ):
        assert rust[field] == py[field], field
    assert rust["points"] == py["points"]

    # The sweep must have moved something, or the engines agreed only that the
    # coefficient makes no difference.
    assert len(rust["points"]) == len(COEF_GRID)
    assert rust["edge_min_bps"] != rust["edge_max_bps"]


def test_rust_and_python_volume_following_plans_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The fifteenth equivalence test, and the first over a plan derived from the
    # replay rather than from parameters alone: `schedule` chooses a trajectory
    # from numbers the caller supplies, whereas this allocation is read out of
    # the capture's own volume profile. So the engines must agree on the
    # bucketing before they can agree on anything else.
    proc = subprocess.run(
        [
            binary,
            "pov-plan",
            "--input",
            SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_ticks(SAMPLE)
    py = pov_schedule(
        df,
        df["product"][0],
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    assert rust == py

    # The profile must have more than one bucket, or "follows the volume" is
    # vacuous -- a single bucket takes the whole parent whatever the rule.
    assert rust["buckets"] > 1

    # The two claims the module makes, checked against the Rust output rather
    # than only the Python one: constant participation, and exact VWAP tracking.
    assert {s["participation"] for s in rust["schedule"]} == {rust["participation"]}
    assert rust["pov_price"] == session_vwap(df)
    assert rust["pov_tracking_bps"] == 0.0

    # The benchmark is a real alternative here, not an infeasible strawman.
    assert rust["twap_feasible"]


def test_rust_and_python_out_of_sample_volume_plans_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The sixteenth equivalence test, and the first over two captures: the
    # engines must agree on both volume profiles, on how they line up, and on
    # the price of the difference between them.
    proc = subprocess.run(
        [
            binary,
            "pov-backtest",
            "--plan-input",
            SAMPLE,
            "--input",
            NEXT_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = pov_backtest(
        read_ticks(SAMPLE),
        read_ticks(NEXT_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    assert rust == py

    # The profiles genuinely differ, or the backtest is the in-sample plan again.
    assert rust["profile_distance"] > 0.0
    assert len({s["participation"] for s in rust["schedule"]}) > 1

    # The oracle is the cheapest allocation the cost model admits, so the price
    # of the forecast is never negative -- checked on the Rust output too.
    assert rust["forecast_cost_bps"] >= 0.0
    assert rust["impact_bps"] >= rust["oracle_impact_bps"]


def test_rust_and_python_pooled_volume_forecasts_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The seventeenth equivalence test, and the first over an estimate built
    # from several captures: the engines must agree on every session's profile,
    # on the order the shares are averaged in, and on two plans priced against
    # a third session -- a last-place disagreement in the mean moves both.
    proc = subprocess.run(
        [
            binary,
            "pov-forecast",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIRD_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = pov_forecast(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIRD_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    _defaulted_by_the_cli_only(rust, py)
    assert rust == py

    # The pooled plan must differ from the naive one, or the engines agreed
    # only on a single session copied twice.
    assert rust["sessions"] == 2
    assert rust["forecast"]["impact_bps"] != rust["naive"]["impact_bps"]
    assert rust["forecast"]["forecast_cost_bps"] >= 0.0
    assert rust["naive"]["forecast_cost_bps"] >= 0.0


def test_rust_and_python_recency_weighted_forecasts_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The eighteenth equivalence test. The weights are the one quantity in the
    # engine neither Polars nor a plain sum produces: each is a `pow` of 0.5
    # called in the host language, then divided by a total the two engines must
    # accumulate in the same order. A half-life of 1.5 sessions gives both
    # weights an infinite binary expansion, so any disagreement shows up.
    half_life = "1.5"
    proc = subprocess.run(
        [
            binary,
            "pov-forecast",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIRD_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
            "--half-life",
            half_life,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = pov_forecast(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIRD_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
        float(half_life),
    )

    assert rust == py

    # The decay must actually have tilted the pool, or the test is the flat
    # case again under a different name.
    assert rust["half_life"] == 1.5
    assert rust["weights"][0] < rust["weights"][1]
    assert rust["weights"] != [0.5, 0.5]
    assert rust["forecast"]["forecast_cost_bps"] >= 0.0


def test_rust_and_python_priced_shortfalls_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The nineteenth equivalence test, and the first over a field that can be
    # absent. `net_bps` is `Option<f64>` in Rust and `float | None` in Python,
    # and the two agree only if serde's `null` and `json.dumps(None)` line up as
    # well as the arithmetic does. Both are checked: the rate is supplied here,
    # and the test above ran the same captures without one.
    shortfall_bps = "40"
    proc = subprocess.run(
        [
            binary,
            "pov-forecast",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIRD_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
            "--shortfall-bps",
            shortfall_bps,
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = pov_forecast(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIRD_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
        0.0,
        float(shortfall_bps),
    )

    _defaulted_by_the_cli_only(rust, py)
    assert rust == py

    # The rate must have reached the report, or this is the null case again.
    assert rust["shortfall_bps"] == 40.0
    for execution in ("capped", "spread"):
        assert rust["capped_improvement"][execution]["net_bps"] is not None


def test_rust_and_python_thin_tail_shortfalls_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The twentieth equivalence test, and the first on a bundled capture that
    # actually leaves a remainder: every other session here has the volume to
    # absorb the parent, so `shortfall_qty` is zero and the netting fields are
    # exercised only by the unit tests. Here the deferral misses quantity and the
    # two plans miss different quantities, so `breakeven_bps` -- a division the
    # engines must round identically -- has something to divide.
    proc = subprocess.run(
        [
            binary,
            "pov-forecast",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = pov_forecast(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIN_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    _defaulted_by_the_cli_only(rust, py)
    assert rust == py

    # The capture must do the thing it was bundled for, or this is the
    # like-for-like case under a longer name.
    deferred = rust["capped_improvement"]["capped"]
    assert rust["forecast_capped"]["capped"]["unfilled_qty"] > 0.0
    assert rust["naive_capped"]["capped"]["unfilled_qty"] > 0.0
    assert deferred["shortfall_qty"] != 0.0
    assert not deferred["like_for_like"]
    # No rate was supplied, so nothing is netted -- but the threshold a rate
    # would have to clear is reported anyway.
    assert deferred["net_bps"] is None
    # The reshape still fills the whole parent, so its arm has no trade-off.
    assert rust["capped_improvement"]["spread"]["like_for_like"]
    assert rust["capped_improvement"]["spread"]["breakeven_bps"] is None


def test_rust_and_python_streamed_sessions_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # Both engines fold the same capture in the same chunks. The chunk count and
    # the residency bound are compared alongside the numbers: two engines that
    # agreed on the VWAP while one of them quietly read the whole file would not
    # be running the same algorithm, and this is the release that claims they do.
    proc = subprocess.run(
        [binary, "stream", "--input", SAMPLE, "--chunk-rows", str(STREAM_CHUNK_ROWS)],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = stream_session(SAMPLE, STREAM_CHUNK_ROWS)

    assert rust == py

    # The fold must have actually chunked: with one chunk this would only prove
    # the two engines agree on a single in-memory pass, which is the property
    # the other thirteen tests already cover.
    assert rust["chunks"] > 1
    assert rust["peak_rows_in_memory"] < rust["rows"]

    # ...and it must be the same session the in-memory pass reports.
    df = read_ticks(SAMPLE)
    assert rust["vwap"] == session_vwap(df)
    assert rust["twap"] == session_twap(df)


def test_rust_and_python_impact_curves_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # Exercise both terms of the Almgren-Chriss model: a non-zero permanent
    # coefficient means the permanent and total-cost fields are non-trivial, so
    # the two engines must agree on the linear term and the round-trip sum too.
    proc = subprocess.run(
        [
            binary,
            "impact",
            "--input",
            IMPACT_SAMPLE,
            "--coef-bps",
            str(COEF_BPS),
            "--perm-coef-bps",
            str(PERM_COEF_BPS),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_impact(IMPACT_SAMPLE)
    py = impact_curve(df, df["product"][0], COEF_BPS, PERM_COEF_BPS)

    assert rust["slices"] == py["slices"]
    assert rust["coef_bps"] == py["coef_bps"]
    assert rust["perm_coef_bps"] == py["perm_coef_bps"]
    assert rust["avg_impact_bps"] == py["avg_impact_bps"]
    assert rust["max_impact_bps"] == py["max_impact_bps"]
    assert rust["total_impact_bps"] == py["total_impact_bps"]
    assert rust["avg_perm_impact_bps"] == py["avg_perm_impact_bps"]
    assert rust["total_perm_impact_bps"] == py["total_perm_impact_bps"]
    assert rust["total_cost_bps"] == py["total_cost_bps"]


def test_rust_and_python_calibration_fits_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The fit is a Polars aggregation (sufficient statistics) plus a 2x2 solve.
    # Both engines must agree on the recovered coefficients *and* the fit-quality
    # diagnostics -- the scalar linear algebra has to be bit-identical too, not
    # just the sums.
    proc = subprocess.run(
        [binary, "calibrate", "--input", CALIBRATION_SAMPLE],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_calibration(CALIBRATION_SAMPLE)
    py = calibrate_impact(df, df["product"][0])

    assert rust["samples"] == py["samples"]
    assert rust["coef_bps"] == py["coef_bps"]
    assert rust["perm_coef_bps"] == py["perm_coef_bps"]
    assert rust["rmse_bps"] == py["rmse_bps"]
    assert rust["r_squared"] == py["r_squared"]


def test_rust_and_python_robust_calibration_fits_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The robust fit is iteratively reweighted least squares: several weighted
    # Polars aggregations, each feeding a 2x2 solve whose coefficients drive the
    # next round of Huber weights. Every sum, every scalar step, and every
    # reweight has to be bit-identical across the two engines for the recovered
    # coefficients to match -- a much tighter test of the shared engine than the
    # single-pass OLS fit. Run it on the noisy replay (one gross outlier) so the
    # weights actually move.
    proc = subprocess.run(
        [
            binary,
            "calibrate",
            "--input",
            NOISY_CALIBRATION_SAMPLE,
            "--huber-delta",
            str(HUBER_DELTA),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    df = read_calibration(NOISY_CALIBRATION_SAMPLE)
    py = calibrate_impact_robust(df, df["product"][0], huber_delta=HUBER_DELTA)

    assert rust["samples"] == py["samples"]
    assert rust["coef_bps"] == py["coef_bps"]
    assert rust["perm_coef_bps"] == py["perm_coef_bps"]
    assert rust["rmse_bps"] == py["rmse_bps"]
    assert rust["r_squared"] == py["r_squared"]

    # And the robust fit must actually differ from the plain OLS fit on the same
    # replay -- otherwise the flag did nothing and the identity above is vacuous.
    ols = subprocess.run(
        [binary, "calibrate", "--input", NOISY_CALIBRATION_SAMPLE],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(ols.stdout)["coef_bps"] != rust["coef_bps"]


def test_rust_and_python_cap_sweeps_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The twenty-first equivalence test. The sweep is the first report whose
    # shape depends on a *comparison across runs* rather than on one run's
    # arithmetic: `like_for_like_from_cap` is found by scanning the grid, and the
    # three counts are decided by which branch each point fell down. A rounding
    # difference too small to change any single number could still move a point
    # from one count to another, so the counts are worth pinning across the two
    # engines and not just the figures under them.
    grid = "0.05,0.1,0.15,0.2,0.25"
    proc = subprocess.run(
        [
            binary,
            "pov-sweep",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            grid,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = cap_sweep(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIN_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in grid.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    _defaulted_by_the_cli_only(rust, py)
    assert rust == py
    # And the sweep is actually exercising the branches it reports, rather than
    # agreeing trivially on a grid where nothing binds.
    assert len(rust["points"]) == 5
    assert rust["like_for_like_points"] + rust["dominated_points"] + rust["traded_off_points"] == 5
    assert any(not p["like_for_like"] for p in rust["points"])


def test_rust_and_python_half_life_sweeps_are_identical():
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    # The twenty-second, and the first whose report contains a value computed
    # *off* the grid: `flat_improvement_bps` is a separate run at `half_life = 0`
    # folded into the same report. A divergence there would not show up in any of
    # the points, so agreeing on the points alone would not be enough.
    grid = "0.25,0.5,1,2,4"
    proc = subprocess.run(
        [
            binary,
            "pov-hl-sweep",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap",
            str(POV_PLAN["cap"]),
            "--half-life-grid",
            grid,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = hl_sweep(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIN_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        [float(v) for v in grid.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    assert rust == py
    # And this is the settings the README quotes, so the engines must agree on
    # the finding as well as on the arithmetic: the sign of the gain is not
    # stable across the grid, and the flat pool is the figure v0.30.0 published.
    assert len(rust["points"]) == 5
    assert rust["sign_stable"] is False
    assert rust["flat_improvement_bps"] == 0.40579986


def test_the_bundled_capture_reaches_a_dominated_cap():
    """The gap v0.31.0 left open, closed and pinned.

    v0.31.0 could report `dominated_points` but no *bundled* invocation reached
    it -- the branch existed only inside the unit fixtures, which is exactly the
    "true in the tests, invisible in the repo" gap v0.30.0 closed for the
    shortfall. It turned out not to need a new capture at all, only a smaller
    parent: halve the order the README already quotes and three of the five caps
    stop having a rate to price. Both engines must agree on that, or the claim
    holds in one language only.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    grid = "0.05,0.1,0.15,0.2,0.25"
    proc = subprocess.run(
        [
            binary,
            "pov-sweep",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            "0.1",
            "--cap-grid",
            grid,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    py = cap_sweep(
        [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)],
        read_ticks(THIN_SAMPLE),
        BUCKET_MS * 1_000_000,
        0.1,
        [float(v) for v in grid.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    _defaulted_by_the_cli_only(rust, py)
    assert rust == py
    assert rust["dominated_points"] == 3
    assert rust["traded_off_points"] == 2


def test_both_clis_flag_a_half_life_nobody_chose():
    """The twenty-fourth, and the first to run the *Python CLI* against the Rust
    one rather than the Python engine.

    ``half_life_defaulted`` is decided by the CLI -- only it can see whether
    ``--half-life`` was typed -- so comparing the binary against the engine
    cannot cover it: the engine always says ``False``. Both front ends must
    raise the flag when the half-life is omitted, both must clear it when the
    same value is passed explicitly, and nothing else in the report may move.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    args = [
        "pov-forecast",
        "--history",
        f"{SAMPLE},{NEXT_SAMPLE}",
        "--input",
        THIN_SAMPLE,
        "--bucket-ms",
        str(BUCKET_MS),
        "--parent-qty",
        str(POV_PLAN["parent_qty"]),
        "--cap",
        str(POV_PLAN["cap"]),
        "--coef-bps",
        str(POV_PLAN["coef_bps"]),
        "--perm-coef-bps",
        str(POV_PLAN["perm_coef_bps"]),
    ]
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}

    def both(extra: list[str]) -> tuple[dict, dict]:
        rust = subprocess.run([binary, *args, *extra], capture_output=True, text=True, check=True)
        py = subprocess.run(
            [sys.executable, "-m", "xexeclab.cli", *args, *extra],
            capture_output=True,
            text=True,
            check=True,
            env=env,
        )
        return json.loads(rust.stdout), json.loads(py.stdout)

    rust_omitted, py_omitted = both([])
    rust_given, py_given = both(["--half-life", "0"])

    assert rust_omitted == py_omitted
    assert rust_given == py_given
    assert rust_omitted["half_life_defaulted"] is True
    assert rust_given["half_life_defaulted"] is False
    # The flag is the only difference: the same half-life was used either way.
    rust_omitted.pop("half_life_defaulted")
    rust_given.pop("half_life_defaulted")
    assert rust_omitted == rust_given


def test_rust_and_python_stability_grids_are_identical():
    """The twenty-fifth: the cap ladder swept across the half-life.

    Run on the settings the README quotes, it is also the finding: three of the
    five caps keep their sign at every half-life, one is inert, and the one that
    flips is 0.25 -- the cap the headline ``improvement_bps`` was quoted at. Its
    row must be the half-life sweep the twenty-second test already pins, point
    for point.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    caps = "0.05,0.1,0.15,0.2,0.25"
    hls = "0.25,0.5,1,2,4"
    proc = subprocess.run(
        [
            binary,
            "pov-stability",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            caps,
            "--half-life-grid",
            hls,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    history = [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE)]
    py = stability(
        history,
        read_ticks(THIN_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in caps.split(",")],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )

    assert rust == py
    # The tightest cap binds both plans alike: it is inert, not a fourth stable
    # cap, so only three caps actually vouch for pooling.
    assert rust["inert_caps"] == 1
    assert [r["cap"] for r in rust["rows"] if r["inert"]] == [0.05]
    assert rust["stable_caps"] == 3
    assert rust["unstable_caps"] == 1
    assert [r["cap"] for r in rust["rows"] if not r["sign_stable"]] == [POV_PLAN["cap"]]
    single = hl_sweep(
        history,
        read_ticks(THIN_SAMPLE),
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        POV_PLAN["cap"],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    assert rust["rows"][-1]["improvement_bps"] == [p["improvement_bps"] for p in single["points"]]


def test_rust_and_python_holdout_rotations_are_identical():
    """The twenty-sixth: the stability grid run once per held-out session.

    Run on the settings the README quotes, it is also the finding. Only three of
    the five caps read the same whichever capture is held out, and one of those
    is inert: the unstable 0.25 row and the gain at 0.1 both belong to the one
    fold the README happened to quote. The last fold must be the grid the
    twenty-fifth test pins.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    caps = "0.05,0.1,0.15,0.2,0.25"
    hls = "0.25,0.5,1,2,4"
    proc = subprocess.run(
        [
            binary,
            "pov-holdout",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            caps,
            "--half-life-grid",
            hls,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    sessions = [read_ticks(SAMPLE), read_ticks(NEXT_SAMPLE), read_ticks(THIN_SAMPLE)]
    args = (
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in caps.split(",")],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    py = holdout(sessions, *args)

    assert rust == py
    assert [f["verdicts"] for f in rust["folds"]] == [
        ["inert", "inert", "gain", "gain", "gain"],
        ["inert", "inert", "gain", "gain", "gain"],
        ["inert", "gain", "gain", "gain", "unstable"],
    ]
    assert rust["consensus"] == ["inert", "mixed", "gain", "gain", "mixed"]
    assert rust["agreeing_caps"] == 3
    assert rust["all_agree"] is False
    grid = stability(sessions[:2], sessions[2], *args)
    last = rust["folds"][-1]
    assert last["flat_improvement_bps"] == [r["flat_improvement_bps"] for r in grid["rows"]]
    assert (last["inert_caps"], last["stable_caps"], last["unstable_caps"]) == (1, 3, 1)

    # Rotate the fourth bundled capture in as well and the agreement is gone:
    # held out, the thin session reads pooling as a loss at every cap that
    # binds, so the only verdict all four folds share is the inert one.
    four = holdout(
        [
            read_ticks(SAMPLE),
            read_ticks(NEXT_SAMPLE),
            read_ticks(THIRD_SAMPLE),
            read_ticks(THIN_SAMPLE),
        ],
        *args,
    )
    assert four["folds"][-1]["verdicts"] == ["inert", "loss", "loss", "loss", "loss"]
    assert four["consensus"] == ["inert", "mixed", "mixed", "mixed", "mixed"]
    assert four["agreeing_caps"] == 1


def test_rust_and_python_walk_forwards_are_identical():
    """The twenty-seventh: the stability grid walked forward in time.

    The rotation the twenty-sixth test pins forecasts early sessions from later
    ones. Walked forward over the four bundled captures, each session read only
    from the ones before it, the two steps share one verdict and it is the inert
    one. And the third capture is where the future shows: the rotation called
    the 0.15 cap a gain for it with the later thin session in the history; from
    its own past that cap is unstable.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    caps = "0.05,0.1,0.15,0.2,0.25"
    hls = "0.25,0.5,1,2,4"
    proc = subprocess.run(
        [
            binary,
            "pov-walkforward",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE},{THIRD_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            caps,
            "--half-life-grid",
            hls,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    sessions = [
        read_ticks(SAMPLE),
        read_ticks(NEXT_SAMPLE),
        read_ticks(THIRD_SAMPLE),
        read_ticks(THIN_SAMPLE),
    ]
    args = (
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in caps.split(",")],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    py = walk_forward(sessions, *args)

    assert rust == py
    assert [f["input"] for f in rust["folds"]] == [2, 3]
    assert [f["verdicts"] for f in rust["folds"]] == [
        ["inert", "inert", "unstable", "gain", "gain"],
        ["inert", "loss", "loss", "loss", "loss"],
    ]
    assert rust["consensus"] == ["inert", "mixed", "mixed", "mixed", "mixed"]
    assert rust["agreeing_caps"] == 1
    assert rust["all_agree"] is False

    rotation = holdout(sessions, *args)
    assert rotation["folds"][2]["verdicts"] == ["inert", "inert", "gain", "gain", "gain"]
    assert rotation["folds"][3]["verdicts"] == rust["folds"][1]["verdicts"]

    # The bundled captures are a minute apart and in this order; given in any
    # other, both engines refuse instead of forecasting from the future.
    swapped = subprocess.run(
        [
            binary,
            "pov-walkforward",
            "--history",
            f"{NEXT_SAMPLE},{SAMPLE},{THIRD_SAMPLE}",
            "--input",
            THIN_SAMPLE,
        ],
        capture_output=True,
        text=True,
    )
    assert swapped.returncode != 0
    assert "time order" in swapped.stderr
    with pytest.raises(ValueError, match="time order"):
        walk_forward([sessions[1], sessions[0], sessions[2], sessions[3]], *args)


def test_rust_and_python_windowed_walk_forwards_are_identical():
    """The twenty-eighth: the walk held to a fixed window of history.

    The twenty-seventh test's steps are not like for like, because the second
    pools one more capture than the first. Held to the two captures before each
    input, the bundled walk gives every cap the verdict it had -- and a loss
    several times deeper on the thin capture, which the oldest capture had been
    diluting. The sign survived the window; the size did not.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    caps = "0.05,0.1,0.15,0.2,0.25"
    hls = "0.25,0.5,1,2,4"
    command = [
        binary,
        "pov-walkforward",
        "--history",
        f"{SAMPLE},{NEXT_SAMPLE},{THIRD_SAMPLE}",
        "--input",
        THIN_SAMPLE,
        "--bucket-ms",
        str(BUCKET_MS),
        "--parent-qty",
        str(POV_PLAN["parent_qty"]),
        "--cap-grid",
        caps,
        "--half-life-grid",
        hls,
        "--coef-bps",
        str(POV_PLAN["coef_bps"]),
        "--perm-coef-bps",
        str(POV_PLAN["perm_coef_bps"]),
    ]
    proc = subprocess.run([*command, "--window", "2"], capture_output=True, text=True, check=True)
    rust = json.loads(proc.stdout)

    sessions = [
        read_ticks(SAMPLE),
        read_ticks(NEXT_SAMPLE),
        read_ticks(THIRD_SAMPLE),
        read_ticks(THIN_SAMPLE),
    ]
    args = (
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in caps.split(",")],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    py = walk_forward(sessions, *args, window=2)
    growing = walk_forward(sessions, *args)

    assert rust == py
    assert rust["window"] == 2
    assert growing["window"] is None
    assert [(f["history_from"], f["input"]) for f in rust["folds"]] == [(0, 2), (1, 3)]
    assert [f["verdicts"] for f in rust["folds"]] == [f["verdicts"] for f in growing["folds"]]
    assert rust["consensus"] == growing["consensus"]
    assert rust["folds"][0] == growing["folds"][0]
    assert growing["folds"][1]["flat_improvement_bps"] == [
        0.0,
        -0.04796504,
        -0.03974886,
        -0.03126811,
        -0.02299611,
    ]
    assert rust["folds"][1]["flat_improvement_bps"] == [
        0.0,
        -0.39690508,
        -0.42989047,
        -0.34684097,
        -0.26496583,
    ]

    # Four captures leave room for a window of two and nothing wider, and a
    # window of one is a pool of one. Both engines refuse both.
    for window, message in (("3", "needs at least 5 sessions"), ("1", "at least 2 sessions")):
        refused = subprocess.run([*command, "--window", window], capture_output=True, text=True)
        assert refused.returncode != 0
        assert message in refused.stderr
        with pytest.raises(ValueError, match=message):
            walk_forward(sessions, *args, window=int(window))


def test_rust_and_python_window_sweeps_are_identical():
    """The twenty-ninth: the walk at every window the captures allow.

    The twenty-eighth test compared two walks by hand and found the verdicts
    equal and the thin capture's loss several times deeper. The sweep reports
    that comparison instead of leaving it to a reader with two outputs: every
    cap reads the same along both walks, only the inert one on a verdict, and
    the newest capture's figure moves by more than its growing-walk size.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    caps = "0.05,0.1,0.15,0.2,0.25"
    hls = "0.25,0.5,1,2,4"

    def command(history: str) -> list[str]:
        return [
            binary,
            "pov-window-sweep",
            "--history",
            history,
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            caps,
            "--half-life-grid",
            hls,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ]

    proc = subprocess.run(
        command(f"{SAMPLE},{NEXT_SAMPLE},{THIRD_SAMPLE}"),
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    sessions = [
        read_ticks(SAMPLE),
        read_ticks(NEXT_SAMPLE),
        read_ticks(THIRD_SAMPLE),
        read_ticks(THIN_SAMPLE),
    ]
    args = (
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in caps.split(",")],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    py = window_sweep(sessions, *args)

    assert rust == py
    assert [w["window"] for w in rust["walks"]] == [None, 2]
    for row in rust["walks"]:
        single = walk_forward(sessions, *args, window=row["window"])
        assert row["consensus"] == single["consensus"]
        assert row["last_flat_improvement_bps"] == single["folds"][-1]["flat_improvement_bps"]
        assert row["consensus"] == ["inert", "mixed", "mixed", "mixed", "mixed"]
        assert row["last_verdicts"] == ["inert", "loss", "loss", "loss", "loss"]
    assert rust["consensus_stable"] == [True] * 5
    assert rust["last_fold_stable"] == [True] * 5
    assert rust["settled_caps"] == 1
    assert rust["all_settled"] is False
    assert rust["last_fold_span_bps"] == [0.0, 0.34894004, 0.39014161, 0.31557286, 0.24196972]
    # The growing walk's loss at the 10% cap is 0.048 bps; the window moves it
    # by seven times that without moving the verdict.
    assert rust["last_fold_span_bps"][1] > 7 * abs(rust["walks"][0]["last_flat_improvement_bps"][1])

    # Three captures are one fold short of a walk, so there is nothing to sweep.
    refused = subprocess.run(command(f"{SAMPLE},{NEXT_SAMPLE}"), capture_output=True, text=True)
    assert refused.returncode != 0
    assert "at least 4 sessions" in refused.stderr
    with pytest.raises(ValueError, match="at least 4 sessions"):
        window_sweep([sessions[0], sessions[1], sessions[3]], *args)


def test_rust_and_python_sweeps_count_the_same_overlap():
    """The thirtieth: how much of the bundled sweep is one fold listed twice.

    The twenty-ninth test read `consensus_stable` and `last_fold_stable` as two
    findings. On four captures they are nearly one: both walks score the third
    capture from the same two sessions, so the only thing the window changed
    was the history under the thin capture. Both engines must say so, in the
    same numbers.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    caps = "0.05,0.1,0.15,0.2,0.25"
    hls = "0.25,0.5,1,2,4"
    proc = subprocess.run(
        [
            binary,
            "pov-window-sweep",
            "--history",
            f"{SAMPLE},{NEXT_SAMPLE},{THIRD_SAMPLE}",
            "--input",
            THIN_SAMPLE,
            "--bucket-ms",
            str(BUCKET_MS),
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            caps,
            "--half-life-grid",
            hls,
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)

    sessions = [
        read_ticks(SAMPLE),
        read_ticks(NEXT_SAMPLE),
        read_ticks(THIRD_SAMPLE),
        read_ticks(THIN_SAMPLE),
    ]
    args = (
        BUCKET_MS * 1_000_000,
        POV_PLAN["parent_qty"],
        [float(v) for v in caps.split(",")],
        [float(v) for v in hls.split(",")],
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    py = window_sweep(sessions, *args)

    assert rust == py
    assert (rust["folds_run"], rust["distinct_folds"], rust["compared_inputs"]) == (4, 3, 1)
    third, thin = rust["inputs"]
    assert (third["input"], third["walks"], third["histories"]) == (2, 2, 1)
    assert third["span_bps"] == [0.0] * 5
    assert (thin["input"], thin["walks"], thin["histories"]) == (3, 2, 2)
    assert thin["verdict_stable"] == rust["last_fold_stable"]
    assert thin["span_bps"] == rust["last_fold_span_bps"]
    # The shared fold is the same figures in both single walks, not close ones.
    growing = walk_forward(sessions, *args)["folds"][0]
    windowed = walk_forward(sessions, *args, window=2)["folds"][0]
    assert growing == windowed


def test_rust_and_python_sweeps_read_every_scored_session(tmp_path):
    """The thirty-first: the sweep's table of sessions, read to the end.

    The bundled captures cannot tell `every_input_stable` from
    `last_fold_stable`: with four of them only the newest was compared with
    anything, so the summary of the table is its last row, and both engines
    must report it as that. Six written sessions can tell them apart, so the
    two engines are also run over those, where the newest session holds at
    every cap and two caps split earlier.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    def both(paths, bucket_ms, parent_qty, caps, hls):
        proc = subprocess.run(
            [
                binary,
                "pov-window-sweep",
                "--history",
                ",".join(paths[:-1]),
                "--input",
                paths[-1],
                "--bucket-ms",
                str(bucket_ms),
                "--parent-qty",
                str(parent_qty),
                "--cap-grid",
                caps,
                "--half-life-grid",
                hls,
                "--coef-bps",
                str(POV_PLAN["coef_bps"]),
                "--perm-coef-bps",
                str(POV_PLAN["perm_coef_bps"]),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        py = window_sweep(
            [read_ticks(p) for p in paths],
            bucket_ms * 1_000_000,
            parent_qty,
            [float(v) for v in caps.split(",")],
            [float(v) for v in hls.split(",")],
            POV_PLAN["coef_bps"],
            POV_PLAN["perm_coef_bps"],
        )
        rust = json.loads(proc.stdout)
        assert rust == py
        return rust

    hls = "0.25,0.5,1,2,4"
    bundled = both(
        [SAMPLE, NEXT_SAMPLE, THIRD_SAMPLE, THIN_SAMPLE],
        BUCKET_MS,
        POV_PLAN["parent_qty"],
        "0.05,0.1,0.15,0.2,0.25",
        hls,
    )
    assert bundled["compared_inputs"] == 1
    assert bundled["every_input_stable"] == bundled["last_fold_stable"] == [True] * 5
    assert bundled["widest_span_bps"] == bundled["last_fold_span_bps"]
    assert bundled["widest_span_input"] == [3] * 5
    assert bundled["newest_only_caps"] == 0

    # Three one-second buckets a session, an hour apart, oldest first.
    shapes = [
        [1.0, 6.0, 3.0],
        [3.5, 3.5, 3.0],
        [1.0, 1.0, 0.02],
        [10.0, 1.0, 0.6],
        [1.0, 6.0, 3.0],
        [3.5, 3.5, 3.0],
    ]
    paths = []
    for hour, volumes in enumerate(shapes):
        path = tmp_path / f"session_{hour}.ndjson"
        with path.open("w") as out:
            for i, size in enumerate(volumes):
                ts_ns = (hour + 1) * 3_600_000_000_000 + i * 1_000_000_000
                tick = {
                    "ts_ns": ts_ns,
                    "product": "BTC-USD",
                    "price": 100.0 + i,
                    "size": size,
                    "side": "buy",
                    "trade_id": ts_ns,
                }
                out.write(json.dumps(tick) + "\n")
        paths.append(str(path))
    six = both(paths, 1000, 0.6, "0.01,0.3,0.5", hls)
    assert (six["folds_run"], six["distinct_folds"], six["compared_inputs"]) == (13, 10, 3)
    assert six["last_fold_stable"] == [True, True, True]
    assert six["every_input_stable"] == [True, False, False]
    assert six["newest_only_caps"] == 2
    assert six["last_fold_span_bps"] == [0.0, 0.2995315, 0.2995315]
    assert six["widest_span_bps"] == [0.0, 1.54614347, 4.32991899]
    assert six["widest_span_input"] == [5, 3, 4]


def test_rust_and_python_agree_on_recorded_trades():
    """The thirty-second, and the first over trades nobody wrote.

    Every capture the other thirty-one read was typed in: round prices, round
    sizes, a tick every 200 ms. The six sessions under `data/real` are 1,916
    consecutive BTC-USD trades off Coinbase's feed, with sizes down to 2e-8 and
    up to nine trades in one microsecond, so the sort, the bucket sums and the
    rounding all meet inputs a fixture does not produce.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    paths = [f"data/real/btc_usd_{i}.ndjson" for i in range(1, 7)]
    caps, hls = [0.05, 0.1, 0.15, 0.2, 0.25], [0.25, 0.5, 1.0, 2.0, 4.0]
    proc = subprocess.run(
        [
            binary,
            "pov-window-sweep",
            "--history",
            ",".join(paths[:-1]),
            "--input",
            paths[-1],
            "--bucket-ms",
            "10000",
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            ",".join(str(c) for c in caps),
            "--half-life-grid",
            ",".join(str(h) for h in hls),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)
    py = window_sweep(
        [read_ticks(p) for p in paths],
        10_000_000_000,
        POV_PLAN["parent_qty"],
        caps,
        hls,
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    assert rust == py
    assert rust["sessions"] == 6 and rust["buckets"] == 10
    assert rust["newest_only_caps"] == 1


def test_rust_and_python_agree_on_a_walk_across_two_days():
    """The thirty-third: twelve recorded sessions, six from each of two days
    thirty-one hours apart, walked with a six-session window so the first fold
    is scored on day two from day one alone. Day two trades six times the
    volume of day one, so the walk meets buckets far larger than the parent.
    """
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    paths = [f"data/real/btc_usd_{i}.ndjson" for i in range(1, 7)]
    paths += [f"data/real/btc_usd_d2_{i}.ndjson" for i in range(1, 7)]
    caps, hls = [0.05, 0.1, 0.15, 0.2, 0.25], [0.25, 0.5, 1.0, 2.0, 4.0]
    proc = subprocess.run(
        [
            binary,
            "pov-walkforward",
            "--history",
            ",".join(paths[:-1]),
            "--input",
            paths[-1],
            "--window",
            "6",
            "--bucket-ms",
            "10000",
            "--parent-qty",
            str(POV_PLAN["parent_qty"]),
            "--cap-grid",
            ",".join(str(c) for c in caps),
            "--half-life-grid",
            ",".join(str(h) for h in hls),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)
    py = walk_forward(
        [read_ticks(p) for p in paths],
        10_000_000_000,
        POV_PLAN["parent_qty"],
        caps,
        hls,
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
        window=6,
    )
    assert rust == py
    assert len(rust["folds"]) == 6
    assert rust["consensus"] == ["mixed"] * 5


def test_rust_and_python_agree_on_recorded_quotes():
    """The thirty-fourth: the top of Coinbase's book at every trade for 100
    seconds, against the 13 typed quotes `book` was checked on until now --
    sizes down to 1e-8 and a spread from one cent to eighteen dollars."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    path = "data/real/btc_usd_d2_1_quotes.ndjson"
    proc = subprocess.run(
        [binary, "book", "--input", path], capture_output=True, text=True, check=True
    )
    df = read_quotes(path)
    assert json.loads(proc.stdout) == quote_metrics(df, df["product"][0])
    assert df.height == 776


def test_rust_and_python_agree_on_a_sweep_sized_from_history():
    """The thirty-fifth: day one's six recorded sessions swept with each fold's
    parent sized as 8.5% of its history's mean session volume. The sizing adds
    a division and a running total, both of which must land on the same bit."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    paths = [f"data/real/btc_usd_{i}.ndjson" for i in range(1, 7)]
    caps, hls = [0.05, 0.1, 0.15, 0.2, 0.25], [0.25, 0.5, 1.0, 2.0, 4.0]
    proc = subprocess.run(
        [
            binary,
            "pov-window-sweep",
            "--history",
            ",".join(paths[:-1]),
            "--input",
            paths[-1],
            "--bucket-ms",
            "10000",
            "--parent-share",
            "0.085",
            "--cap-grid",
            ",".join(str(c) for c in caps),
            "--half-life-grid",
            ",".join(str(h) for h in hls),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)
    py = window_sweep(
        [read_ticks(p) for p in paths],
        10_000_000_000,
        None,
        caps,
        hls,
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
        parent_share=0.085,
    )
    assert rust == py
    assert rust["parent_qty"] is None and rust["parent_share"] == 0.085
    assert rust["settled_caps"] == 0


def test_rust_and_python_both_refuse_a_parent_given_two_ways(capsys):
    """The thirty-sixth: a size and a share on one line leave one unread, so
    both command lines refuse it rather than quietly pick one."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    paths = [f"data/real/btc_usd_{i}.ndjson" for i in range(1, 7)]
    line = [
        "pov-walkforward",
        "--history",
        ",".join(paths[:-1]),
        "--input",
        paths[-1],
        "--bucket-ms",
        "10000",
        "--parent-qty",
        "0.2",
        "--parent-share",
        "0.085",
    ]
    proc = subprocess.run([binary, *line], capture_output=True, text=True)
    assert proc.returncode != 0
    assert "--parent-qty and --parent-share are exclusive" in proc.stderr
    with pytest.raises(SystemExit) as exit_info:
        main(line)
    assert exit_info.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


def test_rust_and_python_agree_on_a_sweep_across_shares():
    """The thirty-seventh: day one's six recorded sessions swept at every
    share on a grid. Each row is a full window sweep at its own share, so a
    share that came out one bit apart would show as a different parent on
    every fold."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    paths = [f"data/real/btc_usd_{i}.ndjson" for i in range(1, 7)]
    shares = SHARE_GRID
    caps, hls = [0.05, 0.1, 0.15, 0.2, 0.25], [0.25, 0.5, 1.0, 2.0, 4.0]
    proc = subprocess.run(
        [
            binary,
            "pov-share-sweep",
            "--history",
            ",".join(paths[:-1]),
            "--input",
            paths[-1],
            "--bucket-ms",
            "10000",
            "--share-grid",
            ",".join(str(s) for s in shares),
            "--cap-grid",
            ",".join(str(c) for c in caps),
            "--half-life-grid",
            ",".join(str(h) for h in hls),
            "--coef-bps",
            str(POV_PLAN["coef_bps"]),
            "--perm-coef-bps",
            str(POV_PLAN["perm_coef_bps"]),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)
    py = share_sweep(
        [read_ticks(p) for p in paths],
        10_000_000_000,
        shares,
        caps,
        hls,
        POV_PLAN["coef_bps"],
        POV_PLAN["perm_coef_bps"],
    )
    assert rust == py
    assert [r["parent_share"] for r in rust["shares"]] == shares
    assert rust["settled_at"] == [0] * 5


def test_rust_and_python_both_refuse_a_parent_on_a_share_sweep(capsys):
    """The thirty-eighth: the share grid is the parent, so a size or a single
    share beside it would be left unread. Both command lines refuse it."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    paths = [f"data/real/btc_usd_{i}.ndjson" for i in range(1, 7)]
    for extra in (["--parent-qty", "0.2"], ["--parent-share", "0.085"]):
        line = [
            "pov-share-sweep",
            "--history",
            ",".join(paths[:-1]),
            "--input",
            paths[-1],
            "--bucket-ms",
            "10000",
            *extra,
        ]
        proc = subprocess.run([binary, *line], capture_output=True, text=True)
        assert proc.returncode != 0
        assert "--parent-qty and --parent-share are not taken" in proc.stderr
        with pytest.raises(SystemExit) as exit_info:
            main(line)
        assert exit_info.value.code == 2
        assert "unrecognized arguments" in capsys.readouterr().err


def test_rust_and_python_agree_on_the_recorded_book():
    """The thirty-ninth: every book metric on the recorded book. The sample book
    was written to be summed by hand; this one is 1,431 snapshots of uneven
    depth, long enough that a differently ordered running total would show."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    def rust(*line: str) -> dict:
        proc = subprocess.run(
            [binary, line[0], "--input", REAL_BOOK, *line[1:]],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)

    df = read_book(REAL_BOOK)
    assert rust("depth") == depth_metrics(df, "BTC-USD")
    assert rust("queue") == queue_metrics(df, "BTC-USD")
    for side in ("buy", "sell"):
        assert rust("sweep", "--side", side, "--size", "0.2") == sweep_cost(
            df, "BTC-USD", side, 0.2
        )
    sizes = ",".join(str(q) for q in REAL_CURVE_SIZES)
    curve = rust("curve", "--side", "buy", "--sizes", sizes)
    assert curve == sweep_curve(df, "BTC-USD", "buy", REAL_CURVE_SIZES)
    assert curve["fitted_points"] < curve["points"]


def test_rust_and_python_agree_on_the_deep_book():
    """The fortieth: the fifty-level book, where every size fills and a sweep
    walks two dozen levels deep, so the running totals are four times longer
    than on the ten-level book and every curve point is fitted."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    def rust(*line: str) -> dict:
        proc = subprocess.run(
            [binary, line[0], "--input", DEEP_BOOK, *line[1:]],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)

    df = read_book(DEEP_BOOK)
    assert rust("depth") == depth_metrics(df, "BTC-USD")
    assert rust("queue") == queue_metrics(df, "BTC-USD")
    for side in ("buy", "sell"):
        assert rust("sweep", "--side", side, "--size", "5.0") == sweep_cost(
            df, "BTC-USD", side, 5.0
        )
    sizes = ",".join(str(q) for q in DEEP_CURVE_SIZES)
    curve = rust("curve", "--side", "buy", "--sizes", sizes)
    assert curve == sweep_curve(df, "BTC-USD", "buy", DEEP_CURVE_SIZES)
    assert curve["fitted_points"] == curve["points"]


def test_rust_and_python_agree_on_the_full_rate_book():
    """The forty-first: the fifty-level book at the full update rate, 330
    snapshots in thirty seconds, where 5 BTC fills on the bid and not on the
    ask, so one curve point is left out of the fit and both sweeps' unfilled
    branches run on real data."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")

    def rust(*line: str) -> dict:
        proc = subprocess.run(
            [binary, line[0], "--input", FULL_RATE_BOOK, *line[1:]],
            capture_output=True,
            text=True,
            check=True,
        )
        return json.loads(proc.stdout)

    df = read_book(FULL_RATE_BOOK)
    assert rust("depth") == depth_metrics(df, "BTC-USD")
    assert rust("queue") == queue_metrics(df, "BTC-USD")
    for side in ("buy", "sell"):
        assert rust("sweep", "--side", side, "--size", "5.0") == sweep_cost(
            df, "BTC-USD", side, 5.0
        )
    sizes = ",".join(str(q) for q in DEEP_CURVE_SIZES)
    curve = rust("curve", "--side", "buy", "--sizes", sizes)
    assert curve == sweep_curve(df, "BTC-USD", "buy", DEEP_CURVE_SIZES)
    assert curve["fitted_points"] == curve["points"] - 1


def test_rust_and_python_agree_on_the_book_grid():
    """The forty-second: every full-rate book thinned from a quarter second to
    ten, every row of depth and queue, the spread ratio and the queue's side."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    grid = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]
    for path in FULL_RATE_BOOKS:
        proc = subprocess.run(
            [binary, "book-grid", "--input", path, "--every-grid", ",".join(str(s) for s in grid)],
            capture_output=True,
            text=True,
            check=True,
        )
        assert json.loads(proc.stdout) == book_grid_sweep(read_book(path), "BTC-USD", grid)


def test_rust_and_python_agree_on_the_book_grid_across_books():
    """The forty-third: one grid over every full-rate book, each spacing read
    over all of them -- the books, the per-spacing ranges and the held count."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    grid = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]
    proc = subprocess.run(
        [
            binary,
            "book-grid-across",
            "--input",
            ",".join(FULL_RATE_BOOKS),
            "--every-grid",
            ",".join(str(s) for s in grid),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    books = [read_book(p) for p in FULL_RATE_BOOKS]
    assert json.loads(proc.stdout) == book_grid_across(books, "BTC-USD", grid)


def test_rust_and_python_agree_on_every_book_left_out():
    """The forty-fourth: each full-rate book left out in turn. Both engines
    agree on every run, and each run's held count is the full run's
    ``held_without`` for the book it leaves out."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    grid = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]
    books = [read_book(p) for p in FULL_RATE_BOOKS]
    held_without = book_grid_across(books, "BTC-USD", grid)["held_without"]
    for out in range(len(FULL_RATE_BOOKS)):
        kept = [p for i, p in enumerate(FULL_RATE_BOOKS) if i != out]
        proc = subprocess.run(
            [
                binary,
                "book-grid-across",
                "--input",
                ",".join(kept),
                "--every-grid",
                ",".join(str(s) for s in grid),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        rust = json.loads(proc.stdout)
        assert rust == book_grid_across(
            [b for i, b in enumerate(books) if i != out], "BTC-USD", grid
        )
        assert rust["held_spacings"] == held_without[out]


def test_rust_names_the_books_that_explain_held_without():
    """The forty-fifth: Rust's ``sign_lost_by`` on every full-rate book matches
    Python's, and accounts for ``held_without`` -- leaving book i out holds a
    spacing exactly when nobody but i lost its queue side there."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    grid = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]
    proc = subprocess.run(
        [
            binary,
            "book-grid-across",
            "--input",
            ",".join(FULL_RATE_BOOKS),
            "--every-grid",
            ",".join(str(s) for s in grid),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    rust = json.loads(proc.stdout)
    books = [read_book(p) for p in FULL_RATE_BOOKS]
    python = book_grid_across(books, "BTC-USD", grid)
    lost = [s["sign_lost_by"] for s in rust["spacings"]]
    assert lost == [s["sign_lost_by"] for s in python["spacings"]]
    for out in range(len(FULL_RATE_BOOKS)):
        freed = sum(1 for names in lost if set(names) <= {out})
        assert rust["held_without"][out] == freed


def test_rust_and_python_agree_on_every_start_of_every_grid():
    """The forty-sixth: every full-rate book at four and ten starts per spacing,
    every range and count. A start of one spacing is another book entirely, so
    this reaches thinned books the earlier tests never built."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    grid = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]
    for path in FULL_RATE_BOOKS:
        book = read_book(path)
        for phases in (4, 10):
            proc = subprocess.run(
                [
                    binary,
                    "book-grid-phase",
                    "--input",
                    path,
                    "--every-grid",
                    ",".join(str(s) for s in grid),
                    "--phases",
                    str(phases),
                ],
                capture_output=True,
                text=True,
                check=True,
            )
            assert json.loads(proc.stdout) == book_grid_phase(book, "BTC-USD", grid, phases)


def test_both_engines_refuse_the_same_grids():
    """The forty-seventh: an infinite spacing once answered in Rust and raised
    ``OverflowError`` in Python; a repeated one was counted twice as held by both.
    Each is now a refusal on both sides, and so is a single start."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    path = FULL_RATE_BOOKS[0]
    book = read_book(path)
    for spacing, grid in (("inf", [float("inf")]), ("1,1", [1.0, 1.0])):
        proc = subprocess.run(
            [binary, "book-grid", "--input", path, "--every-grid", spacing],
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        with pytest.raises(ValueError):
            book_grid_sweep(book, "BTC-USD", grid)
    proc = subprocess.run(
        [binary, "book-grid-phase", "--input", path, "--phases", "1"],
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0
    with pytest.raises(ValueError):
        book_grid_phase(book, "BTC-USD", [1.0], 1)


def test_rust_and_python_agree_on_every_start_across_every_book():
    """The forty-eighth: every full-rate book at once, four and ten starts per
    spacing, whole-report equality; then both refuse one book and one start."""
    binary = _find_binary()
    if not binary:
        pytest.skip("xexec Rust binary not built; run `cargo build --release`")
    grid = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0]
    books = [read_book(p) for p in FULL_RATE_BOOKS]
    for phases in (4, 10):
        proc = subprocess.run(
            [
                binary,
                "book-grid-phase-across",
                "--input",
                ",".join(FULL_RATE_BOOKS),
                "--every-grid",
                ",".join(str(s) for s in grid),
                "--phases",
                str(phases),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        rust = json.loads(proc.stdout)
        assert rust == book_grid_phase_across(books, "BTC-USD", grid, phases)
        for s in rust["spacings"]:
            assert s["held_books"] + len(s["lost_by"]) + len(s["split_by"]) == len(books)
    for inputs, phases in ((FULL_RATE_BOOKS[:1], "4"), (FULL_RATE_BOOKS[:2], "1")):
        proc = subprocess.run(
            [binary, "book-grid-phase-across", "--input", ",".join(inputs), "--phases", phases],
            capture_output=True,
            text=True,
        )
        assert proc.returncode != 0
        with pytest.raises(ValueError):
            book_grid_phase_across(
                [read_book(p) for p in inputs], "BTC-USD", [1.0, 2.0, 5.0], int(phases)
            )
