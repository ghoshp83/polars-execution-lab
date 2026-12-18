use crate::depth::{depth_metrics, queue_metrics};
use crate::model::BookLevel;
use anyhow::{anyhow, Result};
use serde::Serialize;

/// Round to 8 decimal places, half away from zero, as the Python side does.
fn r8(x: f64) -> f64 {
    (x * 1e8).round() / 1e8
}

/// One spacing of a [`GridSweep`]: the depth and queue metrics of the
/// snapshots a grid of `every_s` seconds keeps, beside the full-rate book.
/// - `spread_ratio` -- this row's `avg_spread` over the full-rate figure; under
///   1 means the grid saw a tighter touch than the book had.
/// - `queue_sign_kept` -- whether `avg_queue_imbalance` rests on the same side
///   as at full rate (both strictly positive or both strictly negative).
#[derive(Debug, Serialize)]
pub struct GridRow {
    pub every_s: f64,
    pub snapshots: usize,
    pub avg_bid_depth: f64,
    pub avg_ask_depth: f64,
    pub avg_depth_imbalance: f64,
    pub avg_spread: f64,
    pub avg_bid_queue: f64,
    pub avg_ask_queue: f64,
    pub avg_queue_imbalance: f64,
    pub spread_ratio: f64,
    pub queue_sign_kept: bool,
}

/// A full-rate book thinned to each spacing on a grid, the way `ingest-book
/// --every` thins its writes, and measured at each. `full` is the book as
/// recorded (`every_s` 0); `sign_flips` counts the rows whose queue imbalance
/// left the full-rate side. No spacing is named best: what a grid may hide
/// depends on which metric the reader needs.
#[derive(Debug, Serialize)]
pub struct GridSweep {
    pub product: String,
    pub full: GridRow,
    pub rows: Vec<GridRow>,
    pub sign_flips: usize,
}

/// The snapshots a grid of `every_ns` keeps: the first at least `offset_ns`
/// into the book, then each one at least `every_ns` after the last kept.
/// Offline this keeps the first snapshot that moved after the step; live,
/// `--every` writes the book as it stood at the first update after it, which is
/// the same book unless a copy was skipped.
fn thin(levels: &[BookLevel], every_ns: i64, offset_ns: i64) -> Vec<BookLevel> {
    let mut ts: Vec<i64> = levels.iter().map(|l| l.ts_ns).collect();
    ts.sort_unstable();
    ts.dedup();
    let start = ts.first().map_or(0, |&t| t.saturating_add(offset_ns));
    let mut kept: Vec<i64> = Vec::new();
    for t in ts {
        if t >= start && kept.last().is_none_or(|&last| t - last >= every_ns) {
            kept.push(t);
        }
    }
    levels
        .iter()
        .filter(|l| kept.binary_search(&l.ts_ns).is_ok())
        .cloned()
        .collect()
}

fn row(
    levels: &[BookLevel],
    product: &str,
    every_s: f64,
    full: Option<&GridRow>,
) -> Result<GridRow> {
    let depth = depth_metrics(levels, product)?;
    let queue = queue_metrics(levels, product)?;
    let (spread_ratio, queue_sign_kept) = match full {
        Some(f) => (
            r8(depth.avg_spread / f.avg_spread),
            queue.avg_queue_imbalance * f.avg_queue_imbalance > 0.0,
        ),
        None => (1.0, true),
    };
    Ok(GridRow {
        every_s,
        snapshots: depth.snapshots,
        avg_bid_depth: depth.avg_bid_depth,
        avg_ask_depth: depth.avg_ask_depth,
        avg_depth_imbalance: depth.avg_depth_imbalance,
        avg_spread: depth.avg_spread,
        avg_bid_queue: queue.avg_bid_queue,
        avg_ask_queue: queue.avg_ask_queue,
        avg_queue_imbalance: queue.avg_queue_imbalance,
        spread_ratio,
        queue_sign_kept,
    })
}

/// A grid is positive, finite spacings, none twice: a spacing listed twice would
/// count twice in every held figure read over the grid.
fn check_every_grid(every_grid: &[f64]) -> Result<()> {
    if every_grid.is_empty() {
        return Err(anyhow!("empty --every-grid"));
    }
    if let Some(bad) = every_grid.iter().find(|&&s| !s.is_finite() || s <= 0.0) {
        return Err(anyhow!(
            "--every-grid spacings must be finite and > 0, got {bad}"
        ));
    }
    for (i, s) in every_grid.iter().enumerate() {
        if every_grid[..i].contains(s) {
            return Err(anyhow!("--every-grid repeats {s}"));
        }
    }
    Ok(())
}

/// The book as recorded, the row every spacing is read against.
fn full_row(levels: &[BookLevel], product: &str) -> Result<GridRow> {
    let full = row(levels, product, 0.0, None)?;
    if full.avg_spread.is_nan() || full.avg_spread <= 0.0 {
        return Err(anyhow!(
            "full-rate spread {} is not positive",
            full.avg_spread
        ));
    }
    Ok(full)
}

