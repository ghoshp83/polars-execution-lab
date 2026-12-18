use xexec::grid::{book_grid_across, book_grid_phase, book_grid_phase_across, book_grid_sweep};
use xexec::model::BookLevel;

const S: i64 = 1_000_000_000;

fn bl(ts_ns: i64, side: &str, price: f64, size: f64) -> BookLevel {
    BookLevel {
        ts_ns,
        product: "BTC-USD".into(),
        side: side.into(),
        level: 0,
        price,
        size,
    }
}

/// Five one-level snapshots a second apart. The ask-heavy ones (0 s, 2 s) sit
/// at a 0.1 spread and the bid-heavy ones (1 s, 3 s, 4 s) at 1.0, so at full
/// rate the queue rests on the bid (+0.1) and the spread averages 0.64.
fn book() -> Vec<BookLevel> {
    let ask_heavy = |t| [bl(t, "bid", 100.9, 1.0), bl(t, "ask", 101.0, 3.0)];
    let bid_heavy = |t| [bl(t, "bid", 100.0, 3.0), bl(t, "ask", 101.0, 1.0)];
    [
        ask_heavy(0),
        bid_heavy(S),
        ask_heavy(2 * S),
        bid_heavy(3 * S),
        bid_heavy(4 * S),
    ]
    .concat()
}

#[test]
fn a_grid_keeps_the_first_snapshot_and_each_one_a_step_after_the_last_kept() {
    let sweep = book_grid_sweep(&book(), "BTC-USD", &[1.0, 2.0, 10.0]).unwrap();
    assert_eq!(sweep.full.snapshots, 5);
    let kept: Vec<usize> = sweep.rows.iter().map(|r| r.snapshots).collect();
    assert_eq!(kept, [5, 3, 1]);
    // A one-second grid over a book recorded a second apart keeps all of it.
    let one = &sweep.rows[0];
    assert_eq!(one.avg_spread, sweep.full.avg_spread);
    assert_eq!(one.avg_queue_imbalance, sweep.full.avg_queue_imbalance);
    assert_eq!(one.spread_ratio, 1.0);
}

#[test]
fn a_grid_that_lands_on_one_kind_of_touch_moves_the_queue_to_the_other_side() {
    let sweep = book_grid_sweep(&book(), "BTC-USD", &[1.0, 2.0]).unwrap();
    assert!((sweep.full.avg_queue_imbalance - 0.1).abs() < 1e-8);
    assert!((sweep.full.avg_spread - 0.64).abs() < 1e-8);
    // Two seconds lands on 0 s, 2 s and 4 s: two ask-heavy, one bid-heavy.
    let two = &sweep.rows[1];
    assert!((two.avg_queue_imbalance + 1.0 / 6.0).abs() < 1e-8);
    assert!(!two.queue_sign_kept);
    assert!((two.spread_ratio - 0.625).abs() < 1e-8);
    // The depth summed over the one level is the same either way.
    assert!((two.avg_bid_depth + two.avg_ask_depth - 4.0).abs() < 1e-8);
    assert_eq!(sweep.sign_flips, 1);
}

#[test]
fn a_grid_spacing_must_be_positive() {
    for grid in [vec![], vec![0.0], vec![1.0, -2.0]] {
        assert!(
            book_grid_sweep(&book(), "BTC-USD", &grid).is_err(),
            "{grid:?}"
        );
    }
}

/// Five bid-heavy snapshots: the queue rests on the bid at every spacing.
fn steady_book() -> Vec<BookLevel> {
    (0..5)
        .flat_map(|i| [bl(i * S, "bid", 100.0, 3.0), bl(i * S, "ask", 101.0, 1.0)])
        .collect()
}

#[test]
fn a_spacing_holds_across_books_only_when_every_book_keeps_its_queue_side() {
    let across = book_grid_across(&[book(), steady_book()], "BTC-USD", &[1.0, 2.0]).unwrap();
    assert_eq!(across.books.len(), 2);
    let one = &across.spacings[0];
    assert_eq!(one.sign_kept_books, 2);
    assert_eq!((one.spread_ratio_min, one.spread_ratio_max), (1.0, 1.0));
    assert_eq!(one.imbalance_drift_max, 0.0);
    // At two seconds the first book flips and the steady one does not.
    let two = &across.spacings[1];
    assert_eq!(two.sign_kept_books, 1);
    assert!((two.spread_ratio_min - 0.625).abs() < 1e-8);
    assert_eq!(two.spread_ratio_max, 1.0);
    let first = &across.books[0];
    let drift = (first.rows[1].avg_depth_imbalance - first.full.avg_depth_imbalance).abs();
    assert!((two.imbalance_drift_max - drift).abs() < 1e-8);
    assert!(two.imbalance_drift_max > 0.0);
    assert_eq!(across.held_spacings, 1);
    // Leaving out the flipping book frees its spacing; leaving out the steady
    // one frees nothing.
    assert_eq!(across.held_without, vec![2, 1]);
}

#[test]
fn each_spacing_names_the_books_that_lose_their_queue_side() {
    let across = book_grid_across(&[book(), steady_book()], "BTC-USD", &[1.0, 2.0]).unwrap();
    assert!(across.spacings[0].sign_lost_by.is_empty());
    assert_eq!(across.spacings[1].sign_lost_by, vec![0]);
    // The names follow input order, not the book: swap them and the index moves.
    let swapped = book_grid_across(&[steady_book(), book()], "BTC-USD", &[1.0, 2.0]).unwrap();
    assert_eq!(swapped.spacings[1].sign_lost_by, vec![1]);
    // Kept and lost partition the books at every spacing.
    for s in across.spacings.iter().chain(&swapped.spacings) {
        assert_eq!(s.sign_kept_books + s.sign_lost_by.len(), 2);
    }
}

