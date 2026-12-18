import polars as pl
import pytest

from xexeclab.engine import (
    book_grid_across,
    book_grid_phase,
    book_grid_phase_across,
    book_grid_sweep,
)

S = 1_000_000_000

_SCHEMA = {
    "ts_ns": pl.Int64,
    "product": pl.String,
    "side": pl.String,
    "level": pl.Int64,
    "price": pl.Float64,
    "size": pl.Float64,
}


def _book() -> pl.DataFrame:
    """Five one-level snapshots a second apart; see the Rust twin in
    ``tests/book_grid.rs``. Full rate: queue +0.1 on the bid, spread 0.64."""

    def ask_heavy(t):
        return [(t, "BTC-USD", "bid", 0, 100.9, 1.0), (t, "BTC-USD", "ask", 0, 101.0, 3.0)]

    def bid_heavy(t):
        return [(t, "BTC-USD", "bid", 0, 100.0, 3.0), (t, "BTC-USD", "ask", 0, 101.0, 1.0)]

    rows = ask_heavy(0) + bid_heavy(S) + ask_heavy(2 * S) + bid_heavy(3 * S) + bid_heavy(4 * S)
    return pl.DataFrame(rows, schema=_SCHEMA, orient="row")


def test_a_grid_keeps_the_first_snapshot_and_each_one_a_step_after_the_last_kept():
    sweep = book_grid_sweep(_book(), "BTC-USD", [1.0, 2.0, 10.0])
    assert sweep["full"]["snapshots"] == 5
    assert [r["snapshots"] for r in sweep["rows"]] == [5, 3, 1]
    # A one-second grid over a book recorded a second apart keeps all of it.
    one = sweep["rows"][0]
    assert one["avg_spread"] == sweep["full"]["avg_spread"]
    assert one["avg_queue_imbalance"] == sweep["full"]["avg_queue_imbalance"]
    assert one["spread_ratio"] == 1.0


def test_a_grid_that_lands_on_one_kind_of_touch_moves_the_queue_to_the_other_side():
    sweep = book_grid_sweep(_book(), "BTC-USD", [1.0, 2.0])
    assert sweep["full"]["avg_queue_imbalance"] == pytest.approx(0.1, abs=1e-8)
    assert sweep["full"]["avg_spread"] == pytest.approx(0.64, abs=1e-8)
    # Two seconds lands on 0 s, 2 s and 4 s: two ask-heavy, one bid-heavy.
    two = sweep["rows"][1]
    assert two["avg_queue_imbalance"] == pytest.approx(-1 / 6, abs=1e-8)
    assert two["queue_sign_kept"] is False
    assert two["spread_ratio"] == pytest.approx(0.625, abs=1e-8)
    assert two["avg_bid_depth"] + two["avg_ask_depth"] == pytest.approx(4.0, abs=1e-8)
    assert sweep["sign_flips"] == 1


@pytest.mark.parametrize("grid", [[], [0.0], [1.0, -2.0]])
def test_a_grid_spacing_must_be_positive(grid):
    with pytest.raises(ValueError):
        book_grid_sweep(_book(), "BTC-USD", grid)


def _steady_book() -> pl.DataFrame:
    """Five bid-heavy snapshots: the queue rests on the bid at every spacing."""
    rows = []
    for i in range(5):
        rows += [(i * S, "BTC-USD", "bid", 0, 100.0, 3.0), (i * S, "BTC-USD", "ask", 0, 101.0, 1.0)]
    return pl.DataFrame(rows, schema=_SCHEMA, orient="row")


def test_a_spacing_holds_across_books_only_when_every_book_keeps_its_queue_side():
    across = book_grid_across([_book(), _steady_book()], "BTC-USD", [1.0, 2.0])
    assert len(across["books"]) == 2
    one = across["spacings"][0]
    assert one["sign_kept_books"] == 2
    assert (one["spread_ratio_min"], one["spread_ratio_max"]) == (1.0, 1.0)
    assert one["imbalance_drift_max"] == 0.0
    # At two seconds the first book flips and the steady one does not.
    two = across["spacings"][1]
    assert two["sign_kept_books"] == 1
    assert two["spread_ratio_min"] == pytest.approx(0.625, abs=1e-8)
    assert two["spread_ratio_max"] == 1.0
    first = across["books"][0]
    drift = abs(first["rows"][1]["avg_depth_imbalance"] - first["full"]["avg_depth_imbalance"])
    assert two["imbalance_drift_max"] == pytest.approx(drift, abs=1e-8)
    assert two["imbalance_drift_max"] > 0.0
    assert across["held_spacings"] == 1
    # Leaving out the flipping book frees its spacing; leaving out the steady
    # one frees nothing.
    assert across["held_without"] == [2, 1]


def test_each_spacing_names_the_books_that_lose_their_queue_side():
    across = book_grid_across([_book(), _steady_book()], "BTC-USD", [1.0, 2.0])
    assert across["spacings"][0]["sign_lost_by"] == []
    assert across["spacings"][1]["sign_lost_by"] == [0]
    # The names follow input order, not the book: swap them and the index moves.
    swapped = book_grid_across([_steady_book(), _book()], "BTC-USD", [1.0, 2.0])
    assert swapped["spacings"][1]["sign_lost_by"] == [1]
    # Kept and lost partition the books at every spacing.
    for s in across["spacings"] + swapped["spacings"]:
        assert s["sign_kept_books"] + len(s["sign_lost_by"]) == 2


@pytest.mark.parametrize("books", [[], [_book()]])
def test_a_grid_across_books_needs_two_of_them(books):
    with pytest.raises(ValueError):
        book_grid_across(books, "BTC-USD", [1.0])


@pytest.mark.parametrize("grid", [[float("inf")], [float("nan")], [1.0, 2.0, 1.0]])
def test_a_grid_spacing_must_be_finite_and_listed_once(grid):
    # Infinity used to overflow here, while Rust saturated and answered.
    with pytest.raises(ValueError):
        book_grid_sweep(_book(), "BTC-USD", grid)