/// Sweep a recorded book over `every_grid` (seconds, each > 0). Mirrors
/// `book_grid_sweep` in `python/xexeclab/engine.py`.
pub fn book_grid_sweep(
    levels: &[BookLevel],
    product: &str,
    every_grid: &[f64],
) -> Result<GridSweep> {
    check_every_grid(every_grid)?;
    let full = full_row(levels, product)?;
    let rows = every_grid
        .iter()
        .map(|&s| {
            row(
                &thin(levels, (s * 1e9).round() as i64, 0),
                product,
                s,
                Some(&full),
            )
        })
        .collect::<Result<Vec<_>>>()?;
    let sign_flips = rows.iter().filter(|r| !r.queue_sign_kept).count();
    Ok(GridSweep {
        product: product.to_string(),
        full,
        rows,
        sign_flips,
    })
}

/// One spacing of a [`GridAcross`], read over every book at once.
/// - `sign_kept_books` -- how many books keep their full-rate queue side here.
/// - `sign_lost_by` -- the indices of the books that do not, in input order;
///   a spacing lost by one book alone is the one its absence would hold.
/// - `spread_ratio_min` / `spread_ratio_max` -- the range of `spread_ratio`.
/// - `imbalance_drift_max` -- the widest gap between this row's depth
///   imbalance and its own book's full-rate figure.
#[derive(Debug, Serialize)]
pub struct GridSpacing {
    pub every_s: f64,
    pub sign_kept_books: usize,
    pub sign_lost_by: Vec<usize>,
    pub spread_ratio_min: f64,
    pub spread_ratio_max: f64,
    pub imbalance_drift_max: f64,
}

/// One grid over several full-rate books. `held_spacings` counts the spacings
/// at which every book keeps its queue side; `held_without[i]` counts them
/// with book `i` left out, so a book whose absence raises the count is the
/// one taking spacings away. A spacing held on the books recorded so far is
/// not shown to hold on the next one, so none is named best.
#[derive(Debug, Serialize)]
pub struct GridAcross {
    pub books: Vec<GridSweep>,
    pub spacings: Vec<GridSpacing>,
    pub held_spacings: usize,
    pub held_without: Vec<usize>,
}

/// [`book_grid_sweep`] on each book (two or more), then read per spacing.
/// Mirrors `book_grid_across` in `python/xexeclab/engine.py`.
pub fn book_grid_across(
    books: &[Vec<BookLevel>],
    product: &str,
    every_grid: &[f64],
) -> Result<GridAcross> {
    if books.len() < 2 {
        return Err(anyhow!(
            "book-grid-across needs two or more books, got {}",
            books.len()
        ));
    }
    let books = books
        .iter()
        .map(|levels| book_grid_sweep(levels, product, every_grid))
        .collect::<Result<Vec<_>>>()?;
    let spacings: Vec<GridSpacing> = (0..every_grid.len())
        .map(|i| {
            let rows: Vec<(&GridRow, &GridRow)> =
                books.iter().map(|b| (&b.rows[i], &b.full)).collect();
            GridSpacing {
                every_s: every_grid[i],
                sign_kept_books: rows.iter().filter(|(r, _)| r.queue_sign_kept).count(),
                sign_lost_by: (0..rows.len())
                    .filter(|&j| !rows[j].0.queue_sign_kept)
                    .collect(),
                spread_ratio_min: rows
                    .iter()
                    .map(|(r, _)| r.spread_ratio)
                    .fold(f64::INFINITY, f64::min),
                spread_ratio_max: rows
                    .iter()
                    .map(|(r, _)| r.spread_ratio)
                    .fold(f64::NEG_INFINITY, f64::max),
                imbalance_drift_max: rows
                    .iter()
                    .map(|(r, f)| r8((r.avg_depth_imbalance - f.avg_depth_imbalance).abs()))
                    .fold(f64::NEG_INFINITY, f64::max),
            }
        })
        .collect();
    let held_spacings = spacings
        .iter()
        .filter(|s| s.sign_kept_books == books.len())
        .count();
    let held_without = (0..books.len())
        .map(|out| {
            (0..every_grid.len())
                .filter(|&i| {
                    books
                        .iter()
                        .enumerate()
                        .all(|(j, b)| j == out || b.rows[i].queue_sign_kept)
                })
                .count()
        })
        .collect();
    Ok(GridAcross {
        books,
        spacings,
        held_spacings,
        held_without,
    })
}

