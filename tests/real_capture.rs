//! The six sessions under `data/real` are one unbroken ten-minute run of
//! BTC-USD trades from Coinbase's public feed, cut into consecutive 100-second
//! slices. Every other capture in `data/` was written by hand to make a point;
//! these were not, so what the engine reports on them is a measurement.

use xexec::curve::sweep_curve;
use xexec::depth::{depth_metrics, queue_metrics};
use xexec::grid::{
    book_grid_across, book_grid_phase, book_grid_phase_across, book_grid_sweep, GridPhaseAcross,
};
use xexec::model::{BookLevel, Tick};
use xexec::replay::{read_book, read_ticks};
use xexec::sweep::sweep_cost;
use xexec::walkforward::{
    share_sweep, walk_forward, walk_forward_share, window_sweep, window_sweep_share,
    WindowSweepReport,
};

/// Ten seconds per bucket: the widest five-second gap in the run is empty, and
/// a bucket with no trade has no price to execute at.
const BUCKET: i64 = 10_000_000_000;
const BUCKETS: i64 = 10;
const CAPS: [f64; 5] = [0.05, 0.1, 0.15, 0.2, 0.25];
const HALF_LIVES: [f64; 5] = [0.25, 0.5, 1.0, 2.0, 4.0];

fn sessions() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

fn sweep() -> WindowSweepReport {
    window_sweep(&sessions(), BUCKET, 0.2, &CAPS, &HALF_LIVES, 25.0, 5.0).unwrap()
}

/// What makes the files a recording and not a fixture: the exchange numbers
/// its trades, and no number is missing from the first tick to the last. A
/// session that had been trimmed or reordered to improve a result would show
/// here.
#[test]
fn the_six_sessions_are_one_unbroken_run_of_trades() {
    let sessions = sessions();
    let ticks: Vec<&Tick> = sessions.iter().flatten().collect();
    assert_eq!(ticks.len(), 1916);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    // The exchange stamps whole microseconds; a tick that is not one was
    // rounded through a float on the way to disk.
    assert!(ticks.iter().all(|t| t.ts_ns % 1_000 == 0));

    let start = sessions[0][0].ts_ns / BUCKET;
    for (i, session) in sessions.iter().enumerate() {
        let first = start + i as i64 * BUCKETS;
        let mut seen: Vec<i64> = session.iter().map(|t| t.ts_ns / BUCKET).collect();
        seen.dedup();
        assert_eq!(seen, (first..first + BUCKETS).collect::<Vec<_>>());
    }
}

/// On the written captures the only cap every walk settles is the inert one,
/// where the plan and the benchmark are the same execution. Here a cap that
/// binds gains at every step of every walk -- the first settled cap that is a
/// result -- and the other four change sign from one session to the next.
#[test]
fn one_binding_cap_gains_at_every_real_step() {
    let sessions = sessions();
    let walk = walk_forward(&sessions, BUCKET, 0.2, &CAPS, &HALF_LIVES, 25.0, 5.0, None).unwrap();
    assert_eq!(walk.consensus, ["mixed", "mixed", "mixed", "mixed", "gain"]);
    for fold in &walk.folds {
        assert_eq!(fold.verdicts[4], "gain");
        assert!(fold.flat_improvement_bps[4] > 0.0);
    }
    // The two tightest caps are inert until the newest session and a loss on it.
    assert_eq!(walk.folds[2].verdicts[..2], ["inert", "inert"]);
    assert_eq!(walk.folds[3].verdicts[..2], ["loss", "loss"]);

    let sweep = sweep();
    assert_eq!(sweep.settled_caps, 1);
    assert!(!sweep.all_settled);
    assert!(sweep.walks.iter().all(|w| w.consensus[4] == "gain"));
}

/// v0.40.0 added `every_input_stable` and could only show it on sessions
/// written for the purpose. On recorded ones the newest session reads the same
/// at every window and at every cap, and an earlier session does not.
#[test]
fn the_newest_real_session_holds_where_an_earlier_one_split() {
    let sweep = sweep();
    assert_eq!(
        (sweep.folds_run, sweep.distinct_folds, sweep.compared_inputs),
        (13, 10, 3)
    );
    assert_eq!(sweep.last_fold_stable, [true; 5]);
    assert_eq!(sweep.every_input_stable, [true, true, true, false, true]);
    assert_eq!(sweep.newest_only_caps, 1);
    assert!(!sweep.inputs[1].verdict_stable[3]);
}

/// The widest disagreement between windows is on the newest session at four
/// caps and on the one before it at the fifth, so reading the last row alone
/// understates that cap by a fifth.
#[test]
fn the_widest_real_span_at_one_cap_is_on_an_earlier_session() {
    let sweep = sweep();
    assert_eq!(sweep.widest_span_input, [5, 5, 5, 4, 5]);
    assert_eq!(
        sweep.last_fold_span_bps,
        [0.21014988, 0.39667092, 0.41470266, 0.42218023, 0.76405639]
    );
    assert_eq!(
        sweep.widest_span_bps,
        [0.21014988, 0.39667092, 0.41470266, 0.51403291, 0.76405639]
    );
}

/// Day two: the same feed, collector and cut, thirty-one hours later.
fn day_two() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d2_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// Six more whole sessions, contiguous among themselves, a day and more after
/// the first six; the gap between the two runs is the point of having them.
#[test]
fn day_two_is_its_own_unbroken_run_a_day_and_more_later() {
    let day_one = sessions();
    let day_two = day_two();
    let ticks: Vec<&Tick> = day_two.iter().flatten().collect();
    assert_eq!(ticks.len(), 5248);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_one = day_one.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_one > 24 * 3600 * 1_000_000_000);
    // Over six times the volume of day one: 89 BTC against 14.
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 85.0 && volume < 95.0);
}

/// Day one's one settled cap was the first result here that was not inert. A
/// second day is the first chance to see whether it repeats, and it does not:
/// the 25% cap is unstable on two of day two's four folds and no cap settles.
/// Every session reads the same at every window, so the disagreement is
/// between days, not between windows.
#[test]
fn the_cap_day_one_settled_does_not_settle_on_day_two() {
    let day_two = day_two();
    let walk = walk_forward(&day_two, BUCKET, 0.2, &CAPS, &HALF_LIVES, 25.0, 5.0, None).unwrap();
    let at_25: Vec<&str> = walk.folds.iter().map(|f| f.verdicts[4].as_str()).collect();
    assert_eq!(at_25, ["unstable", "gain", "gain", "unstable"]);
    // 0.2 BTC is under 2.5% of every day-two session, so on the later folds no
    // cap binds and all five caps are one plan.
    for fold in &walk.folds[2..] {
        assert!(fold
            .flat_improvement_bps
            .iter()
            .all(|b| *b == fold.flat_improvement_bps[0]));
    }

    let sweep = window_sweep(&day_two, BUCKET, 0.2, &CAPS, &HALF_LIVES, 25.0, 5.0).unwrap();
    assert_eq!(sweep.settled_caps, 0);
    assert_eq!(sweep.every_input_stable, [true; 5]);
    assert_eq!(sweep.newest_only_caps, 0);
}

/// Walked as one history the 25% cap gains on nine folds out of ten and the
/// newest session is unstable at every cap; scored from exactly six sessions,
/// so that day two's first fold sees only day one, it gains on five of six.
#[test]
fn across_two_days_no_cap_settles() {
    let mut both = sessions();
    both.extend(day_two());
    let walk = walk_forward(&both, BUCKET, 0.2, &CAPS, &HALF_LIVES, 25.0, 5.0, None).unwrap();
    assert_eq!(walk.consensus, ["mixed"; 5]);
    let at_25: Vec<&str> = walk.folds.iter().map(|f| f.verdicts[4].as_str()).collect();
    assert_eq!(at_25[..9], ["gain"; 9]);
    assert_eq!(walk.folds[9].verdicts, ["unstable"; 5]);

    let window = walk_forward(&both, BUCKET, 0.2, &CAPS, &HALF_LIVES, 25.0, 5.0, Some(6)).unwrap();
    let at_25: Vec<&str> = window
        .folds
        .iter()
        .map(|f| f.verdicts[4].as_str())
        .collect();
    assert_eq!(at_25, ["gain", "gain", "gain", "gain", "gain", "unstable"]);
    assert_eq!(window.consensus, ["mixed"; 5]);
}

/// Day one's one settled cap was the fixed parent's doing. Its sessions traded
/// from 0.83 to 5.73 BTC, so 0.2 BTC was 3.5% of one and 24% of another. A
/// share of 0.085 is the same 0.2 against day one's mean session, taken from
/// each fold's history alone, and with it nothing settles.
#[test]
fn sized_to_its_own_history_day_one_settles_no_cap() {
    let day_one = sessions();
    assert_eq!(sweep().settled_caps, 1);
    let sized = window_sweep_share(&day_one, BUCKET, 0.085, &CAPS, &HALF_LIVES, 25.0, 5.0).unwrap();
    assert_eq!(sized.settled_caps, 0);
    assert_eq!(sized.walks[0].consensus, ["mixed"; 5]);
    let grown =
        walk_forward_share(&day_one, BUCKET, 0.085, &CAPS, &HALF_LIVES, 25.0, 5.0, None).unwrap();
    let parents: Vec<f64> = grown.folds.iter().map(|f| f.parent_qty).collect();
    assert_eq!(parents, [0.35185609, 0.25819891, 0.21457672, 0.19137286]);
    let at_25: Vec<&str> = grown.folds.iter().map(|f| f.verdicts[4].as_str()).collect();
    assert_eq!(at_25, ["inert", "unstable", "gain", "gain"]);
}

/// Sizing by share moved the question from the size to the share, and the
/// share is a number nobody fits either. Swept from 5% to 60% of each fold's
/// history, day one settles no cap at any share, and the newest session's
/// verdict changes with the share at every cap: at 25% it gains at the two
/// smallest shares and loses at the two largest.
#[test]
fn across_shares_day_one_settles_nothing_and_the_newest_session_flips() {
    let report = share_sweep(
        &sessions(),
        BUCKET,
        &[0.05, 0.085, 0.15, 0.3, 0.6],
        &CAPS,
        &HALF_LIVES,
        25.0,
        5.0,
    )
    .unwrap();
    assert_eq!(report.settled_at, [0; 5]);
    assert_eq!(report.held_caps, 0);
    assert_eq!(report.last_share_stable, [false; 5]);
    let at_25: Vec<&str> = report
        .shares
        .iter()
        .map(|r| r.last_verdicts[4].as_str())
        .collect();
    assert_eq!(at_25, ["gain", "gain", "unstable", "loss", "loss"]);
}

/// Day three: the same feed, collector and cut, on a Saturday morning.
fn day_three() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d3_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A third unbroken run, two and a half days after the second, and the
/// quietest of the three: under 3 BTC against 14 and 89, with a last session
/// that traded less than a tenth of one.
#[test]
fn day_three_is_its_own_unbroken_run_and_the_quietest() {
    let day_two = day_two();
    let day_three = day_three();
    let ticks: Vec<&Tick> = day_three.iter().flatten().collect();
    assert_eq!(ticks.len(), 1986);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_two = day_two.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_two > 48 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 2.5 && volume < 3.0);
    let last: f64 = day_three[5].iter().map(|t| t.size).sum();
    assert!(last < 0.1);
}

/// On the quietest day the share sweep settles nothing either. What does hold
/// across every share is the newest session's reading at four caps -- and it
/// holds because that session is inert there: a 0.067 BTC session gives every
/// half-life the same figure. `last_share_stable` is a verdict that did not
/// move, not a verdict that says gain or loss.
#[test]
fn on_the_quietest_day_what_holds_across_shares_is_only_inert() {
    let report = share_sweep(
        &day_three(),
        BUCKET,
        &[0.05, 0.085, 0.15, 0.3, 0.6],
        &CAPS,
        &HALF_LIVES,
        25.0,
        5.0,
    )
    .unwrap();
    assert_eq!(report.settled_at, [0; 5]);
    assert_eq!(report.held_caps, 0);
    assert_eq!(report.last_share_stable, [true, true, true, true, false]);
    for row in &report.shares {
        assert!(row.last_verdicts[..4].iter().all(|v| v == "inert"));
    }
    let at_25: Vec<&str> = report
        .shares
        .iter()
        .map(|r| r.last_verdicts[4].as_str())
        .collect();
    assert_eq!(at_25, ["unstable", "inert", "inert", "inert", "inert"]);
}

/// The first recorded book: the top ten levels of each side after every
/// `level2_batch` update, over the same 100 seconds as the first day-three
/// session. Ten levels of BTC-USD hold well under one bitcoin, so the README's
/// 0.2 BTC parent swept at once does not always fit, and two never does.
#[test]
fn the_recorded_book_covers_its_session_and_runs_out_of_levels() {
    let book = read_book("data/real/btc_usd_d3_1_book.ndjson").expect("recorded book must load");
    let session = &day_three()[0];
    let first = book.iter().map(|l| l.ts_ns).min().unwrap();
    let last = book.iter().map(|l| l.ts_ns).max().unwrap();
    assert_eq!(first / BUCKET, session[0].ts_ns / BUCKET);
    assert_eq!(last / BUCKET, session[session.len() - 1].ts_ns / BUCKET);

    let depth = depth_metrics(&book, "BTC-USD").unwrap();
    assert_eq!(depth.snapshots, 1431);
    assert!((depth.avg_ask_depth - 0.66147753).abs() < 1e-8);
    assert!((depth.avg_bid_depth - 0.73534154).abs() < 1e-8);
    assert!(depth.avg_spread < 0.015);

    let parent = sweep_cost(&book, "BTC-USD", "buy", 0.2).unwrap();
    assert_eq!(parent.filled_snapshots, 1279);
    let two = sweep_cost(&book, "BTC-USD", "buy", 2.0).unwrap();
    assert_eq!(two.filled_snapshots, 0);
    // The bid holds more size and still costs more to hit: it sits further out.
    let sell = sweep_cost(&book, "BTC-USD", "sell", 0.2).unwrap();
    assert!(sell.avg_slippage_bps > 7.0 * parent.avg_slippage_bps);

    let curve = sweep_curve(
        &book,
        "BTC-USD",
        "buy",
        &[0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0],
    )
    .unwrap();
    assert_eq!(curve.fitted_points, 3);
    assert!((curve.coef_bps - 0.0848413).abs() < 1e-8);
}

/// Day four: the same feed, collector and cut, on the Sunday morning after.
fn day_four() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d4_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A fourth unbroken run, the morning after the third: 938 trades and about
/// four and a half BTC, with no session so quiet that it goes inert.
#[test]
fn day_four_is_its_own_unbroken_run_the_morning_after() {
    let day_three = day_three();
    let day_four = day_four();
    let ticks: Vec<&Tick> = day_four.iter().flatten().collect();
    assert_eq!(ticks.len(), 938);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_three = day_three.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_three > 20 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 4.5 && volume < 4.6);
    assert!(day_four[5].iter().map(|t| t.size).sum::<f64>() > 1.0);
}

/// Day three's `last_share_stable` held only where its newest session was
/// inert. Day four's newest session traded over a bitcoin, and the reading
/// moves with the share at every cap: nothing holds once nothing is inert.
#[test]
fn when_the_newest_session_trades_nothing_holds_across_shares() {
    let report = share_sweep(
        &day_four(),
        BUCKET,
        &[0.05, 0.085, 0.15, 0.3, 0.6],
        &CAPS,
        &HALF_LIVES,
        25.0,
        5.0,
    )
    .unwrap();
    assert_eq!(report.settled_at, [0; 5]);
    assert_eq!(report.held_caps, 0);
    assert_eq!(report.last_share_stable, [false; 5]);
    for row in &report.shares {
        assert!(row.last_verdicts.iter().all(|v| v != "inert"));
    }
    let at_25: Vec<&str> = report
        .shares
        .iter()
        .map(|r| r.last_verdicts[4].as_str())
        .collect();
    assert_eq!(at_25, ["loss", "unstable", "unstable", "gain", "unstable"]);
}

/// The deep book: fifty levels a side, one snapshot every five seconds, over
/// all six day-four sessions. Every size to 5 BTC fills in every snapshot. Cut
/// to its own top ten levels, the same snapshots fill 2 BTC in 32 of 119 and
/// 5 BTC in none, and the curve fits three points to a coefficient under a
/// third of the deep one: a shallow recording sets a floor, not a measurement.
#[test]
fn fifty_levels_fill_what_ten_levels_of_the_same_book_could_not() {
    let book = read_book("data/real/btc_usd_d4_book.ndjson").expect("recorded book must load");
    let day = day_four();
    let first = book.iter().map(|l| l.ts_ns).min().unwrap();
    let last = book.iter().map(|l| l.ts_ns).max().unwrap();
    assert_eq!(first / BUCKET, day[0][0].ts_ns / BUCKET);
    assert!(last < (day[0][0].ts_ns / BUCKET + 60) * BUCKET);
    assert_eq!(book.iter().map(|l| l.level).max(), Some(49));

    let depth = depth_metrics(&book, "BTC-USD").unwrap();
    assert_eq!(depth.snapshots, 119);
    assert!((depth.avg_ask_depth - 9.67633378).abs() < 1e-8);
    for side in ["buy", "sell"] {
        let five = sweep_cost(&book, "BTC-USD", side, 5.0).unwrap();
        assert_eq!(five.filled_snapshots, 119);
    }
    let top: Vec<_> = book.iter().filter(|l| l.level < 10).cloned().collect();
    assert_eq!(
        sweep_cost(&top, "BTC-USD", "buy", 2.0)
            .unwrap()
            .filled_snapshots,
        32
    );
    assert_eq!(
        sweep_cost(&top, "BTC-USD", "buy", 5.0)
            .unwrap()
            .filled_snapshots,
        0
    );

    let sizes = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0];
    let deep = sweep_curve(&book, "BTC-USD", "buy", &sizes).unwrap();
    assert_eq!(deep.fitted_points, 8);
    assert!((deep.coef_bps - 1.74400041).abs() < 1e-8);
    let shallow = sweep_curve(&top, "BTC-USD", "buy", &sizes).unwrap();
    assert_eq!(shallow.fitted_points, 3);
    assert!((shallow.coef_bps - 0.48342117).abs() < 1e-8);
}

/// Day five: the same feed, collector and cut, on the Monday morning after.
fn day_five() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d5_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A fifth unbroken run, the weekday after the weekend: 2,425 trades and five
/// times day four's volume, the busiest run since day two.
#[test]
fn day_five_is_its_own_unbroken_run_on_a_weekday() {
    let day_four = day_four();
    let day_five = day_five();
    let ticks: Vec<&Tick> = day_five.iter().flatten().collect();
    assert_eq!(ticks.len(), 2425);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_four = day_four.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_four > 20 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 22.7 && volume < 22.8);
}

/// Day five's newest session is inert at the tightest cap at every share, so
/// that cap reads the same at every share's newest step; the other four move
/// with the share. One share settles the inert cap, and none settles the rest.
#[test]
fn on_day_five_only_the_inert_cap_holds_across_shares() {
    let report = share_sweep(
        &day_five(),
        BUCKET,
        &[0.05, 0.085, 0.15, 0.3, 0.6],
        &CAPS,
        &HALF_LIVES,
        25.0,
        5.0,
    )
    .unwrap();
    assert_eq!(report.held_caps, 0);
    assert_eq!(report.settled_at, [1, 0, 0, 0, 0]);
    assert_eq!(report.last_share_stable, [true, false, false, false, false]);
    for row in &report.shares {
        assert_eq!(row.last_verdicts[0], "inert");
    }
}

/// Thirty seconds of the fifty-level book at the full update rate, with copies
/// of the previous snapshot left out, beside the five-second grid `--every 5`
/// would have kept from it. The grid keeps the depth and the curve: the
/// coefficient moves under 4%. It loses the top of book, which moves faster
/// than five seconds: the spread averages a quarter of the full-rate figure,
/// and the queue imbalance changes sign.
#[test]
fn a_five_second_grid_keeps_the_curve_and_loses_the_top_of_book() {
    let book = read_book("data/real/btc_usd_d5_book_full.ndjson").expect("recorded book must load");
    let mut snapshots: std::collections::BTreeMap<i64, Vec<(String, i64, u64, u64)>> =
        Default::default();
    for l in &book {
        let row = (l.side.clone(), l.level, l.price.to_bits(), l.size.to_bits());
        snapshots.entry(l.ts_ns).or_default().push(row);
    }
    assert_eq!(snapshots.len(), 330);
    let written: Vec<_> = snapshots.values().collect();
    assert!(written.windows(2).all(|pair| pair[0] != pair[1]));

    let mut kept = Vec::new();
    for &ts in snapshots.keys() {
        if kept.last().is_none_or(|&last| ts - last >= 5_000_000_000) {
            kept.push(ts);
        }
    }
    let grid: Vec<_> = book
        .iter()
        .filter(|l| kept.contains(&l.ts_ns))
        .cloned()
        .collect();
    assert_eq!(kept.len(), 6);

    let sizes = [0.01, 0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 5.0];
    let full = sweep_curve(&book, "BTC-USD", "buy", &sizes).unwrap();
    let thin = sweep_curve(&grid, "BTC-USD", "buy", &sizes).unwrap();
    assert_eq!((full.fitted_points, thin.fitted_points), (7, 7));
    assert!((full.coef_bps - 1.9721695).abs() < 1e-8);
    assert!((thin.coef_bps - 2.03941096).abs() < 1e-8);
    assert!((thin.coef_bps / full.coef_bps - 1.0).abs() < 0.04);

    let full_depth = depth_metrics(&book, "BTC-USD").unwrap();
    let thin_depth = depth_metrics(&grid, "BTC-USD").unwrap();
    assert!((full_depth.avg_spread - 0.0400303).abs() < 1e-8);
    assert!(full_depth.avg_spread > 4.0 * thin_depth.avg_spread);
    let full_queue = queue_metrics(&book, "BTC-USD").unwrap();
    let thin_queue = queue_metrics(&grid, "BTC-USD").unwrap();
    assert!((full_queue.avg_queue_imbalance - 0.17003025).abs() < 1e-8);
    assert!(thin_queue.avg_queue_imbalance < 0.0);

    // Monday's ask is thinner than Sunday's: 5 BTC lifts all fifty levels and
    // does not fill, while the deeper bid takes it in every snapshot.
    let lift = sweep_cost(&book, "BTC-USD", "buy", 5.0).unwrap();
    let hit = sweep_cost(&book, "BTC-USD", "sell", 5.0).unwrap();
    assert_eq!((lift.filled_snapshots, hit.filled_snapshots), (0, 330));
}