def test_a_repeated_spacing_is_not_counted_twice_as_held():
    with pytest.raises(ValueError):
        book_grid_across([_book(), _steady_book()], "BTC-USD", [1.0, 1.0])


def test_where_a_grid_starts_can_decide_which_side_the_queue_reports():
    phase = book_grid_phase(_book(), "BTC-USD", [2.0], 2)
    two = phase["spacings"][0]
    # From 0 s it lands on 0, 2, 4 (-1/6); from 1 s on 1, 3 (+0.5). Same book.
    assert two["phases_run"] == 2
    assert (two["snapshots_min"], two["snapshots_max"]) == (2, 3)
    assert two["sign_kept_phases"] == 1
    assert two["first_phase_kept"] is False
    assert two["queue_imbalance_min"] == pytest.approx(-1 / 6, abs=1e-8)
    assert two["queue_imbalance_max"] == pytest.approx(0.5, abs=1e-8)
    assert (phase["held_spacings"], phase["lost_spacings"], phase["split_spacings"]) == (0, 0, 1)


def test_the_first_start_is_the_grid_book_grid_runs():
    grid = [1.0, 2.0, 3.0]
    phase = book_grid_phase(_book(), "BTC-USD", grid, 3)
    sweep = book_grid_sweep(_book(), "BTC-USD", grid)
    for p, r in zip(phase["spacings"], sweep["rows"], strict=True):
        assert p["first_phase_kept"] == r["queue_sign_kept"]
    assert phase["full"] == sweep["full"]


def test_a_start_past_the_end_of_the_book_is_left_out_and_the_counts_partition():
    # At 10 s and five starts, offsets 2 s and 4 s still land on a 4 s book; 6 s
    # and 8 s fall past its end and keep nothing.
    phase = book_grid_phase(_book(), "BTC-USD", [1.0, 10.0], 5)
    assert phase["spacings"][1]["phases_run"] == 3
    assert phase["spacings"][1]["snapshots_max"] == 1
    assert phase["held_spacings"] + phase["lost_spacings"] + phase["split_spacings"] == 2
    steady = book_grid_phase(_steady_book(), "BTC-USD", [1.0, 2.0], 4)
    assert steady["held_spacings"] == 2
    assert (steady["lost_spacings"], steady["split_spacings"]) == (0, 0)


@pytest.mark.parametrize("grid,phases", [([1.0], 0), ([1.0], 1), ([], 2), ([float("inf")], 2)])
def test_a_phase_sweep_needs_two_starts_and_a_clean_grid(grid, phases):
    with pytest.raises(ValueError):
        book_grid_phase(_book(), "BTC-USD", grid, phases)


def _kept_at_start_book() -> pl.DataFrame:
    """Bid-heavy at 0, 3, 4 s and ask-heavy at 1, 2 s; see the Rust twin. A
    two-second grid from 0 s keeps the bid (+1/6); from 1 s it reads exactly 0."""

    def ask_heavy(t):
        return [(t, "BTC-USD", "bid", 0, 100.9, 1.0), (t, "BTC-USD", "ask", 0, 101.0, 3.0)]

    def bid_heavy(t):
        return [(t, "BTC-USD", "bid", 0, 100.0, 3.0), (t, "BTC-USD", "ask", 0, 101.0, 1.0)]

    rows = bid_heavy(0) + ask_heavy(S) + ask_heavy(2 * S) + bid_heavy(3 * S) + bid_heavy(4 * S)
    return pl.DataFrame(rows, schema=_SCHEMA, orient="row")


def test_a_spacing_holds_across_books_only_when_every_start_on_every_book_keeps_it():
    across = book_grid_phase_across([_book(), _steady_book()], "BTC-USD", [1.0, 2.0], 2)
    assert len(across["books"]) == 2
    one = across["spacings"][0]
    assert one["held_books"] == 2
    assert one["lost_by"] == [] and one["split_by"] == []
    # At two seconds the first book splits: lost from 0 s, kept from 1 s.
    two = across["spacings"][1]
    assert (two["held_books"], two["first_phase_books"]) == (1, 1)
    assert two["split_by"] == [0]
    assert two["lost_by"] == []
    assert across["held_spacings"] == 1
    assert across["held_without"] == [2, 1]
    # Held, lost and split partition the books at every spacing.
    for s in across["spacings"]:
        assert s["held_books"] + len(s["lost_by"]) + len(s["split_by"]) == 2


def test_a_spacing_held_at_the_first_start_on_every_book_can_still_split():
    books = [_kept_at_start_book(), _steady_book()]
    across = book_grid_phase_across(books, "BTC-USD", [2.0], 2)
    # book-grid-across reads only the first start and calls the spacing held.
    first = book_grid_across(books, "BTC-USD", [2.0])
    assert first["held_spacings"] == 1
    assert across["first_phase_held_spacings"] == first["held_spacings"]
    # Started from 1 s, the grid loses the first book's side.
    assert across["held_spacings"] == 0
    assert across["spacings"][0]["split_by"] == [0]


def test_a_split_spacing_counts_the_starts_that_keep_it_over_every_book():
    books = [_kept_at_start_book(), _steady_book()]
    across = book_grid_phase_across(books, "BTC-USD", [2.0], 2)
    s = across["spacings"][0]
    # Split, not lost: the first book keeps one start of two, the steady book both.
    assert s["held_books"] == 1
    assert (s["kept_starts"], s["starts_run"]) == (3, 4)
    assert s["kept_starts"] == sum(b["spacings"][0]["sign_kept_phases"] for b in across["books"])