/// One spacing of a [`GridPhase`], read over every start the grid was given.
/// - `phases_run` -- the starts that kept a snapshot; one past the end of the
///   book keeps nothing and is left out, so this can be under `phases`.
/// - `sign_kept_phases` -- how many of those keep the full-rate queue side.
/// - `first_phase_kept` -- the verdict at offset 0, the one `book-grid` reports.
/// - `snapshots_min` / `snapshots_max`, `spread_ratio_min` / `spread_ratio_max`,
///   `queue_imbalance_min` / `queue_imbalance_max` -- the range over the starts.
#[derive(Debug, Serialize)]
pub struct PhaseSpacing {
    pub every_s: f64,
    pub phases_run: usize,
    pub snapshots_min: usize,
    pub snapshots_max: usize,
    pub sign_kept_phases: usize,
    pub first_phase_kept: bool,
    pub spread_ratio_min: f64,
    pub spread_ratio_max: f64,
    pub queue_imbalance_min: f64,
    pub queue_imbalance_max: f64,
}

/// One book, each spacing started `phases` ways evenly across the spacing. A
/// spacing is `held` when every start keeps the queue side, `lost` when none
/// does, `split` otherwise; the three counts partition the grid. A split spacing
/// has no verdict of its own: which side it reports is where the grid began.
/// `held` means no start tried lost it: doubling `phases` keeps every start, so
/// it can only move a spacing out of `held` or `lost`, never into them.
#[derive(Debug, Serialize)]
pub struct GridPhase {
    pub product: String,
    pub phases: usize,
    pub full: GridRow,
    pub spacings: Vec<PhaseSpacing>,
    pub held_spacings: usize,
    pub lost_spacings: usize,
    pub split_spacings: usize,
}

/// The grid at `phases` starts (two or more): start `k` is `k / phases` of a
/// spacing after the first snapshot, and start 0 is the grid `book-grid` runs.
/// Mirrors `book_grid_phase` in `python/xexeclab/engine.py`.
pub fn book_grid_phase(
    levels: &[BookLevel],
    product: &str,
    every_grid: &[f64],
    phases: usize,
) -> Result<GridPhase> {
    check_every_grid(every_grid)?;
    if phases < 2 {
        return Err(anyhow!("--phases must be 2 or more, got {phases}"));
    }
    let full = full_row(levels, product)?;
    let mut spacings = Vec::with_capacity(every_grid.len());
    for &s in every_grid {
        let every_ns = (s * 1e9).round() as i64;
        let mut rows = Vec::with_capacity(phases);
        for k in 0..phases {
            let offset_ns = (i128::from(every_ns) * k as i128 / phases as i128) as i64;
            let kept = thin(levels, every_ns, offset_ns);
            if !kept.is_empty() {
                rows.push(row(&kept, product, s, Some(&full))?);
            }
        }
        let range = |f: fn(&GridRow) -> f64| {
            rows.iter()
                .map(f)
                .fold((f64::INFINITY, f64::NEG_INFINITY), |(lo, hi), x| {
                    (lo.min(x), hi.max(x))
                })
        };
        let (spread_ratio_min, spread_ratio_max) = range(|r| r.spread_ratio);
        let (queue_imbalance_min, queue_imbalance_max) = range(|r| r.avg_queue_imbalance);
        spacings.push(PhaseSpacing {
            every_s: s,
            phases_run: rows.len(),
            snapshots_min: rows.iter().map(|r| r.snapshots).min().unwrap_or(0),
            snapshots_max: rows.iter().map(|r| r.snapshots).max().unwrap_or(0),
            sign_kept_phases: rows.iter().filter(|r| r.queue_sign_kept).count(),
            first_phase_kept: rows[0].queue_sign_kept,
            spread_ratio_min,
            spread_ratio_max,
            queue_imbalance_min,
            queue_imbalance_max,
        });
    }
    let held_spacings = spacings
        .iter()
        .filter(|s| s.sign_kept_phases == s.phases_run)
        .count();
    let lost_spacings = spacings.iter().filter(|s| s.sign_kept_phases == 0).count();
    let split_spacings = spacings.len() - held_spacings - lost_spacings;
    Ok(GridPhase {
        product: product.to_string(),
        phases,
        full,
        spacings,
        held_spacings,
        lost_spacings,
        split_spacings,
    })
}