fn day_six() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d6_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A sixth unbroken run, the Tuesday after day five: 1,738 trades and under
/// sixteen BTC, quieter than Monday.
#[test]
fn day_six_is_its_own_unbroken_run() {
    let day_five = day_five();
    let day_six = day_six();
    let ticks: Vec<&Tick> = day_six.iter().flatten().collect();
    assert_eq!(ticks.len(), 1738);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_five = day_five.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_five > 20 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 15.97 && volume < 15.98);
}

const GRID: [f64; 6] = [0.25, 0.5, 1.0, 2.0, 5.0, 10.0];

/// Two full-rate books, thirty seconds each, swept from a quarter second to ten.
/// No spacing keeps the touch on both days: the spread a grid sees runs more
/// than twice the book's at one spacing and under half of it at another, and
/// it does not settle as the grid tightens. The depth imbalance stays within
/// 0.035 of full rate to five seconds on both days.
#[test]
fn no_grid_spacing_keeps_the_touch_on_both_full_rate_books() {
    for day in ["d5", "d6"] {
        let book = read_book(format!("data/real/btc_usd_{day}_book_full.ndjson")).unwrap();
        let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
        let ratios: Vec<f64> = sweep.rows.iter().map(|r| r.spread_ratio).collect();
        assert!(ratios.iter().any(|&r| r > 2.0), "{day} {ratios:?}");
        assert!(ratios.iter().any(|&r| r < 0.5), "{day} {ratios:?}");
        for r in sweep.rows.iter().filter(|r| r.every_s <= 5.0) {
            let drift = r.avg_depth_imbalance - sweep.full.avg_depth_imbalance;
            assert!(drift.abs() < 0.035, "{day} {} {drift}", r.every_s);
        }
    }
}

/// Whether a grid keeps the queue's side depends on the day. Monday's
/// bid-heavy queue (+0.170) reads ask-heavy from five seconds out; Tuesday's
/// ask-heavy queue (-0.297) keeps its side at every spacing, but ten seconds
/// reads it more than twice as heavy.
#[test]
fn the_queue_keeps_its_side_on_one_day_and_loses_it_on_the_other() {
    let book = read_book("data/real/btc_usd_d5_book_full.ndjson").unwrap();
    let monday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    let kept: Vec<usize> = monday.rows.iter().map(|r| r.snapshots).collect();
    assert_eq!(kept, [95, 53, 28, 15, 6, 3]);
    let sides: Vec<bool> = monday.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(sides, [true, true, true, true, false, false]);
    assert_eq!(monday.sign_flips, 2);
    // The five-second row is v0.47.0's hand-thinned grid, now the engine's.
    assert!((monday.rows[4].spread_ratio - 0.24981077).abs() < 1e-8);

    let book = read_book("data/real/btc_usd_d6_book_full.ndjson").unwrap();
    let tuesday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(tuesday.full.snapshots, 440);
    assert_eq!(tuesday.sign_flips, 0);
    assert!((tuesday.full.avg_queue_imbalance + 0.29748286).abs() < 1e-8);
    assert!(tuesday.rows[5].avg_queue_imbalance < 2.0 * tuesday.full.avg_queue_imbalance);
    // Two seconds and wider only ever land on a one-cent touch.
    for r in &tuesday.rows[3..] {
        assert!((r.avg_spread - 0.01).abs() < 1e-8);
    }
}

fn day_seven() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d7_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A seventh unbroken run, the Wednesday after day six: 2,778 trades and over
/// forty-four BTC, most of it in the first three sessions.
#[test]
fn day_seven_is_its_own_unbroken_run() {
    let day_six = day_six();
    let day_seven = day_seven();
    let ticks: Vec<&Tick> = day_seven.iter().flatten().collect();
    assert_eq!(ticks.len(), 2778);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_six = day_six.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_six > 20 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 44.62 && volume < 44.63);
}

fn full_rate_books(days: &[&str]) -> Vec<Vec<BookLevel>> {
    days.iter()
        .map(|d| read_book(format!("data/real/btc_usd_{d}_book_full.ndjson")).unwrap())
        .collect()
}

/// Wednesday's queue sits almost level (+0.017), so a grid flips it from a
/// quarter second out -- and its depth imbalance drifts past 0.035 at five
/// seconds, which neither earlier book did.
#[test]
fn a_near_level_queue_flips_at_a_quarter_second() {
    let book = read_book("data/real/btc_usd_d7_book_full.ndjson").unwrap();
    let wednesday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(wednesday.full.snapshots, 490);
    assert!((wednesday.full.avg_queue_imbalance - 0.01660519).abs() < 1e-8);
    let sides: Vec<bool> = wednesday.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(sides, [false, true, false, false, true, true]);
    assert_eq!(wednesday.sign_flips, 3);
    let drift = wednesday.rows[4].avg_depth_imbalance - wednesday.full.avg_depth_imbalance;
    assert!(drift.abs() > 0.035, "{drift}");
}

/// Two books held four spacings out of six; the third holds one. A spacing
/// that keeps the queue's side on every book recorded so far is not shown to
/// keep it on the next.
#[test]
fn a_third_book_leaves_one_spacing_held_of_the_four_two_books_held() {
    let two = book_grid_across(&full_rate_books(&["d5", "d6"]), "BTC-USD", &GRID).unwrap();
    let kept: Vec<usize> = two.spacings.iter().map(|s| s.sign_kept_books).collect();
    assert_eq!(kept, [2, 2, 2, 2, 1, 1]);
    assert_eq!(two.held_spacings, 4);

    let three = book_grid_across(&full_rate_books(&["d5", "d6", "d7"]), "BTC-USD", &GRID).unwrap();
    let kept: Vec<usize> = three.spacings.iter().map(|s| s.sign_kept_books).collect();
    assert_eq!(kept, [2, 3, 2, 2, 2, 2]);
    assert_eq!(three.held_spacings, 1);
    // Even the one held spacing does not keep the touch: its spread runs high
    // on every book.
    assert!(three.spacings[1].spread_ratio_min > 1.0);
}

fn day_eight() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d8_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// An eighth unbroken run, the Thursday after day seven: 2,987 trades and
/// over thirty-three BTC, most of it in the third and fourth sessions.
#[test]
fn day_eight_is_its_own_unbroken_run() {
    let day_seven = day_seven();
    let day_eight = day_eight();
    let ticks: Vec<&Tick> = day_eight.iter().flatten().collect();
    assert_eq!(ticks.len(), 2987);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_seven = day_seven.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_seven > 20 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 33.19 && volume < 33.20);
}

/// Thursday's queue rests firmly on the bid (+0.114) and keeps its side to
/// five seconds, so a fourth book takes no held spacing away. Leaving each
/// book out in turn shows where the losses came from: without Wednesday four
/// spacings hold, without any other book one or two.
#[test]
fn a_fourth_book_takes_nothing_away_and_one_book_takes_three() {
    let book = read_book("data/real/btc_usd_d8_book_full.ndjson").unwrap();
    let thursday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(thursday.full.snapshots, 470);
    let sides: Vec<bool> = thursday.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(sides, [true, true, true, true, true, false]);
    assert_eq!(thursday.sign_flips, 1);
    // Thursday's depth imbalance drifts past 0.035 at five seconds too.
    let drift = thursday.rows[4].avg_depth_imbalance - thursday.full.avg_depth_imbalance;
    assert!(drift.abs() > 0.035, "{drift}");

    let three = book_grid_across(&full_rate_books(&["d5", "d6", "d7"]), "BTC-USD", &GRID).unwrap();
    assert_eq!(three.held_without, [3, 1, 4]);
    let four = book_grid_across(
        &full_rate_books(&["d5", "d6", "d7", "d8"]),
        "BTC-USD",
        &GRID,
    )
    .unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_books).collect();
    assert_eq!(kept, [3, 4, 3, 3, 3, 2]);
    assert_eq!(four.held_spacings, three.held_spacings);
    assert_eq!(four.held_without, [2, 1, 4, 1]);
}

fn day_nine() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d9_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A ninth unbroken run, a week after day eight: 2,355 trades and over thirty
/// BTC, more than half of it in the last session alone.
#[test]
fn day_nine_is_its_own_unbroken_run() {
    let day_eight = day_eight();
    let day_nine = day_nine();
    let ticks: Vec<&Tick> = day_nine.iter().flatten().collect();
    assert_eq!(ticks.len(), 2355);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_eight = day_eight.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_eight > 6 * 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 30.73 && volume < 30.74);
    let last: f64 = day_nine[5].iter().map(|t| t.size).sum();
    assert!(last > volume / 2.0);
}

/// The second Thursday's queue rests deep on the ask (-0.536) and is the first
/// book to keep its side at every spacing, so a fifth book takes nothing away:
/// one spacing still holds. `sign_lost_by` names who breaks the rest -- the
/// Wednesday book alone at 0.25, 1 and 2 s, the Monday book alone at 5 s, and
/// two books at 10 s, which is why no single absence frees that one.
#[test]
fn a_book_that_never_flips_still_holds_one_spacing_and_the_losers_are_named() {
    let book = read_book("data/real/btc_usd_d9_book_full.ndjson").unwrap();
    let second_thursday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(second_thursday.full.snapshots, 393);
    assert!(second_thursday.full.avg_queue_imbalance < -0.5);
    assert!(second_thursday.rows.iter().all(|r| r.queue_sign_kept));
    assert_eq!(second_thursday.sign_flips, 0);
    // A one-tick spread throughout, so every grid keeps the touch here.
    assert!(second_thursday.rows.iter().all(|r| r.spread_ratio == 1.0));

    let five = book_grid_across(
        &full_rate_books(&["d5", "d6", "d7", "d8", "d9"]),
        "BTC-USD",
        &GRID,
    )
    .unwrap();
    let lost: Vec<Vec<usize>> = five
        .spacings
        .iter()
        .map(|s| s.sign_lost_by.clone())
        .collect();
    assert_eq!(
        lost,
        [vec![2], vec![], vec![2], vec![2], vec![0], vec![0, 3]]
    );
    assert_eq!(five.held_spacings, 1);
    assert_eq!(five.held_without, [2, 1, 4, 1, 1]);
}

fn day_ten() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d10_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A tenth unbroken run, the morning after day nine: 3,042 trades and the same
/// thirty BTC, but spread out -- no session holds a third of it, where day
/// nine's last session held more than half.
#[test]
fn day_ten_is_its_own_unbroken_run() {
    let day_nine = day_nine();
    let day_ten = day_ten();
    let ticks: Vec<&Tick> = day_ten.iter().flatten().collect();
    assert_eq!(ticks.len(), 3042);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_nine = day_nine.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_nine > 23 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 30.63 && volume < 30.65);
    for session in &day_ten {
        let v: f64 = session.iter().map(|t| t.size).sum();
        assert!(v < volume / 3.0);
    }
}

/// The Friday's queue rests on the bid (+0.489) and keeps its side at every
/// spacing, the second book in a row to do so, but unlike day nine it loses the
/// touch: five seconds lands on one-cent spreads against 0.13 at full rate. A
/// sixth book takes nothing away.
#[test]
fn a_sixth_book_keeps_its_side_and_loses_its_touch() {
    let book = read_book("data/real/btc_usd_d10_book_full.ndjson").unwrap();
    let friday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(friday.full.snapshots, 356);
    assert!(friday.full.avg_queue_imbalance > 0.4);
    assert_eq!(friday.sign_flips, 0);
    assert!(friday.rows[4].spread_ratio < 0.1);

    let six = book_grid_across(
        &full_rate_books(&["d5", "d6", "d7", "d8", "d9", "d10"]),
        "BTC-USD",
        &GRID,
    )
    .unwrap();
    assert_eq!(six.held_spacings, 1);
    assert_eq!(six.held_without, [2, 1, 4, 1, 1, 1]);
}

/// Each book at ten starts per spacing. Eleven of the thirty-six book-and-spacing
/// verdicts depend on where the grid began, and three that `book-grid` reports as
/// flips are kept by most starts. Only the half second holds at every start on
/// every book. Day seven's quarter second is the one thing the start cannot move.
#[test]
fn where_a_grid_starts_decides_eleven_of_thirty_six_verdicts() {
    let names = ["d5", "d6", "d7", "d8", "d9", "d10"];
    let books = full_rate_books(&names);
    let runs: Vec<_> = books
        .iter()
        .map(|b| book_grid_phase(b, "BTC-USD", &GRID, 10).unwrap())
        .collect();
    let kept: Vec<Vec<usize>> = runs
        .iter()
        .map(|p| p.spacings.iter().map(|s| s.sign_kept_phases).collect())
        .collect();
    assert_eq!(
        kept,
        [
            vec![10, 10, 10, 10, 7, 6],
            vec![10, 10, 10, 10, 10, 8],
            vec![0, 10, 4, 3, 6, 7],
            vec![10, 10, 9, 9, 6, 7],
            vec![10; 6],
            vec![10; 6],
        ]
    );
    let counts: Vec<(usize, usize, usize)> = runs
        .iter()
        .map(|p| (p.held_spacings, p.lost_spacings, p.split_spacings))
        .collect();
    assert_eq!(
        counts,
        [
            (4, 0, 2),
            (5, 0, 1),
            (1, 1, 4),
            (2, 0, 4),
            (6, 0, 0),
            (6, 0, 0)
        ]
    );
    // Flipped at start 0, kept by most starts: day five at 5 s and 10 s, day
    // eight at 10 s.
    let mut misread = Vec::new();
    for (name, p) in names.iter().zip(&runs) {
        for s in &p.spacings {
            if !s.first_phase_kept && s.sign_kept_phases * 2 > s.phases_run {
                misread.push((*name, s.every_s));
            }
        }
    }
    assert_eq!(misread, [("d5", 5.0), ("d5", 10.0), ("d8", 10.0)]);
    let held_everywhere: Vec<f64> = (0..GRID.len())
        .filter(|&i| runs.iter().all(|p| p.spacings[i].sign_kept_phases == 10))
        .map(|i| GRID[i])
        .collect();
    assert_eq!(held_everywhere, [0.5]);
}

fn day_eleven() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d11_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// An eleventh unbroken run, the Monday after day ten's Friday: 1,882 trades and
/// under half day ten's volume, with one session holding more than a third.
#[test]
fn day_eleven_is_its_own_unbroken_run_after_a_weekend() {
    let day_ten = day_ten();
    let day_eleven = day_eleven();
    let ticks: Vec<&Tick> = day_eleven.iter().flatten().collect();
    assert_eq!(ticks.len(), 1882);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_ten = day_ten.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_ten > 72 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 12.72 && volume < 12.73);
    let fifth: f64 = day_eleven[4].iter().map(|t| t.size).sum();
    assert!(fifth > volume / 3.0);
}

/// The Monday's queue rests on the ask (-0.699) and keeps its side at every
/// spacing, the third book in a row to do so. Its grids see a tighter touch than
/// the book had: from half a second on, the spread is 0.58 of the full-rate one.
/// A seventh book takes nothing away.
#[test]
fn a_seventh_book_keeps_its_side_and_sees_a_tighter_touch() {
    let book = read_book("data/real/btc_usd_d11_book_full.ndjson").unwrap();
    let monday = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(monday.full.snapshots, 270);
    assert!(monday.full.avg_queue_imbalance < -0.6);
    assert_eq!(monday.sign_flips, 0);
    for r in &monday.rows[1..] {
        assert!((r.spread_ratio - 0.58064524).abs() < 1e-8);
    }

    let seven = book_grid_across(
        &full_rate_books(&["d5", "d6", "d7", "d8", "d9", "d10", "d11"]),
        "BTC-USD",
        &GRID,
    )
    .unwrap();
    assert_eq!(seven.held_spacings, 1);
    assert_eq!(seven.held_without, [2, 1, 4, 1, 1, 1, 1]);
}

/// Seven books at ten starts. The half second still holds on all of them, so the
/// count `book-grid-across` gives survives. What it says about each book does not:
/// read at every start, day seven alone takes one spacing away, not three, and
/// day five none. Six book-and-spacing verdicts held at start 0 split elsewhere.
#[test]
fn read_at_every_start_one_book_takes_one_spacing_away_not_three() {
    let books = full_rate_books(&["d5", "d6", "d7", "d8", "d9", "d10", "d11"]);
    let first = book_grid_across(&books, "BTC-USD", &GRID).unwrap();
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(every.held_spacings, 1);
    assert_eq!(every.first_phase_held_spacings, first.held_spacings);
    assert_eq!(first.held_without, [2, 1, 4, 1, 1, 1, 1]);
    assert_eq!(every.held_without, [1, 1, 2, 1, 1, 1, 1]);
    let held: Vec<usize> = every.spacings.iter().map(|s| s.held_books).collect();
    let at_start: Vec<usize> = every.spacings.iter().map(|s| s.first_phase_books).collect();
    assert_eq!(held, [6, 7, 5, 5, 4, 3]);
    assert_eq!(at_start, [6, 7, 6, 6, 6, 5]);
    let lost: Vec<&Vec<usize>> = every.spacings.iter().map(|s| &s.lost_by).collect();
    assert_eq!(
        lost,
        [&vec![2], &vec![], &vec![], &vec![], &vec![], &vec![]]
    );
    let split: Vec<&Vec<usize>> = every.spacings.iter().map(|s| &s.split_by).collect();
    assert_eq!(
        split,
        [
            &vec![],
            &vec![],
            &vec![2, 3],
            &vec![2, 3],
            &vec![0, 2, 3],
            &vec![0, 1, 2, 3]
        ]
    );
}

fn day_twelve() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d12_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twelfth unbroken run and the first recorded in the evening, the day after
/// day eleven's morning: 3,049 trades, three and a half times day eleven's volume,
/// with the first session holding more than a third.
#[test]
fn day_twelve_is_its_own_unbroken_run_in_an_evening() {
    let day_eleven = day_eleven();
    let day_twelve = day_twelve();
    let ticks: Vec<&Tick> = day_twelve.iter().flatten().collect();
    assert_eq!(ticks.len(), 3049);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_eleven = day_eleven.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_eleven > 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 44.22 && volume < 44.23);
    let first: f64 = day_twelve[0].iter().map(|t| t.size).sum();
    assert!(first > volume / 3.0);
}

/// The evening queue is nearly flat (-0.039) and flips once, at 5 s. An eighth
/// book still leaves the half second held, and takes nothing away on its own.
#[test]
fn an_eighth_book_with_a_flat_queue_flips_once_and_takes_nothing_away() {
    let book = read_book("data/real/btc_usd_d12_book_full.ndjson").unwrap();
    let evening = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(evening.full.snapshots, 445);
    assert!(evening.full.avg_queue_imbalance.abs() < 0.05);
    assert_eq!(evening.sign_flips, 1);

    let eight = book_grid_across(
        &full_rate_books(&["d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12"]),
        "BTC-USD",
        &GRID,
    )
    .unwrap();
    assert_eq!(eight.held_spacings, 1);
    assert_eq!(eight.held_without, [1, 1, 4, 1, 1, 1, 1, 1]);
}

/// Eight books at ten starts, counted in (book, start) pairs. Only the half
/// second keeps the side at all 80, but no split spacing is near lost: the
/// least kept, 10 s, still keeps it at 64. A split verdict here reads as
/// mostly held, not as a coin toss.
#[test]
fn every_split_spacing_is_kept_by_most_book_and_start_pairs() {
    let books = full_rate_books(&["d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12"]);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(every.held_spacings, 1);
    assert_eq!(every.held_without, [1, 1, 2, 1, 1, 1, 1, 1]);
    let kept: Vec<usize> = every.spacings.iter().map(|s| s.kept_starts).collect();
    assert_eq!(kept, [70, 80, 68, 67, 65, 64]);
    for s in &every.spacings {
        assert_eq!(s.starts_run, 80);
        assert!(s.kept_starts * 5 >= s.starts_run * 4);
    }
    assert_eq!(every.spacings[5].split_by, vec![0, 1, 2, 3, 7]);
}

fn day_thirteen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d13_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirteenth unbroken run, the next late afternoon: 5,228 trades, more than
/// double day twelve's volume and just above day two's, the most so far.
#[test]
fn day_thirteen_is_its_own_unbroken_run_with_the_most_volume_yet() {
    let day_twelve = day_twelve();
    let day_thirteen = day_thirteen();
    let ticks: Vec<&Tick> = day_thirteen.iter().flatten().collect();
    assert_eq!(ticks.len(), 5228);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twelve = day_twelve.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    assert!(ticks[0].ts_ns - last_day_twelve > 20 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 89.84 && volume < 89.85);
    let twelve: f64 = day_twelve.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 2.0 * twelve);
}