#[test]
fn a_grid_across_books_needs_two_of_them() {
    assert!(book_grid_across(&[book()], "BTC-USD", &[1.0]).is_err());
    assert!(book_grid_across(&[], "BTC-USD", &[1.0]).is_err());
}

#[test]
fn a_grid_spacing_must_be_finite_and_listed_once() {
    // Infinity used to pass here and saturate, while Python overflowed on it.
    for grid in [vec![f64::INFINITY], vec![f64::NAN], vec![1.0, 2.0, 1.0]] {
        assert!(
            book_grid_sweep(&book(), "BTC-USD", &grid).is_err(),
            "{grid:?}"
        );
    }
    // A repeat would be counted twice as held.
    assert!(book_grid_across(&[book(), steady_book()], "BTC-USD", &[1.0, 1.0]).is_err());
}

#[test]
fn where_a_grid_starts_can_decide_which_side_the_queue_reports() {
    let phase = book_grid_phase(&book(), "BTC-USD", &[2.0], 2).unwrap();
    let two = &phase.spacings[0];
    // From 0 s it lands on 0, 2, 4 (-1/6); from 1 s on 1, 3 (+0.5). Same book.
    assert_eq!(two.phases_run, 2);
    assert_eq!((two.snapshots_min, two.snapshots_max), (2, 3));
    assert_eq!(two.sign_kept_phases, 1);
    assert!(!two.first_phase_kept);
    assert!((two.queue_imbalance_min + 1.0 / 6.0).abs() < 1e-8);
    assert!((two.queue_imbalance_max - 0.5).abs() < 1e-8);
    assert_eq!(
        (
            phase.held_spacings,
            phase.lost_spacings,
            phase.split_spacings
        ),
        (0, 0, 1)
    );
}

#[test]
fn the_first_start_is_the_grid_book_grid_runs() {
    let grid = [1.0, 2.0, 3.0];
    let phase = book_grid_phase(&book(), "BTC-USD", &grid, 3).unwrap();
    let sweep = book_grid_sweep(&book(), "BTC-USD", &grid).unwrap();
    for (p, r) in phase.spacings.iter().zip(&sweep.rows) {
        assert_eq!(p.first_phase_kept, r.queue_sign_kept);
    }
    assert_eq!(phase.full.avg_spread, sweep.full.avg_spread);
}

#[test]
fn a_start_past_the_end_of_the_book_is_left_out_and_the_counts_partition() {
    // At 10 s and five starts, offsets 2 s and 4 s still land on a 4 s book; 6 s
    // and 8 s fall past its end and keep nothing.
    let phase = book_grid_phase(&book(), "BTC-USD", &[1.0, 10.0], 5).unwrap();
    assert_eq!(phase.spacings[1].phases_run, 3);
    assert_eq!(phase.spacings[1].snapshots_max, 1);
    assert_eq!(
        phase.held_spacings + phase.lost_spacings + phase.split_spacings,
        2
    );
    let steady = book_grid_phase(&steady_book(), "BTC-USD", &[1.0, 2.0], 4).unwrap();
    assert_eq!(steady.held_spacings, 2);
    assert_eq!((steady.lost_spacings, steady.split_spacings), (0, 0));
}

#[test]
fn a_phase_sweep_needs_two_starts_and_a_clean_grid() {
    for phases in [0, 1] {
        assert!(book_grid_phase(&book(), "BTC-USD", &[1.0], phases).is_err());
    }
    assert!(book_grid_phase(&book(), "BTC-USD", &[], 2).is_err());
    assert!(book_grid_phase(&book(), "BTC-USD", &[f64::INFINITY], 2).is_err());
}

/// Bid-heavy at 0 s, 3 s and 4 s, ask-heavy at 1 s and 2 s: +0.1 at full rate.
/// A two-second grid from 0 s lands on 0, 2, 4 (+1/6) and keeps the bid; from
/// 1 s it lands on 1, 3 (exactly 0) and keeps neither side.
fn kept_at_start_book() -> Vec<BookLevel> {
    let ask_heavy = |t| [bl(t, "bid", 100.9, 1.0), bl(t, "ask", 101.0, 3.0)];
    let bid_heavy = |t| [bl(t, "bid", 100.0, 3.0), bl(t, "ask", 101.0, 1.0)];
    [
        bid_heavy(0),
        ask_heavy(S),
        ask_heavy(2 * S),
        bid_heavy(3 * S),
        bid_heavy(4 * S),
    ]
    .concat()
}

#[test]
fn a_spacing_holds_across_books_only_when_every_start_on_every_book_keeps_it() {
    let across =
        book_grid_phase_across(&[book(), steady_book()], "BTC-USD", &[1.0, 2.0], 2).unwrap();
    assert_eq!(across.books.len(), 2);
    let one = &across.spacings[0];
    assert_eq!(one.held_books, 2);
    assert!(one.lost_by.is_empty() && one.split_by.is_empty());
    // At two seconds the first book splits: lost from 0 s, kept from 1 s.
    let two = &across.spacings[1];
    assert_eq!((two.held_books, two.first_phase_books), (1, 1));
    assert_eq!(two.split_by, vec![0]);
    assert!(two.lost_by.is_empty());
    assert_eq!(across.held_spacings, 1);
    assert_eq!(across.held_without, vec![2, 1]);
    // Held, lost and split partition the books at every spacing.
    for s in &across.spacings {
        assert_eq!(s.held_books + s.lost_by.len() + s.split_by.len(), 2);
    }
}