/// One spacing of a [`GridPhaseAcross`], read over every book at every start.
/// - `held_books` -- the books on which every start keeps the queue side.
/// - `lost_by` / `split_by` -- the indices of the books on which no start, or
///   only some starts, keep it, in input order. The three partition the books.
/// - `first_phase_books` -- the books keeping the side at offset 0, the count
///   `book-grid-across` reports as `sign_kept_books`.
/// - `kept_starts` of `starts_run` -- the (book, start) pairs keeping the side,
///   so a split spacing reads as nearly held or nearly lost. Equal only when
///   `held_books` is every book; zero only when `lost_by` is every book.
/// - `most_missed` / `most_missed_book` -- the most starts any one book loses
///   the side at, and the first book (input order) losing that many, so the
///   misses `kept_starts` totals read as one weak book or many. Zero, with book
///   0, only when `held_books` is every book.
/// - `next_most_missed` -- the most starts any other book loses the side at, so
///   one weak book reads as a gap to the rest and several as a tie. Zero when
///   no other book misses a start; equal to `most_missed` on a tie.
/// - `kept_without_weakest` of `run_without_weakest` -- `kept_starts` of
///   `starts_run` with `most_missed_book` set aside, so the misses left over read
///   as the rest of the books' own. Equal only when no other book misses a start.
/// - `half_missed_by` -- the fewest books whose misses make up at least half of
///   `starts_run - kept_starts`, so misses spread over many books read as a
///   count. 1 when `most_missed` alone is half or more; 0 only when no book
///   misses a start.
/// - `strongest_side_missed` -- the largest full-rate `|avg_queue_imbalance|`
///   of any book missing the side at one start or more, so a miss reads as a
///   faint side lost or a clear one. 0.0 only when no book misses a start.
/// - `faintest_side_held` -- the smallest full-rate `|avg_queue_imbalance|` of
///   any book keeping the side at every start, so the two read together: above
///   `strongest_side_missed`, side strength alone separates the books held from
///   those missed; at or below it, it does not. 0.0 when `held_books` is 0.
/// - `held_no_clearer` -- how many of the `held_books` have a full-rate
///   `|avg_queue_imbalance|` at or below `strongest_side_missed`, so an overlap
///   reads as a count of books rather than a pair of extremes. 0 exactly when
///   side strength alone separates the books held from those missed.
/// - `missed_no_fainter` -- the other side of the same overlap: how many books
///   missing one start or more have a full-rate `|avg_queue_imbalance|` at or
///   above `faintest_side_held`. 0 when `held_books` is 0, so with books on both
///   sides it is 0 exactly when `held_no_clearer` is.
/// - `strongest_missed_book` -- which book `strongest_side_missed` comes from
///   (the first of a tie), so a clear side lost reads as a named book rather
///   than a number. `None` (null) only when no book misses a start.
/// - `faintest_held_book` -- which book `faintest_side_held` comes from (the
///   first of a tie), the held end of the same comparison, so both edges of an
///   overlap are named books. `None` (null) only when `held_books` is 0.
/// - `most_missed_side` -- the full-rate `|avg_queue_imbalance|` of
///   `most_missed_book`, so the book losing the most starts reads as a faint
///   side or a clear one. At most `strongest_side_missed`. `None` (null) only
///   when no book misses a start.
/// - `faintest_side_missed` -- the smallest full-rate `|avg_queue_imbalance|`
///   of any book missing the side at one start or more, the other end of
///   `strongest_side_missed`, so the sides lost read as a range. At most
///   `most_missed_side`. `None` (null) only when no book misses a start.
/// - `strongest_side_held` -- the largest full-rate `|avg_queue_imbalance|` of
///   any book held at every start, the other end of `faintest_side_held`, so
///   the sides kept read as a range beside the sides lost. At least
///   `faintest_side_held`. `None` (null) only when `held_books` is 0.
/// - `faintest_missed_book` -- which book `faintest_side_missed` comes from
///   (the first of a tie), the faint end of the sides lost named the way
///   `strongest_missed_book` names the clear end. `None` (null) only when no
///   book misses a start.
/// - `strongest_held_book` -- which book `strongest_side_held` comes from
///   (the first of a tie), the clear end of the sides kept named the way
///   `faintest_held_book` names the faint end, completing the four named
///   ends. `None` (null) only when `held_books` is 0.
/// - `side_margin` -- `faintest_side_held` minus `strongest_side_missed`, so
///   the gap between the sides kept and the sides lost reads as one number:
///   above zero, side strength alone separates them and by how much; at or
///   below zero, how deep the overlap runs. `None` (null) unless some book is
///   held and some book misses a start.
/// - `separated_only_without` -- the books any one of which, left out, would
///   make `side_margin` positive where it is not. Two of them are alternatives,
///   not a pair. Empty where the spacing is already separated, where
///   `side_margin` is `None`, and where no single book is the whole overlap.
/// - `overlap_books` -- where `side_margin` is not positive, the books inside
///   the overlap, in book order: each held book whose side is no clearer than
///   the clearest lost one and each missing book whose side is no fainter than
///   the faintest held one. These are the books `held_no_clearer` and
///   `missed_no_fainter` count, so its length is their sum. Empty where the
///   spacing is separated or `side_margin` is `None`. Every book in
///   `separated_only_without` is listed here; a book listed here but not
///   there shares its side of the overlap with another.
#[derive(Debug, Serialize)]
pub struct PhaseAcrossSpacing {
    pub every_s: f64,
    pub held_books: usize,
    pub lost_by: Vec<usize>,
    pub split_by: Vec<usize>,
    pub first_phase_books: usize,
    pub kept_starts: usize,
    pub starts_run: usize,
    pub most_missed: usize,
    pub most_missed_book: usize,
    pub next_most_missed: usize,
    pub kept_without_weakest: usize,
    pub run_without_weakest: usize,
    pub half_missed_by: usize,
    pub strongest_side_missed: f64,
    pub faintest_side_held: f64,
    pub held_no_clearer: usize,
    pub missed_no_fainter: usize,
    pub strongest_missed_book: Option<usize>,
    pub faintest_held_book: Option<usize>,
    pub most_missed_side: Option<f64>,
    pub faintest_side_missed: Option<f64>,
    pub strongest_side_held: Option<f64>,
    pub faintest_missed_book: Option<usize>,
    pub strongest_held_book: Option<usize>,
    pub side_margin: Option<f64>,
    pub separated_only_without: Vec<usize>,
    pub overlap_books: Vec<usize>,
}