/// The ninth book leans firmly to the ask side (-0.43) and never flips: every
/// spacing at every start keeps its side, so it takes nothing away.
#[test]
fn a_ninth_book_keeps_its_side_at_every_spacing_and_every_start() {
    let book = read_book("data/real/btc_usd_d13_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 475);
    assert!(sweep.full.avg_queue_imbalance < -0.4);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    assert!(phase
        .spacings
        .iter()
        .all(|s| s.sign_kept_phases == 10 && s.phases_run == 10));

    let nine = book_grid_across(&full_rate_books(&NINE), "BTC-USD", &GRID).unwrap();
    assert_eq!(nine.held_spacings, 1);
    assert_eq!(nine.held_without, [1, 1, 4, 1, 1, 1, 1, 1, 1]);
}

const NINE: [&str; 9] = ["d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13"];

/// Nine books at ten starts. The totals read every split as mostly kept, but
/// day seven (book 2) misses the most starts at four of the five split
/// spacings, and at 2 s keeps only 3 of its 10. Whether it misses alone is
/// `next_most_missed`'s to say (below): mostly it does not.
#[test]
fn the_weakest_book_behind_a_mostly_kept_spacing_is_day_seven() {
    let every = book_grid_phase_across(&full_rate_books(&NINE), "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(every.held_spacings, 1);
    assert_eq!(every.held_without, [1, 1, 2, 1, 1, 1, 1, 1, 1]);
    let kept: Vec<usize> = every.spacings.iter().map(|s| s.kept_starts).collect();
    assert_eq!(kept, [80, 90, 78, 77, 75, 74]);
    let most: Vec<(usize, usize)> = every
        .spacings
        .iter()
        .map(|s| (s.most_missed, s.most_missed_book))
        .collect();
    assert_eq!(most, [(10, 2), (0, 0), (6, 2), (7, 2), (4, 2), (4, 0)]);
    // Mostly kept in total, yet one book loses the side at most of its starts.
    let two = &every.spacings[3];
    assert!(two.kept_starts * 5 >= two.starts_run * 4);
    assert!(two.most_missed * 2 > every.books[2].spacings[3].phases_run);
}

fn day_fourteen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d14_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A fourteenth unbroken run, the first late morning: 3,288 trades, the next
/// day, at under a third of day thirteen's volume.
#[test]
fn day_fourteen_is_its_own_unbroken_run_in_a_late_morning() {
    let day_thirteen = day_thirteen();
    let day_fourteen = day_fourteen();
    let ticks: Vec<&Tick> = day_fourteen.iter().flatten().collect();
    assert_eq!(ticks.len(), 3288);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirteen = day_thirteen
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    assert!(ticks[0].ts_ns - last_day_thirteen > 18 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 26.95 && volume < 26.96);
    let thirteen: f64 = day_thirteen.iter().flatten().map(|t| t.size).sum();
    assert!(volume * 3.0 < thirteen);
}

const TEN: [&str; 10] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14",
];

/// The tenth book leans to the bid (+0.07), where the ninth leaned to the ask,
/// and its first-start grid never flips. Started ten ways it still loses the
/// side at some starts from 2 s, yet takes no spacing away from the rest.
#[test]
fn a_tenth_book_leans_to_the_bid_and_splits_only_from_two_seconds() {
    let book = read_book("data/real/btc_usd_d14_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 362);
    assert!(sweep.full.avg_queue_imbalance > 0.05);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 9, 9, 6]);

    let ten = book_grid_across(&full_rate_books(&TEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(ten.held_spacings, 1);
    assert_eq!(ten.held_without, [1, 1, 4, 1, 1, 1, 1, 1, 1, 1]);
}

/// The weakest book stands alone only where it loses every start. On nine
/// books day seven misses all ten at 0.25 s and no other book misses one, but
/// at 1 s and 2 s a runner-up misses five, and at 5 s and 10 s it ties. A
/// tenth book changes none of that.
#[test]
fn the_weakest_book_stands_alone_only_where_it_loses_every_start() {
    let read = |days: &[&str]| -> Vec<(usize, usize, usize)> {
        book_grid_phase_across(&full_rate_books(days), "BTC-USD", &GRID, 10)
            .unwrap()
            .spacings
            .iter()
            .map(|s| (s.most_missed, s.most_missed_book, s.next_most_missed))
            .collect()
    };
    assert_eq!(
        read(&NINE),
        [
            (10, 2, 0),
            (0, 0, 0),
            (6, 2, 5),
            (7, 2, 5),
            (4, 2, 4),
            (4, 0, 4)
        ]
    );
    assert_eq!(
        read(&TEN),
        [
            (10, 2, 0),
            (0, 0, 0),
            (6, 2, 5),
            (7, 2, 5),
            (4, 2, 4),
            (4, 0, 4)
        ]
    );
    let every = book_grid_phase_across(&full_rate_books(&TEN), "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(every.held_spacings, 1);
    assert_eq!(every.held_without, [1, 1, 2, 1, 1, 1, 1, 1, 1, 1]);
    let kept: Vec<usize> = every.spacings.iter().map(|s| s.kept_starts).collect();
    assert_eq!(kept, [90, 100, 88, 86, 84, 80]);
    // Alone at 0.25 s: every miss there is the weakest book's.
    let quarter = &every.spacings[0];
    assert_eq!(
        quarter.starts_run - quarter.kept_starts,
        quarter.most_missed
    );
    assert_eq!(quarter.lost_by, vec![2]);
}

fn day_fifteen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d15_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A fifteenth unbroken run, the Monday after: 2,794 trades, more than three
/// days after day fourteen, at about the same volume.
#[test]
fn day_fifteen_is_its_own_unbroken_run_after_a_weekend() {
    let day_fourteen = day_fourteen();
    let day_fifteen = day_fifteen();
    let ticks: Vec<&Tick> = day_fifteen.iter().flatten().collect();
    assert_eq!(ticks.len(), 2794);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_fourteen = day_fourteen
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    assert!(ticks[0].ts_ns - last_day_fourteen > 90 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 27.29 && volume < 27.30);
    let fourteen: f64 = day_fourteen.iter().flatten().map(|t| t.size).sum();
    assert!((volume - fourteen).abs() < 0.5);
}

const ELEVEN: [&str; 11] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15",
];

/// The eleventh book leans to the bid (+0.14), as the tenth did, and its
/// first-start grid never flips. Started ten ways it loses the side at some
/// starts from 2 s, yet the half second still holds on every book.
#[test]
fn an_eleventh_book_leans_to_the_bid_and_takes_nothing_away() {
    let book = read_book("data/real/btc_usd_d15_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 463);
    assert!(sweep.full.avg_queue_imbalance > 0.1);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 8, 7, 6]);

    let eleven = book_grid_across(&full_rate_books(&ELEVEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(eleven.held_spacings, 1);
    assert_eq!(eleven.held_without, [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1]);
}

/// Set the weakest book aside and the rest still miss starts at every split
/// spacing. Its share of the misses falls as the spacing widens: all of them
/// at 0.25 s, half or less from 1 s, a sixth at 10 s on eleven books. Leaving
/// it out of the recording would not make a wide grid safe.
#[test]
fn the_weakest_book_takes_a_shrinking_share_of_the_misses() {
    let read = |days: &[&str]| {
        book_grid_phase_across(&full_rate_books(days), "BTC-USD", &GRID, 10).unwrap()
    };
    let rest = |every: &GridPhaseAcross| -> Vec<(usize, usize)> {
        every
            .spacings
            .iter()
            .map(|s| (s.kept_without_weakest, s.run_without_weakest))
            .collect()
    };
    assert_eq!(
        rest(&read(&TEN)),
        [(90, 90), (90, 90), (84, 90), (83, 90), (78, 90), (74, 90)]
    );
    let every = read(&ELEVEN);
    assert_eq!(
        rest(&every),
        [
            (100, 100),
            (100, 100),
            (94, 100),
            (91, 100),
            (85, 100),
            (80, 100)
        ]
    );
    assert_eq!(every.held_spacings, 1);
    assert_eq!(every.held_without, [1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1]);
    let missed: Vec<usize> = every
        .spacings
        .iter()
        .map(|s| s.starts_run - s.kept_starts)
        .collect();
    assert_eq!(missed, [10, 0, 12, 16, 19, 24]);
    let most: Vec<usize> = every.spacings.iter().map(|s| s.most_missed).collect();
    assert_eq!(most, [10, 0, 6, 7, 4, 4]);
    for (s, m) in every.spacings.iter().zip(&missed) {
        assert_eq!(
            m - (s.run_without_weakest - s.kept_without_weakest),
            s.most_missed
        );
    }
    // Alone at 0.25 s; a sixth of the misses at 10 s.
    assert_eq!(missed[0], every.spacings[0].most_missed);
    assert_eq!(every.spacings[5].most_missed * 6, missed[5]);
}

fn day_sixteen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d16_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A sixteenth unbroken run, the next morning: 2,963 trades, under a day after
/// day fifteen, at under three fifths of its volume.
#[test]
fn day_sixteen_is_its_own_unbroken_run_the_next_morning() {
    let day_fifteen = day_fifteen();
    let day_sixteen = day_sixteen();
    let ticks: Vec<&Tick> = day_sixteen.iter().flatten().collect();
    assert_eq!(ticks.len(), 2963);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_fifteen = day_fifteen.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    let gap = ticks[0].ts_ns - last_day_fifteen;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 16.11 && volume < 16.12);
    let fifteen: f64 = day_fifteen.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.6 * fifteen);
}

const TWELVE: [&str; 12] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16",
];

/// The twelfth book leans to the bid (+0.14), as the two before it did, and its
/// first-start grid never flips. Started ten ways it loses the side at some
/// starts from 2 s, and the half second still holds on every book.
#[test]
fn a_twelfth_book_leans_to_the_bid_and_takes_nothing_away() {
    let book = read_book("data/real/btc_usd_d16_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 466);
    assert!(sweep.full.avg_queue_imbalance > 0.1);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 9, 7, 6]);

    let twelve = book_grid_across(&full_rate_books(&TWELVE), "BTC-USD", &GRID).unwrap();
    assert_eq!(twelve.held_spacings, 1);
    assert_eq!(twelve.held_without, [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1]);
}

/// Half the misses come from one book at 0.25 s and 1 s, and from four of
/// twelve at 10 s: a wide grid loses the side on many books a little, not on
/// one book a lot.
#[test]
fn half_the_wide_grid_misses_take_several_books() {
    let read = |days: &[&str]| {
        book_grid_phase_across(&full_rate_books(days), "BTC-USD", &GRID, 10).unwrap()
    };
    let half = |every: &GridPhaseAcross| -> Vec<usize> {
        every.spacings.iter().map(|s| s.half_missed_by).collect()
    };
    assert_eq!(half(&read(&ELEVEN)), [1, 0, 1, 2, 3, 3]);
    let every = read(&TWELVE);
    assert_eq!(half(&every), [1, 0, 1, 2, 3, 4]);
    assert_eq!(every.held_spacings, 1);
    assert_eq!(every.held_without, [1, 1, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1]);
    let missed: Vec<usize> = every
        .spacings
        .iter()
        .map(|s| s.starts_run - s.kept_starts)
        .collect();
    assert_eq!(missed, [10, 0, 12, 17, 22, 28]);
    let most: Vec<usize> = every.spacings.iter().map(|s| s.most_missed).collect();
    assert_eq!(most, [10, 0, 6, 7, 4, 4]);
    // At 10 s even three books at the most anyone misses fall short of half.
    assert!(2 * 3 * every.spacings[5].most_missed < missed[5]);
}

fn day_seventeen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d17_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A seventeenth unbroken run, earlier the next morning: 3,092 trades, under a
/// day after day sixteen, at nearly twice its volume.
#[test]
fn day_seventeen_is_its_own_unbroken_run_the_next_morning() {
    let day_sixteen = day_sixteen();
    let day_seventeen = day_seventeen();
    let ticks: Vec<&Tick> = day_seventeen.iter().flatten().collect();
    assert_eq!(ticks.len(), 3092);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_sixteen = day_sixteen.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    let gap = ticks[0].ts_ns - last_day_sixteen;
    assert!(gap > 22 * 3600 * 1_000_000_000 && gap < 23 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 31.32 && volume < 31.33);
    let sixteen: f64 = day_sixteen.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 1.9 * sixteen);
}

const THIRTEEN: [&str; 13] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17",
];

/// The thirteenth book leans hard to the bid (+0.64) and keeps that side at
/// every spacing from every start: it adds books and starts, not misses.
#[test]
fn a_thirteenth_book_leans_hard_to_the_bid_and_misses_nothing() {
    let book = read_book("data/real/btc_usd_d17_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 345);
    assert!(sweep.full.avg_queue_imbalance > 0.6);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    assert!(phase.spacings.iter().all(|s| s.sign_kept_phases == 10));

    let thirteen = book_grid_across(&full_rate_books(&THIRTEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirteen.held_spacings, 1);
    assert_eq!(
        thirteen.held_without,
        [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    );
}

/// The clearest full-rate side any book loses at some start grows with the
/// spacing, to 0.30 at 10 s; the five books whose side is clearer than that
/// (0.43 and up) keep it at every spacing from every start.
#[test]
fn a_wide_grid_loses_only_the_fainter_sides() {
    let every = book_grid_phase_across(&full_rate_books(&THIRTEEN), "BTC-USD", &GRID, 10).unwrap();
    let strongest: Vec<f64> = every
        .spacings
        .iter()
        .map(|s| s.strongest_side_missed)
        .collect();
    assert_eq!(
        strongest,
        [0.01660519, 0.0, 0.11377945, 0.14396846, 0.17003025, 0.29748286]
    );
    assert!(strongest[1..].windows(2).all(|w| w[0] <= w[1]));
    let missed: Vec<usize> = every
        .spacings
        .iter()
        .map(|s| s.starts_run - s.kept_starts)
        .collect();
    assert_eq!(missed, [10, 0, 12, 17, 22, 28]);
    let clear: Vec<usize> = (0..THIRTEEN.len())
        .filter(|&j| every.books[j].full.avg_queue_imbalance.abs() > strongest[5])
        .collect();
    assert_eq!(clear, [4, 5, 6, 8, 12]);
    for &j in &clear {
        assert!(every.books[j].full.avg_queue_imbalance.abs() > 0.42);
        assert!(every.books[j]
            .spacings
            .iter()
            .all(|s| s.sign_kept_phases == s.phases_run));
    }
}

fn day_eighteen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d18_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// An eighteenth unbroken run, a little earlier the next morning: 3,003 trades,
/// under a day after day seventeen, at well under half its volume.
#[test]
fn day_eighteen_is_its_own_unbroken_run_the_next_morning() {
    let day_seventeen = day_seventeen();
    let day_eighteen = day_eighteen();
    let ticks: Vec<&Tick> = day_eighteen.iter().flatten().collect();
    assert_eq!(ticks.len(), 3003);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_seventeen = day_seventeen
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_seventeen;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 12.80 && volume < 12.81);
    let seventeen: f64 = day_seventeen.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.5 * seventeen);
}

const FOURTEEN: [&str; 14] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
];