#[test]
fn a_spacing_held_at_the_first_start_on_every_book_can_still_split() {
    let books = [kept_at_start_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    // book-grid-across reads only the first start and calls the spacing held.
    let first = book_grid_across(&books, "BTC-USD", &[2.0]).unwrap();
    assert_eq!(first.held_spacings, 1);
    assert_eq!(across.first_phase_held_spacings, first.held_spacings);
    // Started from 1 s, the grid loses the first book's side.
    assert_eq!(across.held_spacings, 0);
    assert_eq!(across.spacings[0].split_by, vec![0]);
}

#[test]
fn a_split_spacing_counts_the_starts_that_keep_it_over_every_book() {
    let books = [kept_at_start_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    // Split, not lost: the first book keeps one start of two, the steady book both.
    assert_eq!(s.held_books, 1);
    assert_eq!((s.kept_starts, s.starts_run), (3, 4));
    let per_book: usize = across
        .books
        .iter()
        .map(|b| b.spacings[0].sign_kept_phases)
        .sum();
    assert_eq!(s.kept_starts, per_book);
}

#[test]
fn the_weakest_book_is_named_and_a_tie_names_the_first() {
    // The steady book misses nothing, so the miss belongs to the second book.
    let books = [steady_book(), kept_at_start_book()];
    let s = &book_grid_phase_across(&books, "BTC-USD", &[2.0], 2)
        .unwrap()
        .spacings[0];
    assert_eq!((s.most_missed, s.most_missed_book), (1, 1));
    // Two equally weak books: input order decides, not the last one seen.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let s = &book_grid_phase_across(&books, "BTC-USD", &[2.0], 2)
        .unwrap()
        .spacings[0];
    assert_eq!((s.most_missed, s.most_missed_book), (1, 0));
}

#[test]
fn a_lone_weak_book_leaves_a_gap_and_two_weak_books_tie() {
    // Only the second book misses, so nothing is left for the rest.
    let books = [steady_book(), kept_at_start_book()];
    let s = &book_grid_phase_across(&books, "BTC-USD", &[2.0], 2)
        .unwrap()
        .spacings[0];
    assert_eq!((s.most_missed, s.next_most_missed), (1, 0));
    // Two equally weak books: the runner-up misses as often as the weakest.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let s = &book_grid_phase_across(&books, "BTC-USD", &[2.0], 2)
        .unwrap()
        .spacings[0];
    assert_eq!((s.most_missed, s.next_most_missed), (1, 1));
}

#[test]
fn setting_the_weakest_book_aside_takes_only_its_own_misses() {
    // A lone weak book: the rest keep every start they run.
    let books = [steady_book(), kept_at_start_book()];
    let s = &book_grid_phase_across(&books, "BTC-USD", &[2.0], 2)
        .unwrap()
        .spacings[0];
    assert_eq!((s.kept_without_weakest, s.run_without_weakest), (2, 2));
    assert_eq!(s.starts_run - s.run_without_weakest, 2);
    // A tie: the first book is set aside, the second's miss stays behind.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let s = &book_grid_phase_across(&books, "BTC-USD", &[2.0], 2)
        .unwrap()
        .spacings[0];
    assert_eq!((s.kept_without_weakest, s.run_without_weakest), (1, 2));
    assert_eq!(
        s.run_without_weakest - s.kept_without_weakest,
        s.next_most_missed
    );
}

#[test]
fn half_the_misses_take_one_weak_book_or_several_even_ones() {
    let half = |books: &[Vec<xexec::model::BookLevel>]| {
        book_grid_phase_across(books, "BTC-USD", &[2.0], 2)
            .unwrap()
            .spacings[0]
            .half_missed_by
    };
    // Nothing missed: no book is needed to account for it.
    assert_eq!(half(&[steady_book(), steady_book()]), 0);
    // One weak book carries every miss.
    assert_eq!(half(&[steady_book(), kept_at_start_book()]), 1);
    // Three books missing one start each: one is a third, two are past half.
    let even = [
        kept_at_start_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    assert_eq!(half(&even), 2);
}

#[test]
fn the_strongest_side_missed_is_the_clearest_full_rate_side_a_grid_loses() {
    // Nothing missed: no side was lost, however clear.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].strongest_side_missed, 0.0);
    // Only the second book misses, so only its full-rate side counts, not the
    // steady book's, however clear that one is.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let lost = across.books[1].full.avg_queue_imbalance.abs();
    assert!(lost > 0.0);
    assert_eq!(across.spacings[0].strongest_side_missed, lost);
}

#[test]
fn the_faintest_side_held_is_the_weakest_full_rate_side_a_grid_keeps() {
    // Only the steady book keeps every start, so only its side counts, not the
    // missing book's, however faint that one is.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let kept = across.books[0].full.avg_queue_imbalance.abs();
    assert!(kept > 0.0);
    assert_eq!(across.spacings[0].held_books, 1);
    assert_eq!(across.spacings[0].faintest_side_held, kept);
    // No book held: there is no side kept to report.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].held_books, 0);
    assert_eq!(across.spacings[0].faintest_side_held, 0.0);
}

#[test]
fn held_no_clearer_counts_the_kept_books_a_lost_side_outshines() {
    // Nothing missed: no lost side to outshine a kept one.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].held_books, 2);
    assert_eq!(across.spacings[0].strongest_side_missed, 0.0);
    assert_eq!(across.spacings[0].held_no_clearer, 0);
    // One kept, one missed: the kept book counts only if its side is no clearer
    // than the missed one's, and then side strength does not separate them.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    let kept = across.books[0].full.avg_queue_imbalance.abs();
    let lost = across.books[1].full.avg_queue_imbalance.abs();
    assert_eq!(s.held_no_clearer, usize::from(kept <= lost));
    assert_eq!(
        s.held_no_clearer == 0,
        s.faintest_side_held > s.strongest_side_missed
    );
    // No book held: nothing to count.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].held_no_clearer, 0);
}

#[test]
fn missed_no_fainter_counts_the_lost_books_a_kept_side_does_not_outshine() {
    // Nothing missed: no lost book to count.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].missed_no_fainter, 0);
    // One kept, one missed: the missed book counts only if its side is at least
    // as clear as the kept one's -- the same overlap held_no_clearer counts.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    let kept = across.books[0].full.avg_queue_imbalance.abs();
    let lost = across.books[1].full.avg_queue_imbalance.abs();
    assert_eq!(s.missed_no_fainter, usize::from(lost >= kept));
    assert_eq!(s.missed_no_fainter == 0, s.held_no_clearer == 0);
    // No book held: no kept side to compare with, so 0 rather than every book.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].held_books, 0);
    assert_eq!(across.spacings[0].missed_no_fainter, 0);
}

#[test]
fn strongest_missed_book_names_the_book_whose_lost_side_is_clearest() {
    // Nothing missed: no book to name, rather than book 0.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].strongest_missed_book, None);
    // One kept, one missed: the missed book is named even though it is second.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].strongest_missed_book, Some(1));
    // Two identical missed books: the first of the tie, and its side is the
    // strongest_side_missed the spacing reports.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.strongest_missed_book, Some(0));
    assert_eq!(
        across.books[0].full.avg_queue_imbalance.abs(),
        s.strongest_side_missed
    );
}

#[test]
fn faintest_held_book_names_the_book_whose_kept_side_is_faintest() {
    // Nothing held: no book to name, rather than book 0.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].faintest_held_book, None);
    // One missed, one kept: the held book is named even though it is second.
    let books = [kept_at_start_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].faintest_held_book, Some(1));
    // Two identical held books: the first of the tie, and its side is the
    // faintest_side_held the spacing reports.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.faintest_held_book, Some(0));
    assert_eq!(
        across.books[0].full.avg_queue_imbalance.abs(),
        s.faintest_side_held
    );
}

#[test]
fn most_missed_side_is_the_side_of_the_book_losing_the_most_starts() {
    // Nothing missed: no side to report, rather than book 0's.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].most_missed_side, None);
    // One book misses: its own side, never above the clearest side lost.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.most_missed_book, 1);
    assert_eq!(
        s.most_missed_side,
        Some(across.books[1].full.avg_queue_imbalance.abs())
    );
    assert!(s.most_missed_side.unwrap() <= s.strongest_side_missed);
}

#[test]
fn faintest_side_missed_is_the_low_end_of_the_sides_lost() {
    // Nothing missed: no faintest lost side, rather than 0.0.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].faintest_side_missed, None);
    // One book misses: both ends of the range are its side.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.faintest_side_missed, Some(s.strongest_side_missed));
    assert!(s.faintest_side_missed <= s.most_missed_side);
}

#[test]
fn strongest_side_held_is_the_high_end_of_the_sides_kept() {
    // No book held: no strongest kept side, rather than 0.0.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].held_books, 0);
    assert_eq!(across.spacings[0].strongest_side_held, None);
    // One book held: both ends of the kept range are its side.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.held_books, 1);
    assert_eq!(s.strongest_side_held, Some(s.faintest_side_held));
}

#[test]
fn faintest_missed_book_names_the_book_whose_lost_side_is_faintest() {
    // Nothing missed: no book to name, rather than book 0.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].faintest_missed_book, None);
    // One kept, one missed: the missed book is named even though it is second.
    let books = [steady_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].faintest_missed_book, Some(1));
    // Two identical missed books: the first of the tie, carrying the
    // faintest_side_missed the spacing reports.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.faintest_missed_book, Some(0));
    assert_eq!(
        Some(across.books[0].full.avg_queue_imbalance.abs()),
        s.faintest_side_missed
    );
}

#[test]
fn strongest_held_book_names_the_book_whose_kept_side_is_clearest() {
    // No book held: no book to name, rather than book 0.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].strongest_held_book, None);
    // One missed, one kept: the kept book is named even though it is second.
    let books = [kept_at_start_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].strongest_held_book, Some(1));
    // Two identical held books: the first of the tie, carrying the
    // strongest_side_held the spacing reports.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    assert_eq!(s.strongest_held_book, Some(0));
    assert_eq!(
        Some(across.books[0].full.avg_queue_imbalance.abs()),
        s.strongest_side_held
    );
}