/// [`book_grid_phase`] on each book (two or more), then read per spacing.
/// `held_spacings` counts the spacings held on every book at every start, and
/// `held_without[i]` the same with book `i` left out. `first_phase_held_spacings`
/// is `book-grid-across`'s `held_spacings` on the same books: a spacing counted
/// there and not in `held_spacings` was held only because of where the grid
/// began. As with one book, more starts can only lower `held_spacings`.
/// `widest_margin_spacing` is the `every_s` of the first spacing with the
/// largest `side_margin` (null when no spacing has one): where side strength
/// separates kept from lost most clearly, or overlaps least if it nowhere
/// separates. `separated_spacings` lists, in grid order, the `every_s` of each
/// spacing whose `side_margin` is positive: every spacing where each kept side
/// is clearer than each lost one. It may be empty even when
/// `widest_margin_spacing` is not, and need not be a run of neighbours.
/// `separated_without[i]` is how many spacings would be listed there with book
/// `i` left out. Unlike `held_without`, which can only rise above
/// `held_spacings`, it can move either way: a book left out may have been the
/// overlap, or the only miss, and with no miss there is nothing to separate.
/// `separated_throughout` lists the spacings in `separated_spacings` that stay
/// there whichever one book is left out, which a count cannot show: one spacing
/// may go as another comes. Leaving a book out never narrows a positive margin,
/// so these are the separated spacings with two or more books held and two or
/// more not. `overlap_throughout` lists, in book order, the books named in
/// `overlap_books` at every spacing whose `side_margin` is not positive: the
/// books that are part of the overlap wherever there is one. It is empty when no
/// spacing has such a margin, and may be empty when several do, because each
/// spacing can overlap on different books. `overlap_count` gives, for each book
/// in book order, how many of those spacings name it in `overlap_books`: the
/// books in `overlap_throughout` are the ones whose count is the number of such
/// spacings, and the count shows how near the others come. `most_overlapped`
/// lists, in book order, the books with the highest count: the books in
/// `overlap_throughout` whenever that is not empty, and otherwise the ones that
/// come nearest. It is empty only when no spacing has such a margin.
/// `never_overlapped` lists, in book order, the books whose count is zero: the
/// books outside every overlap, whose side never falls between the faintest kept
/// and the clearest lost. It is every book when no spacing has such a margin.
/// `overlapped_spacings` lists, in grid order, the `every_s` of each spacing
/// whose `side_margin` is not positive: the overlaps every count above is taken
/// over. With `separated_spacings` it covers every spacing that has a margin;
/// a spacing is in neither when no book missed a start there, or no book kept
/// every start, so there was nothing to separate. No book's count can exceed
/// its length. `marginless_spacings` lists, in grid order, the `every_s` of each
/// such spacing, where `side_margin` is null: with the other two lists it
/// partitions the grid, so every spacing is in exactly one of the three.
/// `narrowest_margin_spacing` is the `every_s` of the first spacing with the
/// smallest `side_margin` (null when no spacing has one), the mirror of
/// `widest_margin_spacing`: where the kept and lost sides overlap most deeply,
/// or separate least if every margin is positive. It is in
/// `overlapped_spacings` whenever that list is not empty, and equals
/// `widest_margin_spacing` when only one spacing has a margin.
/// `narrowest_margin_lead` is how far the second-smallest `side_margin` sits
/// above the smallest (null when fewer than two spacings have one, 0 on a
/// tie): how firmly `narrowest_margin_spacing` is the deepest overlap rather
/// than the first of a near-tie. `widest_margin_lead` is its mirror: how far
/// the largest `side_margin` sits above the second-largest (null when fewer
/// than two spacings have one, 0 on a tie), so how firmly
/// `widest_margin_spacing` is the clearest separation. `margin_span` is the
/// largest `side_margin` minus the smallest (null when fewer than two spacings
/// have one): how far the grid's clearest separation sits from its deepest
/// overlap, never less than either lead. `overlap_share` is the part of that
/// span lying at or below zero, as a fraction of it (null when the span is
/// null or 0): 0 when every margin separates, 1 when none does.
/// `overlapped_spacing_share` counts instead of measuring: the number of
/// `overlapped_spacings` over the number of spacings with a `side_margin`
/// (null when none has one), so a grid can overlap at most spacings by a
/// little or at few by a lot, and the two shares tell those apart.
/// `mean_overlap_depth` says how far: the mean of minus the `side_margin` of
/// the `overlapped_spacings` (null when none overlaps), so the typical
/// overlap's depth rather than only the deepest one that `margin_span` ends at.
/// `shallowest_overlap_spacing` is the other end of the overlaps: the
/// `every_s` of the first overlapped spacing with the largest `side_margin`
/// (null when none overlaps), the overlap nearest to separating, where the
/// deepest is `narrowest_margin_spacing`. `shallowest_overlap_margin` is that
/// overlap's `side_margin` (null when none overlaps): how far the overlap
/// nearest to separating is from separating, zero or below.
#[derive(Debug, Serialize)]
pub struct GridPhaseAcross {
    pub books: Vec<GridPhase>,
    pub spacings: Vec<PhaseAcrossSpacing>,
    pub held_spacings: usize,
    pub first_phase_held_spacings: usize,
    pub held_without: Vec<usize>,
    pub widest_margin_spacing: Option<f64>,
    pub separated_spacings: Vec<f64>,
    pub separated_without: Vec<usize>,
    pub separated_throughout: Vec<f64>,
    pub overlap_throughout: Vec<usize>,
    pub overlap_count: Vec<usize>,
    pub most_overlapped: Vec<usize>,
    pub never_overlapped: Vec<usize>,
    pub overlapped_spacings: Vec<f64>,
    pub marginless_spacings: Vec<f64>,
    pub narrowest_margin_spacing: Option<f64>,
    pub narrowest_margin_lead: Option<f64>,
    pub widest_margin_lead: Option<f64>,
    pub margin_span: Option<f64>,
    pub overlap_share: Option<f64>,
    pub overlapped_spacing_share: Option<f64>,
    pub mean_overlap_depth: Option<f64>,
    pub shallowest_overlap_spacing: Option<f64>,
    pub shallowest_overlap_margin: Option<f64>,
}