/// The fourteenth book leans to the bid too (+0.54) and, like the thirteenth,
/// keeps that side at every spacing from every start.
#[test]
fn a_fourteenth_book_leans_to_the_bid_and_misses_nothing() {
    let book = read_book("data/real/btc_usd_d18_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 307);
    assert!(sweep.full.avg_queue_imbalance > 0.5);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    assert!(phase.spacings.iter().all(|s| s.sign_kept_phases == 10));

    let fourteen = book_grid_across(&full_rate_books(&FOURTEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(fourteen.held_spacings, 1);
    assert_eq!(
        fourteen.held_without,
        [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    );
}

/// At ten starts the faintest side any book keeps is clearer than the
/// strongest any book loses at every spacing but 1 s, where day fourteen
/// (0.07) holds and day eight (0.11) does not. From 2 s each spacing's
/// faintest kept side is the next one's strongest lost. Four starts blur it.
#[test]
fn side_strength_separates_held_from_missed_at_all_but_one_spacing() {
    let books = full_rate_books(&FOURTEEN);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let faintest: Vec<f64> = every
        .spacings
        .iter()
        .map(|s| s.faintest_side_held)
        .collect();
    assert_eq!(
        faintest,
        [0.03946719, 0.01660519, 0.07168341, 0.17003025, 0.29748286, 0.42541018]
    );
    let strongest: Vec<f64> = every
        .spacings
        .iter()
        .map(|s| s.strongest_side_missed)
        .collect();
    assert_eq!(
        strongest,
        [0.01660519, 0.0, 0.11377945, 0.14396846, 0.17003025, 0.29748286]
    );
    let blurred: Vec<f64> = (0..GRID.len())
        .filter(|&i| faintest[i] <= strongest[i])
        .map(|i| GRID[i])
        .collect();
    assert_eq!(blurred, [1.0]);
    assert!(every.spacings[2].split_by.contains(&3));
    assert!(!every.spacings[2].split_by.contains(&9));
    assert_eq!(faintest[3], strongest[4]);
    assert_eq!(faintest[4], strongest[5]);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let blurred_at_four: Vec<f64> = four
        .spacings
        .iter()
        .filter(|s| s.faintest_side_held <= s.strongest_side_missed)
        .map(|s| s.every_s)
        .collect();
    assert_eq!(blurred_at_four, [1.0, 2.0, 5.0]);
}

fn day_nineteen() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d19_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A nineteenth unbroken run, a little earlier again the next morning (a
/// Friday): 6,548 trades, under a day after day eighteen, at over six times its
/// volume -- 87.40 BTC, second only to day thirteen's 89.85.
#[test]
fn day_nineteen_is_its_own_unbroken_run_the_next_morning() {
    let day_eighteen = day_eighteen();
    let day_nineteen = day_nineteen();
    let ticks: Vec<&Tick> = day_nineteen.iter().flatten().collect();
    assert_eq!(ticks.len(), 6548);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_eighteen = day_eighteen
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_eighteen;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 87.39 && volume < 87.40);
    let eighteen: f64 = day_eighteen.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 6.0 * eighteen);
}

const FIFTEEN: [&str; 15] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19",
];

/// The fifteenth book leans to the ask (-0.33), keeps that side at every
/// spacing from every start but 10 s, where two of ten starts lose it.
#[test]
fn a_fifteenth_book_leans_to_the_ask_and_misses_only_at_ten_seconds() {
    let book = read_book("data/real/btc_usd_d19_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 406);
    assert!(sweep.full.avg_queue_imbalance < -0.32 && sweep.full.avg_queue_imbalance > -0.33);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 10, 8]);

    let fifteen = book_grid_across(&full_rate_books(&FIFTEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(fifteen.held_spacings, 1);
    assert_eq!(
        fifteen.held_without,
        [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    );
}

/// At ten starts the 1 s overlap is one book, day fourteen; the fifteenth
/// book's 10 s miss raises the strongest side lost there to 0.33, still under
/// the faintest kept (0.43). Four starts blur three spacings by 3, 2 and 1 books.
#[test]
fn held_no_clearer_puts_one_book_in_the_one_second_overlap() {
    let books = full_rate_books(&FIFTEEN);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let no_clearer: Vec<usize> = every.spacings.iter().map(|s| s.held_no_clearer).collect();
    assert_eq!(no_clearer, [0, 0, 1, 0, 0, 0]);
    let one_s = &every.spacings[2];
    let d14 = &every.books[9];
    assert_eq!(d14.spacings[2].sign_kept_phases, d14.spacings[2].phases_run);
    assert!(d14.full.avg_queue_imbalance.abs() <= one_s.strongest_side_missed);
    assert!(every.spacings[5].split_by.contains(&14));
    assert_eq!(every.spacings[5].strongest_side_missed, 0.3276542);
    assert_eq!(every.spacings[5].faintest_side_held, 0.42541018);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let no_clearer_at_four: Vec<usize> = four.spacings.iter().map(|s| s.held_no_clearer).collect();
    assert_eq!(no_clearer_at_four, [0, 0, 3, 2, 1, 0]);
}

fn day_twenty() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d20_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twentieth unbroken run, the Monday morning after day nineteen, across the
/// weekend: 9,128 trades and 97.46 BTC, the most of either on any day so far.
#[test]
fn day_twenty_is_its_own_unbroken_run_after_the_weekend() {
    let day_nineteen = day_nineteen();
    let day_twenty = day_twenty();
    let ticks: Vec<&Tick> = day_twenty.iter().flatten().collect();
    assert_eq!(ticks.len(), 9128);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_nineteen = day_nineteen
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_nineteen;
    assert!(gap > 71 * 3600 * 1_000_000_000 && gap < 72 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 97.46 && volume < 97.47);
    let nineteen: f64 = day_nineteen.iter().flatten().map(|t| t.size).sum();
    assert!(volume > nineteen);
}

const SIXTEEN: [&str; 16] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20",
];

/// The sixteenth book leans hard to the ask (-0.63, the third-clearest side of
/// any book, after days eleven and seventeen) and still loses that side at one
/// of ten 10 s starts.
#[test]
fn a_sixteenth_book_leans_hard_to_the_ask_and_still_misses_at_ten_seconds() {
    let book = read_book("data/real/btc_usd_d20_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 429);
    assert!(sweep.full.avg_queue_imbalance < -0.62 && sweep.full.avg_queue_imbalance > -0.63);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 10, 9]);

    let sixteen = book_grid_across(&full_rate_books(&SIXTEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(sixteen.held_spacings, 1);
    assert_eq!(
        sixteen.held_without,
        [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    );
}

/// Side strength no longer separates at 10 s: day twenty, lost at one start,
/// is clearer (0.63) than four books kept at every start. missed_no_fainter
/// names that side of the overlap: one lost book there, one at 1 s (day eight
/// against day fourteen). At four starts it is 4 lost books at 5 s against 1 kept.
#[test]
fn a_clear_side_lost_at_ten_seconds_outshines_four_kept_books() {
    let books = full_rate_books(&SIXTEEN);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let no_clearer: Vec<usize> = every.spacings.iter().map(|s| s.held_no_clearer).collect();
    let no_fainter: Vec<usize> = every.spacings.iter().map(|s| s.missed_no_fainter).collect();
    assert_eq!(no_clearer, [0, 0, 1, 0, 0, 4]);
    assert_eq!(no_fainter, [0, 0, 1, 0, 0, 1]);
    let ten_s = &every.spacings[5];
    assert!(ten_s.split_by.contains(&15));
    assert_eq!(ten_s.strongest_side_missed, 0.62972122);
    assert_eq!(ten_s.faintest_side_held, 0.42541018);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let no_clearer_at_four: Vec<usize> = four.spacings.iter().map(|s| s.held_no_clearer).collect();
    let no_fainter_at_four: Vec<usize> =
        four.spacings.iter().map(|s| s.missed_no_fainter).collect();
    assert_eq!(no_clearer_at_four, [0, 0, 3, 2, 1, 0]);
    assert_eq!(no_fainter_at_four, [0, 0, 1, 2, 4, 0]);
}

fn day_twenty_one() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d21_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-first unbroken run, the Tuesday evening after day twenty: 45,718
/// trades and 315.53 BTC, about five times day twenty's trades and three times
/// its volume, the most of either on any day so far by far.
#[test]
fn day_twenty_one_is_an_evening_run_far_busier_than_any_before_it() {
    let day_twenty = day_twenty();
    let day_twenty_one = day_twenty_one();
    let ticks: Vec<&Tick> = day_twenty_one.iter().flatten().collect();
    assert_eq!(ticks.len(), 45718);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty = day_twenty.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty;
    assert!(gap > 32 * 3600 * 1_000_000_000 && gap < 33 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 315.52 && volume < 315.53);
    let twenty: f64 = day_twenty.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 3.0 * twenty);
}

const SEVENTEEN: [&str; 17] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21",
];

/// The seventeenth book leans to the ask (-0.387), never flips on its first
/// start, and loses its side at one of ten 10 s starts, as day twenty does.
#[test]
fn a_seventeenth_book_leans_to_the_ask_and_misses_once_at_ten_seconds() {
    let book = read_book("data/real/btc_usd_d21_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 478);
    assert!(sweep.full.avg_queue_imbalance < -0.38 && sweep.full.avg_queue_imbalance > -0.39);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 10, 9]);

    let seventeen = book_grid_across(&full_rate_books(&SEVENTEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(seventeen.held_spacings, 1);
    assert_eq!(
        seventeen.held_without,
        [1, 1, 4, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    );
}

/// At ten starts the clearest side lost is a different book at every spacing
/// that loses one: day seven at 0.25 s, eight at 1 s, sixteen at 2 s, five at 5 s, twenty at
/// 10 s. Day twenty-one's 10 s miss (0.387) is fainter than every kept side, so
/// the 10 s overlap is still day twenty alone.
#[test]
fn the_clearest_side_lost_is_a_different_book_at_every_spacing() {
    let books = full_rate_books(&SEVENTEEN);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let strongest: Vec<Option<usize>> = every
        .spacings
        .iter()
        .map(|s| s.strongest_missed_book)
        .collect();
    assert_eq!(
        strongest,
        [Some(2), None, Some(3), Some(11), Some(0), Some(15)]
    );
    let ten_s = &every.spacings[5];
    assert!(ten_s.split_by.contains(&16));
    assert_eq!(ten_s.held_no_clearer, 4);
    assert_eq!(ten_s.missed_no_fainter, 1);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let strongest_at_four: Vec<Option<usize>> = four
        .spacings
        .iter()
        .map(|s| s.strongest_missed_book)
        .collect();
    assert_eq!(
        strongest_at_four,
        [Some(2), None, Some(11), Some(11), Some(0), Some(14)]
    );
    // Held at all four 10 s starts, day twenty-one is now the faintest side kept.
    assert_eq!(four.spacings[5].faintest_side_held, 0.38676146);
}

fn day_twenty_two() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d22_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-second unbroken run, the Wednesday early afternoon after day
/// twenty-one: 9,193 trades and 71.73 BTC, more trades than day twenty, the
/// busiest before twenty-one, on under a quarter of twenty-one's volume.
#[test]
fn day_twenty_two_is_an_afternoon_run_back_near_the_usual_volume() {
    let day_twenty = day_twenty();
    let day_twenty_one = day_twenty_one();
    let day_twenty_two = day_twenty_two();
    let ticks: Vec<&Tick> = day_twenty_two.iter().flatten().collect();
    assert_eq!(ticks.len(), 9193);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_one = day_twenty_one
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_one;
    assert!(gap > 20 * 3600 * 1_000_000_000 && gap < 21 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 71.72 && volume < 71.73);
    assert!(ticks.len() > day_twenty.iter().map(Vec::len).sum::<usize>());
    let twenty_one: f64 = day_twenty_one.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.25 * twenty_one);
}

const EIGHTEEN: [&str; 18] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22",
];

/// The eighteenth book leans to the ask (-0.575), never flips at the first
/// start, and keeps its side at all ten starts of every spacing.
#[test]
fn an_eighteenth_book_leans_to_the_ask_and_keeps_every_start() {
    let book = read_book("data/real/btc_usd_d22_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 244);
    assert!(sweep.full.avg_queue_imbalance < -0.57 && sweep.full.avg_queue_imbalance > -0.58);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10; 6]);

    let eighteen = book_grid_across(&full_rate_books(&EIGHTEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(eighteen.held_spacings, 1);
    let mut without = vec![1; 18];
    without[2] = 4;
    assert_eq!(eighteen.held_without, without);
}

/// The faintest side kept is a different book at every spacing too: at ten
/// starts day twelve at 0.25 s, seven at 0.5 s, fourteen at 1 s, five at 2 s,
/// six at 5 s, thirteen at 10 s. Days seven and five sit on both edges at
/// neighbouring spacings, and day twenty-two, kept at 10 s on a side fainter
/// than the clearest lost, makes the 10 s overlap five held books, not four.
#[test]
fn the_faintest_side_kept_is_a_different_book_at_every_spacing() {
    let books = full_rate_books(&EIGHTEEN);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let faintest: Vec<Option<usize>> = every
        .spacings
        .iter()
        .map(|s| s.faintest_held_book)
        .collect();
    assert_eq!(
        faintest,
        [Some(7), Some(2), Some(9), Some(0), Some(1), Some(8)]
    );
    // Day seven: clearest lost at 0.25 s, faintest kept at 0.5 s.
    assert_eq!(every.spacings[0].strongest_missed_book, Some(2));
    // Day five: faintest kept at 2 s, clearest lost at 5 s.
    assert_eq!(every.spacings[4].strongest_missed_book, Some(0));
    let ten_s = &every.spacings[5];
    assert_eq!(ten_s.held_books, 7);
    assert_eq!(ten_s.held_no_clearer, 5);
    assert_eq!(ten_s.missed_no_fainter, 1);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let faintest_at_four: Vec<Option<usize>> =
        four.spacings.iter().map(|s| s.faintest_held_book).collect();
    assert_eq!(
        faintest_at_four,
        [Some(7), Some(2), Some(9), Some(9), Some(9), Some(16)]
    );
}

fn day_twenty_three() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d23_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-third unbroken run, the Thursday lunchtime after day twenty-two:
/// 7,636 trades and 16.81 BTC, fewer trades than day twenty-two on under a
/// quarter of its volume.
#[test]
fn day_twenty_three_is_a_lunchtime_run_on_a_quarter_of_the_volume() {
    let day_twenty_two = day_twenty_two();
    let day_twenty_three = day_twenty_three();
    let ticks: Vec<&Tick> = day_twenty_three.iter().flatten().collect();
    assert_eq!(ticks.len(), 7636);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_two = day_twenty_two
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_two;
    assert!(gap > 22 * 3600 * 1_000_000_000 && gap < 23 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 16.80 && volume < 16.81);
    assert!(ticks.len() < day_twenty_two.iter().map(Vec::len).sum::<usize>());
    let twenty_two: f64 = day_twenty_two.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.25 * twenty_two);
}

const NINETEEN: [&str; 19] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23",
];

/// The nineteenth book leans faintly to the bid (+0.098), flips twice at the
/// first start, and loses its side at some starts of 2, 5 and 10 s.
#[test]
fn a_nineteenth_book_leans_faintly_to_the_bid_and_splits_three_spacings() {
    let book = read_book("data/real/btc_usd_d23_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 439);
    assert!(sweep.full.avg_queue_imbalance > 0.09 && sweep.full.avg_queue_imbalance < 0.10);
    assert_eq!(sweep.sign_flips, 2);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 8, 8, 7]);

    let nineteen = book_grid_across(&full_rate_books(&NINETEEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(nineteen.held_spacings, 1);
    let mut without = vec![1; 19];
    without[2] = 3;
    assert_eq!(nineteen.held_without, without);
}

/// The book losing the most starts is a faint one: at ten starts day seven,
/// the faintest side of all nineteen, at every split spacing to 5 s, and day
/// five (0.170) at 10 s, where the clearest side lost is 0.630. At four starts
/// day twenty-three, itself faint, is the one losing most at 10 s.
#[test]
fn the_book_losing_the_most_starts_has_one_of_the_faintest_sides() {
    let books = full_rate_books(&NINETEEN);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let side = |j: usize| every.books[j].full.avg_queue_imbalance.abs();
    let faintest = (0..books.len()).map(side).fold(f64::INFINITY, f64::min);
    assert_eq!(side(2), faintest);
    let most: Vec<Option<f64>> = every.spacings.iter().map(|s| s.most_missed_side).collect();
    assert_eq!(
        most,
        [
            Some(faintest),
            None,
            Some(faintest),
            Some(faintest),
            Some(faintest),
            Some(side(0))
        ]
    );
    let ten_s = &every.spacings[5];
    assert!(ten_s.most_missed_side.unwrap() < ten_s.strongest_side_missed / 3.0);
    // Day twenty-three, kept at 1 s on a side fainter than the clearest lost.
    assert_eq!(every.spacings[2].held_no_clearer, 2);
    assert_eq!(ten_s.half_missed_by, 5);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    assert_eq!(four.spacings[5].most_missed_book, 18);
    assert_eq!(four.spacings[5].most_missed_side, Some(side(18)));
}

fn day_twenty_four() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d24_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-fourth unbroken run, the Friday morning after day twenty-three:
/// 6,272 trades and 18.72 BTC, fewer trades than day twenty-three on more
/// volume.
#[test]
fn day_twenty_four_is_a_friday_morning_run_on_fewer_trades_and_more_volume() {
    let day_twenty_three = day_twenty_three();
    let day_twenty_four = day_twenty_four();
    let ticks: Vec<&Tick> = day_twenty_four.iter().flatten().collect();
    assert_eq!(ticks.len(), 6272);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_three = day_twenty_three
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_three;
    assert!(gap > 20 * 3600 * 1_000_000_000 && gap < 21 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 18.71 && volume < 18.72);
    assert!(ticks.len() < day_twenty_three.iter().map(Vec::len).sum::<usize>());
    let twenty_three: f64 = day_twenty_three.iter().flatten().map(|t| t.size).sum();
    assert!(volume > twenty_three);
}

const TWENTY: [&str; 20] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24",
];

/// The twentieth book leans to the ask (-0.442), never flips at the first
/// start, and keeps its side at every one of ten starts at every spacing.
#[test]
fn a_twentieth_book_leans_to_the_ask_and_is_kept_at_ten_starts() {
    let book = read_book("data/real/btc_usd_d24_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 319);
    assert!(sweep.full.avg_queue_imbalance > -0.45 && sweep.full.avg_queue_imbalance < -0.44);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10; 6]);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 4, 3]);

    let twenty = book_grid_across(&full_rate_books(&TWENTY), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty.held_spacings, 1);
    let mut without = vec![1; 20];
    without[2] = 3;
    assert_eq!(twenty.held_without, without);
}

/// The faintest side lost is one book at every split spacing: day seven, the
/// faintest of all twenty. It is also the book losing most up to 5 s; at 10 s
/// the sides lost run from it to 0.630, over thirty times as clear. At four
/// starts day twenty-four's one 10 s miss is the clearest side lost there.
#[test]
fn the_faintest_side_lost_is_day_seven_at_every_split_spacing() {
    let books = full_rate_books(&TWENTY);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let side = |j: usize| every.books[j].full.avg_queue_imbalance.abs();
    let faintest = (0..books.len()).map(side).fold(f64::INFINITY, f64::min);
    assert_eq!(side(2), faintest);
    let lost: Vec<Option<f64>> = every
        .spacings
        .iter()
        .map(|s| s.faintest_side_missed)
        .collect();
    let expected = [
        Some(faintest),
        None,
        Some(faintest),
        Some(faintest),
        Some(faintest),
        Some(faintest),
    ];
    assert_eq!(lost, expected);
    for s in &every.spacings[..5] {
        assert_eq!(s.faintest_side_missed, s.most_missed_side);
    }
    let ten_s = &every.spacings[5];
    assert!(ten_s.faintest_side_missed < ten_s.most_missed_side);
    assert!(ten_s.strongest_side_missed > 30.0 * faintest);
    // Day twenty-four, kept at 10 s on a side fainter than the clearest lost.
    assert_eq!(ten_s.held_no_clearer, 6);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let lost: Vec<Option<f64>> = four
        .spacings
        .iter()
        .map(|s| s.faintest_side_missed)
        .collect();
    assert_eq!(lost, expected);
    let ten_s = &four.spacings[5];
    assert_eq!(ten_s.strongest_missed_book, Some(19));
    assert!(ten_s.faintest_side_held < ten_s.strongest_side_missed);
    assert_eq!(ten_s.held_no_clearer, 2);
}

fn day_twenty_five() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d25_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-fifth unbroken run, the Monday morning after day twenty-four:
/// 5,121 trades and 55.56 BTC, fewer trades than day twenty-four on nearly
/// three times the volume.
#[test]
fn day_twenty_five_is_a_monday_morning_run_on_fewer_trades_and_more_volume() {
    let day_twenty_four = day_twenty_four();
    let day_twenty_five = day_twenty_five();
    let ticks: Vec<&Tick> = day_twenty_five.iter().flatten().collect();
    assert_eq!(ticks.len(), 5121);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_four = day_twenty_four
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_four;
    assert!(gap > 70 * 3600 * 1_000_000_000 && gap < 71 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 55.55 && volume < 55.56);
    assert!(ticks.len() < day_twenty_four.iter().map(Vec::len).sum::<usize>());
    let twenty_four: f64 = day_twenty_four.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 2.9 * twenty_four);
}

const TWENTY_ONE: [&str; 21] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25",
];

/// The twenty-first book leans to the ask (-0.297), never flips at the first
/// start, and keeps its side at every one of ten starts at every spacing.
#[test]
fn a_twenty_first_book_leans_to_the_ask_and_is_kept_at_ten_starts() {
    let book = read_book("data/real/btc_usd_d25_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 396);
    assert!(sweep.full.avg_queue_imbalance > -0.30 && sweep.full.avg_queue_imbalance < -0.29);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10; 6]);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 4, 3]);

    let twenty_one = book_grid_across(&full_rate_books(&TWENTY_ONE), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_one.held_spacings, 1);
    let mut without = vec![1; 21];
    without[2] = 3;
    assert_eq!(twenty_one.held_without, without);
}

/// The strongest side kept is one book at every spacing: day eleven, the
/// clearest of all twenty-one, never loses its side, so only the faint end of
/// the kept range moves. Day twenty-five becomes that faint end at 5 s and
/// 10 s at ten starts, which leaves 5 s separated but widens the 10 s overlap.
#[test]
fn the_strongest_side_held_is_day_eleven_at_every_spacing() {
    let books = full_rate_books(&TWENTY_ONE);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let side = |j: usize| every.books[j].full.avg_queue_imbalance.abs();
    let clearest = (0..books.len()).map(side).fold(0.0, f64::max);
    assert_eq!(side(6), clearest);
    for s in &every.spacings {
        assert_eq!(s.strongest_side_held, Some(clearest));
        assert!(s.strongest_side_held >= Some(s.faintest_side_held));
    }
    let five_s = &every.spacings[4];
    assert_eq!(five_s.faintest_held_book, Some(20));
    assert!(five_s.faintest_side_held > five_s.strongest_side_missed);
    let ten_s = &every.spacings[5];
    assert_eq!(ten_s.faintest_held_book, Some(20));
    assert_eq!(ten_s.faintest_side_held, side(20));
    assert_eq!(ten_s.held_no_clearer, 7);
    assert_eq!(ten_s.missed_no_fainter, 4);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for s in &four.spacings {
        assert_eq!(s.strongest_side_held, Some(clearest));
    }
    let ten_s = &four.spacings[5];
    assert!(ten_s.split_by.contains(&20));
    assert_eq!(ten_s.faintest_held_book, Some(16));
    assert_eq!(ten_s.held_no_clearer, 2);
}

fn day_twenty_six() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d26_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-sixth unbroken run, Tuesday lunchtime the day after day
/// twenty-five: 9,841 trades and 91.75 BTC, more of both than day twenty-five.
#[test]
fn day_twenty_six_is_a_tuesday_lunchtime_run_busier_than_day_twenty_five() {
    let day_twenty_five = day_twenty_five();
    let day_twenty_six = day_twenty_six();
    let ticks: Vec<&Tick> = day_twenty_six.iter().flatten().collect();
    assert_eq!(ticks.len(), 9841);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_five = day_twenty_five
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_five;
    assert!(gap > 28 * 3600 * 1_000_000_000 && gap < 30 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 91.74 && volume < 91.75);
    let twenty_five: f64 = day_twenty_five.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 1.6 * twenty_five);
}

const TWENTY_TWO: [&str; 22] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26",
];

/// The twenty-second book leans faintly to the bid (+0.089), never flips at the
/// first start, and still loses starts at every spacing from 1 s at ten starts.
#[test]
fn a_twenty_second_book_leans_faintly_to_the_bid_and_splits_from_one_second() {
    let book = read_book("data/real/btc_usd_d26_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 486);
    assert!(sweep.full.avg_queue_imbalance > 0.08 && sweep.full.avg_queue_imbalance < 0.09);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 9, 7, 7, 6]);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 3, 2, 4]);

    let twenty_two = book_grid_across(&full_rate_books(&TWENTY_TWO), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_two.held_spacings, 1);
    let mut without = vec![1; 22];
    without[2] = 3;
    assert_eq!(twenty_two.held_without, without);
}

/// The faintest side lost is one named book: day seven, the faintest of all
/// twenty-two, at every spacing where a book misses, at ten starts and at four.
/// Day twenty-six, the fourth-faintest, misses from 1 s at ten starts; at four
/// starts it is held at 10 s, where it becomes the faintest side kept and
/// leaves nine lost sides at least as clear.
#[test]
fn the_faintest_side_lost_is_named_day_seven_at_every_split_spacing() {
    let books = full_rate_books(&TWENTY_TWO);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let side = |j: usize| every.books[j].full.avg_queue_imbalance.abs();
    let faintest = (0..books.len()).map(side).fold(f64::INFINITY, f64::min);
    assert_eq!(side(2), faintest);
    let mut sides: Vec<f64> = (0..books.len()).map(side).collect();
    sides.sort_by(f64::total_cmp);
    assert_eq!(sides[3], side(21));
    for (i, s) in every.spacings.iter().enumerate() {
        if i == 1 {
            assert_eq!(s.faintest_missed_book, None);
        } else {
            assert_eq!(s.faintest_missed_book, Some(2));
            assert_eq!(s.faintest_side_missed, Some(faintest));
        }
    }
    for s in &every.spacings[2..] {
        assert!(s.split_by.contains(&21));
    }

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for (i, s) in four.spacings.iter().enumerate() {
        let expected = if i == 1 { None } else { Some(2) };
        assert_eq!(s.faintest_missed_book, expected);
    }
    let ten_s = &four.spacings[5];
    assert_eq!(ten_s.faintest_held_book, Some(21));
    assert_eq!(ten_s.faintest_side_held, side(21));
    assert_eq!(ten_s.held_no_clearer, 3);
    assert_eq!(ten_s.missed_no_fainter, 9);
}

fn day_twenty_seven() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d27_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-seventh unbroken run, Wednesday late afternoon the day after day
/// twenty-six: 25,400 trades and 290.77 BTC, more than three times its volume
/// and second only to day twenty-one's evening.
#[test]
fn day_twenty_seven_is_a_wednesday_late_afternoon_run_three_times_day_twenty_six() {
    let day_twenty_six = day_twenty_six();
    let day_twenty_seven = day_twenty_seven();
    let ticks: Vec<&Tick> = day_twenty_seven.iter().flatten().collect();
    assert_eq!(ticks.len(), 25400);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_six = day_twenty_six
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_six;
    assert!(gap > 28 * 3600 * 1_000_000_000 && gap < 30 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 290.76 && volume < 290.77);
    let twenty_six: f64 = day_twenty_six.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 3.0 * twenty_six);
}

const TWENTY_THREE: [&str; 23] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27",
];

/// The twenty-third book leans to the bid (+0.247), never flips at the first
/// start, and at ten starts loses starts only at 2 s and 10 s.
#[test]
fn a_twenty_third_book_leans_to_the_bid_and_splits_at_two_and_ten_seconds() {
    let book = read_book("data/real/btc_usd_d27_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 491);
    assert!(sweep.full.avg_queue_imbalance > 0.24 && sweep.full.avg_queue_imbalance < 0.25);
    assert_eq!(sweep.sign_flips, 0);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 9, 10, 8]);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 4, 3]);

    let twenty_three = book_grid_across(&full_rate_books(&TWENTY_THREE), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_three.held_spacings, 1);
    let mut without = vec![1; 23];
    without[2] = 3;
    assert_eq!(twenty_three.held_without, without);
}

/// The clearest side kept is one named book: day eleven, the clearest of all
/// twenty-three, at every spacing, at ten starts and at four -- so of the four
/// named ends, the two outer ones never move. Day twenty-seven, missing one
/// start at 2 s, is clearer than the faintest side kept there and ends the
/// separation that spacing had; at 5 s it is held and is the faintest kept.
#[test]
fn the_strongest_side_kept_is_named_day_eleven_at_every_spacing() {
    let books = full_rate_books(&TWENTY_THREE);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let side = |j: usize| every.books[j].full.avg_queue_imbalance.abs();
    let clearest = (0..books.len()).map(side).fold(0.0, f64::max);
    assert_eq!(side(6), clearest);
    for s in &every.spacings {
        assert_eq!(s.strongest_held_book, Some(6));
        assert_eq!(s.strongest_side_held, Some(clearest));
    }
    let two_s = &every.spacings[3];
    assert!(two_s.split_by.contains(&22));
    assert_eq!(two_s.strongest_missed_book, Some(22));
    assert!(two_s.strongest_side_missed > two_s.faintest_side_held);
    assert_eq!(two_s.held_no_clearer, 1);
    assert_eq!(two_s.missed_no_fainter, 1);
    let five_s = &every.spacings[4];
    assert_eq!(five_s.faintest_held_book, Some(22));
    assert!(five_s.faintest_side_held > five_s.strongest_side_missed);

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for s in &four.spacings {
        assert_eq!(s.strongest_held_book, Some(6));
    }
}

fn day_twenty_eight() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d28_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-eighth unbroken run and the first after midnight UTC, Thursday
/// seven hours after day twenty-seven: 13,311 trades and 99.02 BTC, about a
/// third of that late afternoon's volume.
#[test]
fn day_twenty_eight_is_a_thursday_after_midnight_run_a_third_of_day_twenty_seven() {
    let day_twenty_seven = day_twenty_seven();
    let day_twenty_eight = day_twenty_eight();
    let ticks: Vec<&Tick> = day_twenty_eight.iter().flatten().collect();
    assert_eq!(ticks.len(), 13311);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_seven = day_twenty_seven
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_seven;
    assert!(gap > 7 * 3600 * 1_000_000_000 && gap < 8 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 99.02 && volume < 99.03);
    let twenty_seven: f64 = day_twenty_seven.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.35 * twenty_seven);
}

const TWENTY_FOUR: [&str; 24] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28",
];

/// The twenty-fourth book leans to the bid (+0.141), flips twice at the first
/// start, and at ten starts loses starts from 1 s on.
#[test]
fn a_twenty_fourth_book_leans_to_the_bid_and_splits_from_one_second() {
    let book = read_book("data/real/btc_usd_d28_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 485);
    assert!(sweep.full.avg_queue_imbalance > 0.14 && sweep.full.avg_queue_imbalance < 0.15);
    assert_eq!(sweep.sign_flips, 2);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 9, 9, 5, 7]);
    let phase = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 2, 2]);

    let twenty_four = book_grid_across(&full_rate_books(&TWENTY_FOUR), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_four.held_spacings, 1);
    let mut without = vec![1; 24];
    without[2] = 3;
    assert_eq!(twenty_four.held_without, without);
}