#[test]
fn side_margin_is_the_gap_between_the_faintest_kept_and_clearest_lost_sides() {
    // Nothing held, or nothing missed: no gap to measure, rather than 0.0.
    let books = [kept_at_start_book(), kept_at_start_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].side_margin, None);
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    assert_eq!(across.spacings[0].side_margin, None);
    // One lost, one kept: the faintest kept side less the clearest lost one,
    // above zero exactly when side strength separates them.
    let books = [kept_at_start_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[2.0], 2).unwrap();
    let s = &across.spacings[0];
    let m = s.side_margin.unwrap();
    assert_eq!(m, s.faintest_side_held - s.strongest_side_missed);
    assert_eq!(m > 0.0, s.held_no_clearer == 0);
}

#[test]
fn widest_margin_spacing_names_the_first_spacing_with_the_largest_margin() {
    // No margin anywhere: no spacing to name, rather than the first one.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.widest_margin_spacing, None);
    // Otherwise it is a spacing whose margin no other spacing beats, and the
    // first of a tie.
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let margins: Vec<_> = across.spacings.iter().map(|s| s.side_margin).collect();
    let widest = margins
        .iter()
        .flatten()
        .cloned()
        .fold(f64::NEG_INFINITY, f64::max);
    let first = margins.iter().position(|m| *m == Some(widest));
    assert_eq!(
        across.widest_margin_spacing,
        first.map(|i| across.spacings[i].every_s)
    );
}

#[test]
fn separated_spacings_are_exactly_those_where_no_kept_side_is_fainter_than_a_lost_one() {
    // No book misses anywhere: there is nothing to separate from.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert!(across.separated_spacings.is_empty());
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let expected: Vec<f64> = across
        .spacings
        .iter()
        .filter(|s| s.side_margin.is_some() && s.held_no_clearer == 0)
        .map(|s| s.every_s)
        .collect();
    assert_eq!(across.separated_spacings, expected);
    // A separated spacing has a margin, so the widest one is named.
    if !across.separated_spacings.is_empty() {
        assert!(across.widest_margin_spacing.is_some());
    }
}