def test_every_start_kept_means_every_book_held_and_none_kept_means_every_book_lost():
    books = [_book(), _steady_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        assert s["starts_run"] == sum(b["spacings"][i]["phases_run"] for b in across["books"])
        assert (s["kept_starts"] == s["starts_run"]) == (s["held_books"] == len(books))
        assert (s["kept_starts"] == 0) == (len(s["lost_by"]) == len(books))


def test_the_weakest_book_is_named_and_a_tie_names_the_first():
    # The steady book misses nothing, so the miss belongs to the second book.
    s = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    assert (s["spacings"][0]["most_missed"], s["spacings"][0]["most_missed_book"]) == (1, 1)
    # Two equally weak books: input order decides, not the last one seen.
    s = book_grid_phase_across([_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    assert (s["spacings"][0]["most_missed"], s["spacings"][0]["most_missed_book"]) == (1, 0)


def test_no_book_misses_a_start_exactly_when_every_book_holds():
    books = [_book(), _steady_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        misses = [
            b["spacings"][i]["phases_run"] - b["spacings"][i]["sign_kept_phases"]
            for b in across["books"]
        ]
        assert s["most_missed"] == max(misses) == misses[s["most_missed_book"]]
        assert misses.index(max(misses)) == s["most_missed_book"]
        assert (s["most_missed"] == 0) == (s["held_books"] == len(books))


def test_a_lone_weak_book_leaves_a_gap_and_two_weak_books_tie():
    # Only the second book misses, so nothing is left for the rest.
    s = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    assert (s["spacings"][0]["most_missed"], s["spacings"][0]["next_most_missed"]) == (1, 0)
    # Two equally weak books: the runner-up misses as often as the weakest.
    s = book_grid_phase_across([_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    assert (s["spacings"][0]["most_missed"], s["spacings"][0]["next_most_missed"]) == (1, 1)


def test_the_runner_up_is_the_second_largest_miss_count():
    books = [_book(), _steady_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        misses = sorted(
            b["spacings"][i]["phases_run"] - b["spacings"][i]["sign_kept_phases"]
            for b in across["books"]
        )
        assert s["next_most_missed"] == misses[-2] <= s["most_missed"]


def test_setting_the_weakest_book_aside_takes_only_its_own_misses():
    # A lone weak book: the rest keep every start they run.
    s = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    s = s["spacings"][0]
    assert (s["kept_without_weakest"], s["run_without_weakest"]) == (2, 2)
    # A tie: the first book is set aside, the second's miss stays behind.
    s = book_grid_phase_across([_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    s = s["spacings"][0]
    assert (s["kept_without_weakest"], s["run_without_weakest"]) == (1, 2)


def test_the_weakest_book_set_aside_accounts_for_exactly_its_misses():
    books = [_book(), _steady_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for s in across["spacings"]:
        missed_total = s["starts_run"] - s["kept_starts"]
        missed_rest = s["run_without_weakest"] - s["kept_without_weakest"]
        assert missed_total - missed_rest == s["most_missed"]
        assert s["next_most_missed"] <= missed_rest
        assert (missed_rest == 0) == (s["next_most_missed"] == 0)


def test_half_the_misses_take_one_weak_book_or_several_even_ones():
    def half(books):
        return book_grid_phase_across(books, "BTC-USD", [2.0], 2)["spacings"][0]["half_missed_by"]

    # Nothing missed: no book is needed to account for it.
    assert half([_steady_book(), _steady_book()]) == 0
    # One weak book carries every miss.
    assert half([_steady_book(), _kept_at_start_book()]) == 1
    # Three books missing one start each: one is a third, two are past half.
    assert half([_kept_at_start_book()] * 3) == 2


def test_half_missed_by_is_the_fewest_books_reaching_half():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        misses = sorted(
            (
                b["spacings"][i]["phases_run"] - b["spacings"][i]["sign_kept_phases"]
                for b in across["books"]
            ),
            reverse=True,
        )
        total, k = sum(misses), s["half_missed_by"]
        assert 2 * sum(misses[:k]) >= total
        assert k == 0 or 2 * sum(misses[: k - 1]) < total
        assert (k == 1) == (total > 0 and 2 * s["most_missed"] >= total)


def test_the_strongest_side_missed_is_the_clearest_full_rate_side_a_grid_loses():
    # Nothing missed: no side was lost, however clear.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["strongest_side_missed"] == 0.0
    # Only the second book misses, so only its full-rate side counts, not the
    # steady book's, however clear that one is.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    lost = abs(across["books"][1]["full"]["avg_queue_imbalance"])
    assert lost > 0
    assert across["spacings"][0]["strongest_side_missed"] == lost


def test_a_book_with_a_clearer_side_than_the_strongest_missed_holds():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        for b in across["books"]:
            side = abs(b["full"]["avg_queue_imbalance"])
            missed = b["spacings"][i]["phases_run"] - b["spacings"][i]["sign_kept_phases"]
            assert missed == 0 or side <= s["strongest_side_missed"]
        assert (s["strongest_side_missed"] == 0) == (s["held_books"] == len(books))


def test_the_faintest_side_held_is_the_weakest_full_rate_side_a_grid_keeps():
    # Only the steady book keeps every start, so only its side counts, not the
    # missing book's, however faint that one is.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    kept = abs(across["books"][0]["full"]["avg_queue_imbalance"])
    assert kept > 0
    assert across["spacings"][0]["held_books"] == 1
    assert across["spacings"][0]["faintest_side_held"] == kept
    # No book held: there is no side kept to report.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["held_books"] == 0
    assert across["spacings"][0]["faintest_side_held"] == 0.0


def test_every_book_held_is_at_least_as_clear_as_the_faintest_side_held():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        held = [
            abs(b["full"]["avg_queue_imbalance"])
            for b in across["books"]
            if b["spacings"][i]["phases_run"] == b["spacings"][i]["sign_kept_phases"]
        ]
        assert all(side >= s["faintest_side_held"] for side in held)
        assert (s["faintest_side_held"] in held) == (s["held_books"] > 0)


def test_held_no_clearer_counts_the_kept_books_a_lost_side_outshines():
    # Nothing missed: no lost side to outshine a kept one.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["held_books"] == 2
    assert across["spacings"][0]["strongest_side_missed"] == 0.0
    assert across["spacings"][0]["held_no_clearer"] == 0
    # One kept, one missed: the kept book counts only if its side is no clearer.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    kept, lost = (abs(b["full"]["avg_queue_imbalance"]) for b in across["books"])
    assert across["spacings"][0]["held_no_clearer"] == int(kept <= lost)
    # No book held: nothing to count.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["held_no_clearer"] == 0


def test_held_no_clearer_is_zero_exactly_when_side_strength_separates():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for s in across["spacings"]:
        assert 0 <= s["held_no_clearer"] <= s["held_books"]
        separates = s["held_books"] == 0 or s["faintest_side_held"] > s["strongest_side_missed"]
        assert (s["held_no_clearer"] == 0) == separates


def test_missed_no_fainter_counts_the_lost_books_a_kept_side_does_not_outshine():
    # Nothing missed: no lost book to count.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["missed_no_fainter"] == 0
    # One kept, one missed: the missed book counts only if its side is as clear.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    kept, lost = (abs(b["full"]["avg_queue_imbalance"]) for b in across["books"])
    assert across["spacings"][0]["missed_no_fainter"] == int(lost >= kept)
    # No book held: no kept side to compare with, so 0 rather than every book.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["held_books"] == 0
    assert across["spacings"][0]["missed_no_fainter"] == 0


def test_missed_no_fainter_and_held_no_clearer_see_the_same_overlap():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for s in across["spacings"]:
        missing = len(books) - s["held_books"]
        assert 0 <= s["missed_no_fainter"] <= missing
        both_sides = s["held_books"] > 0 and s["kept_starts"] < s["starts_run"]
        if both_sides:
            assert (s["missed_no_fainter"] == 0) == (s["held_no_clearer"] == 0)
            assert (s["missed_no_fainter"] == 0) == (
                s["faintest_side_held"] > s["strongest_side_missed"]
            )
        else:
            assert s["missed_no_fainter"] == 0


def test_strongest_missed_book_names_the_book_whose_lost_side_is_clearest():
    # Nothing missed: no book to name, rather than book 0.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["strongest_missed_book"] is None
    # One kept, one missed: the missed book is named even though it is second.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["strongest_missed_book"] == 1
    # Two identical missed books: the first of the tie.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["strongest_missed_book"] == 0


def test_strongest_missed_book_carries_the_strongest_side_missed():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        j = s["strongest_missed_book"]
        if s["kept_starts"] == s["starts_run"]:
            assert j is None
        else:
            b = across["books"][j]
            assert b["spacings"][i]["sign_kept_phases"] < b["spacings"][i]["phases_run"]
            assert abs(b["full"]["avg_queue_imbalance"]) == s["strongest_side_missed"]


def test_faintest_held_book_names_the_book_whose_kept_side_is_faintest():
    # Nothing held: no book to name, rather than book 0.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["faintest_held_book"] is None
    # One missed, one kept: the held book is named even though it is second.
    across = book_grid_phase_across([_kept_at_start_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["faintest_held_book"] == 1
    # Two identical held books: the first of the tie.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["faintest_held_book"] == 0


def test_faintest_held_book_carries_the_faintest_side_held():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        j = s["faintest_held_book"]
        if s["held_books"] == 0:
            assert j is None
        else:
            b = across["books"][j]
            assert b["spacings"][i]["sign_kept_phases"] == b["spacings"][i]["phases_run"]
            assert abs(b["full"]["avg_queue_imbalance"]) == s["faintest_side_held"]


def test_most_missed_side_is_the_side_of_the_book_losing_the_most_starts():
    # Nothing missed: no side to report, rather than book 0's.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["most_missed_side"] is None
    # One book misses: its own side, never above the clearest side lost.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    s = across["spacings"][0]
    assert s["most_missed_book"] == 1
    assert s["most_missed_side"] == abs(across["books"][1]["full"]["avg_queue_imbalance"])
    assert s["most_missed_side"] <= s["strongest_side_missed"]


def test_most_missed_side_reads_off_most_missed_book():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for s in across["spacings"]:
        if s["most_missed"] == 0:
            assert s["most_missed_side"] is None
        else:
            b = across["books"][s["most_missed_book"]]
            assert s["most_missed_side"] == abs(b["full"]["avg_queue_imbalance"])
            assert s["most_missed_side"] <= s["strongest_side_missed"]


def test_faintest_side_missed_is_the_low_end_of_the_sides_lost():
    # Nothing missed: no faintest lost side, rather than 0.0.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["faintest_side_missed"] is None
    # One book misses: both ends of the range are its side.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    s = across["spacings"][0]
    assert s["faintest_side_missed"] == s["strongest_side_missed"]
    assert s["faintest_side_missed"] <= s["most_missed_side"]


def test_faintest_side_missed_bounds_every_missing_book_from_below():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        lost = [
            abs(b["full"]["avg_queue_imbalance"])
            for b in across["books"]
            if b["spacings"][i]["sign_kept_phases"] < b["spacings"][i]["phases_run"]
        ]
        if not lost:
            assert s["faintest_side_missed"] is None
        else:
            assert s["faintest_side_missed"] == min(lost)
            assert s["faintest_side_missed"] <= s["most_missed_side"]


def test_strongest_side_held_is_the_high_end_of_the_sides_kept():
    # No book held: no strongest kept side, rather than 0.0.
    books = [_kept_at_start_book(), _kept_at_start_book()]
    s = book_grid_phase_across(books, "BTC-USD", [2.0], 2)["spacings"][0]
    assert s["held_books"] == 0
    assert s["strongest_side_held"] is None
    # One book held: both ends of the kept range are its side.
    books = [_steady_book(), _kept_at_start_book()]
    s = book_grid_phase_across(books, "BTC-USD", [2.0], 2)["spacings"][0]
    assert s["held_books"] == 1
    assert s["strongest_side_held"] == s["faintest_side_held"]


def test_strongest_side_held_bounds_every_held_book_from_above():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        kept = [
            abs(b["full"]["avg_queue_imbalance"])
            for b in across["books"]
            if b["spacings"][i]["sign_kept_phases"] == b["spacings"][i]["phases_run"]
        ]
        if not kept:
            assert s["strongest_side_held"] is None
        else:
            assert s["strongest_side_held"] == max(kept)
            assert s["strongest_side_held"] >= s["faintest_side_held"]


def test_faintest_missed_book_names_the_book_whose_lost_side_is_faintest():
    # Nothing missed: no book to name, rather than book 0.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["faintest_missed_book"] is None
    # One kept, one missed: the missed book is named even though it is second.
    across = book_grid_phase_across([_steady_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["faintest_missed_book"] == 1
    # Two identical missed books: the first of the tie.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["faintest_missed_book"] == 0


def test_faintest_missed_book_carries_the_faintest_side_missed():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        j = s["faintest_missed_book"]
        if s["faintest_side_missed"] is None:
            assert j is None
        else:
            b = across["books"][j]
            assert b["spacings"][i]["sign_kept_phases"] < b["spacings"][i]["phases_run"]
            assert abs(b["full"]["avg_queue_imbalance"]) == s["faintest_side_missed"]


def test_strongest_held_book_names_the_book_whose_kept_side_is_clearest():
    # No book held: no book to name, rather than book 0.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["strongest_held_book"] is None
    # One missed, one kept: the kept book is named even though it is second.
    across = book_grid_phase_across([_kept_at_start_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["strongest_held_book"] == 1
    # Two identical held books: the first of the tie.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["strongest_held_book"] == 0


def test_strongest_held_book_carries_the_strongest_side_held():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for i, s in enumerate(across["spacings"]):
        j = s["strongest_held_book"]
        if s["strongest_side_held"] is None:
            assert j is None
        else:
            b = across["books"][j]
            assert b["spacings"][i]["sign_kept_phases"] == b["spacings"][i]["phases_run"]
            assert abs(b["full"]["avg_queue_imbalance"]) == s["strongest_side_held"]


def test_side_margin_is_the_gap_between_the_faintest_kept_and_clearest_lost_sides():
    # Nothing held, or nothing missed: no gap to measure, rather than 0.0.
    across = book_grid_phase_across(
        [_kept_at_start_book(), _kept_at_start_book()], "BTC-USD", [2.0], 2
    )
    assert across["spacings"][0]["side_margin"] is None
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [2.0], 2)
    assert across["spacings"][0]["side_margin"] is None
    # One lost, one kept: the faintest kept side less the clearest lost one.
    across = book_grid_phase_across([_kept_at_start_book(), _steady_book()], "BTC-USD", [2.0], 2)
    s = across["spacings"][0]
    assert s["side_margin"] == s["faintest_side_held"] - s["strongest_side_missed"]


def test_side_margin_is_positive_exactly_when_side_strength_separates():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    for s in across["spacings"]:
        if s["held_books"] == 0 or s["strongest_missed_book"] is None:
            assert s["side_margin"] is None
        else:
            assert (s["side_margin"] > 0) == (s["held_no_clearer"] == 0)


def test_widest_margin_spacing_names_the_first_spacing_with_the_largest_margin():
    # No margin anywhere: no spacing to name, rather than the first one.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["widest_margin_spacing"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margins = [s["side_margin"] for s in across["spacings"]]
    widest = max(m for m in margins if m is not None)
    assert across["widest_margin_spacing"] == across["spacings"][margins.index(widest)]["every_s"]


def test_widest_margin_spacing_is_null_only_when_every_margin_is():
    books = [_kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    no_margin = all(s["side_margin"] is None for s in across["spacings"])
    assert (across["widest_margin_spacing"] is None) == no_margin


def test_separated_spacings_are_exactly_those_where_no_kept_side_is_fainter_than_a_lost_one():
    # No book misses anywhere: there is nothing to separate from.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["separated_spacings"] == []
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    assert across["separated_spacings"] == [
        s["every_s"]
        for s in across["spacings"]
        if s["side_margin"] is not None and s["held_no_clearer"] == 0
    ]
    # A separated spacing has a margin, so the widest one is named.
    if across["separated_spacings"]:
        assert across["widest_margin_spacing"] is not None


def test_separated_spacings_keep_grid_order_and_never_outnumber_the_grid():
    books = [_book(), _steady_book(), _kept_at_start_book()]
    grid = [2.0, 0.5, 1.0]
    across = book_grid_phase_across(books, "BTC-USD", grid, 2)
    sep = across["separated_spacings"]
    assert len(sep) <= len(grid)
    assert sep == [g for g in grid if g in sep]


def test_separated_without_matches_the_sweep_rerun_with_each_book_removed():
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    grid = [0.5, 1.0, 2.0]
    across = book_grid_phase_across(books, "BTC-USD", grid, 2)
    assert len(across["separated_without"]) == len(books)
    for out in range(len(books)):
        rest = [*books[:out], *books[out + 1 :]]
        rerun = book_grid_phase_across(rest, "BTC-USD", grid, 2)
        assert across["separated_without"][out] == len(rerun["separated_spacings"])


def test_separated_without_is_zero_when_one_book_is_left():
    # One book left alone cannot be both kept and lost.
    across = book_grid_phase_across([_book(), _steady_book()], "BTC-USD", [0.5, 1.0, 2.0], 2)
    assert across["separated_without"] == [0, 0]


@pytest.mark.parametrize(
    "mixed, steady, expected",
    [(2, 2, [2.0]), (1, 2, []), (2, 1, [])],
)
def test_separated_throughout_needs_two_kept_and_two_lost_books(mixed, steady, expected):
    # At two seconds the mixed book is lost (side 0.1) and the steady one kept
    # (0.5), so every mix of them is separated there. Only with two of each does
    # it stay separated whichever book is left out.
    books = [_book()] * mixed + [_steady_book()] * steady
    grid = [1.0, 2.0]
    across = book_grid_phase_across(books, "BTC-USD", grid, 2)
    assert across["separated_spacings"] == [2.0]
    assert across["separated_throughout"] == expected
    # Checked against the sweep rerun with each book removed.
    survivors = across["separated_spacings"]
    for out in range(len(books)):
        rerun = book_grid_phase_across([*books[:out], *books[out + 1 :]], "BTC-USD", grid, 2)
        survivors = [s for s in survivors if s in rerun["separated_spacings"]]
    assert across["separated_throughout"] == survivors


def _resized(df: pl.DataFrame, size: float) -> pl.DataFrame:
    """The book with its heavy size of 3 replaced, which moves how clear its
    side is and not when it flips."""
    heavy = pl.when(pl.col("size") == 3.0).then(size).otherwise(pl.col("size"))
    return df.with_columns(heavy.alias("size"))


@pytest.mark.parametrize(
    "names, expected",
    [
        # Either end of the overlap is enough on its own.
        (["lost", "clear_lost", "faint_kept", "kept"], [1, 2]),
        # No second kept book: only the lost end can go.
        (["lost", "clear_lost", "faint_kept"], [1]),
        # No second lost book: only the kept end can go.
        (["clear_lost", "faint_kept", "kept"], [1]),
        # Two books at each end: no single one is the whole overlap.
        (["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"], []),
        # One kept and one lost: leaving either out leaves no margin.
        (["clear_lost", "faint_kept"], []),
        # Already separated, so nothing has to be left out.
        (["lost", "lost", "kept", "kept"], []),
    ],
)
def test_separated_only_without_names_each_book_that_alone_is_the_overlap(names, expected):
    # At two seconds the sides lost are 0.1 and 0.16, those kept 0.12 and 0.5.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    grid = [1.0, 2.0]
    across = book_grid_phase_across(books, "BTC-USD", grid, 2)
    one, two = across["spacings"]
    # Every book is kept at one second: no margin, so nothing to separate.
    assert one["side_margin"] is None
    assert one["separated_only_without"] == []
    assert two["separated_only_without"] == expected
    if len(books) > 2 and not across["separated_spacings"]:
        # Checked against the sweep rerun with each book removed.
        for out in range(len(books)):
            rest = [*books[:out], *books[out + 1 :]]
            rerun = book_grid_phase_across(rest, "BTC-USD", grid, 2)
            assert (rerun["separated_spacings"] == [2.0]) == (out in expected)


@pytest.mark.parametrize(
    "names, expected",
    [
        # One book at each end of the overlap; the faint lost and the clear
        # kept sides are outside it.
        (["lost", "clear_lost", "faint_kept", "kept"], [1, 2]),
        (["lost", "clear_lost", "faint_kept"], [1, 2]),
        # Two books at each end: all four are inside, though no single one
        # left out would separate the spacing.
        (["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"], [1, 2, 3, 4]),
        (["clear_lost", "faint_kept"], [0, 1]),
        # Already separated: no overlap.
        (["lost", "lost", "kept", "kept"], []),
    ],
)
def test_overlap_books_names_every_book_inside_the_overlap(names, expected):
    # At two seconds the sides lost are 0.1 and 0.16, those kept 0.12 and 0.5:
    # the overlap runs from 0.12 to 0.16.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    across = book_grid_phase_across(books, "BTC-USD", [1.0, 2.0], 2)
    one, two = across["spacings"]
    # Every book is kept at one second: no margin, so no overlap.
    assert one["overlap_books"] == []
    assert two["overlap_books"] == expected
    if expected:
        assert two["side_margin"] <= 0
        assert len(two["overlap_books"]) == two["held_no_clearer"] + two["missed_no_fainter"]
    assert set(two["separated_only_without"]) <= set(two["overlap_books"])


@pytest.mark.parametrize(
    "names, expected",
    [
        (["lost", "clear_lost", "faint_kept", "kept"], [1, 2]),
        (["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"], [1, 2, 3, 4]),
        # Already separated: nowhere overlaps, so no book is named.
        (["lost", "lost", "kept", "kept"], []),
    ],
)
def test_overlap_throughout_names_the_books_inside_every_overlap(names, expected):
    # At two seconds the sides lost are 0.1 and 0.16, those kept 0.12 and 0.5;
    # at one second every book is kept, so two seconds is the only overlap.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    across = book_grid_phase_across(books, "BTC-USD", [1.0, 2.0], 2)
    assert across["overlap_throughout"] == expected
    assert across["overlap_throughout"] == across["spacings"][1]["overlap_books"]
    # One second alone has no margin: nothing overlaps, nothing is named,
    # though the books that overlap at two seconds are all there.
    one = book_grid_phase_across(books, "BTC-USD", [1.0], 2)
    assert one["spacings"][0]["side_margin"] is None
    assert one["overlap_throughout"] == []


@pytest.mark.parametrize(
    "names, expected",
    [
        (["lost", "clear_lost", "faint_kept", "kept"], [0, 1, 1, 0]),
        (
            ["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"],
            [0, 1, 1, 1, 1, 0],
        ),
        # Already separated: no overlap, so every book counts none.
        (["lost", "lost", "kept", "kept"], [0, 0, 0, 0]),
    ],
)
def test_overlap_count_says_how_many_overlaps_each_book_is_inside(names, expected):
    # Two seconds is the only overlap (sides lost 0.1 and 0.16, kept 0.12 and
    # 0.5), so a book counts one if it is inside it and none otherwise.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    across = book_grid_phase_across(books, "BTC-USD", [1.0, 2.0], 2)
    assert across["overlap_count"] == expected
    # The books inside every overlap are exactly those counted in all of them.
    overlaps = sum(
        s["side_margin"] is not None and s["side_margin"] <= 0 for s in across["spacings"]
    )
    everywhere = [j for j, c in enumerate(across["overlap_count"]) if overlaps and c == overlaps]
    assert everywhere == across["overlap_throughout"]
    # One second alone has no margin: nothing overlaps, every count is zero.
    one = book_grid_phase_across(books, "BTC-USD", [1.0], 2)
    assert one["overlap_count"] == [0] * len(books)


@pytest.mark.parametrize(
    "names, expected",
    [
        (["lost", "clear_lost", "faint_kept", "kept"], [1, 2]),
        (["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"], [1, 2, 3, 4]),
        (["lost", "lost", "kept", "kept"], []),
    ],
)
def test_most_overlapped_names_the_books_with_the_highest_overlap_count(names, expected):
    # Two seconds is the only overlap, so the books inside it are the most
    # overlapped, and with nothing overlapping no book is.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    across = book_grid_phase_across(books, "BTC-USD", [1.0, 2.0], 2)
    assert across["most_overlapped"] == expected
    # Every book named has the top count, and no book left out has it.
    top = max(across["overlap_count"])
    for j, c in enumerate(across["overlap_count"]):
        assert (j in across["most_overlapped"]) == (top > 0 and c == top)
    # Whenever some book is inside every overlap, those are the most overlapped.
    if across["overlap_throughout"]:
        assert across["most_overlapped"] == across["overlap_throughout"]


@pytest.mark.parametrize(
    "names, expected",
    [
        (["lost", "clear_lost", "faint_kept", "kept"], [0, 3]),
        (["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"], [0, 5]),
        (["lost", "lost", "kept", "kept"], [0, 1, 2, 3]),
    ],
)
def test_never_overlapped_names_the_books_outside_every_overlap(names, expected):
    # Two seconds is the only overlap: the clearest lost and faintest kept books
    # are inside it, the two at the outer ends are not, and with nothing
    # overlapping every book is outside.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    across = book_grid_phase_across(books, "BTC-USD", [1.0, 2.0], 2)
    assert across["never_overlapped"] == expected
    # A book is named exactly when its count is zero, so no book is both
    # never overlapped and most overlapped.
    for j, c in enumerate(across["overlap_count"]):
        assert (j in across["never_overlapped"]) == (c == 0)
        assert not (j in across["never_overlapped"] and j in across["most_overlapped"])


@pytest.mark.parametrize(
    "names, expected",
    [
        (["lost", "clear_lost", "faint_kept", "kept"], [2.0]),
        (["lost", "clear_lost", "clear_lost", "faint_kept", "faint_kept", "kept"], [2.0]),
        (["lost", "lost", "kept", "kept"], []),
    ],
)
def test_overlapped_spacings_lists_the_overlaps_the_counts_are_taken_over(names, expected):
    # Two seconds is the only overlap with the clear books in, and nothing
    # overlaps without them, so the list is [2.0] and then empty.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    books = [made[n] for n in names]
    across = book_grid_phase_across(books, "BTC-USD", [1.0, 2.0], 2)
    assert across["overlapped_spacings"] == expected
    # Overlapped and separated split the spacings that have a margin, and no
    # book is inside more overlaps than there are.
    for s in across["spacings"]:
        over = s["every_s"] in across["overlapped_spacings"]
        sep = s["every_s"] in across["separated_spacings"]
        assert (over or sep) == (s["side_margin"] is not None)
        assert not (over and sep)
    assert max(across["overlap_count"], default=0) <= len(across["overlapped_spacings"])


@pytest.mark.parametrize(
    "names",
    [
        ["kept", "kept"],
        ["lost", "lost"],
        ["lost", "clear_lost", "faint_kept", "kept"],
        ["lost", "lost", "kept", "kept"],
    ],
)
def test_marginless_spacings_completes_the_partition_of_the_grid(names):
    # Two copies of one book are kept together or lost together at every
    # spacing, so no spacing has both a kept and a lost side: the whole grid is
    # marginless. Mixed books leave each spacing in exactly one of the lists.
    made = {
        "lost": _book(),
        "clear_lost": _resized(_book(), 9.0),
        "faint_kept": _resized(_steady_book(), 1.28),
        "kept": _steady_book(),
    }
    across = book_grid_phase_across([made[n] for n in names], "BTC-USD", [1.0, 2.0], 2)
    if len(names) == 2:
        assert across["marginless_spacings"] == [1.0, 2.0]
        assert across["separated_spacings"] == []
        assert across["overlapped_spacings"] == []
    for s in across["spacings"]:
        none = s["every_s"] in across["marginless_spacings"]
        assert none == (s["side_margin"] is None)
        lists = ("separated_spacings", "overlapped_spacings", "marginless_spacings")
        assert sum(s["every_s"] in across[k] for k in lists) == 1


@pytest.mark.parametrize(
    "books, grid, phases",
    [
        (1, [1.0], 2),
        (2, [1.0], 1),
        (2, [1.0, 1.0], 2),
        (2, [float("inf")], 2),
    ],
)
def test_a_phase_sweep_across_books_needs_two_books_two_starts_and_a_clean_grid(
    books, grid, phases
):
    with pytest.raises(ValueError):
        book_grid_phase_across([_book(), _steady_book()][:books], "BTC-USD", grid, phases)


def test_narrowest_margin_spacing_names_the_deepest_overlap_and_mirrors_the_widest():
    # No margin anywhere: no spacing to name, on either end.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["narrowest_margin_spacing"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margins = [s["side_margin"] for s in across["spacings"]]
    least = min(m for m in margins if m is not None)
    assert across["narrowest_margin_spacing"] == across["spacings"][margins.index(least)]["every_s"]
    # Named exactly when the widest is; the deepest overlap is an overlap.
    assert (across["narrowest_margin_spacing"] is None) == (across["widest_margin_spacing"] is None)
    e = across["narrowest_margin_spacing"]
    if across["overlapped_spacings"]:
        assert e in across["overlapped_spacings"]
    assert e not in across["marginless_spacings"]


def test_narrowest_margin_lead_is_how_far_the_runner_up_sits_above_the_deepest_overlap():
    # No margin anywhere: nothing to lead.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["narrowest_margin_lead"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margins = sorted(s["side_margin"] for s in across["spacings"] if s["side_margin"] is not None)
    expected = margins[1] - margins[0] if len(margins) >= 2 else None
    assert across["narrowest_margin_lead"] == expected
    # Never negative: the runner-up cannot sit below the deepest overlap.
    lead = across["narrowest_margin_lead"]
    if lead is not None:
        assert lead >= 0
        assert across["narrowest_margin_spacing"] is not None
    # One spacing on its own has no runner-up, whatever its margin.
    one = book_grid_phase_across(books, "BTC-USD", [1.0], 2)
    assert one["narrowest_margin_lead"] is None


def test_widest_margin_lead_is_how_far_the_clearest_separation_sits_above_the_runner_up():
    # No margin anywhere: nothing to lead.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["widest_margin_lead"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margins = sorted(
        (s["side_margin"] for s in across["spacings"] if s["side_margin"] is not None), reverse=True
    )
    expected = margins[0] - margins[1] if len(margins) >= 2 else None
    assert across["widest_margin_lead"] == expected
    # Never negative, and with exactly two margins both leads are one gap.
    lead = across["widest_margin_lead"]
    if lead is not None:
        assert lead >= 0
        assert across["widest_margin_spacing"] is not None
        if len(margins) == 2:
            assert across["narrowest_margin_lead"] == lead
    # One spacing on its own has no runner-up, whatever its margin.
    one = book_grid_phase_across(books, "BTC-USD", [1.0], 2)
    assert one["widest_margin_lead"] is None


def test_margin_span_is_how_far_the_clearest_separation_sits_from_the_deepest_overlap():
    # No margin anywhere: nothing to span.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["margin_span"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margins = sorted(
        (s["side_margin"] for s in across["spacings"] if s["side_margin"] is not None), reverse=True
    )
    expected = margins[0] - margins[-1] if len(margins) >= 2 else None
    assert across["margin_span"] == expected
    # The span holds both leads, and with exactly two margins all three are one gap.
    span = across["margin_span"]
    if span is not None:
        assert span >= across["widest_margin_lead"]
        assert span >= across["narrowest_margin_lead"]
        if len(margins) == 2:
            assert across["widest_margin_lead"] == span
    # One spacing on its own spans nothing, whatever its margin.
    one = book_grid_phase_across(books, "BTC-USD", [1.0], 2)
    assert one["margin_span"] is None


def test_overlap_share_is_the_part_of_the_span_below_zero():
    # No span, no share.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["overlap_share"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margins = [s["side_margin"] for s in across["spacings"] if s["side_margin"] is not None]
    span = across["margin_span"]
    if span is not None and span > 0.0:
        most, least = max(margins), min(margins)
        share = across["overlap_share"]
        assert share == (min(most, 0.0) - min(least, 0.0)) / span
        assert 0.0 <= share <= 1.0
        # Every margin separating leaves no overlap; none separating is all overlap.
        assert (share == 0.0) == (least >= 0.0)
        assert (share == 1.0) == (most <= 0.0)
    else:
        assert across["overlap_share"] is None
    # One spacing on its own spans nothing, so it has no share either.
    one = book_grid_phase_across(books, "BTC-USD", [1.0], 2)
    assert one["overlap_share"] is None


def test_overlapped_spacing_share_counts_the_overlapped_spacings():
    # No margin anywhere, no share.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert all(s["side_margin"] is None for s in across["spacings"])
    assert across["overlapped_spacing_share"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margined = sum(1 for s in across["spacings"] if s["side_margin"] is not None)
    if margined == 0:
        assert across["overlapped_spacing_share"] is None
    else:
        share = across["overlapped_spacing_share"]
        # The count of overlapped spacings, not how deep they overlap.
        assert share == len(across["overlapped_spacings"]) / margined
        # Every spacing with a margin is either separated or overlapped.
        assert len(across["overlapped_spacings"]) + len(across["separated_spacings"]) == margined
        # Away from an exact-zero margin, both shares agree on the extremes.
        zero = any(s["side_margin"] == 0.0 for s in across["spacings"])
        if across["overlap_share"] is not None and not zero:
            assert (share == 0.0) == (across["overlap_share"] == 0.0)
            assert (share == 1.0) == (across["overlap_share"] == 1.0)


def test_mean_overlap_depth_averages_how_far_the_overlaps_go():
    # Nothing overlaps where nothing has a margin.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["mean_overlap_depth"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    depths = [
        -s["side_margin"]
        for s in across["spacings"]
        if s["side_margin"] is not None and s["side_margin"] <= 0
    ]
    assert len(depths) == len(across["overlapped_spacings"])
    mean = across["mean_overlap_depth"]
    if mean is None:
        assert not depths
    else:
        # An overlap is a margin at or below zero, so its depth is never negative,
        # and the mean sits between the shallowest and the deepest overlap.
        assert mean >= 0.0
        assert min(depths) - 1e-12 <= mean <= max(depths) + 1e-12
        if len(depths) == 1:
            assert mean == depths[0]


def test_shallowest_overlap_spacing_is_the_overlap_nearest_to_separating():
    # Nothing overlaps where nothing has a margin.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["shallowest_overlap_spacing"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    margin = {s["every_s"]: s["side_margin"] for s in across["spacings"]}
    every_s = across["shallowest_overlap_spacing"]
    if every_s is None:
        assert not across["overlapped_spacings"]
    else:
        # It is one of the overlaps, none of them is shallower, and the first
        # of any tie is named.
        assert every_s in across["overlapped_spacings"]
        top = margin[every_s]
        assert top <= 0.0
        assert all(margin[o] <= top for o in across["overlapped_spacings"])
        assert next(o for o in across["overlapped_spacings"] if margin[o] == top) == every_s
        # The shallowest depth is the least, so the mean is never below it.
        assert across["mean_overlap_depth"] >= -top - 1e-12
        if len(across["overlapped_spacings"]) == 1:
            assert across["narrowest_margin_spacing"] == every_s


def test_shallowest_overlap_margin_is_how_far_the_nearest_overlap_is_from_separating():
    # No overlap, no margin to report.
    across = book_grid_phase_across([_steady_book(), _steady_book()], "BTC-USD", [0.5, 2.0], 2)
    assert across["shallowest_overlap_margin"] is None
    books = [_book(), _steady_book(), _kept_at_start_book(), _kept_at_start_book()]
    across = book_grid_phase_across(books, "BTC-USD", [0.5, 1.0, 2.0], 2)
    # It is null exactly when the spacing is, and otherwise the named spacing's
    # own margin: never above zero, never below another overlap's.
    every_s = across["shallowest_overlap_spacing"]
    assert (across["shallowest_overlap_margin"] is None) == (every_s is None)
    if every_s is not None:
        margin = {s["every_s"]: s["side_margin"] for s in across["spacings"]}
        top = across["shallowest_overlap_margin"]
        assert top == margin[every_s]
        assert top <= 0.0
        assert all(m <= top for m in margin.values() if m is not None and m <= 0.0)