/// The gap between the sides kept and lost is widest at 5 s, not at the finest
/// spacing: at ten starts it is positive only at 0.25 s (0.023) and 5 s
/// (0.077), and 2 s is the exact mirror of 5 s because days five and
/// twenty-seven swap ends. At 10 s the overlap runs a third of the way down
/// the scale. Day twenty-eight, lost once at 1 s, becomes the clearest side
/// lost there and deepens that overlap.
#[test]
fn the_side_margin_is_widest_at_five_seconds_and_mirrors_two() {
    let books = full_rate_books(&TWENTY_FOUR);
    let every = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    for s in &every.spacings {
        if let Some(m) = s.side_margin {
            assert_eq!(m > 0.0, s.held_no_clearer == 0);
        }
    }
    let m: Vec<Option<f64>> = every.spacings.iter().map(|s| s.side_margin).collect();
    assert_eq!(m[1], None);
    let positive: Vec<usize> = (0..m.len())
        .filter(|&i| m[i].is_some_and(|x| x > 0.0))
        .collect();
    assert_eq!(positive, [0, 4]);
    assert!(m[4].unwrap() > m[0].unwrap());
    assert_eq!(m[3].unwrap(), -m[4].unwrap());
    assert_eq!(every.spacings[3].faintest_held_book, Some(0));
    assert_eq!(every.spacings[4].faintest_held_book, Some(22));
    assert!(m[5].unwrap() < -0.33);

    let one_s = &every.spacings[2];
    assert_eq!(one_s.strongest_missed_book, Some(23));
    let before = book_grid_phase_across(&books[..23], "BTC-USD", &GRID, 10).unwrap();
    assert!(m[2].unwrap() < before.spacings[2].side_margin.unwrap());

    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    let positive: Vec<usize> = (0..6)
        .filter(|&i| four.spacings[i].side_margin.is_some_and(|x| x > 0.0))
        .collect();
    assert_eq!(positive, [0]);
}

fn day_twenty_nine() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d29_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A twenty-ninth unbroken run, Friday just after midnight UTC and a day after
/// day twenty-eight: 5,287 trades and 39.91 BTC, two fifths of that night's.
#[test]
fn day_twenty_nine_is_a_friday_after_midnight_run_two_fifths_of_day_twenty_eight() {
    let day_twenty_eight = day_twenty_eight();
    let day_twenty_nine = day_twenty_nine();
    let ticks: Vec<&Tick> = day_twenty_nine.iter().flatten().collect();
    assert_eq!(ticks.len(), 5287);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_eight = day_twenty_eight
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_eight;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 39.91 && volume < 39.92);
    let twenty_eight: f64 = day_twenty_eight.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.45 * twenty_eight);
}

const TWENTY_FIVE: [&str; 25] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29",
];

/// The twenty-fifth book leans harder to the ask (-0.951) than any before it,
/// never flips, and is kept at every spacing from every start.
#[test]
fn a_twenty_fifth_book_leans_hardest_to_the_ask_and_is_kept_everywhere() {
    let book = read_book("data/real/btc_usd_d29_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 291);
    assert!(sweep.full.avg_queue_imbalance > -0.96 && sweep.full.avg_queue_imbalance < -0.95);
    assert_eq!(sweep.sign_flips, 0);
    for phases in [4, 10] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        assert!(phase.spacings.iter().all(|s| s.sign_kept_phases == phases));
    }

    let twenty_five = book_grid_across(&full_rate_books(&TWENTY_FIVE), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_five.held_spacings, 1);
    let mut without = vec![1; 25];
    without[2] = 3;
    assert_eq!(twenty_five.held_without, without);
}

/// Where side strength separates kept from lost most clearly depends on how
/// many starts are tried: 5 s at ten starts, 0.25 s at four. Day twenty-nine,
/// kept everywhere and clearer than every other book, takes the strongest kept
/// end from day eleven at every spacing and moves no margin.
#[test]
fn the_widest_margin_moves_with_the_starts_and_day_twenty_nine_takes_the_clear_end() {
    let books = full_rate_books(&TWENTY_FIVE);
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(ten.widest_margin_spacing, Some(5.0));
    let four = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    assert_eq!(four.widest_margin_spacing, Some(0.25));

    let before = book_grid_phase_across(&books[..24], "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(before.widest_margin_spacing, Some(5.0));
    for (s, b) in ten.spacings.iter().zip(&before.spacings) {
        assert_eq!(b.strongest_held_book, Some(6));
        assert_eq!(s.strongest_held_book, Some(24));
        assert_eq!(s.side_margin, b.side_margin);
    }
}

fn day_thirty() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d30_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirtieth unbroken run, Saturday just after midnight UTC and a day after
/// day twenty-nine: 4,095 trades and 23.24 BTC, under three fifths of its.
#[test]
fn day_thirty_is_a_saturday_after_midnight_run_under_three_fifths_of_day_twenty_nine() {
    let day_twenty_nine = day_twenty_nine();
    let day_thirty = day_thirty();
    let ticks: Vec<&Tick> = day_thirty.iter().flatten().collect();
    assert_eq!(ticks.len(), 4095);
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_twenty_nine = day_twenty_nine
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_twenty_nine;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 23.23 && volume < 23.24);
    let twenty_nine: f64 = day_twenty_nine.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.6 * twenty_nine);
}

const TWENTY_SIX: [&str; 26] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30",
];

/// The twenty-sixth book leans to the ask (-0.790), second only to day
/// twenty-nine, never flips, and is kept at every spacing from every start.
#[test]
fn a_twenty_sixth_book_leans_second_hardest_to_the_ask_and_is_kept_everywhere() {
    let book = read_book("data/real/btc_usd_d30_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 317);
    assert!(sweep.full.avg_queue_imbalance > -0.80 && sweep.full.avg_queue_imbalance < -0.78);
    assert_eq!(sweep.sign_flips, 0);
    for phases in [4, 10] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        assert!(phase.spacings.iter().all(|s| s.sign_kept_phases == phases));
    }

    let twenty_six = book_grid_across(&full_rate_books(&TWENTY_SIX), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_six.held_spacings, 1);
    let mut without = vec![1; 26];
    without[2] = 3;
    assert_eq!(twenty_six.held_without, without);
}

/// Side strength separates kept from lost at two spacings that are not
/// neighbours at ten starts (0.25 s and 5 s) and at one at four (0.25 s). The
/// half second, held on every book, is never separated: nothing is lost there
/// to separate from. Day thirty, kept everywhere, changes neither list.
#[test]
fn separation_holds_at_two_spacings_apart_and_never_at_the_one_held_everywhere() {
    let books = full_rate_books(&TWENTY_SIX);
    for (phases, expected) in [(10, vec![0.25, 5.0]), (4, vec![0.25])] {
        let all = book_grid_phase_across(&books, "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(all.separated_spacings, expected);
        let before = book_grid_phase_across(&books[..25], "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(before.separated_spacings, expected);
        let half = &all.spacings[1];
        assert_eq!(half.every_s, 0.5);
        assert_eq!(half.held_books, 26);
        assert_eq!(half.side_margin, None);
        for (s, b) in all.spacings.iter().zip(&before.spacings) {
            assert_eq!(s.side_margin, b.side_margin);
            assert_eq!(s.strongest_held_book, Some(24));
        }
    }
}

fn day_thirty_one() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d31_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-first unbroken run, Sunday just after midnight UTC and a day after
/// day thirty: 4,333 trades, more than its 4,095, in under four fifths of its
/// volume (17.99 BTC).
#[test]
fn day_thirty_one_is_a_sunday_after_midnight_run_of_more_trades_in_less_volume() {
    let day_thirty = day_thirty();
    let day_thirty_one = day_thirty_one();
    let ticks: Vec<&Tick> = day_thirty_one.iter().flatten().collect();
    assert_eq!(ticks.len(), 4333);
    assert!(ticks.len() > day_thirty.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty = day_thirty.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 17.99 && volume < 18.0);
    let thirty: f64 = day_thirty.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.8 * thirty);
}

const TWENTY_SEVEN: [&str; 27] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
];