#[test]
fn separated_without_matches_the_sweep_rerun_with_each_book_removed() {
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let grid = [0.5, 1.0, 2.0];
    let across = book_grid_phase_across(&books, "BTC-USD", &grid, 2).unwrap();
    assert_eq!(across.separated_without.len(), books.len());
    for (out, &separated) in across.separated_without.iter().enumerate() {
        let mut rest = books.to_vec();
        rest.remove(out);
        let rerun = book_grid_phase_across(&rest, "BTC-USD", &grid, 2).unwrap();
        assert_eq!(separated, rerun.separated_spacings.len());
    }
    // With two books, one left alone cannot be both kept and lost.
    let across = book_grid_phase_across(&books[..2], "BTC-USD", &grid, 2).unwrap();
    assert_eq!(across.separated_without, [0, 0]);
}

#[test]
fn separated_throughout_needs_two_kept_and_two_lost_books() {
    // At two seconds `book()` is lost (side 0.1) and `steady_book()` kept (0.5),
    // so every mix of them is separated there. Only with two of each does it
    // stay separated whichever book is left out.
    let grid = [1.0, 2.0];
    for (books, expected) in [
        (
            vec![book(), book(), steady_book(), steady_book()],
            vec![2.0],
        ),
        (vec![book(), steady_book(), steady_book()], vec![]),
        (vec![book(), book(), steady_book()], vec![]),
    ] {
        let across = book_grid_phase_across(&books, "BTC-USD", &grid, 2).unwrap();
        assert_eq!(across.separated_spacings, [2.0]);
        assert_eq!(across.separated_throughout, expected);
        // Checked against the sweep rerun with each book removed.
        let mut survivors = across.separated_spacings.clone();
        for out in 0..books.len() {
            let mut rest = books.clone();
            rest.remove(out);
            let rerun = book_grid_phase_across(&rest, "BTC-USD", &grid, 2).unwrap();
            survivors.retain(|s| rerun.separated_spacings.contains(s));
        }
        assert_eq!(across.separated_throughout, survivors);
    }
}

/// `book()` with a clearer side: 0.16 at full rate, still lost at two seconds.
fn clearer_lost_book() -> Vec<BookLevel> {
    let mut rows = book();
    for r in rows.iter_mut().filter(|r| r.size == 3.0) {
        r.size = 9.0;
    }
    rows
}

/// `steady_book()` with a side of 0.12: between the two lost books' sides.
fn fainter_kept_book() -> Vec<BookLevel> {
    let mut rows = steady_book();
    for r in rows.iter_mut().filter(|r| r.size == 3.0) {
        r.size = 1.28;
    }
    rows
}

#[test]
fn separated_only_without_names_each_book_that_alone_is_the_overlap() {
    // At two seconds the sides lost are 0.1 and 0.16, those kept 0.12 and 0.5.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    let grid = [1.0, 2.0];
    for (books, expected) in [
        // Either end of the overlap is enough on its own.
        (vec![&lost, &clear_lost, &faint_kept, &kept], vec![1, 2]),
        // No second kept book: only the lost end can go.
        (vec![&lost, &clear_lost, &faint_kept], vec![1]),
        // No second lost book: only the kept end can go.
        (vec![&clear_lost, &faint_kept, &kept], vec![1]),
        // Two books at each end: no single one is the whole overlap.
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![],
        ),
        // One kept and one lost: leaving either out leaves no margin.
        (vec![&clear_lost, &faint_kept], vec![]),
        // Already separated, so nothing has to be left out.
        (vec![&lost, &lost, &kept, &kept], vec![]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &grid, 2).unwrap();
        // Every book is kept at one second: no margin, so nothing to separate.
        assert_eq!(across.spacings[0].side_margin, None);
        assert!(across.spacings[0].separated_only_without.is_empty());
        assert_eq!(across.spacings[1].separated_only_without, expected);
        if books.len() > 2 && across.separated_spacings.is_empty() {
            // Checked against the sweep rerun with each book removed.
            for out in 0..books.len() {
                let mut rest = books.clone();
                rest.remove(out);
                let rerun = book_grid_phase_across(&rest, "BTC-USD", &grid, 2).unwrap();
                assert_eq!(rerun.separated_spacings == [2.0], expected.contains(&out));
            }
        }
    }
}

#[test]
fn overlap_books_names_every_book_inside_the_overlap() {
    // At two seconds the sides lost are 0.1 and 0.16, those kept 0.12 and 0.5:
    // the overlap runs from 0.12 to 0.16.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    let grid = [1.0, 2.0];
    for (books, expected) in [
        // One book at each end of the overlap; the faint lost and the clear
        // kept sides are outside it.
        (vec![&lost, &clear_lost, &faint_kept, &kept], vec![1, 2]),
        (vec![&lost, &clear_lost, &faint_kept], vec![1, 2]),
        // Two books at each end: all four are inside, though no single one
        // left out would separate the spacing.
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![1, 2, 3, 4],
        ),
        (vec![&clear_lost, &faint_kept], vec![0, 1]),
        // Already separated: no overlap.
        (vec![&lost, &lost, &kept, &kept], vec![]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &grid, 2).unwrap();
        // Every book is kept at one second: no margin, so no overlap.
        assert!(across.spacings[0].overlap_books.is_empty());
        let two = &across.spacings[1];
        assert_eq!(two.overlap_books, expected);
        if !expected.is_empty() {
            assert!(two.side_margin.unwrap() <= 0.0);
            assert_eq!(
                two.overlap_books.len(),
                two.held_no_clearer + two.missed_no_fainter
            );
        }
        for out in &two.separated_only_without {
            assert!(two.overlap_books.contains(out));
        }
    }
}