/// The fewest of `misses` (largest first) totalling at least half their sum;
/// 0 when the sum is 0.
fn half_missed_by(mut misses: Vec<usize>) -> usize {
    let total: usize = misses.iter().sum();
    misses.sort_unstable_by(|a, b| b.cmp(a));
    let mut taken = 0;
    for (k, m) in misses.iter().enumerate() {
        if 2 * taken >= total {
            return k;
        }
        taken += m;
    }
    misses.len()
}

/// Mirrors `book_grid_phase_across` in `python/xexeclab/engine.py`.
pub fn book_grid_phase_across(
    books: &[Vec<BookLevel>],
    product: &str,
    every_grid: &[f64],
    phases: usize,
) -> Result<GridPhaseAcross> {
    if books.len() < 2 {
        return Err(anyhow!(
            "book-grid-phase-across needs two or more books, got {}",
            books.len()
        ));
    }
    let books = books
        .iter()
        .map(|levels| book_grid_phase(levels, product, every_grid, phases))
        .collect::<Result<Vec<_>>>()?;
    let held = |b: &GridPhase, i: usize| b.spacings[i].sign_kept_phases == b.spacings[i].phases_run;
    let missed =
        |b: &GridPhase, i: usize| b.spacings[i].phases_run - b.spacings[i].sign_kept_phases;
    // Whether spacing `i` is separated with book `out` left out.
    let separated_leaving = |out: usize, i: usize| {
        let sides = |kept: bool| {
            books
                .iter()
                .enumerate()
                .filter(move |(j, b)| *j != out && held(b, i) == kept)
                .map(|(_, b)| b.full.avg_queue_imbalance.abs())
        };
        let faintest_kept = sides(true).reduce(f64::min);
        let clearest_lost = sides(false).reduce(f64::max);
        faintest_kept
            .zip(clearest_lost)
            .is_some_and(|(kept, lost)| kept - lost > 0.0)
    };
    let spacings: Vec<PhaseAcrossSpacing> = (0..every_grid.len())
        .map(|i| {
            // First book with the most misses: strictly greater only, since
            // `max_by_key` would keep the last of a tie.
            let mut most_missed_book = 0;
            for j in 1..books.len() {
                if missed(&books[j], i) > missed(&books[most_missed_book], i) {
                    most_missed_book = j;
                }
            }
            let strongest_side_missed = books
                .iter()
                .filter(|b| missed(b, i) > 0)
                .map(|b| b.full.avg_queue_imbalance.abs())
                .fold(0.0, f64::max);
            let faintest_side_held = books
                .iter()
                .filter(|b| held(b, i))
                .map(|b| b.full.avg_queue_imbalance.abs())
                .reduce(f64::min);
            // First missing book with the clearest side, strictly greater only.
            let side = |j: usize| books[j].full.avg_queue_imbalance.abs();
            let mut strongest_missed_book: Option<usize> = None;
            for (j, b) in books.iter().enumerate() {
                if missed(b, i) > 0 && strongest_missed_book.is_none_or(|k| side(j) > side(k)) {
                    strongest_missed_book = Some(j);
                }
            }
            // First held book with the faintest side, strictly smaller only.
            let mut faintest_held_book: Option<usize> = None;
            for (j, b) in books.iter().enumerate() {
                if held(b, i) && faintest_held_book.is_none_or(|k| side(j) < side(k)) {
                    faintest_held_book = Some(j);
                }
            }
            // First missing book with the faintest side, strictly smaller only.
            let mut faintest_missed_book: Option<usize> = None;
            for (j, b) in books.iter().enumerate() {
                if missed(b, i) > 0 && faintest_missed_book.is_none_or(|k| side(j) < side(k)) {
                    faintest_missed_book = Some(j);
                }
            }
            // First held book with the clearest side, strictly greater only.
            let mut strongest_held_book: Option<usize> = None;
            for (j, b) in books.iter().enumerate() {
                if held(b, i) && strongest_held_book.is_none_or(|k| side(j) > side(k)) {
                    strongest_held_book = Some(j);
                }
            }
            let side_margin = faintest_side_held
                .zip(strongest_missed_book)
                .map(|(faintest, k)| faintest - side(k));
            PhaseAcrossSpacing {
                side_margin,
                separated_only_without: (0..books.len())
                    .filter(|&out| {
                        side_margin.is_some_and(|m| m <= 0.0) && separated_leaving(out, i)
                    })
                    .collect(),
                overlap_books: (0..books.len())
                    .filter(|&j| {
                        side_margin.is_some_and(|m| m <= 0.0)
                            && if held(&books[j], i) {
                                side(j) <= strongest_side_missed
                            } else {
                                faintest_side_held.is_some_and(|f| side(j) >= f)
                            }
                    })
                    .collect(),
                strongest_held_book,
                faintest_missed_book,
                strongest_side_held: books
                    .iter()
                    .filter(|b| held(b, i))
                    .map(|b| b.full.avg_queue_imbalance.abs())
                    .reduce(f64::max),
                faintest_side_missed: books
                    .iter()
                    .filter(|b| missed(b, i) > 0)
                    .map(|b| b.full.avg_queue_imbalance.abs())
                    .reduce(f64::min),
                most_missed_side: (missed(&books[most_missed_book], i) > 0)
                    .then(|| side(most_missed_book)),
                strongest_missed_book,
                faintest_held_book,
                missed_no_fainter: faintest_side_held.map_or(0, |faintest| {
                    books
                        .iter()
                        .filter(|b| {
                            missed(b, i) > 0 && b.full.avg_queue_imbalance.abs() >= faintest
                        })
                        .count()
                }),
                held_no_clearer: books
                    .iter()
                    .filter(|b| {
                        held(b, i) && b.full.avg_queue_imbalance.abs() <= strongest_side_missed
                    })
                    .count(),
                strongest_side_missed,
                most_missed: missed(&books[most_missed_book], i),
                most_missed_book,
                next_most_missed: (0..books.len())
                    .filter(|&j| j != most_missed_book)
                    .map(|j| missed(&books[j], i))
                    .max()
                    .unwrap_or(0),
                every_s: every_grid[i],
                held_books: books.iter().filter(|b| held(b, i)).count(),
                lost_by: (0..books.len())
                    .filter(|&j| books[j].spacings[i].sign_kept_phases == 0)
                    .collect(),
                split_by: (0..books.len())
                    .filter(|&j| !held(&books[j], i) && books[j].spacings[i].sign_kept_phases > 0)
                    .collect(),
                first_phase_books: books
                    .iter()
                    .filter(|b| b.spacings[i].first_phase_kept)
                    .count(),
                kept_starts: books.iter().map(|b| b.spacings[i].sign_kept_phases).sum(),
                starts_run: books.iter().map(|b| b.spacings[i].phases_run).sum(),
                kept_without_weakest: (0..books.len())
                    .filter(|&j| j != most_missed_book)
                    .map(|j| books[j].spacings[i].sign_kept_phases)
                    .sum(),
                run_without_weakest: (0..books.len())
                    .filter(|&j| j != most_missed_book)
                    .map(|j| books[j].spacings[i].phases_run)
                    .sum(),
                half_missed_by: half_missed_by(books.iter().map(|b| missed(b, i)).collect()),
                faintest_side_held: faintest_side_held.unwrap_or(0.0),
            }
        })
        .collect();
    let held_spacings = spacings
        .iter()
        .filter(|s| s.held_books == books.len())
        .count();
    let first_phase_held_spacings = spacings
        .iter()
        .filter(|s| s.first_phase_books == books.len())
        .count();
    let held_without = (0..books.len())
        .map(|out| {
            (0..every_grid.len())
                .filter(|&i| {
                    books
                        .iter()
                        .enumerate()
                        .all(|(j, b)| j == out || held(b, i))
                })
                .count()
        })
        .collect();
    let mut widest: Option<(f64, f64)> = None;
    for s in &spacings {
        if let Some(m) = s.side_margin {
            if widest.is_none_or(|(best, _)| m > best) {
                widest = Some((m, s.every_s));
            }
        }
    }
    let widest_margin_spacing = widest.map(|(_, every_s)| every_s);
    let mut narrowest: Option<(f64, f64)> = None;
    for s in &spacings {
        if let Some(m) = s.side_margin {
            if narrowest.is_none_or(|(least, _)| m < least) {
                narrowest = Some((m, s.every_s));
            }
        }
    }
    let narrowest_margin_spacing = narrowest.map(|(_, every_s)| every_s);
    let mut least: Option<f64> = None;
    let mut runner_up: Option<f64> = None;
    for m in spacings.iter().filter_map(|s| s.side_margin) {
        if least.is_none_or(|l| m < l) {
            runner_up = least;
            least = Some(m);
        } else if runner_up.is_none_or(|r| m < r) {
            runner_up = Some(m);
        }
    }
    let narrowest_margin_lead = least.zip(runner_up).map(|(l, r)| r - l);
    let mut most: Option<f64> = None;
    let mut second: Option<f64> = None;
    for m in spacings.iter().filter_map(|s| s.side_margin) {
        if most.is_none_or(|b| m > b) {
            second = most;
            most = Some(m);
        } else if second.is_none_or(|r| m > r) {
            second = Some(m);
        }
    }
    let widest_margin_lead = most.zip(second).map(|(b, r)| b - r);
    let margin_span = most
        .zip(least)
        .filter(|_| second.is_some())
        .map(|(b, l)| b - l);
    let overlap_share = most
        .zip(least)
        .zip(margin_span)
        .filter(|&(_, span)| span > 0.0)
        .map(|((b, l), span)| (b.min(0.0) - l.min(0.0)) / span);
    let separated_spacings = spacings
        .iter()
        .filter(|s| s.side_margin.is_some_and(|m| m > 0.0))
        .map(|s| s.every_s)
        .collect();
    let separated_without = (0..books.len())
        .map(|out| {
            (0..every_grid.len())
                .filter(|&i| separated_leaving(out, i))
                .count()
        })
        .collect();
    let separated_throughout = spacings
        .iter()
        .filter(|s| s.side_margin.is_some_and(|m| m > 0.0))
        .filter(|s| s.held_books >= 2 && books.len() - s.held_books >= 2)
        .map(|s| s.every_s)
        .collect();
    let overlapping: Vec<&PhaseAcrossSpacing> = spacings
        .iter()
        .filter(|s| s.side_margin.is_some_and(|m| m <= 0.0))
        .collect();
    let overlap_throughout = (0..books.len())
        .filter(|j| {
            !overlapping.is_empty() && overlapping.iter().all(|s| s.overlap_books.contains(j))
        })
        .collect();
    let overlap_count: Vec<usize> = (0..books.len())
        .map(|j| {
            overlapping
                .iter()
                .filter(|s| s.overlap_books.contains(&j))
                .count()
        })
        .collect();
    let top = overlap_count.iter().copied().max().unwrap_or(0);
    let most_overlapped = (0..books.len())
        .filter(|&j| top > 0 && overlap_count[j] == top)
        .collect();
    let never_overlapped = (0..books.len())
        .filter(|&j| overlap_count[j] == 0)
        .collect();
    let margined = spacings.iter().filter(|s| s.side_margin.is_some()).count();
    let overlapped_spacing_share =
        (margined > 0).then(|| overlapping.len() as f64 / margined as f64);
    let mean_overlap_depth = (!overlapping.is_empty()).then(|| {
        let mut total = 0.0;
        for s in &overlapping {
            total += s.side_margin.unwrap_or(0.0);
        }
        -total / overlapping.len() as f64
    });
    let mut shallowest: Option<(f64, f64)> = None;
    for s in &overlapping {
        if let Some(m) = s.side_margin {
            if shallowest.is_none_or(|(best, _)| m > best) {
                shallowest = Some((m, s.every_s));
            }
        }
    }
    let shallowest_overlap_spacing = shallowest.map(|(_, every_s)| every_s);
    let shallowest_overlap_margin = shallowest.map(|(m, _)| m);
    let overlapped_spacings = overlapping.iter().map(|s| s.every_s).collect();
    let marginless_spacings = spacings
        .iter()
        .filter(|s| s.side_margin.is_none())
        .map(|s| s.every_s)
        .collect();
    Ok(GridPhaseAcross {
        books,
        spacings,
        held_spacings,
        first_phase_held_spacings,
        held_without,
        widest_margin_spacing,
        separated_spacings,
        separated_without,
        separated_throughout,
        overlap_throughout,
        overlap_count,
        most_overlapped,
        never_overlapped,
        overlapped_spacings,
        marginless_spacings,
        narrowest_margin_spacing,
        narrowest_margin_lead,
        widest_margin_lead,
        margin_span,
        overlap_share,
        overlapped_spacing_share,
        mean_overlap_depth,
        shallowest_overlap_spacing,
        shallowest_overlap_margin,
    })
}