/// The twenty-seventh book leans to the ask (-0.473), never flips, and is kept
/// at every spacing from every start.
#[test]
fn a_twenty_seventh_book_leans_to_the_ask_and_is_kept_everywhere() {
    let book = read_book("data/real/btc_usd_d31_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 279);
    assert!(sweep.full.avg_queue_imbalance > -0.48 && sweep.full.avg_queue_imbalance < -0.47);
    assert_eq!(sweep.sign_flips, 0);
    for phases in [4, 10] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        assert!(phase.spacings.iter().all(|s| s.sign_kept_phases == phases));
    }

    let twenty_seven = book_grid_across(&full_rate_books(&TWENTY_SEVEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_seven.held_spacings, 1);
    let mut without = vec![1; 27];
    without[2] = 3;
    assert_eq!(twenty_seven.held_without, without);
}

/// Day seven is the only book lost at 0.25 s, so leaving it out leaves nothing
/// to separate there: at four starts no separated spacing is left, while the
/// held count rises. Leaving out other books adds one: day fourteen or sixteen
/// at four starts, day five or twenty-seven at ten. Day thirty-one changes none
/// of it.
#[test]
fn leaving_out_day_seven_gains_a_held_spacing_and_loses_a_separated_one() {
    let books = full_rate_books(&TWENTY_SEVEN);
    for (phases, listed, changed) in [
        (10, vec![0.25, 5.0], [(0, 3), (2, 1), (22, 3)]),
        (4, vec![0.25], [(2, 0), (9, 2), (11, 2)]),
    ] {
        let all = book_grid_phase_across(&books, "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(all.separated_spacings, listed);
        let mut without = vec![listed.len(); 27];
        for (out, n) in changed {
            without[out] = n;
        }
        assert_eq!(all.separated_without, without);
        assert_eq!((all.held_spacings, all.held_without[2]), (1, 2));
        let before = book_grid_phase_across(&books[..26], "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(before.separated_spacings, listed);
        assert_eq!(before.separated_without, without[..26]);
        // Checked against the sweep rerun without day seven.
        let mut rest = books.clone();
        rest.remove(2);
        let rerun = book_grid_phase_across(&rest, "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(rerun.separated_spacings, listed[1..]);
        assert_eq!(rerun.spacings[0].side_margin, None);
    }
}

fn day_thirty_two() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d32_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-second unbroken run, Monday just after midnight UTC and a day after
/// day thirty-one: 7,322 trades, under twice its 4,333, in over five times its
/// volume (106.71 BTC).
#[test]
fn day_thirty_two_is_a_monday_after_midnight_run_of_over_five_times_the_volume() {
    let day_thirty_one = day_thirty_one();
    let day_thirty_two = day_thirty_two();
    let ticks: Vec<&Tick> = day_thirty_two.iter().flatten().collect();
    assert_eq!(ticks.len(), 7322);
    assert!(ticks.len() < 2 * day_thirty_one.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_one = day_thirty_one
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_one;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 106.7 && volume < 106.72);
    let thirty_one: f64 = day_thirty_one.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 5.0 * thirty_one);
}

const TWENTY_EIGHT: [&str; 28] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32",
];

/// The twenty-eighth book (-0.454) never flips from the first start, yet at
/// 10 s it loses its side from one start in four and two in ten: a sweep from
/// one start would call it held everywhere.
#[test]
fn a_twenty_eighth_book_never_flips_from_the_first_start_but_splits_at_ten_seconds() {
    let book = read_book("data/real/btc_usd_d32_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 411);
    assert!(sweep.full.avg_queue_imbalance > -0.46 && sweep.full.avg_queue_imbalance < -0.45);
    assert_eq!(sweep.sign_flips, 0);
    for (phases, kept_at_ten) in [(4, 3), (10, 8)] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(kept, [phases, phases, phases, phases, phases, kept_at_ten]);
        assert!(phase.spacings[5].first_phase_kept);
    }

    let twenty_eight = book_grid_across(&full_rate_books(&TWENTY_EIGHT), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_eight.held_spacings, 1);
    let mut without = vec![1; 28];
    without[2] = 3;
    assert_eq!(twenty_eight.held_without, without);
}

/// At ten starts only 5 s stays separated whichever book is left out; at four
/// nothing does, as 0.25 s rests on day seven and 5 s is not separated at all.
/// So 5 s survives any one book but not the number of starts. Day thirty-two
/// changes neither list, but at four starts it is the clearest side lost at
/// 10 s.
#[test]
fn only_five_seconds_at_ten_starts_stays_separated_whichever_book_is_left_out() {
    let books = full_rate_books(&TWENTY_EIGHT);
    for (phases, listed, throughout) in [
        (10, vec![0.25, 5.0], vec![5.0]),
        (4, vec![0.25], Vec::<f64>::new()),
    ] {
        let all = book_grid_phase_across(&books, "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(all.separated_spacings, listed);
        assert_eq!(all.separated_throughout, throughout);
        // The one book lost at 0.25 s, and the two at the edges of 5 s's margin
        // at ten starts (day five, clearest lost, and day twenty-seven, faintest
        // kept), each left out of a rerun.
        for out in [0, 2, 22] {
            let mut rest = books.clone();
            rest.remove(out);
            let rerun = book_grid_phase_across(&rest, "BTC-USD", &GRID, phases).unwrap();
            for s in &throughout {
                assert!(rerun.separated_spacings.contains(s));
            }
            assert_eq!(rerun.separated_spacings.contains(&0.25), out != 2);
        }
        let before = book_grid_phase_across(&books[..27], "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(before.separated_spacings, listed);
        assert_eq!(before.separated_throughout, throughout);
        let clearest_lost = all.spacings[5].strongest_missed_book;
        assert_eq!(clearest_lost, Some(if phases == 4 { 27 } else { 15 }));
    }
}

fn day_thirty_three() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d33_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-third unbroken run, a Tuesday morning a day and a half after day
/// thirty-two: 4,561 trades, under two thirds of its 7,322, in under a quarter
/// of its volume (25.36 BTC).
#[test]
fn day_thirty_three_is_a_tuesday_morning_run_of_under_a_quarter_of_the_volume() {
    let day_thirty_two = day_thirty_two();
    let day_thirty_three = day_thirty_three();
    let ticks: Vec<&Tick> = day_thirty_three.iter().flatten().collect();
    assert_eq!(ticks.len(), 4561);
    assert!(3 * ticks.len() < 2 * day_thirty_two.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_two = day_thirty_two
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_two;
    assert!(gap > 33 * 3600 * 1_000_000_000 && gap < 34 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 25.35 && volume < 25.37);
    let thirty_two: f64 = day_thirty_two.iter().flatten().map(|t| t.size).sum();
    assert!(volume < 0.25 * thirty_two);
}

const TWENTY_NINE: [&str; 29] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33",
];

/// The twenty-ninth book (-0.273) flips once from the first start, at 10 s. At
/// 5 s the first start keeps its side and other starts lose it.
#[test]
fn a_twenty_ninth_book_flips_at_ten_seconds_and_splits_at_five() {
    let book = read_book("data/real/btc_usd_d33_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 456);
    assert!(sweep.full.avg_queue_imbalance > -0.28 && sweep.full.avg_queue_imbalance < -0.27);
    assert_eq!(sweep.sign_flips, 1);
    assert!(!sweep.rows[5].queue_sign_kept);
    for (phases, kept_wide) in [(4, [3, 3]), (10, [8, 7])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(kept[..4], [phases; 4]);
        assert_eq!(kept[4..], kept_wide);
        assert!(phase.spacings[4].first_phase_kept);
    }

    let twenty_nine = book_grid_across(&full_rate_books(&TWENTY_NINE), "BTC-USD", &GRID).unwrap();
    assert_eq!(twenty_nine.held_spacings, 1);
    let mut without = vec![1; 29];
    without[2] = 3;
    assert_eq!(twenty_nine.held_without, without);
}

/// 5 s at ten starts stayed separated whichever of twenty-eight books was left
/// out, and one more book ends it: leaving books out says nothing about adding
/// one. Day thirty-three is lost there with a side clearer than day
/// twenty-seven's, which is kept, so leaving out either one separates it again.
#[test]
fn a_twenty_ninth_book_ends_the_separation_that_survived_leaving_any_one_out() {
    let books = full_rate_books(&TWENTY_NINE);
    for (phases, listed, throughout, before_without, after_without) in [
        (
            10,
            vec![0.25, 5.0],
            vec![5.0],
            [vec![], vec![0, 22], vec![]],
            [vec![], vec![0, 22], vec![22, 28]],
        ),
        (
            4,
            vec![0.25],
            vec![],
            [vec![11], vec![], vec![9]],
            [vec![11], vec![], vec![]],
        ),
    ] {
        let before = book_grid_phase_across(&books[..28], "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(before.separated_spacings, listed);
        assert_eq!(before.separated_throughout, throughout);
        let after = book_grid_phase_across(&books, "BTC-USD", &GRID, phases).unwrap();
        assert_eq!(after.separated_spacings, [0.25]);
        assert!(after.separated_throughout.is_empty());
        assert_eq!(after.widest_margin_spacing, Some(0.25));
        for (across, at_one_two_five) in [(&before, before_without), (&after, after_without)] {
            for (s, expected) in across.spacings[2..5].iter().zip(at_one_two_five) {
                assert_eq!(s.separated_only_without, expected);
            }
            // At 10 s no single book is the whole overlap.
            assert!(across.spacings[5].side_margin.unwrap() < 0.0);
            assert!(across.spacings[5].separated_only_without.is_empty());
        }
    }
}

fn day_thirty_four() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d34_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-fourth unbroken run, the Wednesday just after midnight, fourteen
/// hours after day thirty-three's morning: 6,252 trades, over a third more
/// than its 4,561, in half as much again of its volume (39.03 BTC).
#[test]
fn day_thirty_four_is_a_wednesday_after_midnight_with_half_again_the_volume() {
    let day_thirty_three = day_thirty_three();
    let day_thirty_four = day_thirty_four();
    let ticks: Vec<&Tick> = day_thirty_four.iter().flatten().collect();
    assert_eq!(ticks.len(), 6252);
    assert!(3 * ticks.len() > 4 * day_thirty_three.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_three = day_thirty_three
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_three;
    assert!(gap > 14 * 3600 * 1_000_000_000 && gap < 15 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 39.02 && volume < 39.04);
    let thirty_three: f64 = day_thirty_three.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 1.5 * thirty_three);
}

const THIRTY: [&str; 30] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34",
];

/// The thirtieth book (+0.582) keeps its side from every start up to 5 s and
/// flips once from the first start, at 10 s, where it is lost from two of four
/// starts and one of ten.
#[test]
fn a_thirtieth_book_is_kept_to_five_seconds_and_split_at_ten() {
    let book = read_book("data/real/btc_usd_d34_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 391);
    assert!(sweep.full.avg_queue_imbalance > 0.58 && sweep.full.avg_queue_imbalance < 0.59);
    assert_eq!(sweep.sign_flips, 1);
    assert!(!sweep.rows[5].queue_sign_kept);
    for (phases, kept_ten) in [(4, 2), (10, 9)] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(kept[..5], [phases; 5]);
        assert_eq!(kept[5], kept_ten);
        assert!(!phase.spacings[5].first_phase_kept);
    }

    let thirty = book_grid_across(&full_rate_books(&THIRTY), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty.held_spacings, 1);
    let mut without = vec![1; 30];
    without[2] = 3;
    assert_eq!(thirty.held_without, without);
}

/// Where side strength does not separate kept from lost, `overlap_books` says
/// by how many books. At ten starts 2 s and 5 s miss by one book at each end,
/// the two `separated_only_without` names, and 10 s by thirteen or more. The
/// thirtieth book is lost at 10 s from two of four starts with a clearer side
/// than any book lost there before (0.582 against 0.454), so at four starts
/// the 10 s overlap grows from sixteen books to twenty-two.
#[test]
fn a_thirtieth_book_widens_the_ten_second_overlap_from_sixteen_books_to_twenty_two() {
    let books = full_rate_books(&THIRTY);
    let ten_before = book_grid_phase_across(&books[..29], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(ten.spacings[2].overlap_books, [3, 9, 18, 21, 23]);
    for s in &ten.spacings[3..5] {
        assert_eq!(s.overlap_books.len(), 2);
        assert_eq!(s.overlap_books, s.separated_only_without);
    }
    assert_eq!(ten_before.spacings[5].overlap_books.len(), 13);
    assert_eq!(
        ten.spacings[5].overlap_books,
        [1, 4, 5, 8, 13, 14, 15, 16, 17, 19, 20, 26, 27, 29]
    );
    // Day twenty's lost side (0.630) is still the clearest: the margin is unmoved.
    assert_eq!(
        ten.spacings[5].side_margin,
        ten_before.spacings[5].side_margin
    );

    let before = book_grid_phase_across(&books[..29], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    assert_eq!(before.spacings[5].strongest_missed_book, Some(27));
    assert_eq!(after.spacings[5].strongest_missed_book, Some(29));
    assert_eq!(before.spacings[5].overlap_books.len(), 16);
    assert_eq!(
        after.spacings[5].overlap_books,
        [0, 1, 3, 4, 5, 8, 10, 11, 13, 14, 16, 17, 18, 19, 20, 21, 22, 23, 26, 27, 28, 29]
    );
    // Below 10 s the thirtieth book is kept from every start, so no other
    // overlap moves, and 0.25 s is still the only separated spacing.
    for (b, a) in before.spacings[..5].iter().zip(&after.spacings[..5]) {
        assert_eq!(b.overlap_books, a.overlap_books);
    }
    for across in [&ten, &after] {
        assert_eq!(across.separated_spacings, [0.25]);
        for s in &across.spacings {
            assert_eq!(
                s.overlap_books.len(),
                if s.side_margin.is_some_and(|m| m <= 0.0) {
                    s.held_no_clearer + s.missed_no_fainter
                } else {
                    0
                }
            );
        }
    }
}

fn day_thirty_five() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d35_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-fifth unbroken run, late on the same Wednesday, twenty-two and a
/// half hours after day thirty-four: 7,995 trades, over a quarter more than its
/// 6,252, in over a quarter more of its volume (50.28 BTC).
#[test]
fn day_thirty_five_is_a_wednesday_evening_with_a_quarter_more_of_both() {
    let day_thirty_four = day_thirty_four();
    let day_thirty_five = day_thirty_five();
    let ticks: Vec<&Tick> = day_thirty_five.iter().flatten().collect();
    assert_eq!(ticks.len(), 7995);
    assert!(4 * ticks.len() > 5 * day_thirty_four.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_four = day_thirty_four
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_four;
    assert!(gap > 22 * 3600 * 1_000_000_000 && gap < 23 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 50.27 && volume < 50.29);
    let thirty_four: f64 = day_thirty_four.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 1.25 * thirty_four);
}

const THIRTY_ONE: [&str; 31] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35",
];

/// The thirty-first book (-0.382) never flips from the first start, but other
/// starts lose its side from 5 s: one of four at 5 s and 10 s, one of ten at
/// 5 s and two of ten at 10 s.
#[test]
fn a_thirty_first_book_is_kept_from_the_first_start_and_split_from_others() {
    let book = read_book("data/real/btc_usd_d35_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 479);
    assert!(sweep.full.avg_queue_imbalance > -0.39 && sweep.full.avg_queue_imbalance < -0.38);
    assert_eq!(sweep.sign_flips, 0);
    for (phases, kept_wide) in [(4, [3, 3]), (10, [9, 8])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let kept: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(kept[..4], [phases; 4]);
        assert_eq!(kept[4..], kept_wide);
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_one = book_grid_across(&full_rate_books(&THIRTY_ONE), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_one.held_spacings, 1);
    let mut without = vec![1; 31];
    without[2] = 3;
    assert_eq!(thirty_one.held_without, without);
}

/// `overlap_throughout` names the books inside every overlap. At four starts
/// six are (days 8, 15, 16, 23, 26 and 28), with thirty books and with
/// thirty-one. At ten starts none is: 1 s and 2 s overlap on different books.
/// The thirty-first book is lost at 5 s from one start in ten with a clearer
/// side than any book lost there before (0.382 against day thirty-three's
/// 0.273), so at ten starts the 5 s overlap grows from two books to six and no
/// single book left out separates it any more.
#[test]
fn a_thirty_first_book_widens_the_five_second_overlap_from_two_books_to_six() {
    let books = full_rate_books(&THIRTY_ONE);
    let ten_before = book_grid_phase_across(&books[..30], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    assert_eq!(ten_before.spacings[4].overlap_books, [22, 28]);
    assert_eq!(ten_before.spacings[4].separated_only_without, [22, 28]);
    assert_eq!(ten.spacings[4].strongest_missed_book, Some(30));
    assert_eq!(ten.spacings[4].overlap_books, [1, 14, 20, 22, 28, 30]);
    assert!(ten.spacings[4].separated_only_without.is_empty());
    assert!(ten.spacings[4].side_margin < ten_before.spacings[4].side_margin);
    // Day twenty's lost side (0.630) is still the clearest at 10 s.
    assert_eq!(
        ten.spacings[5].side_margin,
        ten_before.spacings[5].side_margin
    );
    assert_eq!(ten.spacings[5].overlap_books.len(), 15);
    // 1 s and 2 s share no book, so no book is inside every overlap.
    assert_eq!(ten.spacings[2].overlap_books, [3, 9, 18, 21, 23]);
    assert_eq!(ten.spacings[3].overlap_books, [0, 22]);
    assert!(ten_before.overlap_throughout.is_empty());
    assert!(ten.overlap_throughout.is_empty());

    let before = book_grid_phase_across(&books[..30], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    assert_eq!(before.spacings[4].overlap_books.len(), 10);
    assert_eq!(after.spacings[4].strongest_missed_book, Some(30));
    assert_eq!(after.spacings[4].overlap_books.len(), 14);
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.separated_spacings, [0.25]);
        let overlapping: Vec<_> = across
            .spacings
            .iter()
            .filter(|s| s.side_margin.is_some_and(|m| m <= 0.0))
            .collect();
        assert_eq!(overlapping.len(), 4);
        for j in 0..across.books.len() {
            assert_eq!(
                across.overlap_throughout.contains(&j),
                overlapping.iter().all(|s| s.overlap_books.contains(&j))
            );
        }
    }
    // The new book widens one overlap but leaves the six inside every one.
    assert_eq!(before.overlap_throughout, [3, 10, 11, 18, 21, 23]);
    assert_eq!(after.overlap_throughout, before.overlap_throughout);
}

fn day_thirty_six() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d36_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-sixth unbroken run, late on the Thursday, a day after day
/// thirty-five: 13,258 trades, half as many again as its 7,995, in four times
/// its volume (202.50 BTC).
#[test]
fn day_thirty_six_is_a_thursday_evening_with_four_times_the_volume() {
    let day_thirty_five = day_thirty_five();
    let day_thirty_six = day_thirty_six();
    let ticks: Vec<&Tick> = day_thirty_six.iter().flatten().collect();
    assert_eq!(ticks.len(), 13258);
    assert!(2 * ticks.len() > 3 * day_thirty_five.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_five = day_thirty_five
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_five;
    assert!(gap > 24 * 3600 * 1_000_000_000 && gap < 25 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 202.49 && volume < 202.51);
    let thirty_five: f64 = day_thirty_five.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 4.0 * thirty_five);
}

const THIRTY_TWO: [&str; 32] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36",
];

/// The thirty-second book (+0.158) never flips from the first start, but other
/// starts lose its side: one of four at 5 s and 10 s, and two, three and four
/// of ten at 2 s, 5 s and 10 s.
#[test]
fn a_thirty_second_book_is_kept_from_the_first_start_and_split_from_others() {
    let book = read_book("data/real/btc_usd_d36_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 475);
    assert!(sweep.full.avg_queue_imbalance > 0.15 && sweep.full.avg_queue_imbalance < 0.16);
    assert_eq!(sweep.sign_flips, 0);
    for (phases, kept) in [(4, [4, 4, 4, 4, 3, 3]), (10, [10, 10, 10, 8, 7, 6])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let got: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(got, kept);
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_two = book_grid_across(&full_rate_books(&THIRTY_TWO), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_two.held_spacings, 1);
    let mut without = vec![1; 32];
    without[2] = 3;
    assert_eq!(thirty_two.held_without, without);
}

/// `overlap_count` says how many overlaps each book is inside. At ten starts
/// there are four (1, 2, 5 and 10 s) and no book is inside more than two: days
/// 6, 19, 25, 27 and 35 are in two. The six inside all four at four starts are
/// in one or none at ten. The thirty-second book is lost at 5 s and 10 s at four
/// starts with a side clear enough to join both overlaps there; at ten starts it
/// is lost at 2, 5 and 10 s but fainter than every side kept, so it is in none.
/// No other count and no margin moves.
#[test]
fn no_book_is_inside_more_than_two_of_the_four_overlaps_at_ten_starts() {
    let books = full_rate_books(&THIRTY_TWO);
    let ten_before = book_grid_phase_across(&books[..31], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..31], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        let overlapping: Vec<_> = across
            .spacings
            .iter()
            .filter(|s| s.side_margin.is_some_and(|m| m <= 0.0))
            .collect();
        assert_eq!(overlapping.len(), 4);
        for j in 0..across.books.len() {
            let inside = overlapping
                .iter()
                .filter(|s| s.overlap_books.contains(&j))
                .count();
            assert_eq!(across.overlap_count[j], inside);
            assert_eq!(across.overlap_throughout.contains(&j), inside == 4);
        }
    }
    assert_eq!(ten.overlap_count.iter().max(), Some(&2));
    let twice: Vec<usize> = (0..32).filter(|&j| ten.overlap_count[j] == 2).collect();
    assert_eq!(twice, [1, 14, 20, 22, 30]);
    assert_eq!(after.overlap_throughout, [3, 10, 11, 18, 21, 23]);
    let six: Vec<usize> = after
        .overlap_throughout
        .iter()
        .map(|&j| ten.overlap_count[j])
        .collect();
    assert_eq!(six, [1, 0, 0, 1, 1, 1]);

    for s in &ten.spacings[3..] {
        assert!(s.split_by.contains(&31));
    }
    assert_eq!(ten.overlap_count[31], 0);
    assert_eq!(after.overlap_count[31], 2);
    assert_eq!(after.spacings[4].overlap_books.len(), 15);
    assert_eq!(after.spacings[5].overlap_books.len(), 24);
    assert_eq!(ten.overlap_count[..31], ten_before.overlap_count[..]);
    assert_eq!(after.overlap_count[..31], before.overlap_count[..]);
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        assert_eq!(new.separated_spacings, [0.25]);
    }
}

fn day_thirty_seven() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d37_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-seventh unbroken run, late on the Friday and into the Saturday,
/// just under a day after day thirty-six: 106,103 trades, eight times its
/// 13,258, in five times its volume (1,039.92 BTC), the most of both of any day.
#[test]
fn day_thirty_seven_is_a_friday_night_with_eight_times_the_trades() {
    let day_thirty_six = day_thirty_six();
    let day_thirty_seven = day_thirty_seven();
    let ticks: Vec<&Tick> = day_thirty_seven.iter().flatten().collect();
    assert_eq!(ticks.len(), 106103);
    assert!(ticks.len() > 8 * day_thirty_six.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_six = day_thirty_six
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_six;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 1039.91 && volume < 1039.93);
    let thirty_six: f64 = day_thirty_six.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 5.0 * thirty_six);
}

const THIRTY_THREE: [&str; 33] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37",
];

/// The thirty-third book (+0.579) never flips from the first start, and other
/// starts lose its side only once in four at 10 s and twice in ten at 5 s.
#[test]
fn a_thirty_third_book_is_kept_from_the_first_start_and_lost_by_few_others() {
    let book = read_book("data/real/btc_usd_d37_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 499);
    assert!(sweep.full.avg_queue_imbalance > 0.57 && sweep.full.avg_queue_imbalance < 0.58);
    assert_eq!(sweep.sign_flips, 0);
    for (phases, kept) in [(4, [4, 4, 4, 4, 4, 3]), (10, [10, 10, 10, 10, 8, 10])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let got: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(got, kept);
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_three = book_grid_across(&full_rate_books(&THIRTY_THREE), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_three.held_spacings, 1);
    let mut without = vec![1; 33];
    without[2] = 3;
    assert_eq!(thirty_three.held_without, without);
}

/// `most_overlapped` names the books with the highest `overlap_count`. At four
/// starts it is the six inside every overlap, before and after the thirty-third
/// book. At ten starts no book is inside every overlap, and the five inside two
/// become fifteen: the thirty-third book is lost at 5 s from two starts with a
/// side clearer than any lost there before (0.579 against 0.382), so the 5 s
/// margin falls from -0.135 to -0.332 and its overlap widens from 6 books to 16.
/// It is kept at 10 s with a side inside that overlap too, so it is in two.
#[test]
fn the_most_overlapped_books_go_from_five_to_fifteen_at_ten_starts() {
    let books = full_rate_books(&THIRTY_THREE);
    let ten_before = book_grid_phase_across(&books[..32], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..32], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        let top = *across.overlap_count.iter().max().unwrap();
        let named: Vec<usize> = (0..across.books.len())
            .filter(|&j| top > 0 && across.overlap_count[j] == top)
            .collect();
        assert_eq!(across.most_overlapped, named);
    }
    for across in [&before, &after] {
        assert_eq!(across.most_overlapped, [3, 10, 11, 18, 21, 23]);
        assert_eq!(across.most_overlapped, across.overlap_throughout);
    }
    assert!(ten_before.overlap_throughout.is_empty() && ten.overlap_throughout.is_empty());
    assert_eq!(ten_before.most_overlapped, [1, 14, 20, 22, 30]);
    assert_eq!(
        ten.most_overlapped,
        [1, 4, 5, 8, 13, 14, 16, 17, 19, 20, 22, 26, 27, 30, 32]
    );
    assert_eq!(ten.overlap_count[ten.most_overlapped[0]], 2);

    let (was, now) = (&ten_before.spacings[4], &ten.spacings[4]);
    assert_eq!(now.strongest_missed_book, Some(32));
    assert!(was.strongest_side_missed < 0.39 && now.strongest_side_missed > 0.57);
    assert!(was.side_margin.unwrap() > -0.14 && now.side_margin.unwrap() < -0.33);
    assert_eq!((was.overlap_books.len(), now.overlap_books.len()), (6, 16));
    assert_eq!(ten.overlap_count[32], 2);
    assert_eq!(after.overlap_count[32], 1);
    for (i, (a, b)) in ten.spacings.iter().zip(&ten_before.spacings).enumerate() {
        if i != 4 {
            assert_eq!(a.side_margin, b.side_margin);
        }
    }
    for (a, b) in after.spacings.iter().zip(&before.spacings) {
        assert_eq!(a.side_margin, b.side_margin);
    }
    for across in [&ten, &after] {
        assert_eq!(across.separated_spacings, [0.25]);
    }
}

fn day_thirty_eight() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d38_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-eighth unbroken run, on the Monday morning after the weekend, two
/// and a third days after day thirty-seven: 9,960 trades in 150.04 BTC, under a
/// tenth of the Friday night's trades.
#[test]
fn day_thirty_eight_is_a_monday_morning_after_the_weekend() {
    let day_thirty_seven = day_thirty_seven();
    let day_thirty_eight = day_thirty_eight();
    let ticks: Vec<&Tick> = day_thirty_eight.iter().flatten().collect();
    assert_eq!(ticks.len(), 9960);
    assert!(10 * ticks.len() < day_thirty_seven.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_seven = day_thirty_seven
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_seven;
    assert!(gap > 56 * 3600 * 1_000_000_000 && gap < 57 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 150.04 && volume < 150.05);
}

const THIRTY_FOUR: [&str; 34] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38",
];

/// The thirty-fourth book (+0.024) is the second faintest recorded. It flips
/// twice on one start, at 5 s and 10 s, and other starts keep it only half the
/// time from 1 s up.
#[test]
fn a_thirty_fourth_book_is_faint_and_kept_by_half_the_starts_from_one_second() {
    let book = read_book("data/real/btc_usd_d38_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 471);
    assert!(sweep.full.avg_queue_imbalance > 0.02 && sweep.full.avg_queue_imbalance < 0.03);
    assert_eq!(sweep.sign_flips, 2);
    for (phases, kept) in [(4, [4, 4, 2, 2, 3, 2]), (10, [10, 10, 5, 5, 5, 5])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let got: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(got, kept);
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, true, false, false]);
    }

    let thirty_four = book_grid_across(&full_rate_books(&THIRTY_FOUR), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_four.held_spacings, 1);
    let mut without = vec![1; 34];
    without[2] = 3;
    assert_eq!(thirty_four.held_without, without);
}

/// `never_overlapped` names the books whose `overlap_count` is zero. Before the
/// thirty-fourth book that is seven at four starts and nine at ten, and both
/// ends of the side range are always among them: the two faintest sides
/// and the two clearest never fall inside an overlap. The
/// thirty-fourth book joins at both start counts from the faint end: it is split
/// at 1, 2, 5 and 10 s, but every side lost there is fainter than every side
/// kept. At 0.25 s it is kept, as the faintest side kept, and the one margin
/// that separates narrows from 0.023 to 0.0075. No other margin moves.
#[test]
fn the_books_outside_every_overlap_include_both_ends_and_the_thirty_fourth() {
    let books = full_rate_books(&THIRTY_FOUR);
    let ten_before = book_grid_phase_across(&books[..33], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..33], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        let zero: Vec<usize> = (0..across.books.len())
            .filter(|&j| across.overlap_count[j] == 0)
            .collect();
        assert_eq!(across.never_overlapped, zero);
        for j in &across.never_overlapped {
            assert!(!across.most_overlapped.contains(j));
        }
        for end in [2, 7, 24, 25] {
            assert!(across.never_overlapped.contains(&end));
        }
    }
    assert_eq!(before.never_overlapped, [2, 6, 7, 12, 15, 24, 25]);
    assert_eq!(after.never_overlapped, [2, 6, 7, 12, 15, 24, 25, 33]);
    assert_eq!(
        ten_before.never_overlapped,
        [2, 6, 7, 10, 11, 12, 24, 25, 31]
    );
    assert_eq!(ten.never_overlapped, [2, 6, 7, 10, 11, 12, 24, 25, 31, 33]);

    for s in &ten.spacings[2..] {
        assert!(s.split_by.contains(&33));
    }
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        let (was, now) = (
            old.spacings[0].side_margin.unwrap(),
            new.spacings[0].side_margin.unwrap(),
        );
        assert!(was > 0.022 && was < 0.023 && now > 0.0075 && now < 0.0076);
        assert_eq!(new.spacings[0].faintest_held_book, Some(33));
        for (a, b) in new.spacings[1..].iter().zip(&old.spacings[1..]) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        assert_eq!(new.overlap_count[..33], old.overlap_count[..]);
        assert_eq!(new.most_overlapped, old.most_overlapped);
        assert_eq!(new.separated_spacings, [0.25]);
    }
}

fn day_thirty_nine() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d39_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A thirty-ninth unbroken run, late on the same Monday, under fifteen hours
/// after day thirty-eight: 15,790 trades in 208.62 BTC, more of both than the
/// morning.
#[test]
fn day_thirty_nine_is_late_on_the_same_monday() {
    let day_thirty_eight = day_thirty_eight();
    let day_thirty_nine = day_thirty_nine();
    let ticks: Vec<&Tick> = day_thirty_nine.iter().flatten().collect();
    assert_eq!(ticks.len(), 15790);
    assert!(ticks.len() > day_thirty_eight.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_eight = day_thirty_eight
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_eight;
    assert!(gap > 14 * 3600 * 1_000_000_000 && gap < 15 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 208.62 && volume < 208.63);
}

const THIRTY_FIVE: [&str; 35] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39",
];

/// The thirty-fifth book (-0.283) never flips. Every start keeps it to 2 s, and
/// only the widest spacings lose it on some starts: one of four at 5 s and
/// 10 s, three of ten at 10 s alone.
#[test]
fn a_thirty_fifth_book_never_flips_and_is_lost_only_on_the_widest_spacings() {
    let book = read_book("data/real/btc_usd_d39_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 452);
    assert!(sweep.full.avg_queue_imbalance > -0.29 && sweep.full.avg_queue_imbalance < -0.28);
    assert_eq!(sweep.sign_flips, 0);
    for (phases, kept) in [(4, [4, 4, 4, 4, 3, 3]), (10, [10, 10, 10, 10, 10, 7])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let got: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(got, kept);
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_five = book_grid_across(&full_rate_books(&THIRTY_FIVE), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_five.held_spacings, 1);
    let mut without = vec![1; 35];
    without[2] = 3;
    assert_eq!(thirty_five.held_without, without);
}

/// `overlapped_spacings` names the spacings every overlap count is taken over:
/// 1, 2, 5 and 10 s at both start counts, everything but 0.25 s, which
/// separates, and 0.5 s, which loses no book. At four starts six books are
/// inside all four, the most any count can reach; at ten no book is inside more
/// than two. The thirty-fifth book joins the 5 s overlap at both start counts
/// and the 10 s one at four. At ten starts it is lost at 10 s yet stays outside
/// that overlap, fainter than every side kept there. It changes no list and no
/// margin.
#[test]
fn the_overlaps_are_four_spacings_and_the_thirty_fifth_joins_the_widest() {
    let books = full_rate_books(&THIRTY_FIVE);
    let ten_before = book_grid_phase_across(&books[..34], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..34], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.overlapped_spacings, [1.0, 2.0, 5.0, 10.0]);
        let n = across.overlapped_spacings.len();
        let full: Vec<usize> = (0..across.books.len())
            .filter(|&j| across.overlap_count[j] == n)
            .collect();
        assert_eq!(across.overlap_throughout, full);
        assert!(across.overlap_count.iter().all(|&c| c <= n));
    }
    for across in [&before, &after] {
        assert_eq!(across.overlap_throughout, [3, 10, 11, 18, 21, 23]);
    }
    for across in [&ten_before, &ten] {
        assert!(across.overlap_throughout.is_empty());
        assert_eq!(across.overlap_count.iter().max(), Some(&2));
    }

    assert_eq!(after.overlap_count[34], 2);
    assert!(after.spacings[4].overlap_books.contains(&34));
    assert!(after.spacings[5].overlap_books.contains(&34));
    assert_eq!(ten.overlap_count[34], 1);
    assert!(ten.spacings[4].overlap_books.contains(&34));
    assert!(ten.spacings[5].split_by.contains(&34));
    assert!(!ten.spacings[5].overlap_books.contains(&34));
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        assert_eq!(new.overlap_count[..34], old.overlap_count[..]);
        assert_eq!(new.most_overlapped, old.most_overlapped);
        assert_eq!(new.never_overlapped, old.never_overlapped);
        assert_eq!(new.separated_spacings, [0.25]);
    }
}

fn day_forty() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d40_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A fortieth unbroken run, late on Tuesday, between twenty-three and
/// twenty-four hours after day thirty-nine: 8,725 trades in 48.01 BTC, fewer of
/// both than the Monday evening.
#[test]
fn day_forty_is_late_on_tuesday_a_day_after_thirty_nine() {
    let day_thirty_nine = day_thirty_nine();
    let day_forty = day_forty();
    let ticks: Vec<&Tick> = day_forty.iter().flatten().collect();
    assert_eq!(ticks.len(), 8725);
    assert!(ticks.len() < day_thirty_nine.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_thirty_nine = day_thirty_nine
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_thirty_nine;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    assert!(volume > 48.01 && volume < 48.02);
}

const THIRTY_SIX: [&str; 36] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40",
];

/// The thirty-sixth book (+0.199) flips once, at 10 s. Every start keeps it to
/// 2 s; the first start loses it at 10 s, where two of four and two of ten
/// starts miss it, and one of ten misses it at 5 s.
#[test]
fn a_thirty_sixth_book_flips_at_ten_seconds_and_its_first_start_loses_it() {
    let book = read_book("data/real/btc_usd_d40_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 438);
    assert!(sweep.full.avg_queue_imbalance > 0.19 && sweep.full.avg_queue_imbalance < 0.20);
    assert_eq!(sweep.sign_flips, 1);
    for (phases, kept) in [(4, [4, 4, 4, 4, 4, 2]), (10, [10, 10, 10, 10, 9, 8])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let got: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(got, kept);
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, true, true, false]);
    }

    let thirty_six = book_grid_across(&full_rate_books(&THIRTY_SIX), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_six.held_spacings, 1);
    let mut without = vec![1; 36];
    without[2] = 3;
    assert_eq!(thirty_six.held_without, without);
}

/// `marginless_spacings` names the spacings with no margin at all: only 0.5 s,
/// at both start counts, before and after the thirty-sixth book, because it is
/// the one spacing every book keeps at every start. The grid splits one
/// separated, four overlapped, one marginless. At ten starts the new book is
/// kept at 2 s no clearer than the clearest side lost there, so it joins that
/// overlap and leaving out the first book no longer separates 2 s. At four
/// starts it joins the 5 s and 10 s overlaps. No margin moves.
#[test]
fn only_half_a_second_has_no_margin_and_the_thirty_sixth_closes_a_way_out() {
    let books = full_rate_books(&THIRTY_SIX);
    let ten_before = book_grid_phase_across(&books[..35], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..35], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.marginless_spacings, [0.5]);
        assert_eq!(across.separated_spacings, [0.25]);
        assert_eq!(across.overlapped_spacings, [1.0, 2.0, 5.0, 10.0]);
        let s = &across.spacings[1];
        assert_eq!(s.held_books, across.books.len());
        assert!(s.side_margin.is_none());
    }

    assert_eq!(ten.overlap_count[35], 1);
    assert!(ten.spacings[3].overlap_books.contains(&35));
    assert!(!ten.spacings[3].split_by.contains(&35));
    assert_eq!(ten_before.spacings[3].separated_only_without, [0, 22]);
    assert_eq!(ten.spacings[3].separated_only_without, [22]);
    assert_eq!(ten_before.separated_without[0], 2);
    assert_eq!(ten.separated_without[0], 1);
    assert_eq!(after.overlap_count[35], 2);
    assert!(after.spacings[4].overlap_books.contains(&35));
    assert!(after.spacings[5].overlap_books.contains(&35));
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        assert_eq!(new.overlap_count[..35], old.overlap_count[..]);
        assert_eq!(new.most_overlapped, old.most_overlapped);
        assert_eq!(new.never_overlapped, old.never_overlapped);
    }
}