#[test]
fn overlap_throughout_names_the_books_inside_every_overlap() {
    // At two seconds the sides lost are 0.1 and 0.16, those kept 0.12 and 0.5;
    // at one second every book is kept, so two seconds is the only overlap.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    for (books, expected) in [
        (vec![&lost, &clear_lost, &faint_kept, &kept], vec![1, 2]),
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![1, 2, 3, 4],
        ),
        // Already separated: nowhere overlaps, so no book is named.
        (vec![&lost, &lost, &kept, &kept], vec![]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &[1.0, 2.0], 2).unwrap();
        assert_eq!(across.overlap_throughout, expected);
        assert_eq!(across.overlap_throughout, across.spacings[1].overlap_books);
        // One second alone has no margin: nothing overlaps, nothing is named,
        // though the books that overlap at two seconds are all there.
        let one = book_grid_phase_across(&books, "BTC-USD", &[1.0], 2).unwrap();
        assert!(one.spacings[0].side_margin.is_none());
        assert!(one.overlap_throughout.is_empty());
    }
}

#[test]
fn overlap_count_says_how_many_overlaps_each_book_is_inside() {
    // Two seconds is the only overlap (sides lost 0.1 and 0.16, kept 0.12 and
    // 0.5), so a book counts one if it is inside it and none otherwise.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    for (books, expected) in [
        (
            vec![&lost, &clear_lost, &faint_kept, &kept],
            vec![0, 1, 1, 0],
        ),
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![0, 1, 1, 1, 1, 0],
        ),
        // Already separated: no overlap, so every book counts none.
        (vec![&lost, &lost, &kept, &kept], vec![0, 0, 0, 0]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &[1.0, 2.0], 2).unwrap();
        assert_eq!(across.overlap_count, expected);
        // The books inside every overlap are exactly those counted in all of them.
        let overlaps = across
            .spacings
            .iter()
            .filter(|s| s.side_margin.is_some_and(|m| m <= 0.0))
            .count();
        let everywhere: Vec<usize> = (0..books.len())
            .filter(|&j| overlaps > 0 && across.overlap_count[j] == overlaps)
            .collect();
        assert_eq!(everywhere, across.overlap_throughout);
        // One second alone has no margin: nothing overlaps, every count is zero.
        let one = book_grid_phase_across(&books, "BTC-USD", &[1.0], 2).unwrap();
        assert_eq!(one.overlap_count, vec![0; books.len()]);
    }
}

#[test]
fn most_overlapped_names_the_books_with_the_highest_overlap_count() {
    // Two seconds is the only overlap, so the books inside it are the most
    // overlapped, and with nothing overlapping no book is.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    for (books, expected) in [
        (vec![&lost, &clear_lost, &faint_kept, &kept], vec![1, 2]),
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![1, 2, 3, 4],
        ),
        (vec![&lost, &lost, &kept, &kept], vec![]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &[1.0, 2.0], 2).unwrap();
        assert_eq!(across.most_overlapped, expected);
        // Every book named has the top count, and no book left out has it.
        let top = across.overlap_count.iter().copied().max().unwrap();
        for (j, &c) in across.overlap_count.iter().enumerate() {
            assert_eq!(across.most_overlapped.contains(&j), top > 0 && c == top);
        }
        // Whenever some book is inside every overlap, those are the most overlapped.
        if !across.overlap_throughout.is_empty() {
            assert_eq!(across.most_overlapped, across.overlap_throughout);
        }
    }
}

#[test]
fn never_overlapped_names_the_books_outside_every_overlap() {
    // Two seconds is the only overlap: the clearest lost and faintest kept books
    // are inside it, the two at the outer ends are not, and with nothing
    // overlapping every book is outside.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    for (books, expected) in [
        (vec![&lost, &clear_lost, &faint_kept, &kept], vec![0, 3]),
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![0, 5],
        ),
        (vec![&lost, &lost, &kept, &kept], vec![0, 1, 2, 3]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &[1.0, 2.0], 2).unwrap();
        assert_eq!(across.never_overlapped, expected);
        // A book is named exactly when its count is zero, so no book is both
        // never overlapped and most overlapped.
        for (j, &c) in across.overlap_count.iter().enumerate() {
            assert_eq!(across.never_overlapped.contains(&j), c == 0);
            assert!(!(across.never_overlapped.contains(&j) && across.most_overlapped.contains(&j)));
        }
    }
}

#[test]
fn overlapped_spacings_lists_the_overlaps_the_counts_are_taken_over() {
    // Two seconds is the only overlap with the clear books in, and nothing
    // overlaps without them, so the list is [2.0] and then empty.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    for (books, expected) in [
        (vec![&lost, &clear_lost, &faint_kept, &kept], vec![2.0]),
        (
            vec![
                &lost,
                &clear_lost,
                &clear_lost,
                &faint_kept,
                &faint_kept,
                &kept,
            ],
            vec![2.0],
        ),
        (vec![&lost, &lost, &kept, &kept], vec![]),
    ] {
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &[1.0, 2.0], 2).unwrap();
        assert_eq!(across.overlapped_spacings, expected);
        // Overlapped and separated split the spacings that have a margin, and
        // no book is inside more overlaps than there are.
        for s in &across.spacings {
            let over = across.overlapped_spacings.contains(&s.every_s);
            let sep = across.separated_spacings.contains(&s.every_s);
            assert_eq!(over || sep, s.side_margin.is_some());
            assert!(!(over && sep));
        }
        let most = across.overlap_count.iter().copied().max().unwrap_or(0);
        assert!(most <= across.overlapped_spacings.len());
    }
}

#[test]
fn marginless_spacings_completes_the_partition_of_the_grid() {
    // Two copies of one book are kept together or lost together at every
    // spacing, so no spacing has both a kept and a lost side: the whole grid is
    // marginless. Mixed books leave each spacing in exactly one of the lists.
    let (lost, clear_lost) = (book(), clearer_lost_book());
    let (faint_kept, kept) = (fainter_kept_book(), steady_book());
    for books in [
        vec![&kept, &kept],
        vec![&lost, &lost],
        vec![&lost, &clear_lost, &faint_kept, &kept],
        vec![&lost, &lost, &kept, &kept],
    ] {
        let same = books.len() == 2;
        let books: Vec<Vec<BookLevel>> = books.into_iter().cloned().collect();
        let across = book_grid_phase_across(&books, "BTC-USD", &[1.0, 2.0], 2).unwrap();
        if same {
            assert_eq!(across.marginless_spacings, vec![1.0, 2.0]);
            assert!(across.separated_spacings.is_empty());
            assert!(across.overlapped_spacings.is_empty());
        }
        for s in &across.spacings {
            let none = across.marginless_spacings.contains(&s.every_s);
            assert_eq!(none, s.side_margin.is_none());
            let lists = [
                &across.separated_spacings,
                &across.overlapped_spacings,
                &across.marginless_spacings,
            ];
            assert_eq!(lists.iter().filter(|l| l.contains(&s.every_s)).count(), 1);
        }
    }
}

#[test]
fn a_phase_sweep_across_books_needs_two_books_two_starts_and_a_clean_grid() {
    assert!(book_grid_phase_across(&[book()], "BTC-USD", &[1.0], 2).is_err());
    assert!(book_grid_phase_across(&[book(), steady_book()], "BTC-USD", &[1.0], 1).is_err());
    assert!(book_grid_phase_across(&[book(), steady_book()], "BTC-USD", &[1.0, 1.0], 2).is_err());
}

#[test]
fn narrowest_margin_spacing_names_the_deepest_overlap_and_mirrors_the_widest() {
    // No margin anywhere: no spacing to name, on either end.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.narrowest_margin_spacing, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let margins: Vec<_> = across.spacings.iter().map(|s| s.side_margin).collect();
    let least = margins
        .iter()
        .flatten()
        .cloned()
        .fold(f64::INFINITY, f64::min);
    let first = margins.iter().position(|m| *m == Some(least));
    assert_eq!(
        across.narrowest_margin_spacing,
        first.map(|i| across.spacings[i].every_s)
    );
    // Named exactly when the widest is; the deepest overlap is an overlap.
    assert_eq!(
        across.narrowest_margin_spacing.is_some(),
        across.widest_margin_spacing.is_some()
    );
    if let Some(e) = across.narrowest_margin_spacing {
        if !across.overlapped_spacings.is_empty() {
            assert!(across.overlapped_spacings.contains(&e));
        }
        assert!(!across.marginless_spacings.contains(&e));
    }
}

#[test]
fn narrowest_margin_lead_is_how_far_the_runner_up_sits_above_the_deepest_overlap() {
    // No margin anywhere: nothing to lead.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.narrowest_margin_lead, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let mut margins: Vec<f64> = across
        .spacings
        .iter()
        .filter_map(|s| s.side_margin)
        .collect();
    margins.sort_by(f64::total_cmp);
    let expected = (margins.len() >= 2).then(|| margins[1] - margins[0]);
    assert_eq!(across.narrowest_margin_lead, expected);
    // Never negative: the runner-up cannot sit below the deepest overlap.
    if let Some(lead) = across.narrowest_margin_lead {
        assert!(lead >= 0.0);
        assert!(across.narrowest_margin_spacing.is_some());
    }
    // One spacing on its own has no runner-up, whatever its margin.
    let one = book_grid_phase_across(&books, "BTC-USD", &[1.0], 2).unwrap();
    assert_eq!(one.narrowest_margin_lead, None);
}

#[test]
fn widest_margin_lead_is_how_far_the_clearest_separation_sits_above_the_runner_up() {
    // No margin anywhere: nothing to lead.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.widest_margin_lead, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let mut margins: Vec<f64> = across
        .spacings
        .iter()
        .filter_map(|s| s.side_margin)
        .collect();
    margins.sort_by(|a, b| b.total_cmp(a));
    let expected = (margins.len() >= 2).then(|| margins[0] - margins[1]);
    assert_eq!(across.widest_margin_lead, expected);
    // Never negative, and with exactly two margins both leads are one gap.
    if let Some(lead) = across.widest_margin_lead {
        assert!(lead >= 0.0);
        assert!(across.widest_margin_spacing.is_some());
        if margins.len() == 2 {
            assert_eq!(across.narrowest_margin_lead, Some(lead));
        }
    }
    // One spacing on its own has no runner-up, whatever its margin.
    let one = book_grid_phase_across(&books, "BTC-USD", &[1.0], 2).unwrap();
    assert_eq!(one.widest_margin_lead, None);
}

#[test]
fn margin_span_is_how_far_the_clearest_separation_sits_from_the_deepest_overlap() {
    // No margin anywhere: nothing to span.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.margin_span, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let mut margins: Vec<f64> = across
        .spacings
        .iter()
        .filter_map(|s| s.side_margin)
        .collect();
    margins.sort_by(|a, b| b.total_cmp(a));
    let expected = (margins.len() >= 2).then(|| margins[0] - margins[margins.len() - 1]);
    assert_eq!(across.margin_span, expected);
    // The span holds both leads, and with exactly two margins all three are one gap.
    if let Some(span) = across.margin_span {
        assert!(span >= across.widest_margin_lead.unwrap());
        assert!(span >= across.narrowest_margin_lead.unwrap());
        if margins.len() == 2 {
            assert_eq!(across.widest_margin_lead, Some(span));
        }
    }
    // One spacing on its own spans nothing, whatever its margin.
    let one = book_grid_phase_across(&books, "BTC-USD", &[1.0], 2).unwrap();
    assert_eq!(one.margin_span, None);
}