fn day_forty_one() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d41_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-first unbroken run, early on Thursday morning, between thirty-one
/// and thirty-two hours after day forty: 8,291 trades in 67.56 BTC, fewer trades
/// than the Tuesday evening but more volume.
#[test]
fn day_forty_one_is_early_on_thursday_fewer_trades_more_volume_than_forty() {
    let day_forty = day_forty();
    let day_forty_one = day_forty_one();
    let ticks: Vec<&Tick> = day_forty_one.iter().flatten().collect();
    assert_eq!(ticks.len(), 8291);
    assert!(ticks.len() < day_forty.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty = day_forty.iter().flatten().map(|t| t.ts_ns).max().unwrap();
    let gap = ticks[0].ts_ns - last_day_forty;
    assert!(gap > 31 * 3600 * 1_000_000_000 && gap < 32 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty: f64 = day_forty.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 67.56 && volume < 67.57);
    assert!(volume > forty);
}

const THIRTY_SEVEN: [&str; 37] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41",
];

/// The thirty-seventh book leans to the ask (-0.270) and never flips. Every
/// start keeps it to 2 s; one of four loses it at 5 s and at 10 s, one of ten
/// only at 10 s, and the first start keeps it everywhere.
#[test]
fn a_thirty_seventh_book_never_flips_and_its_first_start_keeps_it() {
    let book = read_book("data/real/btc_usd_d41_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 443);
    assert!(sweep.full.avg_queue_imbalance > -0.28 && sweep.full.avg_queue_imbalance < -0.27);
    assert_eq!(sweep.sign_flips, 0);
    for (phases, kept) in [(4, [4, 4, 4, 4, 3, 3]), (10, [10, 10, 10, 10, 10, 9])] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        let got: Vec<usize> = phase.spacings.iter().map(|s| s.sign_kept_phases).collect();
        assert_eq!(got, kept);
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_seven = book_grid_across(&full_rate_books(&THIRTY_SEVEN), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_seven.held_spacings, 1);
    let mut without = vec![1; 37];
    without[2] = 3;
    assert_eq!(thirty_seven.held_without, without);
}

/// `narrowest_margin_spacing` names the deepest overlap: 10 s at both start
/// counts, before and after the thirty-seventh book, while the widest margin
/// stays at 0.25 s. At four starts 10 s is clearly deepest; at ten starts 5 s
/// trails it by under a thousandth, so the two widest spacings overlap almost
/// equally. The new book joins the 5 s and 10 s overlaps at four starts and
/// only the 5 s one at ten, where it is lost once at 10 s on a side fainter
/// than every kept one. No margin and no list moves.
#[test]
fn ten_seconds_is_the_deepest_overlap_and_five_trails_it_by_a_thousandth() {
    let books = full_rate_books(&THIRTY_SEVEN);
    let ten_before = book_grid_phase_across(&books[..36], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..36], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.narrowest_margin_spacing, Some(10.0));
        assert_eq!(across.widest_margin_spacing, Some(0.25));
        assert_eq!(across.marginless_spacings, [0.5]);
        assert_eq!(across.overlapped_spacings, [1.0, 2.0, 5.0, 10.0]);
    }
    let margin = |a: &GridPhaseAcross, i: usize| a.spacings[i].side_margin.unwrap();
    for across in [&before, &after] {
        assert!(margin(across, 5) < -0.49);
        assert!(margin(across, 4) > -0.32);
    }
    for across in [&ten_before, &ten] {
        let gap = margin(across, 4) - margin(across, 5);
        assert!(gap > 0.0 && gap < 0.001);
    }

    assert_eq!(after.overlap_count[36], 2);
    assert!(after.spacings[4].overlap_books.contains(&36));
    assert!(after.spacings[5].overlap_books.contains(&36));
    assert_eq!(ten.overlap_count[36], 1);
    assert!(ten.spacings[4].overlap_books.contains(&36));
    assert_eq!(ten_before.spacings[4].held_no_clearer, 14);
    assert_eq!(ten.spacings[4].held_no_clearer, 15);
    assert!(ten.spacings[5].split_by.contains(&36));
    assert!(!ten.spacings[5].overlap_books.contains(&36));
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        assert_eq!(new.overlap_count[..36], old.overlap_count[..]);
        assert_eq!(new.most_overlapped, old.most_overlapped);
        assert_eq!(new.never_overlapped, old.never_overlapped);
        assert_eq!(new.separated_spacings, old.separated_spacings);
    }
}

fn day_forty_two() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d42_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-second unbroken run, on Friday morning, between twenty-six and
/// twenty-seven hours after day forty-one: 5,065 trades in 52.50 BTC, fewer
/// trades and less volume than the Thursday.
#[test]
fn day_forty_two_is_friday_morning_fewer_trades_less_volume_than_forty_one() {
    let day_forty_one = day_forty_one();
    let day_forty_two = day_forty_two();
    let ticks: Vec<&Tick> = day_forty_two.iter().flatten().collect();
    assert_eq!(ticks.len(), 5065);
    assert!(ticks.len() < day_forty_one.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_one = day_forty_one
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_one;
    assert!(gap > 26 * 3600 * 1_000_000_000 && gap < 27 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_one: f64 = day_forty_one.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 52.49 && volume < 52.50);
    assert!(volume < forty_one);
}

const THIRTY_EIGHT: [&str; 38] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42",
];

/// The thirty-eighth book leans to the ask (-0.507) and never flips, and every
/// start keeps it at every spacing, at four starts and at ten.
#[test]
fn a_thirty_eighth_book_is_kept_by_every_start_at_every_spacing() {
    let book = read_book("data/real/btc_usd_d42_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 417);
    assert!(sweep.full.avg_queue_imbalance > -0.51 && sweep.full.avg_queue_imbalance < -0.50);
    assert_eq!(sweep.sign_flips, 0);
    for phases in [4, 10] {
        let phase = book_grid_phase(&book, "BTC-USD", &GRID, phases).unwrap();
        assert!(phase.spacings.iter().all(|s| s.sign_kept_phases == phases));
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_eight = book_grid_across(&full_rate_books(&THIRTY_EIGHT), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_eight.held_spacings, 1);
    let mut without = vec![1; 38];
    without[2] = 3;
    assert_eq!(thirty_eight.held_without, without);
}

/// `narrowest_margin_lead` says how firmly 10 s is the deepest overlap. At four
/// starts the runner-up, 5 s, sits 0.18 above it; at ten starts only 0.00066,
/// under a two-hundredth of that, so the pick there is a near-tie. The
/// thirty-eighth book is kept everywhere and moves no margin, so neither lead
/// moves; it joins the 10 s overlap at four starts and both the 5 s and 10 s
/// overlaps at ten, which makes it one of the most overlapped books there.
#[test]
fn ten_seconds_leads_by_a_fifth_at_four_starts_and_a_near_tie_at_ten() {
    let books = full_rate_books(&THIRTY_EIGHT);
    let ten_before = book_grid_phase_across(&books[..37], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..37], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.narrowest_margin_spacing, Some(10.0));
        let margin = |i: usize| across.spacings[i].side_margin.unwrap();
        assert_eq!(across.narrowest_margin_lead, Some(margin(4) - margin(5)));
    }
    for across in [&before, &after] {
        let lead = across.narrowest_margin_lead.unwrap();
        assert!(lead > 0.1826 && lead < 0.1827);
    }
    for across in [&ten_before, &ten] {
        let lead = across.narrowest_margin_lead.unwrap();
        assert!(lead > 0.0006 && lead < 0.0007);
    }
    assert_eq!(after.narrowest_margin_lead, before.narrowest_margin_lead);
    assert_eq!(ten.narrowest_margin_lead, ten_before.narrowest_margin_lead);

    for across in [&ten, &after] {
        assert!(across.spacings.iter().all(|s| !s.split_by.contains(&37)));
        assert!(across.spacings.iter().all(|s| !s.lost_by.contains(&37)));
    }
    assert_eq!(after.overlap_count[37], 1);
    assert!(after.spacings[5].overlap_books.contains(&37));
    assert_eq!(ten.overlap_count[37], 2);
    assert!(ten.spacings[4].overlap_books.contains(&37));
    assert!(ten.spacings[5].overlap_books.contains(&37));
    let mut most = ten_before.most_overlapped.clone();
    most.push(37);
    assert_eq!(ten.most_overlapped, most);
    assert_eq!(after.most_overlapped, before.most_overlapped);
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
            assert_eq!(a.held_books, b.held_books + 1);
        }
        assert_eq!(new.overlap_count[..37], old.overlap_count[..]);
        assert_eq!(new.never_overlapped, old.never_overlapped);
        assert_eq!(new.separated_spacings, old.separated_spacings);
    }
}

fn day_forty_three() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d43_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-third unbroken run, just after midnight into Saturday, fifteen hours
/// after day forty-two: 5,701 trades in 28.78 BTC, more trades than the Friday
/// morning but little over half its volume.
#[test]
fn day_forty_three_is_saturday_after_midnight_more_trades_less_volume_than_forty_two() {
    let day_forty_two = day_forty_two();
    let day_forty_three = day_forty_three();
    let ticks: Vec<&Tick> = day_forty_three.iter().flatten().collect();
    assert_eq!(ticks.len(), 5701);
    assert!(ticks.len() > day_forty_two.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_two = day_forty_two
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_two;
    assert!(gap > 14 * 3600 * 1_000_000_000 && gap < 16 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_two: f64 = day_forty_two.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 28.77 && volume < 28.78);
    assert!(volume < forty_two);
}

const THIRTY_NINE: [&str; 39] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43",
];

/// The thirty-ninth book leans to the bid (+0.294) and never flips. Four starts
/// keep it everywhere; at ten starts two of them lose it at 10 s.
#[test]
fn a_thirty_ninth_book_loses_ten_seconds_at_two_of_ten_starts() {
    let book = read_book("data/real/btc_usd_d43_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 319);
    assert!(sweep.full.avg_queue_imbalance > 0.29 && sweep.full.avg_queue_imbalance < 0.30);
    assert_eq!(sweep.sign_flips, 0);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    assert!(four.spacings.iter().all(|s| s.sign_kept_phases == 4));
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 10, 8]);
    for phase in [&four, &ten] {
        assert!(phase.spacings.iter().all(|s| s.first_phase_kept));
    }

    let thirty_nine = book_grid_across(&full_rate_books(&THIRTY_NINE), "BTC-USD", &GRID).unwrap();
    assert_eq!(thirty_nine.held_spacings, 1);
    let mut without = vec![1; 39];
    without[2] = 3;
    assert_eq!(thirty_nine.held_without, without);
}

/// `widest_margin_lead` says how firmly 0.25 s is the clearest separation. It
/// is the only positive margin, +0.0075, and the runner-up, 1 s, overlaps by
/// about 0.07, so the lead (0.080 at four starts, 0.077 at ten) is ten times the
/// width it leads with: firmly first, but by the depth of the next overlap, not
/// by a wide separation. At four starts 1 s and 2 s tie as that runner-up. The
/// thirty-ninth book moves no margin: at ten starts it splits 10 s without
/// entering its overlap, and it joins the 5 s overlap at ten starts and both
/// 5 s and 10 s at four.
#[test]
fn a_quarter_second_leads_by_ten_times_its_own_margin() {
    let books = full_rate_books(&THIRTY_NINE);
    let ten_before = book_grid_phase_across(&books[..38], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..38], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.widest_margin_spacing, Some(0.25));
        assert_eq!(across.separated_spacings, [0.25]);
        let margin = |i: usize| across.spacings[i].side_margin.unwrap();
        let lead = across.widest_margin_lead.unwrap();
        assert_eq!(across.spacings[1].side_margin, None);
        assert_eq!(lead, margin(0) - margin(2));
        assert!(lead > 10.0 * margin(0) && lead < 11.0 * margin(0));
    }
    for across in [&before, &after] {
        let lead = across.widest_margin_lead.unwrap();
        assert!(lead > 0.0798 && lead < 0.0799);
        let margin = |i: usize| across.spacings[i].side_margin.unwrap();
        assert_eq!(margin(2), margin(3));
    }
    for across in [&ten_before, &ten] {
        let lead = across.widest_margin_lead.unwrap();
        assert!(lead > 0.0767 && lead < 0.0768);
    }
    assert_eq!(after.widest_margin_lead, before.widest_margin_lead);
    assert_eq!(ten.widest_margin_lead, ten_before.widest_margin_lead);

    assert!(ten.spacings[5].split_by.contains(&38));
    assert!(!ten.spacings[5].overlap_books.contains(&38));
    assert_eq!(
        ten.spacings[5].held_books,
        ten_before.spacings[5].held_books
    );
    assert!(after.spacings.iter().all(|s| !s.split_by.contains(&38)));
    for across in [&ten, &after] {
        assert!(across.spacings.iter().all(|s| !s.lost_by.contains(&38)));
    }
    assert_eq!(ten.overlap_count[38], 1);
    assert!(ten.spacings[4].overlap_books.contains(&38));
    assert_eq!(after.overlap_count[38], 2);
    assert!(after.spacings[4].overlap_books.contains(&38));
    assert!(after.spacings[5].overlap_books.contains(&38));
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        assert_eq!(new.narrowest_margin_lead, old.narrowest_margin_lead);
        assert_eq!(new.overlap_count[..38], old.overlap_count[..]);
        assert_eq!(new.most_overlapped, old.most_overlapped);
        assert_eq!(new.never_overlapped, old.never_overlapped);
    }
    for (a, b) in after.spacings.iter().zip(&before.spacings) {
        assert_eq!(a.held_books, b.held_books + 1);
    }
}

fn day_forty_four() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d44_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-fourth unbroken run, late on Saturday night, twenty-three hours
/// after day forty-three: 4,907 trades in 26.41 BTC, fewer trades and less
/// volume than the night before.
#[test]
fn day_forty_four_is_saturday_late_night_fewer_trades_less_volume_than_forty_three() {
    let day_forty_three = day_forty_three();
    let day_forty_four = day_forty_four();
    let ticks: Vec<&Tick> = day_forty_four.iter().flatten().collect();
    assert_eq!(ticks.len(), 4907);
    assert!(ticks.len() < day_forty_three.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_three = day_forty_three
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_three;
    assert!(gap > 22 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_three: f64 = day_forty_three.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 26.40 && volume < 26.41);
    assert!(volume < forty_three);
}

const FORTY: [&str; 40] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43", "d44",
];

/// The fortieth book leans faintly to the ask (-0.092) and flips twice, at 1 s
/// and 2 s. The first start loses it at both; the others lose 5 s and 10 s too.
#[test]
fn a_fortieth_book_flips_at_one_and_two_seconds() {
    let book = read_book("data/real/btc_usd_d44_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 279);
    assert!(sweep.full.avg_queue_imbalance > -0.10 && sweep.full.avg_queue_imbalance < -0.09);
    assert_eq!(sweep.sign_flips, 2);
    let kept: Vec<bool> = sweep.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(kept, [true, true, false, false, true, true]);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 2, 3, 3, 3]);
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 5, 7, 8, 8]);
    for phase in [&four, &ten] {
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, false, false, true, true]);
    }

    let forty = book_grid_across(&full_rate_books(&FORTY), "BTC-USD", &GRID).unwrap();
    assert_eq!(forty.held_spacings, 1);
    let mut without = vec![1; 40];
    without[2] = 2;
    assert_eq!(forty.held_without, without);
}

/// `margin_span` is the distance from the clearest separation to the deepest
/// overlap: 0.25 s at +0.0075 down to 10 s, so 0.501 at four starts and 0.340
/// at ten. Almost all of it, over 97%, is overlap: the grid's spread of margins
/// measures how deep its worst spacing overlaps, not how far its best one
/// separates. The fortieth book moves no margin. It splits every spacing from
/// 1 s out, and at four starts it is inside all four overlaps, so it joins
/// `overlap_throughout` and `most_overlapped`; it also closes the one leave-out
/// that would have separated 1 s at four starts (d16's).
#[test]
fn the_margin_span_is_almost_all_overlap() {
    let books = full_rate_books(&FORTY);
    let ten_before = book_grid_phase_across(&books[..39], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..39], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.widest_margin_spacing, Some(0.25));
        assert_eq!(across.narrowest_margin_spacing, Some(10.0));
        let margin = |i: usize| across.spacings[i].side_margin.unwrap();
        let span = across.margin_span.unwrap();
        assert_eq!(span, margin(0) - margin(5));
        assert!(span > across.widest_margin_lead.unwrap());
        assert!(span > across.narrowest_margin_lead.unwrap());
        assert!(-margin(5) > 0.97 * span);
    }
    for across in [&before, &after] {
        let span = across.margin_span.unwrap();
        assert!(span > 0.5005 && span < 0.5006);
    }
    for across in [&ten_before, &ten] {
        let span = across.margin_span.unwrap();
        assert!(span > 0.3400 && span < 0.3401);
    }

    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        assert_eq!(new.margin_span, old.margin_span);
        assert_eq!(new.widest_margin_lead, old.widest_margin_lead);
        assert_eq!(new.narrowest_margin_lead, old.narrowest_margin_lead);
        for (a, b) in new.spacings.iter().zip(&old.spacings) {
            assert_eq!(a.side_margin, b.side_margin);
        }
        for (i, (a, b)) in new.spacings.iter().zip(&old.spacings).enumerate() {
            assert_eq!(a.held_books, b.held_books + usize::from(i < 2));
            assert_eq!(a.split_by.contains(&39), i >= 2);
            assert!(!a.lost_by.contains(&39));
        }
        assert_eq!(new.overlap_count[..39], old.overlap_count[..]);
    }
    assert_eq!(after.overlap_count[39], 4);
    assert_eq!(before.overlap_throughout, [3, 10, 11, 18, 21, 23]);
    assert_eq!(after.overlap_throughout, [3, 10, 11, 18, 21, 23, 39]);
    assert_eq!(after.most_overlapped, after.overlap_throughout);
    assert_eq!(ten.overlap_count[39], 1);
    assert!(ten.spacings[2].overlap_books.contains(&39));
    assert_eq!(ten.most_overlapped, ten_before.most_overlapped);
    assert!(ten.overlap_throughout.is_empty());

    assert_eq!(before.spacings[2].separated_only_without, [11]);
    assert!(after.spacings[2].separated_only_without.is_empty());
    assert_eq!(before.separated_without[11], 2);
    assert_eq!(after.separated_without[11], 1);
}

fn day_forty_five() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d45_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-fifth unbroken run, early on Monday morning, twenty-five hours
/// after day forty-four: 7,466 trades in 65.32 BTC, more trades and more
/// than twice the volume of Saturday night.
#[test]
fn day_forty_five_is_monday_small_hours_more_trades_more_volume_than_forty_four() {
    let day_forty_four = day_forty_four();
    let day_forty_five = day_forty_five();
    let ticks: Vec<&Tick> = day_forty_five.iter().flatten().collect();
    assert_eq!(ticks.len(), 7466);
    assert!(ticks.len() > day_forty_four.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_four = day_forty_four
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_four;
    assert!(gap > 25 * 3600 * 1_000_000_000 && gap < 26 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_four: f64 = day_forty_four.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 65.31 && volume < 65.32);
    assert!(volume > 2.0 * forty_four);
}

const FORTY_ONE: [&str; 41] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43", "d44",
    "d45",
];

/// The forty-first book leans faintly to the ask (-0.087) and flips once, at
/// 2 s. Every start keeps it to 1 s; from 2 s out only some do.
#[test]
fn a_forty_first_book_flips_only_at_two_seconds() {
    let book = read_book("data/real/btc_usd_d45_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 431);
    assert!(sweep.full.avg_queue_imbalance > -0.09 && sweep.full.avg_queue_imbalance < -0.08);
    assert_eq!(sweep.sign_flips, 1);
    let kept: Vec<bool> = sweep.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(kept, [true, true, true, false, true, true]);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 3, 3, 2]);
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 5, 5, 5]);
    for phase in [&four, &ten] {
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, false, true, true]);
    }

    let forty_one = book_grid_across(&full_rate_books(&FORTY_ONE), "BTC-USD", &GRID).unwrap();
    assert_eq!(forty_one.held_spacings, 1);
    let mut without = vec![1; 41];
    without[2] = 2;
    assert_eq!(forty_one.held_without, without);
}