#[test]
fn overlap_share_is_the_part_of_the_span_below_zero() {
    // No span, no share.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.overlap_share, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let margins: Vec<f64> = across
        .spacings
        .iter()
        .filter_map(|s| s.side_margin)
        .collect();
    match across.margin_span {
        Some(span) if span > 0.0 => {
            let most = margins.iter().copied().fold(f64::MIN, f64::max);
            let least = margins.iter().copied().fold(f64::MAX, f64::min);
            let share = across.overlap_share.unwrap();
            assert_eq!(share, (most.min(0.0) - least.min(0.0)) / span);
            assert!((0.0..=1.0).contains(&share));
            // Every margin separating leaves no overlap; none separating is all overlap.
            assert_eq!(share == 0.0, least >= 0.0);
            assert_eq!(share == 1.0, most <= 0.0);
        }
        _ => assert_eq!(across.overlap_share, None),
    }
    // One spacing on its own spans nothing, so it has no share either.
    let one = book_grid_phase_across(&books, "BTC-USD", &[1.0], 2).unwrap();
    assert_eq!(one.overlap_share, None);
}

#[test]
fn overlapped_spacing_share_counts_the_overlapped_spacings() {
    // No margin anywhere, no share.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert!(across.spacings.iter().all(|s| s.side_margin.is_none()));
    assert_eq!(across.overlapped_spacing_share, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let margined = across
        .spacings
        .iter()
        .filter(|s| s.side_margin.is_some())
        .count();
    if margined == 0 {
        assert_eq!(across.overlapped_spacing_share, None);
    } else {
        let share = across.overlapped_spacing_share.unwrap();
        // The count of overlapped spacings, not how deep they overlap.
        assert_eq!(
            share,
            across.overlapped_spacings.len() as f64 / margined as f64
        );
        // Every spacing with a margin is either separated or overlapped.
        assert_eq!(
            across.overlapped_spacings.len() + across.separated_spacings.len(),
            margined
        );
        // Away from an exact-zero margin, both shares agree on the extremes.
        let zero = across.spacings.iter().any(|s| s.side_margin == Some(0.0));
        if let (Some(by_distance), false) = (across.overlap_share, zero) {
            assert_eq!(share == 0.0, by_distance == 0.0);
            assert_eq!(share == 1.0, by_distance == 1.0);
        }
    }
}

#[test]
fn mean_overlap_depth_averages_how_far_the_overlaps_go() {
    // Nothing overlaps where nothing has a margin.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.mean_overlap_depth, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let depths: Vec<f64> = across
        .spacings
        .iter()
        .filter_map(|s| s.side_margin)
        .filter(|&m| m <= 0.0)
        .map(|m| -m)
        .collect();
    assert_eq!(depths.len(), across.overlapped_spacings.len());
    match across.mean_overlap_depth {
        None => assert!(depths.is_empty()),
        Some(mean) => {
            // An overlap is a margin at or below zero, so its depth is never negative,
            // and the mean sits between the shallowest and the deepest overlap.
            let lo = depths.iter().copied().fold(f64::INFINITY, f64::min);
            let hi = depths.iter().copied().fold(0.0, f64::max);
            assert!(mean >= 0.0);
            assert!(mean >= lo - 1e-12 && mean <= hi + 1e-12);
            if depths.len() == 1 {
                assert_eq!(mean, depths[0]);
            }
        }
    }
}

#[test]
fn shallowest_overlap_spacing_is_the_overlap_nearest_to_separating() {
    // Nothing overlaps where nothing has a margin.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.shallowest_overlap_spacing, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    let margin = |every_s: f64| {
        across
            .spacings
            .iter()
            .find(|s| s.every_s == every_s)
            .and_then(|s| s.side_margin)
            .unwrap()
    };
    match across.shallowest_overlap_spacing {
        None => assert!(across.overlapped_spacings.is_empty()),
        Some(every_s) => {
            // It is one of the overlaps, none of them is shallower, and the first
            // of any tie is named.
            assert!(across.overlapped_spacings.contains(&every_s));
            let top = margin(every_s);
            assert!(top <= 0.0);
            for &o in &across.overlapped_spacings {
                assert!(margin(o) <= top);
            }
            let first = across
                .overlapped_spacings
                .iter()
                .copied()
                .find(|&o| margin(o) == top);
            assert_eq!(first, Some(every_s));
            // The shallowest depth is the least, so the mean is never below it.
            assert!(across.mean_overlap_depth.unwrap() >= -top - 1e-12);
            if across.overlapped_spacings.len() == 1 {
                assert_eq!(across.narrowest_margin_spacing, Some(every_s));
            }
        }
    }
}

#[test]
fn shallowest_overlap_margin_is_how_far_the_nearest_overlap_is_from_separating() {
    // No overlap, no margin to report.
    let books = [steady_book(), steady_book()];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 2.0], 2).unwrap();
    assert_eq!(across.shallowest_overlap_margin, None);
    let books = [
        book(),
        steady_book(),
        kept_at_start_book(),
        kept_at_start_book(),
    ];
    let across = book_grid_phase_across(&books, "BTC-USD", &[0.5, 1.0, 2.0], 2).unwrap();
    // It is null exactly when the spacing is, and otherwise the named spacing's
    // own margin: never above zero, never below another overlap's.
    assert_eq!(
        across.shallowest_overlap_margin.is_none(),
        across.shallowest_overlap_spacing.is_none()
    );
    if let Some(every_s) = across.shallowest_overlap_spacing {
        let named = across
            .spacings
            .iter()
            .find(|s| s.every_s == every_s)
            .and_then(|s| s.side_margin);
        assert_eq!(across.shallowest_overlap_margin, named);
        let top = named.unwrap();
        assert!(top <= 0.0);
        for s in &across.spacings {
            if let Some(m) = s.side_margin {
                if m <= 0.0 {
                    assert!(m <= top);
                }
            }
        }
        // The narrowest margin is the deepest overlap, so it is never above this.
        assert!(across.margin_span.is_some());
    }
}