/// `overlap_share` puts a number on v0.86.0's finding: of the span from the
/// clearest separation to the deepest overlap, 98.5% lies at or below zero at
/// four starts and 97.8% at ten. The one separated spacing, 0.25 s, is under
/// a fortieth of the grid's spread. The forty-first book moves no margin, so
/// no share: it is kept by every start to 1 s, and yet its side is fainter
/// than the clearest one lost there, so it joins the 1 s overlap at both
/// start counts. At four starts it is inside three of the four overlaps, one
/// short of `overlap_throughout`.
#[test]
fn the_overlap_share_is_almost_all_of_the_span() {
    let books = full_rate_books(&FORTY_ONE);
    let ten_before = book_grid_phase_across(&books[..40], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..40], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        let margin = |i: usize| across.spacings[i].side_margin.unwrap();
        assert!(margin(0) > 0.0);
        let span = across.margin_span.unwrap();
        let share = across.overlap_share.unwrap();
        assert_eq!(share, -margin(5) / span);
        assert!(1.0 - share < 1.0 / 40.0);
    }
    for across in [&before, &after] {
        let share = across.overlap_share.unwrap();
        assert!(share > 0.9849 && share < 0.9850);
    }
    for across in [&ten_before, &ten] {
        let share = across.overlap_share.unwrap();
        assert!(share > 0.9778 && share < 0.9779);
    }

    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        assert_eq!(new.overlap_share, old.overlap_share);
        assert_eq!(new.margin_span, old.margin_span);
        for (i, (a, b)) in new.spacings.iter().zip(&old.spacings).enumerate() {
            assert_eq!(a.side_margin, b.side_margin);
            assert_eq!(a.held_books, b.held_books + usize::from(i < 3));
            assert_eq!(a.split_by.contains(&40), i >= 3);
            assert!(!a.lost_by.contains(&40));
        }
        assert!(new.spacings[2].overlap_books.contains(&40));
        assert_eq!(
            new.spacings[2].held_no_clearer,
            old.spacings[2].held_no_clearer + 1
        );
        assert_eq!(new.overlap_count[..40], old.overlap_count[..]);
        assert_eq!(new.overlap_throughout, old.overlap_throughout);
        assert_eq!(new.most_overlapped, old.most_overlapped);
    }
    assert_eq!(after.overlap_count[40], 3);
    assert!(!after.spacings[5].overlap_books.contains(&40));
    assert_eq!(ten.overlap_count[40], 1);
}

fn day_forty_six() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d46_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-sixth unbroken run, early on Tuesday morning, just under a day
/// after day forty-five: 7,063 trades in 51.84 BTC, fewer trades and less
/// volume than Monday at the same hour.
#[test]
fn day_forty_six_is_tuesday_small_hours_fewer_trades_less_volume_than_forty_five() {
    let day_forty_five = day_forty_five();
    let day_forty_six = day_forty_six();
    let ticks: Vec<&Tick> = day_forty_six.iter().flatten().collect();
    assert_eq!(ticks.len(), 7063);
    assert!(ticks.len() < day_forty_five.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_five = day_forty_five
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_five;
    assert!(gap > 23 * 3600 * 1_000_000_000 && gap < 24 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_five: f64 = day_forty_five.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 51.84 && volume < 51.85);
    assert!(volume < forty_five);
}

const FORTY_TWO: [&str; 42] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43", "d44",
    "d45", "d46",
];

/// The forty-second book leans to the ask (-0.102) and flips once, at 10 s.
/// Every start keeps it to 2 s; at 5 s and 10 s only some do.
#[test]
fn a_forty_second_book_flips_only_at_ten_seconds() {
    let book = read_book("data/real/btc_usd_d46_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 443);
    assert!(sweep.full.avg_queue_imbalance > -0.11 && sweep.full.avg_queue_imbalance < -0.10);
    assert_eq!(sweep.sign_flips, 1);
    let kept: Vec<bool> = sweep.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(kept, [true, true, true, true, true, false]);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 3, 2]);
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 8, 4]);
    for phase in [&four, &ten] {
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, true, true, false]);
    }

    let forty_two = book_grid_across(&full_rate_books(&FORTY_TWO), "BTC-USD", &GRID).unwrap();
    assert_eq!(forty_two.held_spacings, 1);
    let mut without = vec![1; 42];
    without[2] = 2;
    assert_eq!(forty_two.held_without, without);
}

/// `overlapped_spacing_share` counts where `overlap_share` measures: four of
/// the five spacings with a margin overlap, 0.8 at both start counts, while
/// 98.5% and 97.8% of the span lies at or below zero. The grid overlaps at
/// most spacings and deeply at them. The forty-second book changes neither
/// share, but at ten starts it is the faintest side kept at 2 s, so that
/// margin nearly doubles in depth (-0.077 to -0.145) and leaving out d27
/// (book 22) no longer separates 2 s. At four starts it joins all four
/// overlaps and so `overlap_throughout`.
#[test]
fn the_overlapped_spacing_share_is_four_fifths() {
    let books = full_rate_books(&FORTY_TWO);
    let ten_before = book_grid_phase_across(&books[..41], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..41], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        assert_eq!(across.overlapped_spacing_share, Some(4.0 / 5.0));
        assert_eq!(across.overlapped_spacings, [1.0, 2.0, 5.0, 10.0]);
        assert_eq!(across.separated_spacings, [0.25]);
        assert!(across.overlap_share.unwrap() > across.overlapped_spacing_share.unwrap());
    }

    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        assert_eq!(new.overlap_share, old.overlap_share);
        assert_eq!(new.margin_span, old.margin_span);
        for (i, (a, b)) in new.spacings.iter().zip(&old.spacings).enumerate() {
            assert_eq!(a.held_books, b.held_books + usize::from(i < 4));
            assert_eq!(a.split_by.contains(&41), i >= 4);
            assert!(!a.lost_by.contains(&41));
        }
    }
    for (i, (a, b)) in after.spacings.iter().zip(&before.spacings).enumerate() {
        assert_eq!(a.side_margin, b.side_margin, "spacing {i}");
    }
    let mut throughout = before.overlap_throughout.clone();
    throughout.push(41);
    assert_eq!(after.overlap_throughout, throughout);
    assert_eq!(after.overlap_count[41], 4);

    for (i, (a, b)) in ten.spacings.iter().zip(&ten_before.spacings).enumerate() {
        if i != 3 {
            assert_eq!(a.side_margin, b.side_margin, "spacing {i}");
        }
    }
    let old = ten_before.spacings[3].side_margin.unwrap();
    let new = ten.spacings[3].side_margin.unwrap();
    assert!(old > -0.08 && old < -0.07);
    assert!(new > -0.15 && new < -0.14);
    assert_eq!(ten.spacings[3].faintest_held_book, Some(41));
    assert_eq!(ten_before.separated_without[22], 2);
    assert_eq!(ten.separated_without[22], 1);
    assert_eq!(ten.overlap_count[41], 2);
}

fn day_forty_seven() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d47_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-seventh unbroken run, just after midnight on Wednesday, under a
/// day after day forty-six: 14,130 trades in 103.75 BTC, twice Tuesday's
/// count and volume at nearly the same hour.
#[test]
fn day_forty_seven_is_wednesday_small_hours_twice_forty_six() {
    let day_forty_six = day_forty_six();
    let day_forty_seven = day_forty_seven();
    let ticks: Vec<&Tick> = day_forty_seven.iter().flatten().collect();
    assert_eq!(ticks.len(), 14130);
    assert!(ticks.len() > 2 * day_forty_six.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_six = day_forty_six
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_six;
    assert!(gap > 22 * 3600 * 1_000_000_000 && gap < 23 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_six: f64 = day_forty_six.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 103.75 && volume < 103.76);
    assert!(volume > 2.0 * forty_six);
}

const FORTY_THREE: [&str; 43] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43", "d44",
    "d45", "d46", "d47",
];

/// The forty-third book leans faintly to the bid (+0.061) and flips from 2 s
/// on. Some starts lose it at every spacing from 0.5 s, the first book that
/// any start loses at 0.5 s.
#[test]
fn a_forty_third_book_flips_from_two_seconds() {
    let book = read_book("data/real/btc_usd_d47_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 464);
    assert!(sweep.full.avg_queue_imbalance > 0.06 && sweep.full.avg_queue_imbalance < 0.07);
    assert_eq!(sweep.sign_flips, 3);
    let kept: Vec<bool> = sweep.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(kept, [true, true, true, false, false, false]);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 3, 2, 2, 3]);
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 8, 8, 6, 5, 7]);
    for phase in [&four, &ten] {
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, false, false, false]);
    }

    let forty_three = book_grid_across(&full_rate_books(&FORTY_THREE), "BTC-USD", &GRID).unwrap();
    assert_eq!(forty_three.held_spacings, 1);
    let mut without = vec![1; 43];
    without[2] = 2;
    assert_eq!(forty_three.held_without, without);
}

/// `mean_overlap_depth` is how far below zero the typical overlap sits: 0.237
/// at four starts and 0.220 at ten, each under the deepest margin. At four
/// starts the forty-third book keeps 0.5 s at every start, moves no margin
/// and joins no overlap. At ten starts it is the first book to split
/// 0.5 s, the spacing every earlier book held at every start: nothing is held
/// everywhere any more, 0.5 s turns from marginless to a shallow overlap
/// (-0.044), five of six margins overlap, and the mean depth falls to 0.184,
/// since the new overlap is shallower than the others.
#[test]
fn the_mean_overlap_depth_falls_as_half_a_second_overlaps() {
    let books = full_rate_books(&FORTY_THREE);
    let ten_before = book_grid_phase_across(&books[..42], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..42], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for across in [&ten_before, &ten, &before, &after] {
        let depth = across.mean_overlap_depth.unwrap();
        let deepest = across
            .spacings
            .iter()
            .filter_map(|s| s.side_margin)
            .fold(f64::INFINITY, f64::min);
        assert!(depth > 0.0 && depth < -deepest);
        assert_eq!(across.separated_spacings, [0.25]);
    }

    // Four starts: the new book changes nothing that depends on the margins.
    let depth = after.mean_overlap_depth.unwrap();
    assert!(depth > 0.236 && depth < 0.237);
    assert_eq!(after.mean_overlap_depth, before.mean_overlap_depth);
    assert_eq!(after.held_spacings, 1);
    for (i, (a, b)) in after.spacings.iter().zip(&before.spacings).enumerate() {
        assert_eq!(a.side_margin, b.side_margin, "spacing {i}");
    }
    assert_eq!(after.overlap_count[42], 0);
    assert!(after.never_overlapped.contains(&42));

    // Ten starts: 0.5 s is split for the first time.
    let old = ten_before.mean_overlap_depth.unwrap();
    let new = ten.mean_overlap_depth.unwrap();
    assert!(old > 0.219 && old < 0.220);
    assert!(new > 0.184 && new < 0.185);
    assert_eq!(ten_before.held_spacings, 1);
    assert_eq!(ten_before.marginless_spacings, [0.5]);
    assert_eq!(ten_before.overlapped_spacing_share, Some(4.0 / 5.0));
    assert_eq!(ten.held_spacings, 0);
    assert_eq!(ten.first_phase_held_spacings, 1);
    let mut without = vec![0; 43];
    without[2] = 1;
    without[42] = 1;
    assert_eq!(ten.held_without, without);
    assert!(ten.marginless_spacings.is_empty());
    assert_eq!(ten.overlapped_spacings, [0.5, 1.0, 2.0, 5.0, 10.0]);
    assert_eq!(ten.overlapped_spacing_share, Some(5.0 / 6.0));
    let half = &ten.spacings[1];
    assert_eq!(half.split_by, [42]);
    assert!(half.lost_by.is_empty());
    assert_eq!(half.strongest_missed_book, Some(42));
    assert_eq!(half.faintest_held_book, Some(2));
    let margin = half.side_margin.unwrap();
    assert!(margin > -0.045 && margin < -0.044);
    for (i, (a, b)) in ten.spacings.iter().zip(&ten_before.spacings).enumerate() {
        if i != 1 {
            assert_eq!(a.side_margin, b.side_margin, "spacing {i}");
        }
    }
    assert_eq!(ten.margin_span, ten_before.margin_span);
    assert_eq!(ten.overlap_share, ten_before.overlap_share);
}

fn day_forty_eight() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d48_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-eighth unbroken run, Thursday early morning, under thirty hours
/// after day forty-seven: 8,460 trades in 38.49 BTC, fewer trades than
/// Wednesday's small hours and under two fifths of the volume.
#[test]
fn day_forty_eight_is_thursday_early_morning_quieter_than_forty_seven() {
    let day_forty_seven = day_forty_seven();
    let day_forty_eight = day_forty_eight();
    let ticks: Vec<&Tick> = day_forty_eight.iter().flatten().collect();
    assert_eq!(ticks.len(), 8460);
    assert!(ticks.len() < day_forty_seven.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_seven = day_forty_seven
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_seven;
    assert!(gap > 29 * 3600 * 1_000_000_000 && gap < 30 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_seven: f64 = day_forty_seven.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 38.48 && volume < 38.49);
    assert!(volume < 0.4 * forty_seven);
}

const FORTY_FOUR: [&str; 44] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43", "d44",
    "d45", "d46", "d47", "d48",
];

/// The forty-fourth book leans to the bid (+0.133) and flips only at 5 s,
/// where two of four starts and three of ten lose it; one of ten
/// also loses 10 s.
#[test]
fn a_forty_fourth_book_flips_only_at_five_seconds() {
    let book = read_book("data/real/btc_usd_d48_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 403);
    assert!(sweep.full.avg_queue_imbalance > 0.13 && sweep.full.avg_queue_imbalance < 0.14);
    assert_eq!(sweep.sign_flips, 1);
    let kept: Vec<bool> = sweep.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(kept, [true, true, true, true, false, true]);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 2, 4]);
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 7, 9]);
    for phase in [&four, &ten] {
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, true, false, true]);
    }

    let forty_four = book_grid_across(&full_rate_books(&FORTY_FOUR), "BTC-USD", &GRID).unwrap();
    assert_eq!(forty_four.held_spacings, 1);
    let mut without = vec![1; 44];
    without[2] = 2;
    assert_eq!(forty_four.held_without, without);
}

/// `shallowest_overlap_spacing` names the overlap nearest to separating. At
/// four starts that is a tie: 1 s and 2 s share the same margin (-0.072, the
/// same clearest lost and faintest kept sides), and the first, 1 s, is named.
/// At ten starts it is the 0.5 s overlap the forty-third book opened (-0.044),
/// under a seventh as deep as 10 s, the deepest. The forty-fourth book moves no
/// margin and so neither name; at four starts it joins every overlap.
#[test]
fn the_shallowest_overlap_is_a_tie_at_four_starts_and_half_a_second_at_ten() {
    let books = full_rate_books(&FORTY_FOUR);
    let ten_before = book_grid_phase_across(&books[..43], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..43], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (i, (a, b)) in new.spacings.iter().zip(&old.spacings).enumerate() {
            assert_eq!(a.side_margin, b.side_margin, "spacing {i}");
        }
        assert_eq!(
            new.shallowest_overlap_spacing,
            old.shallowest_overlap_spacing
        );
        let shallowest = new.shallowest_overlap_spacing.unwrap();
        assert!(new.overlapped_spacings.contains(&shallowest));
        assert_eq!(new.narrowest_margin_spacing, Some(10.0));
    }

    // Four starts: a tie between 1 s and 2 s, the first named.
    assert_eq!(after.shallowest_overlap_spacing, Some(1.0));
    let one = after.spacings[2].side_margin.unwrap();
    assert_eq!(after.spacings[3].side_margin, Some(one));
    assert!(one > -0.073 && one < -0.072);
    assert_eq!(before.overlap_throughout.len(), 8);
    assert_eq!(after.overlap_throughout.len(), 9);
    assert!(after.overlap_throughout.contains(&43));
    assert_eq!(after.overlap_count[43], 4);

    // Ten starts: the shallow 0.5 s overlap, far from the deepest.
    assert_eq!(ten.shallowest_overlap_spacing, Some(0.5));
    let half = ten.spacings[1].side_margin.unwrap();
    let deepest = ten.spacings[5].side_margin.unwrap();
    assert!(half > -0.045 && half < -0.044);
    assert!(7.0 * half > deepest);
    assert_eq!(ten.held_spacings, 0);
    assert_eq!(ten.overlap_count[43], 2);
    assert_eq!(ten_before.most_overlapped.len(), 19);
    assert_eq!(ten.most_overlapped.len(), 20);
}

fn day_forty_nine() -> Vec<Vec<Tick>> {
    (1..=6)
        .map(|i| {
            read_ticks(format!("data/real/btc_usd_d49_{i}.ndjson")).expect("real session must load")
        })
        .collect()
}

/// A forty-ninth unbroken run, Friday afternoon, over thirty-three hours after
/// day forty-eight: 23,775 trades in 290.62 BTC, nearly three times the trades
/// of Thursday's early morning and over seven times the volume.
#[test]
fn day_forty_nine_is_friday_afternoon_busier_than_forty_eight() {
    let day_forty_eight = day_forty_eight();
    let day_forty_nine = day_forty_nine();
    let ticks: Vec<&Tick> = day_forty_nine.iter().flatten().collect();
    assert_eq!(ticks.len(), 23775);
    assert!(ticks.len() > 2 * day_forty_eight.iter().flatten().count());
    for pair in ticks.windows(2) {
        assert_eq!(pair[1].trade_id, pair[0].trade_id + 1);
        assert!(pair[1].ts_ns >= pair[0].ts_ns);
    }
    let last_day_forty_eight = day_forty_eight
        .iter()
        .flatten()
        .map(|t| t.ts_ns)
        .max()
        .unwrap();
    let gap = ticks[0].ts_ns - last_day_forty_eight;
    assert!(gap > 33 * 3600 * 1_000_000_000 && gap < 34 * 3600 * 1_000_000_000);
    let volume: f64 = ticks.iter().map(|t| t.size).sum();
    let forty_eight: f64 = day_forty_eight.iter().flatten().map(|t| t.size).sum();
    assert!(volume > 290.61 && volume < 290.62);
    assert!(volume > 7.0 * forty_eight);
}

const FORTY_FIVE: [&str; 45] = [
    "d5", "d6", "d7", "d8", "d9", "d10", "d11", "d12", "d13", "d14", "d15", "d16", "d17", "d18",
    "d19", "d20", "d21", "d22", "d23", "d24", "d25", "d26", "d27", "d28", "d29", "d30", "d31",
    "d32", "d33", "d34", "d35", "d36", "d37", "d38", "d39", "d40", "d41", "d42", "d43", "d44",
    "d45", "d46", "d47", "d48", "d49",
];

/// The forty-fifth book leans to the bid (+0.336) and flips only at 5 s,
/// where two of four starts and three of ten lose it; two of four and two of
/// ten also lose 10 s.
#[test]
fn a_forty_fifth_book_flips_only_at_five_seconds() {
    let book = read_book("data/real/btc_usd_d49_book_full.ndjson").unwrap();
    let sweep = book_grid_sweep(&book, "BTC-USD", &GRID).unwrap();
    assert_eq!(sweep.full.snapshots, 487);
    assert!(sweep.full.avg_queue_imbalance > 0.33 && sweep.full.avg_queue_imbalance < 0.34);
    assert_eq!(sweep.sign_flips, 1);
    let kept: Vec<bool> = sweep.rows.iter().map(|r| r.queue_sign_kept).collect();
    assert_eq!(kept, [true, true, true, true, false, true]);
    let four = book_grid_phase(&book, "BTC-USD", &GRID, 4).unwrap();
    let kept: Vec<usize> = four.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [4, 4, 4, 4, 2, 2]);
    let ten = book_grid_phase(&book, "BTC-USD", &GRID, 10).unwrap();
    let kept: Vec<usize> = ten.spacings.iter().map(|s| s.sign_kept_phases).collect();
    assert_eq!(kept, [10, 10, 10, 10, 7, 8]);
    for phase in [&four, &ten] {
        let first: Vec<bool> = phase.spacings.iter().map(|s| s.first_phase_kept).collect();
        assert_eq!(first, [true, true, true, true, false, true]);
    }

    let forty_five = book_grid_across(&full_rate_books(&FORTY_FIVE), "BTC-USD", &GRID).unwrap();
    assert_eq!(forty_five.held_spacings, 1);
    let mut without = vec![1; 45];
    without[2] = 2;
    assert_eq!(forty_five.held_without, without);
}

/// `shallowest_overlap_margin` says how far the overlap nearest to separating
/// is from separating: -0.072 at four starts, -0.044 at ten. Both are over five
/// times further below zero than the one separated spacing, 0.25 s, is above
/// it (+0.0075), so no overlap is close to separating by that measure. The
/// forty-fifth book moves no margin; it joins the 5 s and 10 s overlaps at
/// both start counts.
#[test]
fn the_nearest_overlap_is_over_five_times_further_from_separating_than_the_separation() {
    let books = full_rate_books(&FORTY_FIVE);
    let ten_before = book_grid_phase_across(&books[..44], "BTC-USD", &GRID, 10).unwrap();
    let ten = book_grid_phase_across(&books, "BTC-USD", &GRID, 10).unwrap();
    let before = book_grid_phase_across(&books[..44], "BTC-USD", &GRID, 4).unwrap();
    let after = book_grid_phase_across(&books, "BTC-USD", &GRID, 4).unwrap();
    for (new, old) in [(&ten, &ten_before), (&after, &before)] {
        for (i, (a, b)) in new.spacings.iter().zip(&old.spacings).enumerate() {
            assert_eq!(a.side_margin, b.side_margin, "spacing {i}");
        }
        assert_eq!(new.shallowest_overlap_margin, old.shallowest_overlap_margin);
        let shallowest = new.shallowest_overlap_margin.unwrap();
        let named = new.shallowest_overlap_spacing.unwrap();
        let at = new.spacings.iter().find(|s| s.every_s == named).unwrap();
        assert_eq!(at.side_margin, Some(shallowest));
        assert_eq!(new.separated_spacings, [0.25]);
        let separated = new.spacings[0].side_margin.unwrap();
        assert!(separated > 0.0075 && separated < 0.0076);
        assert!(-shallowest > 5.0 * separated);
        let joined: Vec<f64> = new
            .spacings
            .iter()
            .filter(|s| s.overlap_books.contains(&44))
            .map(|s| s.every_s)
            .collect();
        assert_eq!(joined, [5.0, 10.0]);
        assert_eq!(new.overlap_count[44], 2);
    }
    let four = after.shallowest_overlap_margin.unwrap();
    assert!(four > -0.073 && four < -0.072);
    let half = ten.shallowest_overlap_margin.unwrap();
    assert!(half > -0.045 && half < -0.044);
    assert_eq!(after.overlap_throughout.len(), 9);
    assert_eq!(ten_before.most_overlapped.len(), 20);
    assert_eq!(ten.most_overlapped.len(), 21);
}
