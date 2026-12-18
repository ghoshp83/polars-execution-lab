# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/), and the project adheres to
[Semantic Versioning](https://semver.org/).

## [0.91.0] - 2026-12-18

### Added
- **`shallowest_overlap_margin`** on `book-grid-phase-across` (Rust and
  Python): the `side_margin` of the overlap nearest to separating (the one
  `shallowest_overlap_spacing` names), null when none overlaps. Says how far
  that overlap is from separating, not only where it is.
- **A forty-ninth recorded day**, `data/real/btc_usd_d49_{1..6}`: Friday
  15:56:20 to 16:06:20 UTC, with 23,775 trades and 290.62 BTC.
- **A forty-fifth full-rate book**, `data/real/btc_usd_d49_book_full.ndjson`:
  fifty levels a side for thirty seconds, 487 snapshots, 14 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- The shallowest overlap is -0.072 at four starts and -0.044 at ten, over five
  times further below zero than the only separated spacing (0.25 s, +0.0075)
  is above it.
- Day forty-nine (queue +0.336, flips only at 5 s) moves no margin. It joins
  the 5 s and 10 s overlaps at both start counts (`most_overlapped` 20 -> 21
  at ten starts).

## [0.90.0] - 2026-12-17

### Added
- **`shallowest_overlap_spacing`** on `book-grid-phase-across` (Rust and
  Python): the `every_s` of the first overlapped spacing with the largest
  `side_margin`, null when none overlaps. The overlap nearest to separating,
  the other end from `narrowest_margin_spacing`.
- **A forty-eighth recorded day**, `data/real/btc_usd_d48_{1..6}`: Thursday
  06:36:50 to 06:46:50 UTC, with 8,460 trades and 38.49 BTC.
- **A forty-fourth full-rate book**, `data/real/btc_usd_d48_book_full.ndjson`:
  fifty levels a side for thirty seconds, 403 snapshots, 102 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On forty-three books the shallowest overlap at four starts is a tie between
  1 s and 2 s (both -0.072), and the first-of-tie rule names 1 s. At ten
  starts it is 0.5 s (-0.044), under a seventh as deep as 10 s.
- Day forty-eight (queue +0.133, flips only at 5 s) moves no margin. At four
  starts it joins all four overlaps (`overlap_throughout` 8 -> 9).

## [0.89.0] - 2026-12-16

### Added
- **`mean_overlap_depth`** on `book-grid-phase-across` (Rust and Python): the
  mean of minus the `side_margin` of the `overlapped_spacings`, null when none
  overlaps. The typical overlap's depth, next to `overlapped_spacing_share`
  (how many overlap) and `margin_span` (the deepest).
- **A forty-seventh recorded day**, `data/real/btc_usd_d47_{1..6}`: Wednesday
  00:33:50 to 00:43:50 UTC, with 14,130 trades and 103.75 BTC.
- **A forty-third full-rate book**, `data/real/btc_usd_d47_book_full.ndjson`:
  fifty levels a side for thirty seconds, 464 snapshots, 35 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On forty-two books the mean overlap depth is 0.237 at four starts and 0.220
  at ten.
- Day forty-seven (queue +0.061, flips from 2 s) moves nothing at four starts.
  At ten starts it is the first book any start loses at 0.5 s, so no spacing
  is held everywhere any more: 0.5 s becomes a shallow overlap (-0.044), five
  of six margins overlap and the mean depth falls to 0.184.

## [0.88.0] - 2026-12-15

### Added
- **`overlapped_spacing_share`** on `book-grid-phase-across` (Rust and
  Python): the number of `overlapped_spacings` over the number of spacings with
  a `side_margin`, null when none has one. It counts where `overlap_share`
  measures.
- **A forty-sixth recorded day**, `data/real/btc_usd_d46_{1..6}`: Tuesday
  01:39:50 to 01:49:50 UTC, with 7,063 trades and 51.84 BTC.
- **A forty-second full-rate book**, `data/real/btc_usd_d46_book_full.ndjson`:
  fifty levels a side for thirty seconds, 443 snapshots, 51 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On forty-one books four of five spacings with a margin overlap (0.8) at both
  start counts, against 0.985 and 0.978 of the span: most spacings overlap, and
  deeply.
- Day forty-six (queue -0.102, flips only at 10 s) changes neither share. At ten
  starts it is the faintest side kept at 2 s, so that margin goes from -0.077
  to -0.145 and leaving out day twenty-seven no longer separates 2 s.

## [0.87.0] - 2026-12-14

### Added
- **`overlap_share`** on `book-grid-phase-across` (Rust and Python): the part
  of `margin_span` lying at or below zero, as a fraction of it. 0 when every
  margin separates, 1 when none does, null when the span is null or 0.
- **A forty-fifth recorded day**, `data/real/btc_usd_d45_{1..6}`: Monday
  01:36:10 to 01:46:10 UTC, with 7,466 trades and 65.32 BTC.
- **A forty-first full-rate book**, `data/real/btc_usd_d45_book_full.ndjson`:
  fifty levels a side for thirty seconds, 431 snapshots, 66 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On forty books the share is 0.985 at four starts and 0.978 at ten: the one
  separated spacing (0.25 s) is less than a fortieth of the spread of margins.
- Day forty-five (queue -0.087, flips only at 2 s) moves no margin. Every start
  keeps it to 1 s, yet its side is fainter than the clearest one lost there, so
  it joins the 1 s overlap at both start counts.

## [0.86.0] - 2026-12-13

### Added
- **`margin_span`** on `book-grid-phase-across` (Rust and Python): the largest
  `side_margin` minus the smallest, null when fewer than two spacings have one.
  It is the distance from `widest_margin_spacing` to `narrowest_margin_spacing`,
  never less than either lead.
- **A forty-fourth recorded day**, `data/real/btc_usd_d44_{1..6}`: Saturday
  23:47:00 to 23:57:00 UTC, with 4,907 trades and 26.41 BTC.
- **A fortieth full-rate book**, `data/real/btc_usd_d44_book_full.ndjson`:
  fifty levels a side for thirty seconds, 279 snapshots, 167 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-nine books the span runs from 0.25 s (+0.0075) to 10 s: 0.501 at
  four starts and 0.340 at ten, over 97% of it overlap. The spread of margins
  measures the deepest overlap, not the widest separation.
- Day forty-four (queue -0.092, flips at 1 s and 2 s) splits every spacing from
  1 s out and moves no margin. At four starts it is inside all four overlaps,
  so `overlap_throughout` and `most_overlapped` grow from six books to seven,
  and it closes the one leave-out (d16) that would have separated 1 s there.

## [0.85.0] - 2026-12-12

### Added
- **`widest_margin_lead`** on `book-grid-phase-across` (Rust and Python): the
  largest `side_margin` minus the second-largest, null when fewer than two
  spacings have one and 0 on a tie, the mirror of `narrowest_margin_lead`. It
  says how firmly `widest_margin_spacing` is the clearest separation.
- **A forty-third recorded day**, `data/real/btc_usd_d43_{1..6}`: Saturday
  00:42:00 to 00:52:00 UTC, with 5,701 trades and 28.78 BTC.
- **A thirty-ninth full-rate book**, `data/real/btc_usd_d43_book_full.ndjson`:
  fifty levels a side for thirty seconds, 319 snapshots, 147 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-eight books 0.25 s, the only separated spacing (+0.0075), leads
  1 s by 0.080 at four starts and 0.077 at ten: ten times its own margin, so
  firmly first because the runner-up overlaps, not because it separates widely.
  At four starts 1 s and 2 s tie as runner-up.
- Day forty-three (queue +0.294, no flips) loses 10 s on two of ten starts
  without entering that overlap and moves no margin, so neither lead moves. It
  joins the 5 s overlap at ten starts and the 5 s and 10 s overlaps at four.

## [0.84.0] - 2026-12-11

### Added
- **`narrowest_margin_lead`** on `book-grid-phase-across` (Rust and Python):
  the second-smallest `side_margin` minus the smallest, null when fewer than
  two spacings have one and 0 on a tie. It says how firmly
  `narrowest_margin_spacing` is the deepest overlap rather than the first of a
  near-tie.
- **A forty-second recorded day**, `data/real/btc_usd_d42_{1..6}`: Friday
  09:31:40 to 09:41:40 UTC, with 5,065 trades and 52.50 BTC.
- **A thirty-eighth full-rate book**, `data/real/btc_usd_d42_book_full.ndjson`:
  fifty levels a side for thirty seconds, 417 snapshots, 77 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-seven books 10 s leads 5 s by 0.183 at four starts and by 0.00066
  at ten: at ten starts the deepest overlap is a near-tie.
- Day forty-two (queue -0.507, no flips) is kept by every start at every
  spacing and moves no margin, so neither lead moves. It joins the 10 s overlap
  at four starts and the 5 s and 10 s overlaps at ten, where it becomes one of
  the most overlapped books (15 -> 16).

## [0.83.0] - 2026-12-10

### Added
- **`narrowest_margin_spacing`** on `book-grid-phase-across` (Rust and
  Python): the `every_s` of the first spacing with the smallest `side_margin`,
  null when no spacing has one. The mirror of `widest_margin_spacing`: where
  kept and lost sides overlap most deeply. It is in `overlapped_spacings`
  whenever that list is not empty.
- **A forty-first recorded day**, `data/real/btc_usd_d41_{1..6}`: Thursday
  07:20:10 to 07:30:10 UTC, with 8,291 trades and 67.56 BTC.
- **A thirty-seventh full-rate book**, `data/real/btc_usd_d41_book_full.ndjson`:
  fifty levels a side for thirty seconds, 443 snapshots, 63 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-six books `narrowest_margin_spacing` is 10 s at four starts and at
  ten. At four starts it is clearly deepest (-0.493 against -0.310 at 5 s); at
  ten starts 5 s trails it by under a thousandth (-0.3319 against -0.3325).
- Day forty-one (queue -0.270, no flips) leaves it there. It joins the 5 s and
  10 s overlaps at four starts and only the 5 s one at ten (`held_no_clearer`
  14 -> 15). No margin and no list moves.

## [0.82.0] - 2026-12-09

### Added
- **`marginless_spacings`** on `book-grid-phase-across` (Rust and Python): the
  `every_s`, in grid order, of each spacing whose `side_margin` is null, where
  no book missed a start or no book kept every start. With
  `separated_spacings` and `overlapped_spacings` it puts every spacing in
  exactly one list.
- **A fortieth recorded day**, `data/real/btc_usd_d40_{1..6}`: Tuesday
  23:22:10 to 23:32:10 UTC, with 8,725 trades and 48.01 BTC.
- **A thirty-sixth full-rate book**, `data/real/btc_usd_d40_book_full.ndjson`:
  fifty levels a side for thirty seconds, 438 snapshots, 60 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-five books `marginless_spacings` is 0.5 s alone at four starts and
  at ten: the one spacing every book keeps at every start. The grid splits one
  separated (0.25 s), four overlapped (1, 2, 5, 10 s), one marginless.
- Day forty (queue +0.199, one flip at 10 s) leaves that split as it is. At ten
  starts it joins the 2 s overlap, kept there no clearer than the clearest
  side lost, so leaving out day five no longer separates 2 s
  (`separated_only_without` [0, 22] -> [22]). At four starts it joins the 5 s
  and 10 s overlaps. No margin moves.

## [0.81.0] - 2026-12-08

### Added
- **`overlapped_spacings`** on `book-grid-phase-across` (Rust and Python): the
  `every_s`, in grid order, of each spacing whose `side_margin` is not
  positive, the overlaps every overlap count is taken over. With
  `separated_spacings` it covers every spacing that has a margin, and no
  book's `overlap_count` can exceed its length.
- **A thirty-ninth recorded day**, `data/real/btc_usd_d39_{1..6}`: Monday
  23:43:40 to 23:53:40 UTC, with 15,790 trades and 208.62 BTC.
- **A thirty-fifth full-rate book**, `data/real/btc_usd_d39_book_full.ndjson`:
  fifty levels a side for thirty seconds, 452 snapshots, 47 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-four books `overlapped_spacings` is 1, 2, 5 and 10 s at four
  starts and at ten. At four starts the six books in `overlap_throughout` are
  inside all four; at ten no book is inside more than two.
- Day thirty-nine (queue -0.283, no flips) joins the 5 s overlap at both
  numbers of starts and the 10 s one at four. At ten starts it is lost at 10 s
  but its side is fainter than every side kept there, so it stays outside that
  overlap. No list and no margin moves, and only 0.25 s is separated.

## [0.80.0] - 2026-12-07

### Added
- **`never_overlapped`** on `book-grid-phase-across` (Rust and Python): the
  books, in book order, whose `overlap_count` is zero, inside no overlap at any
  spacing. It is every book when no spacing has a `side_margin` that is not
  positive, and never shares a book with `most_overlapped`.
- **A thirty-eighth recorded day**, `data/real/btc_usd_d38_{1..6}`: Monday
  08:44:10 to 08:54:10 UTC, with 9,960 trades and 150.04 BTC.
- **A thirty-fourth full-rate book**, `data/real/btc_usd_d38_book_full.ndjson`:
  fifty levels a side for thirty seconds, 471 snapshots, 30 unchanged updates
  skipped. Equivalence tests 42 to 48 now cover it too.

### Notes
- On thirty-three books `never_overlapped` is seven books at four starts and
  nine at ten; the two faintest sides and the two clearest are always among
  them.
- Day thirty-eight (queue +0.024, the second faintest) is split at 1, 2, 5 and
  10 s, but every side lost there is fainter than every side kept, so it joins
  `never_overlapped` at both numbers of starts. At 0.25 s it is the faintest
  side kept, and the only positive margin narrows from 0.023 to 0.0075. No
  other margin moves, and only 0.25 s is separated.

## [0.79.0] - 2026-12-05

### Added
- **`most_overlapped`** on `book-grid-phase-across` (Rust and Python): the
  books, in book order, with the highest `overlap_count`. It equals
  `overlap_throughout` whenever that is not empty, and is empty only when no
  spacing has a `side_margin` that is not positive.
- **A thirty-seventh recorded day**, `data/real/btc_usd_d37_{1..6}`: Friday
  23:50:50 to Saturday 00:00:50 UTC, with 106,103 trades and 1,039.92 BTC, the
  most of both of any recorded day.
- **A thirty-third full-rate book**, `data/real/btc_usd_d37_book_full.ndjson`:
  fifty levels a side for thirty seconds, 499 snapshots, no unchanged updates.
  Equivalence tests 42 to 48 now cover it too.

### Notes
- At four starts `most_overlapped` is the six books in `overlap_throughout`,
  before and after day thirty-seven.
- At ten starts no book is inside every overlap. Day thirty-seven (queue
  +0.579) is lost at 5 s from two starts with the clearest side lost there
  (0.579 against 0.382), so the 5 s margin falls from -0.135 to -0.332 and the
  overlap widens from six books to sixteen. The most overlapped books go from
  five to fifteen, all inside two of the four overlaps. Only 0.25 s is
  separated, at both numbers of starts.

## [0.78.0] - 2026-12-04

### Added
- **`overlap_count`** on `book-grid-phase-across` (Rust and Python): for each
  book, in book order, how many spacings whose `side_margin` is not positive
  list it in `overlap_books`. The books in `overlap_throughout` are those whose
  count is the number of such spacings.
- **A thirty-sixth recorded day**, `data/real/btc_usd_d36_{1..6}`: Thursday
  23:48:40-23:58:40 UTC, with 13,258 trades and 202.50 BTC.
- **A thirty-second full-rate book**, `data/real/btc_usd_d36_book_full.ndjson`:
  fifty levels a side for thirty seconds, 475 snapshots; 28 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- At ten starts four spacings overlap (1, 2, 5 and 10 s) and no book is inside
  more than two of them; days 6, 19, 25, 27 and 35 are inside two. The six
  books inside all four at four starts are inside one or none at ten.
- Day thirty-six (queue +0.158) never flips from the first start. At four
  starts it joins the 5 s and 10 s overlaps (count 2); at ten it is lost at
  2, 5 and 10 s but fainter than every side kept, so its count is 0. No other
  count and no margin moves. Only 0.25 s is separated, at both numbers of
  starts.

## [0.77.0] - 2026-12-03

### Added
- **`overlap_throughout`** on `book-grid-phase-across` (Rust and Python): the
  books, in book order, listed in `overlap_books` at every spacing whose
  `side_margin` is not positive. Empty when no spacing has such a margin, and
  possibly empty when several do, since each can overlap on different books.
- **A thirty-fifth recorded day**, `data/real/btc_usd_d35_{1..6}`: Wednesday
  23:36:10-23:46:10 UTC, with 7,995 trades and 50.28 BTC.
- **A thirty-first full-rate book**, `data/real/btc_usd_d35_book_full.ndjson`:
  fifty levels a side for thirty seconds, 479 snapshots; 25 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- At ten starts no book is inside every overlap: the 1 s and 2 s overlaps
  share none. At four starts six are (days 8, 15, 16, 23, 26 and 28), on thirty
  books and on thirty-one.
- Day thirty-five (queue -0.382) never flips from the first start, but is lost
  at 5 s from one start in ten with a clearer side than any book lost there
  before (0.382 against 0.273). The 5 s overlap at ten starts grows from two
  books to six, the margin goes from -0.027 to -0.135, and
  `separated_only_without` there goes from days twenty-seven and thirty-three
  to none. Only 0.25 s is separated, at both numbers of starts.

## [0.76.0] - 2026-12-02

### Added
- **`overlap_books`** on each `book-grid-phase-across` spacing (Rust and
  Python): where `side_margin` is not positive, the books inside the overlap,
  in book order. A kept book is inside when its side is no clearer than the
  clearest lost one; a lost book when its side is no fainter than the faintest
  kept one. These are the books `held_no_clearer` and `missed_no_fainter`
  count, so its length is their sum. Every book `separated_only_without`
  names is listed. Empty where the spacing is separated or `side_margin` is
  null.
- **A thirty-fourth recorded day**, `data/real/btc_usd_d34_{1..6}`: Wednesday
  00:54:40-01:04:40 UTC, with 6,252 trades and 39.03 BTC.
- **A thirtieth full-rate book**, `data/real/btc_usd_d34_book_full.ndjson`:
  fifty levels a side for thirty seconds, 391 snapshots; 90 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- Day thirty-four (queue +0.582) is kept from every start up to 5 s and lost at
  10 s from two starts in four and one in ten. At four starts it is the
  clearest side lost at 10 s, so the overlap there grows from sixteen books to
  twenty-two and the margin goes from -0.365 to -0.493.
- At ten starts, 2 s and 5 s each miss separation by two books, one at each
  end, the same two `separated_only_without` names; 1 s by five, 10 s by
  fourteen. Only 0.25 s is separated, at both numbers of starts.

## [0.75.0] - 2026-12-01

### Added
- **`separated_only_without`** on each `book-grid-phase-across` spacing (Rust
  and Python): the books any one of which, left out, would separate a spacing
  that is not separated. They are alternatives, not a set to leave out
  together. It is empty where the spacing is already separated, where
  `side_margin` is null, and where no single book is the whole overlap.
- **A thirty-third recorded day**, `data/real/btc_usd_d33_{1..6}`: Tuesday
  10:18:00-10:28:00 UTC, with 4,561 trades and 25.36 BTC.
- **A twenty-ninth full-rate book**, `data/real/btc_usd_d33_book_full.ndjson`:
  fifty levels a side for thirty seconds, 456 snapshots; 45 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Changed
- The READMEs now limit 0.74.0's result, that 5 s stays separated at ten starts
  whichever book is left out, to the twenty-eight books it was measured on. It
  does not hold on twenty-nine. The field is unchanged: it only ever covered
  leaving books out, not adding one.

### Notes
- Day thirty-three (queue -0.273) loses its side at 5 s from two starts in ten.
  Its side is clearer than day twenty-seven's, which is kept, so the 5 s margin
  at ten starts goes from +0.077 to -0.027. Only 0.25 s is still separated,
  `separated_throughout` is empty, and the widest margin moves from 5 s to
  0.25 s, as at four starts.
- At ten starts, leaving out day twenty-seven alone would separate 2 s or 5 s.
  So would day five at 2 s and day thirty-three at 5 s. At four starts it is
  day sixteen at 1 s. At 10 s no single book is enough.

## [0.74.0] - 2026-11-30

### Added
- **`separated_throughout`** on `book-grid-phase-across` (Rust and Python): the
  spacings in `separated_spacings` that stay there whichever one book is left
  out. These are the separated spacings with at least two books held and at
  least two not.
- **A thirty-second recorded day**, `data/real/btc_usd_d32_{1..6}`: Monday
  00:21:40-00:31:40 UTC, with 7,322 trades and 106.71 BTC.
- **A twenty-eighth full-rate book**, `data/real/btc_usd_d32_book_full.ndjson`:
  fifty levels a side for thirty seconds, 411 snapshots; 82 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- With ten starts, 5 s is the only spacing that stays separated whichever book
  is left out. With four starts none does, and 5 s is not separated at all.
- Day thirty-two (queue -0.454) never flips from the first start, but at 10 s it
  loses its side from one start in four and two in ten. It changes neither list
  of separated spacings. With four starts it is the clearest side lost at 10 s,
  where the margin goes from -0.354 to -0.365.

## [0.73.0] - 2026-11-29

### Added
- **`separated_without`** on `book-grid-phase-across` (Rust and Python): for
  each book, how many spacings would be in `separated_spacings` with that book
  left out. It can be above or below the full count.
- **A thirty-first recorded day**, `data/real/btc_usd_d31_{1..6}`: Sunday
  00:19:20-00:29:20 UTC, with 4,333 trades and 17.99 BTC.
- **A twenty-seventh full-rate book**, `data/real/btc_usd_d31_book_full.ndjson`:
  fifty levels a side for thirty seconds, 279 snapshots; 152 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- The 0.25 s separation rests on day seven, the only book lost there. Without
  it the separated count falls from two to one with ten starts and from one to
  zero with four, while the held count rises from one to two. Leaving out day
  five or twenty-seven (ten starts), or day fourteen or sixteen (four), adds
  one. Day thirty-one (queue -0.473) is kept everywhere and changes none of
  these counts.

## [0.72.0] - 2026-11-28

### Added
- **`separated_spacings`** on `book-grid-phase-across` (Rust and Python):
  the `every_s` of each spacing whose `side_margin` is positive, in grid
  order; empty when none is.
- **A thirtieth recorded day**, `data/real/btc_usd_d30_{1..6}`: Saturday
  00:21:30-00:31:30 UTC, with 4,095 trades and 23.24 BTC.
- **A twenty-sixth full-rate book**, `data/real/btc_usd_d30_book_full.ndjson`:
  fifty levels a side for thirty seconds, 317 snapshots; 141 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty-six books side strength separates kept from lost at 0.25 s and
  5 s with ten starts (not neighbours) and at 0.25 s alone with four. The
  half second, held on every book, is never separated, because nothing is
  lost there. Day thirty (queue -0.790) is kept everywhere and changes neither
  list nor any margin.

## [0.71.0] - 2026-11-27

### Added
- **`widest_margin_spacing`** on `book-grid-phase-across` (Rust and Python):
  the `every_s` of the first spacing with the largest `side_margin`, null when
  no spacing has one.
- **A twenty-ninth recorded day**, `data/real/btc_usd_d29_{1..6}`: Friday
  00:17:30-00:27:30 UTC, with 5,287 trades and 39.91 BTC.
- **A twenty-fifth full-rate book**, `data/real/btc_usd_d29_book_full.ndjson`:
  fifty levels a side for thirty seconds, 291 snapshots; 181 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty-five books the widest margin is at 5 s with ten starts and at
  0.25 s with four, so where side strength separates best depends on how many
  starts are tried. Day twenty-nine (queue -0.951, the clearest side of all
  twenty-five) is kept everywhere, takes the strongest kept end from day
  eleven at every spacing, and moves no margin.

## [0.70.0] - 2026-11-26

### Added
- **`side_margin`** on each `book-grid-phase-across` spacing (Rust and
  Python): `faintest_side_held` minus `strongest_side_missed`, null unless
  some book is held and some book misses a start. Above zero exactly when
  `held_no_clearer` is 0, so the separation reads as a width and an overlap
  as a depth.
- **A twenty-eighth recorded day**, `data/real/btc_usd_d28_{1..6}`: the first
  run after midnight UTC, Thursday 00:18:30-00:28:30 UTC, with 13,311 trades
  and 99.02 BTC.
- **A twenty-fourth full-rate book**, `data/real/btc_usd_d28_book_full.ndjson`:
  fifty levels a side for thirty seconds, 485 snapshots; 5 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty-four books at ten starts the margin is positive only at 0.25 s
  (0.023) and 5 s (0.077), so the widest separation is not at the finest
  spacing; 2 s is the exact mirror of 5 s (days five and twenty-seven swap
  ends) and the 10 s overlap is 0.333 deep. Day twenty-eight becomes the
  clearest side lost at 1 s and deepens that overlap from -0.042 to -0.069.
  At four starts only 0.25 s is separated.

## [0.69.0] - 2026-11-25

### Added
- **`strongest_held_book`** on each `book-grid-phase-across` spacing (Rust
  and Python): which book `strongest_side_held` comes from, the first of a
  tie; null when no book is held at every start. The clear-end twin of
  `faintest_held_book`, and the last of the four named ends.
- **A twenty-seventh recorded day**, `data/real/btc_usd_d27_{1..6}`: the
  Wednesday late afternoon after day twenty-six (16:59:20-17:09:20 UTC), with
  25,400 trades and 290.77 BTC.
- **A twenty-third full-rate book**, `data/real/btc_usd_d27_book_full.ndjson`:
  fifty levels a side for thirty seconds, 491 snapshots; 12 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty-three books the clearest side kept is day eleven's at every
  spacing, at ten starts and at four; with v0.68.0's finding, both outer
  named ends are fixed books. Day twenty-seven (+0.247) misses one start at
  2 s, clearer than the faintest side kept there (0.170), so 2 s loses the separation
  it had on twenty-two books (`held_no_clearer` and `missed_no_fainter` 0 to
  1); at 5 s it is held and becomes the faintest side kept.

## [0.68.0] - 2026-11-24

### Added
- **`faintest_missed_book`** on each `book-grid-phase-across` spacing (Rust
  and Python): which book `faintest_side_missed` comes from, the first of a
  tie; null when no book misses a start. The faint-end twin of
  `strongest_missed_book`.
- **A twenty-sixth recorded day**, `data/real/btc_usd_d26_{1..6}`: the Tuesday
  lunchtime after day twenty-five (12:43:10-12:53:10 UTC), with 9,841 trades
  and 91.75 BTC.
- **A twenty-second full-rate book**, `data/real/btc_usd_d26_book_full.ndjson`:
  fifty levels a side for thirty seconds, 486 snapshots; 17 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty-two books the faintest side lost is day seven's (the faintest of
  all) at every spacing where a book misses, at ten starts and at four.
  Day twenty-six (+0.089) splits from 1 s at ten starts; at four starts it is
  held at 10 s and becomes the faintest side kept there, so `held_no_clearer`
  goes from 2 to 3 and `missed_no_fainter` from 1 to 9.

## [0.67.0] - 2026-11-23

### Added
- **`strongest_side_held`** on each `book-grid-phase-across` spacing (Rust
  and Python): the largest full-rate `|avg_queue_imbalance|` of any book held
  at every start, the other end of `faintest_side_held` and never below it;
  null when no book is held.
- **A twenty-fifth recorded day**, `data/real/btc_usd_d25_{1..6}`: the Monday
  morning after day twenty-four (07:37:20-07:47:20 UTC), with 5,121 trades and
  55.56 BTC.
- **A twenty-first full-rate book**, `data/real/btc_usd_d25_book_full.ndjson`:
  fifty levels a side for thirty seconds, 396 snapshots; 76 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty-one books the strongest side kept is day eleven's (0.699, the
  clearest of all) at every spacing, at ten starts and at four, so only the
  faint end of the kept range moves. At ten starts day twenty-five (0.297)
  becomes that faint end at 5 and 10 seconds: 5 s stays separated, but at
  10 s `held_no_clearer` goes from 6 to 7 and `missed_no_fainter` from 1 to 4.

## [0.66.0] - 2026-11-20

### Added
- **`faintest_side_missed`** on each `book-grid-phase-across` spacing (Rust
  and Python): the smallest full-rate `|avg_queue_imbalance|` of any book
  missing a start, the other end of `strongest_side_missed` and never above
  `most_missed_side`; null when no book misses a start.
- **A twenty-fourth recorded day**, `data/real/btc_usd_d24_{1..6}`: the
  Friday morning after day twenty-three (08:50:50-09:00:50 UTC), with 6,272
  trades and 18.72 BTC.
- **A twentieth full-rate book**, `data/real/btc_usd_d24_book_full.ndjson`:
  fifty levels a side for thirty seconds, 319 snapshots; 161 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On twenty books the faintest side lost is day seven's (0.017) at every split
  spacing, at ten starts and at four. At ten seconds the sides lost span 0.017
  to 0.630, so a wide grid loses faint and clear sides alike. At four starts
  day twenty-four's single ten-second miss (0.442) is clearer than the faintest
  side kept (0.387), so side strength no longer separates kept from lost there;
  at ten starts `held_no_clearer` at ten seconds goes from 5 to 6.

## [0.65.0] - 2026-11-19

### Added
- **`most_missed_side`** on each `book-grid-phase-across` spacing (Rust and
  Python): the full-rate `|avg_queue_imbalance|` of `most_missed_book`, never
  above `strongest_side_missed`; null when no book misses a start.
- **A twenty-third recorded day**, `data/real/btc_usd_d23_{1..6}`: the
  Thursday lunchtime after day twenty-two (12:31:00-12:41:00 UTC), with 7,636
  trades and 16.81 BTC.
- **A nineteenth full-rate book**, `data/real/btc_usd_d23_book_full.ndjson`:
  fifty levels a side for thirty seconds, 439 snapshots; 58 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On nineteen books at ten starts the book losing the most starts is day
  seven, the faintest side of all, at every split spacing up to five seconds,
  and day five (0.170) at ten, under a third of the clearest side lost there.
  Misses pile up on faint books while the clearest losses are scattered.
  Day twenty-three is kept at one second on a side fainter than the clearest
  lost, so `held_no_clearer` there goes from 1 to 2.

## [0.64.0] - 2026-11-18

### Added
- **`faintest_held_book`** on each `book-grid-phase-across` spacing (Rust and
  Python): which book `faintest_side_held` comes from, the first of a tie; null
  when no book keeps every start. With `strongest_missed_book`, both edges of
  the side-strength comparison are named books.
- **A twenty-second recorded day**, `data/real/btc_usd_d22_{1..6}`: the
  Wednesday early afternoon after day twenty-one (13:29:30-13:39:30 UTC), with
  9,193 trades and 71.73 BTC.
- **An eighteenth full-rate book**, `data/real/btc_usd_d22_book_full.ndjson`:
  fifty levels a side for thirty seconds, 244 snapshots; 183 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On eighteen books at ten starts the faintest side kept is a different book
  at every spacing (days twelve, seven, fourteen, five, six and thirteen), and
  days seven and five each sit on both edges at neighbouring spacings. Day
  twenty-two keeps its side everywhere, on a side fainter than the clearest one
  lost at ten seconds, so `held_no_clearer` there goes from 4 to 5.

## [0.63.0] - 2026-11-17

### Added
- **`strongest_missed_book`** on each `book-grid-phase-across` spacing (Rust and
  Python): which book `strongest_side_missed` comes from, the first of a tie;
  null when no book misses a start.
- **A twenty-first recorded day**, `data/real/btc_usd_d21_{1..6}`: the Tuesday
  evening after day twenty (17:00:50-17:10:50 UTC), with 45,718 trades and
  315.53 BTC, about five times the trades and over three times the volume of
  any earlier day.
- **A seventeenth full-rate book**, `data/real/btc_usd_d21_book_full.ndjson`:
  fifty levels a side for thirty seconds, 478 snapshots; 19 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- On seventeen books at ten starts the clearest side lost is a different book
  at every spacing that loses any (days seven, eight, sixteen, five and
  twenty). Day twenty-one loses its side once at ten seconds, but more faintly
  than any side kept, so `held_no_clearer` and `missed_no_fainter` are
  unchanged at `[0, 0, 1, 0, 0, 4]` and `[0, 0, 1, 0, 0, 1]`.

## [0.62.0] - 2026-11-16

### Added
- **`missed_no_fainter`** on each `book-grid-phase-across` spacing (Rust and
  Python): how many of the books lost at some start have a full-rate
  `|avg_queue_imbalance|` at or above `faintest_side_held`. It is the other
  side of the overlap `held_no_clearer` counts: 0 when no book holds, and with
  books on both sides 0 exactly when `held_no_clearer` is.
- **A twentieth recorded day**, `data/real/btc_usd_d20_{1..6}`: the Monday
  morning after day nineteen (08:00:10-08:10:10 UTC), with 9,128 trades and
  97.46 BTC, the most of either on any day.
- **A sixteenth full-rate book**, `data/real/btc_usd_d20_book_full.ndjson`:
  fifty levels a side for thirty seconds, 429 snapshots; 70 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Changed
- **Side strength no longer separates kept from lost at ten seconds.** The
  sixteenth book leans hard to the ask (-0.630, the third-clearest side of any
  book) and loses it at one of ten starts at ten seconds. That lifts
  `strongest_side_missed` there from 0.328 to 0.630, above the faintest kept
  side (0.425). The READMEs said since v0.59.0 that books clearer than that
  never lost their side; they now say this held for fifteen books and fails on
  the sixteenth.

### Notes
- On sixteen books at ten starts `held_no_clearer` reads `[0, 0, 1, 0, 0, 4]`
  and `missed_no_fainter` `[0, 0, 1, 0, 0, 1]`: at ten seconds one clear book
  lost once outshines four kept at every start, and at one second there is one
  book on each side (day fourteen kept, day eight lost). At four starts they
  read `[0, 0, 3, 2, 1, 0]` and `[0, 0, 1, 2, 4, 0]`. Sixteen books still hold
  one spacing, the half second.

## [0.61.0] - 2026-11-13

### Added
- **`held_no_clearer`** on each `book-grid-phase-across` spacing (Rust and
  Python): how many of the books kept at every start have a full-rate
  `|avg_queue_imbalance|` at or below `strongest_side_missed`. It is 0 exactly
  when side strength alone separates the books kept from those missed, so an
  overlap reads as a count of books instead of a pair of extremes.
- **A nineteenth recorded day**, `data/real/btc_usd_d19_{1..6}`: the next
  morning, a Friday (08:29:50-08:39:50 UTC), with 6,548 trades, the most of any
  day, and 87.40 BTC, second only to day thirteen.
- **A fifteenth full-rate book**, `data/real/btc_usd_d19_book_full.ndjson`:
  fifty levels a side for thirty seconds, 406 snapshots; 83 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- The one-second overlap v0.60.0 found is a single book. On fifteen books at
  ten starts `held_no_clearer` reads `[0, 0, 1, 0, 0, 0]`, and that one book is
  day fourteen. At four starts it reads `[0, 0, 3, 2, 1, 0]`. This is measured
  on fifteen books, not proven.
- The fifteenth book leans to the ask (-0.328) and loses its side at two of ten
  starts at ten seconds only. That lifts `strongest_side_missed` there from
  0.297 to 0.328, still under the faintest kept side (0.425). Fifteen books
  still hold one spacing, the half second.

## [0.60.0] - 2026-11-12

### Added
- **`faintest_side_held`** on each `book-grid-phase-across` spacing (Rust and
  Python): the smallest full-rate `|avg_queue_imbalance|` of any book that keeps
  its queue side at every start. It is 0.0 when no book does. Above
  `strongest_side_missed`, side strength alone separates the books kept from
  those missed at that spacing.
- **An eighteenth recorded day**, `data/real/btc_usd_d18_{1..6}`: the next
  morning, a Thursday (08:46:50-08:56:50 UTC), with 3,003 trades and 12.81 BTC,
  about two fifths of day seventeen's volume.
- **A fourteenth full-rate book**, `data/real/btc_usd_d18_book_full.ndjson`:
  fifty levels a side for thirty seconds, 307 snapshots; 153 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- Side strength nearly separates the books a grid keeps from those it loses.
  On fourteen books at ten starts `faintest_side_held` reads
  `[0.039, 0.017, 0.072, 0.170, 0.297, 0.425]` against `strongest_side_missed`
  `[0.017, 0, 0.114, 0.144, 0.170, 0.297]`. It is clearer at every spacing but
  one second, where day fourteen (0.072) keeps its side and day eight (0.114)
  does not. At four starts the two overlap at one, two and five seconds. This
  is measured on fourteen books, not proven.
- The fourteenth book leans to the bid (+0.536) and keeps its side at every
  spacing from every start, so the misses stay `[10, 0, 12, 17, 22, 28]`.
  Fourteen books still hold one spacing, the half second.

## [0.59.0] - 2026-11-11

### Added
- **`strongest_side_missed`** on each `book-grid-phase-across` spacing (Rust
  and Python): the largest full-rate `|avg_queue_imbalance|` of any book that
  loses its queue side at one start or more. It is 0.0 only when no book misses
  a start.
- **A seventeenth recorded day**, `data/real/btc_usd_d17_{1..6}`: the next
  morning, a Wednesday (09:07:30-09:17:30 UTC), with 3,092 trades and 31.33 BTC,
  nearly twice day sixteen's volume.
- **A thirteenth full-rate book**, `data/real/btc_usd_d17_book_full.ndjson`:
  fifty levels a side for thirty seconds, 345 snapshots; 117 unchanged updates
  were not written. Equivalence tests 42 to 48 now cover it too.

### Notes
- A wide grid loses only the fainter sides. On thirteen books at ten starts
  `strongest_side_missed` reads `[0.017, 0, 0.114, 0.144, 0.170, 0.297]`, rising
  with the spacing. The five books whose full-rate side is clearer than 0.297
  (0.425 and up) keep it at every spacing from every start. That threshold is
  measured on thirteen books, not proven.
- The thirteenth book leans hard to the bid (+0.637) and keeps its side at every
  spacing from every start, so the misses stay `[10, 0, 12, 17, 22, 28]`.
  Thirteen books still hold one spacing, the half second.

## [0.58.0] - 2026-11-10

### Added
- **`half_missed_by`** on each `book-grid-phase-across` spacing (Rust and
  Python): the fewest books whose misses make up at least half of
  `starts_run - kept_starts`, taking the books with the most misses first. It is
  1 when the weakest book alone has half or more, and 0 only when nothing is
  missed.
- **A sixteenth recorded day**, `data/real/btc_usd_d16_{1..6}`: the next morning,
  a Tuesday (10:30:20-10:40:20 UTC), with 2,963 trades and 16.12 BTC, under
  three fifths of day fifteen's volume.
- **A twelfth full-rate book**, `data/real/btc_usd_d16_book_full.ndjson`: fifty
  levels a side for thirty seconds, 466 snapshots; 33 unchanged updates were not
  written. Equivalence tests 42 to 48 now cover it too.

### Notes
- Wide grids lose the side on many books a little, not on one book a lot. On
  twelve books at ten starts the misses total `[10, 0, 12, 17, 22, 28]` and
  `half_missed_by` reads `[1, 0, 1, 2, 3, 4]`. At 10 s it takes four books to
  account for half the misses, and even three books at the most any single book
  misses (4) fall short of half.
- The twelfth book leans to the bid (+0.14). Its first-start grid never flips,
  but at ten starts it keeps its side at `[10, 10, 10, 9, 7, 6]`. Twelve books
  still hold one spacing, the half second.

## [0.57.0] - 2026-11-09

### Added
- **`kept_without_weakest` and `run_without_weakest`** on each
  `book-grid-phase-across` spacing (Rust and Python): `kept_starts` and
  `starts_run` with `most_missed_book` set aside. The misses left over belong to
  the other books. The two are equal only when no other book misses a start.
- **A fifteenth recorded day**, `data/real/btc_usd_d15_{1..6}`: a Monday late
  morning (10:36:00-10:46:00 UTC), 2,794 trades and 27.29 BTC, about day
  fourteen's volume.
- **An eleventh full-rate book**, `data/real/btc_usd_d15_book_full.ndjson`: fifty
  levels a side for thirty seconds, 463 snapshots; 31 unchanged updates were not
  written. Equivalence tests 42 to 48 now cover it too.

### Notes
- Setting the weakest book aside does not make a wide grid safe. On ten books
  at ten starts the others keep `[90, 90, 84, 83, 78, 74]` of 90. On eleven
  books the misses total `[10, 0, 12, 16, 19, 24]`, and the weakest book's share
  is `[10, 0, 6, 7, 4, 4]`. That is all of them at 0.25 s, half at 1 s, and a
  sixth at 10 s.
- The eleventh book leans to the bid (+0.14). Its first-start grid never flips,
  but at ten starts it keeps its side at `[10, 10, 10, 8, 7, 6]`. Eleven books
  still hold one spacing, the half second.

## [0.56.0] - 2026-11-05

### Added
- **`next_most_missed`** on each `book-grid-phase-across` spacing (Rust and
  Python): the most starts any book other than `most_missed_book` loses the
  queue side at. A gap to `most_missed` means one weak book; a tie means
  several. Zero when no other book misses a start.
- **A fourteenth recorded day**, `data/real/btc_usd_d14_{1..6}`: a Thursday late
  morning (11:37:10-11:47:10 UTC), 3,288 trades and 26.95 BTC, under a third of
  day thirteen's volume.
- **A tenth full-rate book**, `data/real/btc_usd_d14_book_full.ndjson`: fifty
  levels a side for thirty seconds, 362 snapshots; 104 unchanged updates were
  not written. Equivalence tests 42 to 48 now cover it too.

### Changed
- The 0.55.0 real-capture test `the_misses_behind_a_mostly_kept_spacing_are_mostly_one_book`
  is renamed `the_weakest_book_behind_a_mostly_kept_spacing_is_day_seven`, in
  both languages. Its assertions are unchanged; its name and doc said more than
  they checked (see Notes).

### Notes
- 0.55.0 read `most_missed` as "the misses are mostly one book's". That holds
  only at a quarter second. `next_most_missed` on the same nine books at ten
  starts is `[0, 0, 5, 5, 4, 4]` against `most_missed` `[10, 0, 6, 7, 4, 4]`:
  at 1 s day seven has 6 of 12 misses and a runner-up has 5, and at 5 s and
  10 s another book ties it. Ten books give the same figures.
- The tenth book leans to the bid (+0.07) and its first-start grid never flips,
  but at ten starts it keeps its side at `[10, 10, 10, 9, 9, 6]`. Ten books
  still hold one spacing, the half second; `kept_starts` is
  `[90, 100, 88, 86, 84, 80]` of 100.

## [0.55.0] - 2026-11-04

### Added
- **`most_missed` and `most_missed_book`** on each `book-grid-phase-across`
  spacing (Rust and Python): the most starts any one book loses the queue side
  at, and the first book, in input order, losing that many. `kept_starts` totals
  the misses; these say whether they are one weak book's or spread thin. Zero,
  with book 0, only when every book holds.
- **A thirteenth recorded day**, `data/real/btc_usd_d13_{1..6}`: a Wednesday late
  afternoon (16:58:00-17:08:00 UTC), 5,228 trades and 89.85 BTC, more than double
  day twelve's volume and the most recorded so far, just above day two's 89.40.
- **A ninth full-rate book**, `data/real/btc_usd_d13_book_full.ndjson`: fifty
  levels a side for thirty seconds, 475 snapshots; 17 unchanged updates were not
  written. Equivalence tests 42 to 48 now cover it too.

### Notes
- The ninth book leans to the ask side (queue imbalance -0.43) and never flips:
  it keeps its side at every spacing and every start, and takes nothing away.
  Nine books still hold one spacing, the half second.
- Nine books at ten starts: `kept_starts` is `[80, 90, 78, 77, 75, 74]` of 90, so
  every split still reads as mostly kept. But `most_missed` is
  `[10, 0, 6, 7, 4, 4]`, and day seven (book 2) is the weakest book at four of
  the five split spacings: at 2 s it keeps only 3 of its 10 starts. A mostly
  kept total can hide one book that mostly loses.

## [0.54.0] - 2026-11-03

### Added
- **`kept_starts` and `starts_run`** on each `book-grid-phase-across` spacing (Rust
  and Python): the (book, start) pairs keeping the queue side, out of those run.
  A split spacing now reads as nearly held or nearly lost; the two are equal only
  when every book holds, and `kept_starts` is zero only when every book loses.
- **A twelfth recorded day**, `data/real/btc_usd_d12_{1..6}`: the first recorded
  in the evening (19:11:50-19:21:50 UTC, a Tuesday), 3,049 trades and 44.23 BTC,
  three and a half times day eleven's volume.
- **An eighth full-rate book**, `data/real/btc_usd_d12_book_full.ndjson`: fifty
  levels a side for thirty seconds, 445 snapshots; 56 unchanged updates were not
  written. Equivalence tests 42 to 48 now cover it too.

### Notes
- The evening queue is nearly flat (-0.039) and flips once, at 5 s. Eight books
  still hold one spacing, the half second, at the first start and at every start.
- Eight books at ten starts: `kept_starts` is `[70, 80, 68, 67, 65, 64]` of 80.
  Every split spacing keeps the side at four fifths of its pairs or more, so a
  split here is mostly held, not a coin toss. Day twelve is in four spacings'
  `split_by` and takes none away on its own: `held_without` is
  `[1, 1, 2, 1, 1, 1, 1, 1]`.

## [0.53.0] - 2026-11-02

### Added
- **`book-grid-phase-across`** (Rust and Python): `book-grid-phase` on two or more
  full-rate books (comma-separated `--input`, `--every-grid`, `--phases`), read
  per spacing over every book at every start. Per spacing it reports
  `held_books`, `lost_by` and `split_by` (book indices, input order; the three
  partition the books) and `first_phase_books`, the count `book-grid-across`
  gives. Overall `held_spacings`, `held_without` and
  `first_phase_held_spacings`, which is `book-grid-across`'s `held_spacings` on
  the same books. No spacing is named best.
- **An eleventh recorded day**, `data/real/btc_usd_d11_{1..6}`: the Monday after
  day ten, 1,882 trades and 12.72 BTC, under half day ten's volume.
- **A seventh full-rate book**, `data/real/btc_usd_d11_book_full.ndjson`: fifty
  levels a side for thirty seconds, 270 snapshots; 185 unchanged updates were not
  written. Equivalence tests 42 to 46 now cover it too; 48 is new.

### Notes
- Seven books at ten starts: the half second still holds on every book at every
  start, so `held_spacings` stays 1 and matches `first_phase_held_spacings`.
- The per-book reading does not survive. `held_without` is `[2, 1, 4, 1, 1, 1, 1]`
  at the first start and `[1, 1, 2, 1, 1, 1, 1]` at every start: day seven alone
  takes one spacing away, not three, and leaving out day five frees nothing.
  Books held per spacing fall from `[6, 7, 6, 6, 6, 5]` to `[6, 7, 5, 5, 4, 3]`.
- Day eleven's queue rests on the ask (-0.699) and keeps its side at every
  spacing and every start, the third book in a row to do so. From half a second
  on, its grids see a spread 0.58 of the full-rate one.

## [0.52.0] - 2026-10-30

### Added
- **`book-grid-phase`** (Rust and Python): each spacing on `--every-grid` started
  `--phases` ways (default 4, two or more) evenly across itself. Per spacing it
  reports `phases_run`, `sign_kept_phases`, `first_phase_kept` (the verdict
  `book-grid` gives) and the range of snapshots, `spread_ratio` and queue
  imbalance; overall `held_spacings`, `lost_spacings` and `split_spacings`, which
  partition the grid. A start past the end of the book keeps nothing and is left
  out of `phases_run`. No start or spacing is named best.
- **A tenth recorded day**, `data/real/btc_usd_d10_{1..6}`: the Friday after day
  nine, 3,042 trades and 30.64 BTC, with no session holding a third of it.
- **A sixth full-rate book**, `data/real/btc_usd_d10_book_full.ndjson`: fifty
  levels a side for thirty seconds, 356 snapshots; 102 unchanged updates were
  not written. Equivalence tests 42 to 45 now cover it too; 46 and 47 are new.

### Fixed
- `--every-grid inf` answered in Rust and raised `OverflowError` in Python. Both
  now refuse a non-finite spacing with the same kind of error.
- A repeated spacing such as `--every-grid 1,1` was counted twice in
  `held_spacings` and `held_without`. Both engines now refuse it, as
  `--share-grid` already refused its own repeats.

### Notes
- Six books at ten starts: 24 of 36 book-and-spacing verdicts held at every start,
  one lost at every start (day seven at 0.25 s), 11 split. Three verdicts that
  `book-grid` reports as flips are kept by most starts: day five at 5 and 10 s,
  day eight at 10 s.
- The half second is the only spacing held at every start on every book, and
  across six books `held_spacings` is still 1. `held_without` is
  `[2, 1, 4, 1, 1, 1]`.
- Day ten's queue rests on the bid (+0.489) and keeps its side at every spacing
  but not its touch: the spread averages 0.13 at full rate, 0.01 at 5 s.
- Starts are a sample: day eight's 1 and 2 s pass all of four starts and lose one
  of ten.

## [0.51.0] - 2026-10-29

### Added
- **`sign_lost_by`** on each `book-grid-across` spacing (Rust and Python): the
  indices, in input order, of the books that lose their queue's side there.
  `held_without[i]` is the number of spacings lost by book `i` alone or by
  nobody, and equivalence test 45 checks the two agree on the Rust binary's
  own output.
- **A ninth recorded day**, `data/real/btc_usd_d9_{1..6}`: the Thursday a week
  after day eight, 2,355 trades and 30.73 BTC, 18.63 of it in the last session.
- **A fifth full-rate book**, `data/real/btc_usd_d9_book_full.ndjson`: fifty
  levels a side for thirty seconds, 393 snapshots; 68 unchanged updates were
  not written. Equivalence tests 42 to 44 now cover it too.

### Notes
- Day nine's queue rests deep on the ask (-0.536) and is the first recorded
  book to keep its side at every spacing, at a one-cent spread throughout.
- Across five books one spacing still holds, the same half second.
  `held_without` is `[2, 1, 4, 1, 1]`.
- `sign_lost_by` over the five books: day seven alone at 0.25, 1 and 2 s; day
  five alone at 5 s; days five and eight at 10 s, so no single absence frees
  ten seconds.

## [0.50.0] - 2026-10-22

### Added
- **`held_without`** on `book-grid-across` (Rust and Python): per book, the
  number of spacings at which every other book keeps its queue's side. A book
  whose absence raises the count above `held_spacings` is the one taking
  spacings away. No book is named an outlier.
- **An eighth recorded day**, `data/real/btc_usd_d8_{1..6}`: a Thursday
  morning, 2,987 trades and 33.19 BTC.
- **A fourth full-rate book**, `data/real/btc_usd_d8_book_full.ndjson`: fifty
  levels a side for thirty seconds, 470 snapshots; 38 unchanged updates were
  not written.
- **What a fourth book changes**, pinned in both languages, and equivalence
  test 44: each full-rate book left out in turn, Rust against Python, with
  each run's held count checked against `held_without`. Equivalence tests 42
  and 43 now cover the day-eight book too.

### Notes
- Day eight's queue rests on the bid (+0.114) and flips only at ten seconds,
  so across four books one spacing still holds, the same half second.
- `held_without` over days five to eight is `[2, 1, 4, 1]`: without day seven
  four spacings hold, so one near-level book accounts for three of the losses.
- Day eight's depth imbalance drifts 0.044 at five seconds; day seven was not
  the only book past 0.035.

## [0.49.0] - 2026-10-21

### Added
- **`book-grid-across`** (Rust `xexec book-grid-across`, Python `xexeclab
  book-grid-across`): one `--every-grid` over two or more full-rate books,
  given as a comma-separated `--input`. Each book's `book-grid` sweep is kept
  whole; per spacing it reports `sign_kept_books`, `spread_ratio_min` /
  `spread_ratio_max`, and `imbalance_drift_max` (the widest depth-imbalance
  gap from a book's own full-rate figure). `held_spacings` counts the spacings
  at which every book keeps its queue's side. Fewer than two books is refused.
  No spacing is named best.
- **A seventh recorded day**, `data/real/btc_usd_d7_{1..6}`: a Wednesday
  morning, 2,778 trades and 44.63 BTC.
- **A third full-rate book**, `data/real/btc_usd_d7_book_full.ndjson`: fifty
  levels a side for thirty seconds, 490 snapshots; 13 unchanged updates were
  not written.
- **What a third book changes**, pinned in both languages, and equivalence
  test 43: `book-grid-across` on all three full-rate books, Rust against
  Python, bit for bit. Equivalence test 42 now covers the day-seven book too.

### Notes
- Days five and six keep their queue's side together at four spacings of six
  (a quarter second to two seconds). Day seven's queue sits almost level
  (+0.017) and flips at a quarter, one and two seconds, so across all three
  books one spacing holds: half a second, where the spread still reads 1.04 to
  1.20 of each book's own. The held count is a property of the books recorded.
- Day seven's depth imbalance drifts 0.043 from full rate at five seconds;
  days five and six stayed within 0.035 to five seconds, and their test still
  pins that for those two books only.

## [0.48.0] - 2026-10-20

### Added
- **`book-grid`** (Rust `xexec book-grid`, Python `xexeclab book-grid`): a
  full-rate book thinned to each spacing on `--every-grid` (seconds, each > 0,
  default `1,2,5`) the way `ingest-book --every` thins its writes, with depth
  and queue metrics at each beside the book as recorded. Each row reports
  `spread_ratio` (its spread over the full-rate one) and `queue_sign_kept`;
  `sign_flips` counts the rows whose queue imbalance changed side. No spacing
  is named best. Offline the grid keeps the first snapshot that moved after
  each step, which is the book `--every` would have written unless a copy was
  skipped in between.
- **A sixth recorded day**, `data/real/btc_usd_d6_{1..6}`: a Tuesday morning,
  1,738 trades and 15.97 BTC.
- **A second full-rate book**, `data/real/btc_usd_d6_book_full.ndjson`: fifty
  levels a side for thirty seconds, 440 snapshots; 47 unchanged updates were
  not written.
- **What the grid hides on both books**, pinned in both languages, and
  equivalence test 42: every row of `book-grid` on both full-rate books, Rust
  against Python, bit for bit.

### Notes
- From a quarter second to ten, the spread a grid sees does not settle as the
  grid tightens. Day five reads 1.13, 1.20, 1.45, 2.50, 0.25 and 0.25 times the
  full-rate spread; day six 0.61, 1.19, 3.60, then 0.08 from two seconds on,
  where every kept snapshot is at a one-cent touch. The depth imbalance stays
  within 0.035 of full rate to five seconds. The queue keeps its side at every
  spacing on day six (-0.297 at full rate, -0.616 at ten seconds) and loses it
  from five seconds on day five. v0.47.0's hand-thinned five-second grid is
  the day-five row at 5 s, unchanged.

## [0.47.0] - 2026-10-19

### Changed
- **`ingest-book` without `--every` writes only snapshots that moved.** Most
  updates change a price below the levels recorded, and the collector used to
  write a copy of the previous snapshot for each of them. A copy says nothing
  new about the book; it only weights a stretch by how busy the deeper book was.
  The completion event counts the copies skipped as `unchanged`. With `--every`
  the snapshots are a time grid, and each step is still written whether it
  moved or not.

### Added
- **A fifth recorded day**, `data/real/btc_usd_d5_{1..6}`: a Monday morning,
  2,425 trades and 22.73 BTC, five times the Sunday's volume.
- **A full-rate book**, `data/real/btc_usd_d5_book_full.ndjson`: fifty levels a
  side for thirty seconds with no `--every`, 330 snapshots. 132 more updates
  moved nothing recorded and were not written.
- **What both do**, pinned in both languages. On day five the tightest cap is
  inert on the newest session at every share, so it is the only cap whose
  newest reading holds across shares; no cap settles across them. On the
  full-rate book 5 BTC fills on the bid in every snapshot and on the ask in
  none.
- **Equivalence test 41:** depth, queue, 5 BTC sweeps and the eight-point curve
  on the full-rate book, Rust against Python, bit for bit. One curve point is
  unfilled and left out of the fit.

### Notes
- What `--every 5` hides, measured on the full-rate book against the six
  snapshots a five-second grid keeps from it: the curve coefficient moves from
  1.972 to 2.039 bps, under 4%. The average spread falls from 0.040 to 0.010,
  and the queue imbalance changes sign, from +0.170 to -0.081. A grid is fine
  for depth and impact. It is not fine for anything read at the touch.

## [0.46.0] - 2026-10-18

### Added
- **`ingest-book --every SECONDS`** writes at most one snapshot per that much
  exchange time. Every update in between is still applied, so each snapshot
  written is the whole book at its instant; only the ones between are dropped.
  The feed sends over ten updates a second, so a deep book over a whole run was
  otherwise too large to keep. A value that is not positive is refused before
  the collector connects.
- **A fourth recorded day**, `data/real/btc_usd_d4_{1..6}`: a Sunday morning,
  938 trades and 4.52 BTC.
- **A deep recorded book**, `data/real/btc_usd_d4_book.ndjson`: fifty levels a
  side, one snapshot every five seconds, 119 snapshots over all six day-four
  sessions.
- **What both do**, pinned in both languages. Day four settles no cap at any
  share, and its newest session, which traded over a bitcoin, is inert nowhere,
  so `last_share_stable` is false at every cap. On the deep book 5 BTC fills on
  either side in every snapshot; the same snapshots cut to ten levels fill 2 BTC
  in 32 of 119 and 5 BTC in none.
- **Equivalence test 40:** depth, queue, 5 BTC sweeps and an eight-point curve
  on the deep book, Rust against Python, bit for bit.

### Notes
- `curve` divides by the depth recorded, so the depth recorded sets the
  coefficient. On the same day-four snapshots it fits 1.744 bps from all eight
  sizes at fifty levels and 0.483 bps from three at ten. The 0.085 bps v0.45.0
  fitted on the ten-level day-three book is the same kind of floor.
- All twenty-four recorded sessions as one history, swept over shares 5% to 60%,
  settle no cap.

## [0.45.0] - 2026-10-17

### Fixed
- **`ingest-book` records the live feed.** The BTC-USD `level2_batch` snapshot
  is the whole book, over a megabyte, and `websockets` closes a connection whose
  message passes its 1 MiB default before the collector reads it. Each reconnect
  asked for the snapshot again, so the live collector never wrote a row. The
  book connection now takes a message of any size. The offline tests never sent
  a snapshot that large; one now checks the connection's limit.

### Added
- **`ingest-book --seconds`**, as `ingest` and `ingest-quotes` have, so a book
  recorded beside a trade capture covers the same stretch of exchange time.
  `--max-snapshots` now defaults to 500 only when no duration is given.
- **A third recorded day**, `data/real/btc_usd_d3_{1..6}`: a Saturday morning,
  1,986 trades and 2.76 BTC, the quietest of the three.
- **The first recorded book**, `data/real/btc_usd_d3_1_book.ndjson`: 1,431
  snapshots of the top ten levels per side, cut to the first day-three session.
- **What both do**, pinned in both languages. Over the day-three sessions the
  share sweep settles no cap, and `last_share_stable` is true at four caps only
  because the newest session is `inert` there. On the book, a 0.2 BTC buy swept
  at once fills in 1,279 of 1,431 snapshots and 2 BTC in none; `curve` fits
  0.0848413 bps from the three sizes that fill.
- **Equivalence test 39:** depth, queue, both sweeps and the curve on the
  recorded book, Rust against Python, bit for bit.

### Notes
- All eighteen recorded sessions as one history, swept over shares 5% to 60%,
  also settle no cap. The newest session is inert at every cap and every share.
- The book's coefficient is fitted against displayed depth and the share
  sweep's `--coef-bps` against traded volume, so the one is not a value for
  the other.

## [0.44.0] - 2026-10-16

### Added
- **`pov-share-sweep`.** Runs `pov-window-sweep --parent-share` at every share
  on `--share-grid` (default `0.05,0.1,0.2`; at least two points, strictly
  increasing, each in (0, 1]). Each row reports the verdict every walk settled
  on per cap, or `null`, plus the newest session's verdict on the growing walk.
  Per cap, `settled_at` counts the shares it settled at, and `share_stable`
  means settled at every share on one verdict (`held_caps` counts these).
  `last_share_stable` says whether the newest session's verdict stayed the same
  at every share. Nothing ranks the shares. In Rust the function is
  `share_sweep`; Python has the same name.
- **The command takes its parent from the grid alone.** `--parent-qty` and
  `--parent-share` are refused on both command lines rather than left unread.
- **What the share does to the recorded days**, pinned in both languages for
  day one. Swept from 5% to 60%, no cap settles at any share, and the newest
  session's verdict changes with the share at every cap. At 25% it reads
  `gain, gain, unstable, loss, loss`.
- **Two equivalence tests (37 and 38):** the share sweep over day one, and both
  command lines refusing a parent beside the grid.

### Notes
- The same grid on day two, and on both days as twelve sessions, also settles
  nothing. As the share grows, the newest session's verdicts turn `inert` from
  the tightest cap upward. On day two every cap is inert from a share of 0.3; on
  both days together, at 0.6. A parent that large makes the cap bind both plans
  alike. Fifteen sweeps, and no settled cap on recorded trades at any share
  tried.

## [0.43.0] - 2026-10-15

### Added
- **`--parent-share F` on `pov-walkforward` and `pov-window-sweep`.** Each
  fold sizes its parent as `F`, in (0, 1], of its history's mean session
  volume, the same per-session total the forecast measures. The parent is read
  from the sessions behind a fold and never from the session it scores, so the
  walk still uses nothing a desk would not have had. `--parent-qty` and
  `--parent-share` are exclusive in both command lines; given neither, the
  parent is 1 as before. In Rust the sized walks are `walk_forward_share` and
  `window_sweep_share`; in Python, `parent_share=` on `walk_forward` and
  `window_sweep` with `parent_qty=None`.
- **Each fold reports its `parent_qty`**, and the reports carry
  `parent_share`. On a sized walk the report's own `parent_qty` is `null`,
  since no single size was priced.
- **What sizing does to the recorded days**, pinned in both languages: at a
  share of 0.085, 0.2 BTC against day one's mean session, day one settles no
  cap (`settled_caps` 1 with the fixed parent, 0 sized) and the 25% cap reads
  `inert, unstable, gain, gain`. On day two the share comes to 1.25 to 1.42
  BTC and the 25% cap reads `gain, loss, gain, unstable`.
- **Two equivalence tests (35 and 36):** the sized sweep over day one, and both
  command lines refusing a parent given two ways.

### Changed
- `parent_qty` on `WalkForwardReport` and `WindowSweepReport` is now
  `Option<f64>` in Rust. With a fixed parent the JSON is unchanged apart from the
  new fields.

### Notes
- Day one's sessions ran from 0.83 to 5.73 BTC, so the fixed 0.2 BTC parent the
  README used was 3.5% of one and 24% of another. Its one settled cap, 25%, does
  not survive sizing the same 0.2 to each fold's history. It did not survive a
  second day either (v0.42.0): the one settled result on recorded trades
  survives neither check.
- The share is a parameter nobody fits, like the half-life and the window, and
  nothing reports a best one.

## [0.42.0] - 2026-10-14

### Added
- **A second recorded day.** `data/real/btc_usd_d2_{1..6}.ndjson`: 5,248
  consecutive BTC-USD trades from Coinbase's public feed, 2026-10-14 15:17:10 to
  15:27:10 UTC, cut like day one into six 100-second sessions on 10-second
  boundaries. Thirty-one hours after day one, with 2.7 times its trades and 6.3
  times its volume. Both collectors reported zero reconnects.
- **Recorded quotes.** `data/real/btc_usd_d2_1_quotes.ndjson`: 776 top-of-book
  quotes from the `ticker` channel, taken alongside the trades and cut to the
  first day-two session. One quote per trade at that trade's time; the spread
  runs from one cent to eighteen dollars and never crosses.
- **`ingest --seconds` and `ingest-quotes --seconds`.** A capture can be bounded
  by exchange time instead of, or as well as, a count. The window opens at the
  first record written; the first record stamped at or past its end stops the
  capture and is not written. `--max-trades` / `--max-quotes` still default to
  500 when no duration is given; with `--seconds` alone there is no count. A
  call with neither bound is refused before it connects.
- **What the engine reports on day two and across both days**, pinned in both
  languages: day two settles no cap, and the 25% cap day one settled is
  `unstable` on two of its four folds. Across all twelve sessions every
  consensus is `mixed`: the 25% cap gains on nine folds of ten (five of six with
  `--window 6`) and the newest session is `unstable` at every cap. On day two's
  later folds a 0.2 BTC parent binds at no cap, so all five caps are one plan.
- **Two equivalence tests (33 and 34):** the six-session-window walk across both
  days, and `book` on the recorded quotes.

### Notes
- The v0.41.0 README called its 25% result "not evidence that a 25% cap is a
  good one". Day two is the evidence that it was not: the one settled result on
  recorded trades did not repeat a day later. Two days still cannot say which
  of the two is typical.
- The first day-two capture was sized by count, 2,600 trades, and covered 258
  seconds instead of the ten minutes it was meant to; `--seconds` is the fix.

## [0.41.0] - 2026-10-13

### Changed
- **The Python engine runs on Polars 2.x (`polars>=2,<3`).** Since v0.24.0 this
  project waited for the Rust crate to publish a `2.x` before moving, so that
  the two engines would not be on different generations. They were never going
  to be: Polars numbers its Python package and its Rust crate independently,
  and the source tag `py-2.0.0` declares crate version 0.55.1 — the line
  `Cargo.toml` has pinned since v0.23.0. Measured on Polars 2.0.0: all 317
  Python tests pass, including the 32 equivalence tests against a binary built
  on crate 0.55.2, and a 400,000-tick capture fingerprints bit for bit the same
  as under 1.44.2 (60,507 values). Polars 1.x is no longer supported. The pairing it replaces
  was the mismatched one — Python 1.43.2 is built from crate 0.54.4.
- **The weekly `upstream` watch compares crate lines.** It waited for a stable
  2.x on both registries, which crates.io was not going to produce. It now
  reads the newest stable Python release, fetches the crate version that
  release's tag declares, and goes red when its line differs from the
  `polars` requirement in `Cargo.toml`. Today: Python 2.0.0, built from 0.55.1,
  pin 0.55, green.
- CI runs two jobs instead of three. The Python job installs Polars 2.x.

### Added
- **`data/real/` — six recorded sessions.** 1,916 consecutive BTC-USD trades
  from Coinbase's public feed, ten minutes on 2026-10-13 cut into 100-second
  slices on 10-second boundaries. Trade ids are contiguous from first to last;
  `data/real/README.md` says what was done to the capture and what the files
  are not. Every earlier capture in `data/` was written by hand.
- **What the engine reports on them**, pinned in both languages
  (`tests/real_capture.rs`, `python/tests/test_real_capture.py`). At a 0.2 BTC
  parent and 10-second buckets the walk-forward settles one cap, and it is the
  first settled cap that is not inert: 25% gains at every step of every walk
  (0.20 to 0.96 bps). The other four are `mixed`. The v0.40.0 fields, inert on
  the hand-written captures, separate here: three sessions are compared,
  `every_input_stable` is false at the 20% cap, `newest_only_caps` is 1, and
  the widest span at that cap is 0.51403291 bps on the fifth session against
  0.42218023 on the newest.
- **A 32nd equivalence test**, the first over trades nobody wrote: both engines
  produce the same `pov-window-sweep` report on the recorded sessions, with
  sizes down to 2e-8 and up to nine trades in one microsecond.

### Fixed
- **Live timestamps were up to 128 ns off.** The collectors converted the
  exchange's ISO time through a float, whose spacing at today's epoch is
  256 ns, so a trade stamped `…44.325540` was written as `…325540096`. The
  conversion is now done in integers and returns the microsecond exactly. No
  bundled file was affected before this release; the recorded sessions hold
  the corrected values.

### Removed
- The advisory `polars2` CI job and `python/tests/polars2_baseline.json`, which
  compared Polars 1.x with 2.x and have nothing left to compare.
  `python -m xexeclab.compat` stays for the next major.

### Notes
- The recorded sessions are ten minutes of one product, and neighbours in
  time. They show the commands behaving on real prices and sizes. They are not
  evidence about the strategy, and the README says so next to every figure.
- The crates.io release (0.55.2) is a patch ahead of the crate the Python
  wheel is built from (0.55.1): the engines share a line, not a commit.

## [0.40.0] - 2026-10-12

### Added
- **`every_input_stable` on `pov-window-sweep` — the verdict question asked of
  every scored session.** `last_fold_stable` is the last entry of `inputs`.
  v0.39.0 listed the other entries and left the reader to scan them. This is
  that scan, per cap: true when every scored session got one verdict from all
  the walks that scored it.
- **`widest_span_bps` and `widest_span_input` — how far a cap's size moved, and
  on which session.** `last_fold_span_bps` is the newest session's span. The
  widest one can sit on an earlier session. A tie goes to the newer session, so
  a cap that never moved points at the newest.
- **`newest_only_caps` — caps the walks agreed on at the newest session and
  split on at an earlier one.** These are the caps a reader of
  `last_fold_stable` alone would call unmoved.
- **Finding, and it is two results.** On the bundled captures the new fields
  add nothing: one session was compared, so `every_input_stable` equals
  `last_fold_stable`, each widest span is the newest session's, and
  `newest_only_caps` is 0. On six written sessions they separate. The newest
  session keeps its verdict at all three caps, two of those caps change verdict
  on an earlier session, and the widest span is 4.33 bps on the fifth session
  against 0.30 on the newest.
- Five tests each side, a Python test that counts the grids the sweep runs,
  and a 31st equivalence test. It runs both engines over the bundled captures
  and over six sessions it writes itself, the first equivalence case where
  `newest_only_caps` is not zero.

### Changed
- **The sweep computes each shared fold once.** A window's first fold is the
  growing walk's fold on that session, and the sweep now takes it from there:
  `distinct_folds` grids instead of `folds_run`, which is 3 instead of 4 on the
  bundled captures and 10 instead of 13 on six sessions. No reported figure
  changed, and each walk the sweep lists still equals the walk
  `pov-walkforward` prints for that window. This closes the note v0.39.0 left.

### Notes
- No existing field changed. The four new fields are additions to the report.
- Earlier sessions are scored by fewer walks than the newest, so
  `every_input_stable` is not a stricter version of `last_fold_stable`. It is
  the rest of the comparisons the sweep already made.
- Polars 2.0 re-measured 2026-10-12: PyPI 2.0.0, Rust crate still 0.55.2. The
  `polars>=1.0,<2` cap stands.

## [0.39.0] - 2026-10-09

### Added
- **`inputs` on `pov-window-sweep` — every scored session against the walks
  that scored it.** v0.38.0 compared the walks on the newest session only,
  because it is the one input every walk scores. Earlier sessions are scored by
  several walks too. Each entry carries the session's `input`, the number of
  `walks` that scored it, the number of different `histories` among them, and
  `verdict_stable` and `span_bps` per cap. The last entry is the newest
  session, and its two per-cap fields equal `last_fold_stable` and
  `last_fold_span_bps`.
- **`folds_run`, `distinct_folds` and `compared_inputs` — how much of the sweep
  is one fold listed twice.** A window of `w` starts on session `w` with
  sessions `0..w` behind it, which is the fold the growing walk ran there. Each
  windowed walk therefore brings one fold fewer than it lists.
  `compared_inputs` counts the scored sessions forecast from more than one
  history.
- **Finding on the bundled captures, and it qualifies v0.38.0's.** The two
  walks list four folds and three are distinct. The third capture is scored
  twice from the same two sessions, its span is exactly zero at every cap, and
  `compared_inputs` is 1. The five `consensus_stable` caps and the
  newest-session figures v0.38.0 reported are one comparison read two ways.
- Five tests each side and a 30th equivalence test that pins the overlap on
  the bundled captures and checks the shared fold is identical in both single
  walks.

### Notes
- The sweep still runs every walk in full; the repeated fold is counted, not
  skipped, so each row can still be traced to the walk `pov-walkforward` prints.
- No existing field changed. The four new fields are additions to the report.
- Polars 2.0 re-measured 2026-10-09: PyPI 2.0.0, Rust crate still 0.55.2. The
  `polars>=1.0,<2` cap stands.

## [0.38.0] - 2026-10-08

### Added
- **`pov-window-sweep` — the walk at every window the sessions allow.**
  v0.37.0 gave the walk a `--window` and said nothing chooses one, which left
  the window where the half-life was before `pov-hl-sweep`: a parameter nobody
  fits, quoted at whichever value was typed. `window_sweep` in both engines
  runs `walk_forward` with a growing history and then at every window from 2
  to `sessions - 2`, and lists the walks in that order.
- Per cap it reports `consensus_stable` (every walk's consensus was the same),
  `last_fold_stable` (every walk gave the newest session the same verdict) and
  `last_fold_span_bps` (the widest gap between two walks' `flat_improvement_bps`
  on the newest session). The newest session is the one input every walk
  scores, so the last two compare like with like; a walk's consensus rests on
  its own folds, and a wider window has fewer.
- `settled_caps` and `all_settled` count only caps that matched on a verdict.
  Two walks that both call a cap `mixed` match without either having settled,
  and counting that as agreement would report a sweep as settled on exactly the
  caps no walk could settle.
- **Finding on the bundled captures.** At the README's settings all five caps
  are `consensus_stable` and one is settled, the inert one. The thin capture
  keeps its verdict at every cap and its figure moves by 0.24 to 0.39 bps at
  the four binding caps, against a growing-walk loss of 0.02 to 0.05 bps. The
  comparison v0.37.0 made in prose is now a reported field.
- Eight tests each side and a 29th equivalence test that pins the sweep on the
  bundled captures and the three-capture refusal on both engines.

### Notes
- There is no best window and no ranking of the walks, and a test scans the
  report for one.
- Four bundled captures allow the growing walk and a window of two, nothing
  wider. A sweep over more windows needs more captures.
- Polars 2.0 re-measured 2026-10-08: PyPI 2.0.0, Rust crate still 0.55.2. The
  `polars>=1.0,<2` cap stands.

## [0.37.0] - 2026-10-07

### Added
- **`pov-walkforward --window N` — a walk whose steps are like for like.**
  v0.36.0 said of its own folds that each pools one more session than the last,
  so a verdict that changes along the walk may be the history growing and not
  the input differing. With a window, every step pools exactly the `N` sessions
  immediately before its input. `walk_forward` in both engines takes the window
  as an optional last argument; without it the walk is unchanged.
- **`history_from` on every fold and `window` on the report.** Sessions
  `history_from..input` are a fold's history: `0` throughout on a growing walk,
  `input - window` on a rolling one. `window` repeats the argument and is `null`
  when the history grows.
- **The finding.** On the four bundled captures at `--window 2` every cap keeps
  the verdict the growing walk gave it, and the size does not survive. Read from
  the two captures before it, the thin session's loss at the 10% cap is
  0.39690508 bps where the growing history reported 0.04796504, and the 15%,
  20% and 25% caps move by a factor of about eleven. The oldest capture had been
  diluting the loss; the sign was the session's and most of the magnitude was
  how far back the history went.
- **Nothing chooses a window**, pinned by a test on each side. A second test
  pins five sessions that agree on two caps with a growing history, on none at
  a window of two and on all three at a window of three, where the widest
  window is also the one with a step fewer.
- A window below 2 is refused (a pool of one is not a pool), and so is one that
  would leave a single step: `N + 2` sessions is the minimum.
- Seven tests each side and a 28th equivalence test that pins the windowed walk
  on the bundled captures and both refusals.

### Changed
- `xexec::walkforward::walk_forward` takes a trailing `window: Option<usize>`.
  Rust callers pass `None` for the v0.36.0 behaviour; the Python keyword
  defaults to `None`, so Python callers are unaffected.
- CI and the weekly `upstream` check run on `ubuntu-24.04` instead of
  `ubuntu-latest`. GitHub moves that label to Ubuntu 26 from 2026-10-19, and a
  suite that compares floating-point output bit for bit across two Polars
  versions should change its runner image on purpose and not on a schedule.

### Notes
- Polars 2.0 re-measured 2026-10-07: PyPI 2.0.0, Rust crate still 0.55.2.
  Adoption remains blocked on the crate alone; the `<2` cap from v0.36.0 stands.

## [0.36.0] - 2026-10-06

### Added
- **`pov-walkforward` — the stability grid walked forward in time.**
  `pov-holdout` says of itself that it is a rotation and not a backtest: a fold
  that holds out an early session forecasts it from later ones. `src/walkforward.rs`
  and `walk_forward` in `engine.py` are the version a desk could have run.
  Session `i` is the input and sessions `0..i` are the history, for every `i`
  from 2 up. The command takes the same arguments as `pov-holdout`, and its last
  fold is both `pov-stability`'s report and the rotation's last fold.
- **The time order is checked, not assumed.** Each session must start after the
  one before it ends; out-of-order or overlapping captures are refused by both
  engines with the offending session named.
- **The finding.** Over the four bundled captures the walk has two steps and the
  only verdict they share is the inert 5% cap. It also shows what the rotation
  borrowed: scoring the third capture, `pov-holdout` called the 15% cap a gain
  with the later thin session in its history; from its own past that cap is
  unstable.
- **No pooled figure and no best step**, pinned by a test on each side. The
  report also says plainly that its folds are not like for like — each pools one
  more session than the last — and it needs at least four sessions, so that
  there are two steps to compare.
- Eight tests each side (`tests/walk_forward.rs`,
  `python/tests/test_walk_forward.py`) and a 27th equivalence test that pins the
  walk on the bundled captures and the refusal of a swapped order.
- **Offline tests for the live collectors** (`python/tests/test_ingest_live.py`).
  The three `stream_coinbase*` functions were the only untested code path; five
  tests now drive them against a scripted feed: the target count, skipped
  non-data messages, resume after a drop, the reconnect budget, and the book
  being rebuilt from the fresh snapshot.

### Fixed
- **The trade collector reconnects.** `ingest` was documented alongside the
  quote and book collectors as auto-reconnecting but had no reconnect at all: a
  dropped connection ended the capture with an exception. It now resumes like
  the other two, within the same `max_reconnects` budget, and logs
  `ingest_reconnect`. A resumed capture skips the `last_match` the exchange
  replays on resubscribe when that trade is already on disk, so a drop cannot
  double a trade's volume.
- **The event-log schema lists every event.** `events.py` documented three of
  the twelve event names the collectors emit.
- **README: CI runs three jobs**, not two — the advisory Polars 2.0 job has
  existed since v0.21.0.

### Changed
- **The Python dependency is capped at `polars>=1.0,<2`.** Polars 2.0.0 was
  published to PyPI on 2026-10-06. The pin had no upper bound and CI installed
  `polars` unpinned, so the next run would have put the Python engine on 2.0
  against a Rust binary built on the 0.55 crate — the cross-generation
  comparison this project's equivalence claim rules out. `pyproject.toml` and
  the CI install are capped; the advisory job now installs the stable 2.x
  release in place of a release candidate.

### Notes
- `ingest_complete` gains a `reconnects` field, matching the quote and book
  collectors.
- Polars 2.0 re-measured on 2026-10-06 with `python -m xexeclab.upstream`: PyPI
  2.0.0 (ready), crate 0.55.2 (not ready). Adoption stays blocked on the Rust
  crate and the weekly watch stays green until it ships. Against 2.0.0 the
  Python engine passes all 242 non-equivalence tests, and the 400,000-tick
  fingerprint matches 1.43.2 bit for bit across 60,507 values.

## [0.35.0] - 2026-10-05

### Added
- **`pov-holdout` — the stability grid run once per held-out session.**
  `pov-stability` asks whether a cap's verdict survives the half-life, but it has
  only ever asked it of one input session, and which session is held out is a
  choice nobody examined. `src/holdout.rs` and `holdout` in `engine.py` rotate
  it: every session takes a turn as the input while the others, in the order
  given, are the history. The command takes the same `--history` and `--input`
  as `pov-stability` and rotates the two together, so its last fold is that
  command's report.
- **A verdict per cap per fold: `inert`, `gain`, `loss` or `unstable`.** The
  direction is part of the verdict because `sign_stable` cannot tell a row on
  which pooling always paid from one on which it always cost. A test on each
  side uses a rotation in which no fold has an unstable cap and the folds still
  disagree on the sign.
- **`consensus`, `agreeing_caps`, `all_agree`.** `consensus` is the verdict every
  fold gave a cap, or `mixed`. It is a verdict and not a flag so that agreement
  on `inert` — agreement that nothing was measured — stays visible as such.
- **The finding.** On the README's three captures only three of the five caps
  read the same whichever one is held out, and one of those is the inert 5% cap.
  The gain at 10% and the instability at 0.25 both belong to the single fold
  every earlier release quoted. With the fourth bundled capture rotated in, the
  inert cap is the only one all four folds agree on.
- **No pooled figure and no best fold**, pinned by a test on each side. The
  report is a rotation, not a backtest: early sessions are forecast from later
  ones, so it measures dependence on the held-out session and nothing else.
- Seven tests each side (`tests/holdout.rs`, `python/tests/test_holdout.py`) and
  a 26th equivalence test that pins the rotation on the bundled captures.

### Fixed
- **Python writers create a missing output directory.** `convert`, the `synth-*`
  commands and the `ingest-*` commands opened `--out` directly and failed on a
  path whose parent did not exist — for `convert`, after the whole input had been
  read. `write_ticks` and every writer in `ingest.py` now create the parent
  first. One test each for the Parquet/NDJSON sink and the synthetic writer.
- README: the `pov-stability` usage comment still said four of five caps keep
  their sign. v0.34.0 corrected the prose and missed the comment; it now says
  three, one inert. The 25th equivalence test's docstring had the same error.

### Notes
- Polars 2.0 re-measured on 2026-10-05 with `python -m xexeclab.upstream`: crate
  0.55.2 and PyPI 1.44.2, no stable 2.0 on either registry, so adoption stays
  blocked upstream.

## [0.34.0] - 2026-10-02

### Added
- **`inert` on `pov-hl-sweep` and on every `pov-stability` row.** v0.33.0 counted
  a row as stable whenever its sign never flipped, and a row that is exactly zero
  at every half-life never flips. That is the weakest kind of stable: the cap
  binds both plans in every bucket, they trade identically, and the half-life has
  nothing to act on. `inert` is `true` when every grid point **and** the flat pool
  improve by exactly zero. `sign_stable` is unchanged, so an inert row still
  reports it `true`; the new flag says why.
- **`inert_caps` on `pov-stability`.** The grid now reports three counts that
  partition it, the way `pov-sweep`'s like-for-like / dominated / traded-off
  counts do: `inert_caps`, `stable_caps`, `unstable_caps`. A test on each side
  uses a fixture with one row of each kind and fails if any row is booked twice.
- **The finding, corrected.** v0.33.0 reported that four of five caps keep their
  sign at the README's settings. One of the four is the 5% cap, which is inert:
  **three caps vouch for pooling, one is inert, and 0.25 is still the one that
  flips.** The same 1% cap that is inert on a test fixture at parent 1.0 is not
  inert at parent 0.6, so the flag is read off the run, never off the cap value.
- Two tests each side for the grid, one each side for `hl_sweep`; the 25th
  equivalence test now pins `inert_caps == 1` at cap 0.05 and `stable_caps == 3`.

### Changed
- **`stable_caps` no longer counts inert rows.** It was `rows where sign_stable`;
  it is now `rows where sign_stable and not inert`. On the README's settings it
  drops from 4 to 3. `unstable_caps` and `all_sign_stable` are unchanged in
  meaning: an inert row does not make `all_sign_stable` false, but it is no
  longer counted as evidence for it.

### Notes
- Polars 2.0 re-measured on 2026-10-02 with `python -m xexeclab.upstream`: still
  not released on either registry, so adoption stays blocked upstream.

## [0.33.0] - 2026-10-01

### Added
- **`half_life_defaulted` on `pov-forecast` and `pov-sweep`.** v0.32.0 showed
  that the sign of `improvement_bps` can turn on the half-life, but only a reader
  who ran `pov-hl-sweep` could see it; one who read a single `pov-forecast` still
  had the v0.30.0 problem and no way to know it. Both reports now carry the flag,
  `true` when `--half-life` was omitted and the CLI chose `0` on the reader's
  behalf. It is `false` whenever a half-life is passed, **including an explicit
  `0`**, because a deliberate choice and an omitted one must not look the same.
  The library always reports `false`: every library caller passes a half-life,
  and only the CLI can see whether one was typed.
- **`pov-stability` — the cap ladder swept across the half-life.**
  `pov-sweep` fixes the half-life and sweeps the cap; `pov-hl-sweep` does the
  reverse. `src/stability.rs` and `stability` in `engine.py` run one half-life
  sweep per cap and line the rows up, each row exactly the report
  `pov-hl-sweep` prints at that cap. `stable_caps`, `unstable_caps` and
  `all_sign_stable` summarise them.
- **The finding.** On the settings the README has quoted since v0.30.0 (parent
  0.2, coef 25/5, the thin capture), **four of five caps keep their sign at every
  half-life; the one that does not is 0.25** — the cap the headline was quoted
  at. At parent 0.1 every row is stable, but pooling pays at the 5% and 10% caps
  and costs at 15% and above, at every half-life: stable is not positive, and
  there the cap decides the sign rather than the guess.
- **No best cell, by design and pinned by a test.** The largest gain over a cap
  *and* a half-life on the session being scored is fitting with twice the freedom
  `best_half_life` already warns about, and it would read as a recommendation
  however it was labelled. A test on each side serialises the report and fails if
  any `best`/`worst`/`optimal`/`argmax`/`recommend` field ever appears.
- Seven tests each side for the grid (`tests/stability.rs`,
  `python/tests/test_stability.py`), one more each side per report for the
  library's `false`, and two equivalence tests: the **24th**, the first to run the
  Python **CLI** against the Rust one (the flag lives in the CLI, so comparing the
  binary against the engine could not cover it), and the **25th** over the grid on
  the README's settings.

### Changed
- `--half-life` on the Python CLI's `pov-forecast` and `pov-sweep` now defaults
  to unset rather than `0.0`, so omission can be told apart from a choice. The
  value used is unchanged.
- Five existing equivalence tests that run the binary without `--half-life` now
  assert the flag differs from the engine's, as it should, before comparing the
  rest exactly.
- README: a seventh `pov-*` usage block and the stability finding beside the
  half-life one.

### Notes
- **Polars 2.0 is still not adoptable**; re-measured 2026-10-01 with the
  upstream tripwire.

## [0.32.0] - 2026-09-24

### Added
- **`pov-hl-sweep` — the other parameter, the one nobody owns.** `pov-sweep`
  (v0.31.0) sweeps the participation cap, which a desk at least *chooses*.
  `--half-life` is not like that: it sets how fast an older session's weight
  decays in the pool, nothing in this repo fits it, nothing outside it measures
  it, and it defaults to `0` because something had to. `src/hlsweep.rs` and
  `hl_sweep` in `engine.py` re-run `pov-forecast` across a grid of half-lives at
  a fixed cap and report whether the verdict survived the guess.
- **The finding, and it lands on this project's own published numbers.** On the
  exact settings the README has quoted since v0.30.0 — history
  `sample_ticks,sample_ticks_next`, the thin capture, parent 0.2, cap 0.25, coef
  25/5 — pooling is worth **+0.40579986 bps at the default half-life of 0** and
  **−0.05410227 bps at a half-life of 0.25 sessions**. `sign_stable` is `false`
  and `improvement_span_bps` is **0.4190375**, wider than the headline itself.
  Two releases of figures were quoted at an unexamined default; the README now
  says so.
- **Both limits of the grid named and tested, not implied.** A short half-life
  puts all the weight on the most recent session — which *is* the naive plan the
  forecast is scored against — so `improvement_bps` goes to zero;
  `newest_weight` reports the half-life in units a reader can act on. A long one
  converges on the equal-weight pool, run once and reported beside the grid as
  `flat_improvement_bps`. A test each side pins each limit.
- **`half_life = 0` is refused inside the grid**, with the reason in the error:
  `pov_forecast` reads `0` as the equal-weight pool, which is the limit the
  *long* end of the grid approaches, so admitting it at the short end would
  invert the ordering the rest of the report is written against.
- **`best_half_life` is reported as the shape of the grid, not as a
  recommendation.** It is fitted on the very session being scored; the doc
  comment, the README and the docstring all say so rather than leaving a reader
  to work it out.
- Eight tests each side (`tests/hl_sweep.rs`, `python/tests/test_hl_sweep.py`)
  and a **22nd** equivalence test — the first over a report containing a value
  computed *off* the grid, so agreeing on the points alone would not catch a
  divergence in `flat_improvement_bps`.

### Fixed
- **`dominated_points` is no longer invisible outside the unit tests.** v0.31.0
  could report it but no *bundled* invocation reached it, which is the same
  "true in the tests, absent from the repo" gap v0.30.0 closed for the
  shortfall. It needed no new capture — only a smaller parent. Halving the order
  the README already quotes to 0.1 turns **three of the five caps dominated**
  (two still traded off): the pooled plan is dearer per unit filled *and* misses
  more, so no non-negative rate reverses it. A **23rd** equivalence test pins
  that across both engines, and the README says which regime the order size puts
  a reader in.

### Changed
- README: a sixth `pov-*` usage block, the half-life limitation written out in
  full, and the `dominated_points` paragraph corrected now that bundled data
  reaches it.

### Notes
- **Polars 2.0 is still not adoptable**, and it is still the Rust crate that
  binds. Re-measured 2026-09-24: `rust crate newest stable 0.55.2`,
  `python package newest stable 1.44.2`, both `2.0 ready: False` — unchanged
  since 2026-09-21. The weekly `upstream` tripwire goes red the week both
  registries ship a stable 2.0; nothing here moves before then.

## [0.31.0] - 2026-09-23

### Added
- **`pov-sweep`: the breakeven rate as a shape, not a number.** v0.30.0 derived
  `breakeven_bps` — what a missed unit would have to be worth for the verdict to
  flip — but reported it at the one cap the run was given. The cap is a desk's
  own risk parameter, not a property of the market, so a threshold quoted at a
  single cap is quoted at an arbitrary point: two desks asking the same question
  of the same session get answers that do not compare. The new command re-runs
  `pov-forecast` across a grid of caps and lines the answers up, exactly as
  `sensitivity` does for the impact coefficient. On the bundled thin capture at
  `--cap-grid 0.05,0.1,0.15,0.2,0.25` the rate runs **7.72908423 bps at a 10% cap
  down to 3.56522873 at 25%** — the v0.30.0 figure turns out to be the loosest
  point of the ladder, and a desk reading only that understates its own bar by
  more than a factor of two. New module `src/capsweep.rs` and `cap_sweep` in
  `python/xexeclab/engine.py`, wired to both CLIs as `pov-sweep --cap-grid`.
  It deliberately accepts no `--shortfall-bps`: a caller who has a rate wants
  `net_bps` at their own cap, not a ladder.
- **The dominance finding, promoted from a comment to a reported field.**
  v0.30.0 recorded, in prose, that under the forward carry a plan which gets more
  away early both misses less *and* pays less per unit filled — so where only a
  thin tail binds, one plan dominates outright and no non-negative rate can
  reverse it. That is now `dominated_points` on the sweep, beside
  `like_for_like_points` and `traded_off_points`. The three counts **partition**
  the grid, which is a property a test pins rather than a claim the docs make:
  a reader can see at a glance how much of a ladder a rate actually decides.
  `like_for_like_from_cap` reports the threshold above which the two plans stop
  differing at all, scanned from the top of the grid down so it is a threshold
  and not the first of several disconnected stretches.
- Eight tests each side, and a twenty-first cross-language equivalence test. The
  sweep is the first report whose shape depends on a comparison *across* runs
  rather than one run's arithmetic, so the equivalence test pins the three counts
  and not only the figures beneath them: a rounding difference too small to move
  any single number could still move a point from one count to another.

### Changed
- README documents `pov-sweep` with a fourth usage block and extends the
  `pov-forecast` limitation to say plainly that the v0.30.0 threshold was quoted
  at one arbitrary cap.

### Notes
- Polars 2.0 is still not adoptable and this release does not change that. Both
  tripwires were re-measured on 2026-09-23: the Rust crate's newest stable is
  0.55.2 and the Python package's is 1.44.2, neither 2.0-ready. The weekly
  advisory job remains the thing that will say when it changes.

## [0.30.0] - 2026-09-22

### Added
- **`breakeven_bps`: the rate the engine can derive, instead of the one it
  cannot.** v0.29.0 could net a gain against a shortfall only when the caller
  supplied a price for the missed quantity, and nothing derives that price — so
  with no rate, nothing ranked the two plans. Each `CappedGain` now also reports
  `improvement_bps * parent_qty / shortfall_qty`: the rate at which the two
  cancel. It is arithmetic on figures already reported, not a judgement about the
  order, and it turns an unanswerable question ("what is a missed unit worth?")
  into one a desk can answer about its own mandate ("is it worth more or less
  than this?"). `null` when nothing was missed, and `null` when one plan is both
  cheaper per unit filled and missed less, since no non-negative rate reverses
  that.
- **`data/sample_ticks_thin.ndjson`: the first bundled capture that leaves a
  remainder.** Every other sample session has the volume to absorb the parent, so
  `shortfall_qty` was zero throughout and the netting fields were exercised only
  by tests — a gap v0.28.0 opened and v0.29.0 confirmed. This session's volume
  collapses after the first second, so the forward carry has nowhere later to put
  what the cap deferred. At `--cap 0.25` against the pooled history the pooled
  plan is **0.40579986 bps cheaper per unit filled and misses 0.02276431 more**
  of a 0.2 parent; the two tie at **3.56522873 bps**. Under the reshape the
  comparison is exactly flat: water-filling pins both thin buckets at the cap
  whatever shape the plan had, so the plans coincide and `improvement_bps` is 0.
- Four tests each side and a twentieth cross-language equivalence test, the first
  run on a capture where the two engines have a non-zero shortfall to divide.

### Changed
- The `pov-forecast` limitation in the README no longer says the bundled history
  cannot exercise the shortfall — it now names the capture that does, and reports
  the measured numbers above.

### Notes
- **Polars 2.0 is still not adoptable** and this release does not change that:
  the Rust crate remains the binding constraint. The weekly `upstream` tripwire
  is live and will go red the week both crates.io and PyPI ship a stable 2.0.

## [0.29.0] - 2026-09-21

### Added
- **A price for the quantity a plan misses, supplied by the caller.** v0.28.0
  reported `improvement_bps` and `shortfall_qty` side by side and refused to net
  them, because basis points and unfilled quantity do not convert. They convert
  once someone says what missing a unit of the parent costs, and that is a
  property of the order and its mandate, not of any session the engine has seen.
  `pov-forecast --shortfall-bps` takes that rate; each `CappedGain` then also
  reports `net_bps` — `improvement_bps - shortfall_qty / parent_qty *
  shortfall_bps` — and the rate is echoed back as `shortfall_bps` on the report.
  Omitted, both fields are `null` and nothing is netted. A rate of `0` is a
  different statement from no rate at all and the report keeps them apart. This
  is the first field in the engine that can be absent.
- Four tests each side and a nineteenth cross-language equivalence test — the
  first over an optional field, so serde's `null` and `json.dumps(None)` are
  checked to agree as well as the arithmetic does.

### Changed
- The `pov-forecast` limitation in the README now says why the engine will not
  rank the two capped executions for you, what supplying a rate does and does not
  buy, and that **the bundled history does not exercise it**: at every cap the
  pooled and naive plans miss the same quantity, so `shortfall_qty` is zero and
  `net_bps` equals `improvement_bps` there. The tests carry the non-zero case.
- 135 Rust tests and 200 Python (19 of them cross-language equivalence).

## [0.28.0] - 2026-09-20

### Added
- **A capped twin for `improvement_bps`.** v0.27.0 reported both capped
  executions on `pov-forecast` but left the headline comparison uncapped, because
  the executions had no figure that could be subtracted: their `impact_bps` is
  per unit of *parent*, so an execution the cap left short reports a smaller
  number for having traded less, and the difference would have rewarded missing
  the order. `filled_impact_bps` on `CappedReplay` and `SpreadPlan` re-bases that
  impact onto the quantity that actually filled, and `capped_improvement` uses it
  to ask the pooling question inside the cap, once per execution: an
  `improvement_bps` per unit traded, a `shortfall_qty` for what the pooled plan
  missed that the naive one did not, and `like_for_like` when that shortfall is
  zero. The two are reported side by side rather than netted, because basis
  points and unfilled quantity are different currencies.
- Four tests each side (131 Rust, 195 Python, 18 of them cross-language
  equivalence): that `filled_impact_bps` does not fall with the shortfall, that
  the capped comparison reports rather than absorbs a plan that filled less, that
  a slack cap gives the uncapped answer back, and that a session too thin for the
  parent leaves the forecasts nothing to win.

### Changed
- The `pov-forecast` limitation in the README now carries the capped comparison
  and its measured numbers. On the bundled history at `--cap 0.14` the 0.39 bps
  uncapped `improvement_bps` is worth 0.02 bps under the replay and 0.11 under
  the reshape, both `like_for_like` — the two executions disagree by a factor of
  five about what the same pooling bought, which is why neither is reported alone.

## [0.27.0] - 2026-09-19

### Added
- **`pov-forecast` reports both capped executions, for both plans it prices.**
  Since v0.26.0 `pov-backtest` has shown what a desk that respects the cap would
  have got, two ways: a `capped` replay that defers the excess and a `spread`
  that re-shapes the plan to fit. `pov-forecast` showed neither, so a pooled plan
  could come back `feasible: false` with nothing said about what staying inside
  the cap would have cost. `forecast_capped` and `naive_capped` now carry both,
  computed by the same two functions the backtest uses, so no command can charge
  the same allocation differently.
- **Four tests each side.** The single-history collapse now has to hold with the
  cap binding. The reshape completes for two forecasts that disagree about every
  slot, so under it the shortfall is a property of the session; a cap the session
  cannot fill misses the same half either way; and the forward carry is what
  still charges a forecast for its shape. 127 Rust, 191 Python.

### Changed
- **The README says what `improvement_bps` does not price.** It compares the
  *uncapped* allocations, so it can credit a pool for volume the cap would never
  have let it take. On the bundled history the cap is slack and both executions
  are inert; at `--cap 0.14` the naive plan breaches where the pooled one does
  not, and the 0.39 bps improvement becomes 0.02 bps under the replay.
- **GitHub Actions off deprecated Node 20.** `actions/checkout` v4 → v5 and
  `actions/setup-python` v5 → v6 in both workflows; GitHub was already
  force-running them on Node 24 and warning on every run.

## [0.26.0] - 2026-09-18

### Added
- **`pov-backtest` reports a `spread` plan beside the `capped` replay.** The
  capped replay only carries quantity forward, so a cap that binds near the
  close leaves a remainder an earlier bucket had the volume to absorb — its
  `unfilled_qty` is an upper bound, not the least a capped desk must miss. The
  `spread` water-fills the same plan instead: sizes stay proportional to the
  plan wherever the cap is slack, every binding bucket is pinned at `cap` times
  its traded volume, and what those buckets cannot take is re-spread over the
  rest in the same proportions. Feasible by construction, and it fills the whole
  parent whenever `parent_qty <= cap * exec_volume`. Same fields as the capped
  replay, identical in both engines, covered by the `pov-backtest` equivalence
  test.
- Tests on both sides: the reshape splits the pinned bucket's excess by planned
  proportion rather than into the next bucket, it completes a parent the forward
  carry leaves short, it misses exactly the quantity the session had no volume
  for, and a cap that never binds collapses back to the uncapped backtest.

### Changed
- The README states what each of the two capped executions bounds, and that
  neither is the cheap plan — pinning a bucket at the cap moves participation
  away from the oracle.

## [0.25.0] - 2026-09-17

### Added
- **`pov-backtest` reports a `capped` replay.** An infeasible backtest said the
  forecast breached the cap, but not what a desk that respects the cap would
  have got. The same plan is now also executed slot by slot, taking at most
  `cap` of each slot's traded volume and carrying the rest forward. It reports
  `filled_qty`, `unfilled_qty`, `completed`, `capped_slots`, the price,
  tracking, impact and per-slot sizes. Identical in both engines and covered by
  the existing `pov-backtest` equivalence test.
- Tests on both sides: the deferral lands in the next slot, a cap too tight
  for the close leaves a reported remainder, and a cap that never binds
  collapses back to the uncapped backtest.

### Changed
- README: the `pov-backtest` limitation now states that the capped replay
  knows each bucket's volume in advance and only carries forward.

## [0.24.0] - 2026-09-16

### Added
- **`python/xexeclab/upstream.py` watches for a stable Polars 2.0** on both
  crates.io and PyPI, using only the standard library. Release candidates never
  count, and versions compare numerically, not as text. It exits 1 only when
  both engines can move.
- A weekly `upstream` workflow runs it, so CI goes red the week migration
  becomes possible. Today: crate 0.55.2, PyPI 1.44.2 stable (2.0.0rc1 ignored).
- Tests for the watch's version logic.

### Changed
- The README's Polars 2.0 note now carries the ordered migration checklist.

## [0.23.0] - 2026-09-15

### Added
- A sweep test over two identical snapshots pins that the running size total is
  windowed per snapshot -- the one expression the upgrade had to touch.

### Changed
- **The Rust engine moves from `polars` 0.44 to 0.55.2**, the latest crate on
  crates.io, keeping the same minimal feature set (`lazy`, `abs`, `cum_agg`).
  The one source change: a window expression's `.over(...)` now returns a
  `Result`, so the order-book sweep propagates it. The full Rust suite and all
  18 cross-language equivalence tests pass unchanged against the new binary --
  eleven minor versions of the engine moved and not one reported value did.
- The README's Polars 2.0 disclaimer now states the current crate pin.

## [0.22.0] - 2026-09-14

### Added
- **`python/tests/test_precision.py` pins the `r8` magnitude ceiling.** Every
  reported value is rounded to 8 absolute decimals, but a double's spacing grows
  with magnitude: below 2^26 it is finer than 1e-8 and every 8th decimal is
  resolved; above it a 1e-8 step can vanish, and near 1e9 the resolution is
  about 1.2e-7. Past 2^53 / 1e8 the rounding is the identity.

### Changed
- The README's byte-identical claim now says it concerns 8dp-rounded values, and
  the honest disclaimer states the ceiling: prices, sizes, basis points and
  ratios sit far below it, volume and notional totals can cross it. The engines
  still agree bit for bit above it -- the equivalence tests prove agreement, not
  resolution.

## [0.21.0] - 2026-09-13

### Added
- **A cross-version bit-identity check -- `python -m xexeclab.compat`.** The
  advisory Polars 2.0 CI job ran the test suite only, and its fixtures are a few
  ticks long: too small for the streaming engine to partition, so a change in how
  a column is summed could never show up there. The module builds a
  deterministic 400,000-tick capture, fingerprints every `summary` and
  `pov_schedule` value as an exact hex float, and compares a fingerprint taken
  under Polars 1.x with one taken under 2.0.

  Known differences are recorded in `python/tests/polars2_baseline.json`; the
  check passes while the versions differ exactly as recorded and fails on any
  new, changed, or vanished difference, so it never settles into a permanently
  red job that people learn to ignore. On 1.43.2 vs 2.0.0-rc.1 all 60,507 values
  match, and the baseline is empty.

### Changed
- The `polars2` CI job now runs the check after the test suite, building a
  second environment on Polars 1.x to compare against.

## [0.20.0] - 2026-09-12

### Added
- **Recency-weighted pooling -- `--half-life` / `half_life` on `pov-forecast`.**
  v0.19.0 pooled the history sessions with equal weight, which is the right
  estimator for a profile that is merely noisy and the wrong one for a profile
  that is drifting: a week-old session votes as loudly as yesterday's. The
  forecast is now a **weighted** mean of the history share profiles, with a
  session `age` sessions back weighted `0.5 ** (age / half_life)` and the weights
  normalised over the history.

  The parameter is the dial between the two plans `pov-forecast` already prices:
  `--half-life 0` (the default, and the v0.19.0 behaviour) pools every session
  equally, and a half-life far below one session drives the weight onto the last
  session, where the forecast *is* the naive baseline. Both ends are pinned by
  tests. The result reports `half_life` and the normalised `weights` it used, so
  the plan can be re-derived from the output.

  Which half-life is right is a property of the market, not of the engine:
  `improvement_bps` is how a desk would choose it, session by session.

### Fixed
- **`_measured` totalled bucket volume with the built-in `sum`.** From Python
  3.12 that uses compensated summation and Rust's plain running sum does not, so
  the two engines' totals could differ in the last bit and diverge after
  rounding. It is an explicit loop now, as the rest of the mirrored host-side
  arithmetic already was. CI pins Python 3.11, where the two agree, so this could
  only ever have been hit by a user on 3.12 or newer -- the package supports
  `>=3.11`.

## [0.19.0] - 2026-09-11

### Added
- **Pooled volume forecasts -- `pov-forecast` / `pov_forecast`.** `pov-backtest`
  (v0.18.0) judges the naive forecast: one earlier session's profile, used
  unchanged, with every burst and lull of that one session baked into the plan.
  This builds the plan from the **mean share profile of several history
  sessions** (`--history a.ndjson,b.ndjson`, oldest first) and prices it against
  the execution session beside two references -- the naive forecast (the most
  recent history session alone) and the oracle.

  Sessions are pooled by **share, not by volume**, so a session that traded ten
  times as much cannot outvote the others. The result carries a `PlanScore` for
  each plan (`profile_distance`, `price`, `tracking_bps`, `impact_bps`,
  `max_participation`, `feasible`, `forecast_cost_bps`) and `improvement_bps`,
  the naive plan's impact minus the pooled plan's.

  `forecast_cost_bps` is still never negative -- the oracle is the minimum under
  this cost model. `improvement_bps` has **no such guarantee**: when a session
  repeats the most recent one exactly, pooling only adds error and the number
  goes negative. A test pins that case, so the claim that averaging helps is
  checked per session rather than assumed.

- **A third bundled session, `data/sample_ticks_third.ndjson`**, whose shape sits
  between the first two. Pooling `sample_ticks` and `sample_ticks_next` forecasts
  it more closely than `sample_ticks_next` alone does.

- **Seventeenth cross-language equivalence test.** The first over an estimate
  built from several captures: the engines must agree on every session's
  profile, on the order the shares are averaged in, and on two plans priced
  against a third session.

### Changed
- The out-of-sample pricing is factored into one path (`price_plan`, with the
  oracle and the rounded `PlanScore` beside it) on both engines, so the backtest
  and the forecast cannot charge the same allocation differently. `pov_backtest`
  output is unchanged.

### Notes
- The mean is summed in an explicit loop, session by session, on both engines.
  Python's built-in `sum` uses compensated float summation from 3.12, which Rust
  does not, so it would not be bit-identical.
- Still no new Polars feature flags.

## [0.18.0] - 2026-09-10

### Added
- **Out-of-sample volume plans -- `pov-backtest` / `pov_backtest`.** `pov-plan`
  (v0.17.0) allocates against the volume a capture *already* traded, so both of
  its properties -- constant participation and exact VWAP tracking -- hold only
  inside the capture the plan was built from. Used as a forward schedule, the
  plan meets a different session. This replays the allocation derived from one
  capture (`--plan-input`) against another (`--input`), lining the buckets up by
  time into the session rather than by wall clock, and reports what the forecast
  error did: per-bucket participation against the volume that actually arrived,
  whether any bucket breached the cap, how far the tracking drifted from the
  session VWAP, and the total-variation `profile_distance` between the shapes.

  The comparison point is the **oracle** -- the volume-following plan built on
  the execution session itself, as if its volume had been known. Under the
  two-term law, equal participation in every bucket minimises impact per unit of
  parent, so the oracle is the cheapest allocation the cost model admits and
  `forecast_cost_bps` (`impact_bps - oracle_impact_bps`) can never be negative.
  It is reported rather than assumed, so a regression surfaces as a negative
  number.

  A cap breach is **reported** (`feasible: false`) rather than refused: the
  backtest exists to show what the forecast did, and a breach is the most
  important thing it can do.

- **A second bundled session, `data/sample_ticks_next.ndjson`.** The same product
  a minute later, over the same three seconds of the clock, with a thin middle
  second. Planned on `sample_ticks.ndjson` with `--parent-qty 0.2 --cap 0.25`,
  the plan that took a constant 11.6% of every bucket in sample takes 34% of
  that thin second -- over the cap -- while the oracle stays inside it.

- **Sixteenth cross-language equivalence test.** The first over two captures:
  the engines must agree on both profiles, on their alignment, and on the price
  of the difference. It also checks `forecast_cost_bps >= 0` against the Rust
  output.

### Changed
- `pov_schedule`'s argument checks and capture measurement are factored into
  helpers shared with `pov_backtest` on both engines. Refusals and their
  wordings are unchanged.

### Notes
- Still no new Polars feature flags: the two profiles are aligned by slot index
  and assembled into one frame, not joined, and `abs` was already enabled.

## [0.17.0] - 2026-09-09

### Added
- **Volume-following execution plans -- `pov-plan` / `pov_schedule`.** `schedule`
  (v0.12.0) chooses a trajectory against a single assumed `per_slice_volume`:
  one number, held to be true of every interval. Real volume is not flat, and a
  clock-uniform slice dropped into a thin interval is a large share of a small
  market -- which is precisely what the square-root impact law charges most for.

  This plan is derived from measured volume instead. The capture is bucketed
  (the same buckets `bars` builds), and each bucket receives the parent order in
  proportion to the volume it actually traded. Two properties follow from that
  allocation, and both are reported rather than assumed:

  1. **Participation is constant by construction.** Allocating
     `parent_qty * volume_i / total_volume` into a bucket holding `volume_i`
     leaves `parent_qty / total_volume` in every bucket, whatever the profile
     looks like. So the participation cap is one scalar check -- there is
     nothing to redistribute, and no water-filling loop for the two engines to
     disagree about.
  2. **It tracks the session VWAP exactly.** The achieved price is the
     volume-weighted mean of the bucket VWAPs, which is the session VWAP itself.
     `pov_tracking_bps` is therefore zero, and it is reported so that a
     regression shows up as a number rather than as silence.

  The clock-uniform allocation of the same quantity over the same buckets is
  priced alongside it with the same two-term impact law. It has neither
  property, and where it breaches the participation cap the output says so
  (`twap_feasible: false`) instead of clipping it and calling the result a
  benchmark.

- **Fifteenth cross-language equivalence test.** The first over a plan derived
  from the replay rather than from parameters alone: the engines have to agree
  on the volume profile before they can agree on the allocation. Alongside the
  exact equality it checks constant participation and exact VWAP tracking
  against the Rust output, not only the Python one.

### Notes
- No new Polars feature flags. The profile is a `group_by` over an integer
  bucket column, which the crate's minimal feature set already covers.
- Named `pov-plan`, not `pov`, because `simulate --algo pov` already fills a POV
  order; this one plans one from measured volume rather than simulating it.

## [0.16.0] - 2026-09-08

### Added
- **Streamed sessions -- `stream` / `stream_session`.** Every other command in
  this project starts by reading the whole replay into memory: Python calls
  `pl.read_ndjson`, Rust deserialises the file into a `Vec`. That is fine for a
  fixture and wrong for a real capture -- a day of trades on a liquid product
  does not fit the machine that wants the VWAP of it.

  So the capture is folded in chunks of `chunk_rows`. Each chunk is aggregated
  with the Polars engine -- the same `sum` expressions `session_vwap` and
  `order_flow` use over a whole frame -- and reduced into a fixed-size
  accumulator. Only one chunk plus one carried tick is ever resident, and
  `peak_rows_in_memory` reports that bound in the output, so the claim is a
  number rather than a sentence in a README. On the bundled 13-row sample:
  4 chunks, 5 rows resident.

  The carried tick is the subtle part. A sample-and-hold TWAP weights each price
  by the gap to the *next* trade, and at a chunk boundary that next trade is in
  the following chunk. Dropping it would silently lose one interval per boundary
  and drift the answer as a function of the chunk size, so the last tick of each
  chunk is carried across. A test folds the same file at `chunk_rows` 1 through
  1000 and requires every reported number to be identical: a chunk size is a
  memory setting, and a memory setting that moves the VWAP is a bug.

  A streamed pass cannot sort what it has not seen, so unlike the in-memory
  readers -- which sort by `ts_ns` -- `stream` requires a capture already in time
  order and refuses one that is not, rather than pricing shuffled gaps as real.
  Parquet is refused by extension for the same honesty: it is a columnar sink,
  not a line-oriented stream.

- **Fourteenth cross-language equivalence test.** Both engines fold
  `data/sample_ticks.ndjson` in the same chunks and must return identical
  reports -- chunk count and residency bound included, so an engine that
  quietly read the whole file would fail even if its VWAP agreed.

- **Polars 2.0 forward-compatibility job in CI (advisory).** Polars 2.0rc1 is
  out, and its headline change is that the streaming engine becomes the default
  for every `LazyFrame` query. The Python engine here already runs on it: the
  full suite passes unchanged under `2.0.0-rc.1`, since none of 2.0's breaking
  changes (stricter type coercion, stricter `concat` height checks, removed
  ambiguous casts) touch the expressions this project uses. A new
  `continue-on-error` CI job keeps checking that, so the claim stays verified
  rather than becoming a note about one afternoon.

### Notes
- **The project is deliberately not pinned to Polars 2.0.** Two reasons. It is a
  release candidate, and the stable is still weeks out. More importantly the
  Rust `polars` crate has not gone 2.0 -- crates.io tops out at 0.55.2, and this
  crate pins 0.44 -- so pinning the Python half to 2.0 would put the two engines
  on different generations and leave the cross-language equivalence tests
  comparing across a version boundary rather than proving one engine. The
  dependency stays `polars>=1.0`; the advisory job watches the gap.
- The Python test suite validates this release's fold against Polars' own
  out-of-core engine (`scan_ndjson(...).collect(engine="streaming")`) on the
  session sums. The fold exists because that engine has no notion of the
  sample-and-hold carry across a chunk boundary; where it *can* answer, it is
  used as the reference.
- The Rust crate's Polars feature set is unchanged (`lazy`, `abs`, `cum_agg`).
  No `json`, `parquet` or `streaming` features were added.

## [0.15.0] - 2026-09-07

### Added
- **Coefficient sensitivity -- `sensitivity` / `sensitivity`.** v0.14.0 reports
  `edge_bps` as though the temporary-impact coefficient were known. It is not: it
  is fitted, by `calibrate` or `curve`, from noisy data. So the same comparison is
  re-run across a grid of `coef_bps` and the answers are lined up, which lets a
  desk ask whether a verdict is a property of the execution or of the number that
  was fed into it.

  `verdict_stable` is the headline, and it is deliberately strict: true only when
  every point on the grid picks the same best alternative *and* agrees on the sign
  of the edge. A constant winner is not enough -- a comparison that shrinks
  through zero has changed its answer even if the same benchmark keeps winning.
  An edge of exactly zero is a tie, and a tie is not a stable verdict either.

  When the sign does flip, `breakeven_coef_bps` is the coefficient at which it
  does. That number is exact rather than approximate: the edge is affine in
  `coef_bps` (drift does not depend on it, and both impact terms are linear in
  their coefficients), so interpolating between the two bracketing grid points
  lands on the true crossing. A test asserts this by re-running `counterfactual`
  at the reported breakeven and requiring the edge back to be zero.

  `perm_coef_bps` is held fixed: this sweeps one axis, not the plane.

  On the bundled sample the verdict is stable -- the realised schedule loses to
  volume-following at every coefficient from 10bps to 30bps, by between 0.73 and
  0.94bps. That result is kept as it is: the loss reported in v0.14.0 is a
  property of the schedule, not of the calibration.
- `sensitivity` on both CLIs, reading the same realised-fill replay as
  `counterfactual` and taking the grid as `--coef-grid 10,20,30`.

### Changed
- The cross-language equivalence suite gains a thirteenth test. It compares the
  whole grid point by point, not just the summary, because a disagreement at a
  single coefficient can flip `verdict_stable` and invent or erase a breakeven.

## [0.14.0] - 2026-09-05

### Added
- **Counterfactual scheduling -- `counterfactual` / `counterfactual`.** v0.13.0
  split a realised execution into the cost its size always implied and the cost
  it did not, but that residual is a bucket. This release asks how much of it the
  *schedule* earned. The quantity that actually filled is re-allocated across the
  same intervals as a plain TWAP and as a volume-following participation, priced
  on the same prices, the same traded volumes and the same two-term impact law,
  and the three are ranked. `edge_bps` is the headline -- the gap to the best
  benchmark, so a positive number means the realised schedule was the better one.

  Holding quantity fixed is what makes the comparison fair: the unfilled
  remainder is identical under every strategy, so its opportunity cost cancels
  and is deliberately not reported here (`shortfall` is where that lives). Each
  strategy reports `drift_bps` and `impact_bps` separately, so a desk can see
  whether it lost on *when* it traded or on *how much* it took at once, with the
  per-interval `legs` carrying the same split.

  An allocation that would take more than an interval ever traded is refused, not
  priced: the impact law is undefined above full participation, and a benchmark
  the market could not have filled is fiction, not a comparison.
- `counterfactual` on both CLIs, reading the same realised-fill replay as
  `shortfall` and needing only the arrival price and the impact coefficients --
  the benchmark quantity comes from what actually filled.

### Changed
- The cross-language equivalence suite gains its twelfth test. Three strategies
  are priced and then *ranked*, so a last-place disagreement in any one of them
  can flip `best_alternative` outright; the test pins the ordering as well as the
  numbers.

## [0.13.0] - 2026-09-03

### Added
- **Post-trade attribution -- `shortfall` / `shortfall`.** v0.12.0 chose an
  execution trajectory; this release scores one after the fills come back, and
  closes the loop the repo has been building: measure the book, fit the
  coefficients, price a schedule, choose a schedule, then judge what actually
  happened against the model that chose it. `shortfall` reads realised child
  fills (`ts_ns`, `side`, `qty`, `price`, `interval_volume`), measures the
  implementation shortfall of the filled quantity against the arrival (decision)
  price, then prices those same fills again through the *same* two-term law the
  rest of the repo uses -- `coef_bps * sqrt(participation)` temporary plus
  `perm_coef_bps * participation` permanent -- and differences the two.

  The difference is the point. `realised_bps` on its own is not a measure of
  execution quality: it rewards whoever happened to be handed the small orders.
  `modelled_bps` is the cost the parent's size was always going to pay and that
  no algorithm avoids; `residual_bps` is what is left over -- timing, venue
  selection, spread capture, adverse selection, luck -- and it is the only part
  of the number a desk can be held to. The per-fill `slices` carry the same three
  columns, so a single bad child is visible rather than averaged away.

  Quantity that never filled is charged, not dropped. `opportunity_bps` prices
  the unfilled remainder at the drift from arrival to the last fill, weighted by
  its share of the parent, so an algorithm cannot improve its average price by
  simply not finishing. `realised_bps` is quoted on the filled notional and
  `total_bps` on the parent; `total_bps` is the honest headline.

  Reconciliation errors are refused rather than reported: fills that mix sides in
  one parent, a child that took more than its interval held, and fills totalling
  more than the parent all raise, because a participation or a fill rate above 1
  is a data problem that a summary statistic would bury.
- `read_fills` on both engines and a `Fill` record type, plus the
  `data/sample_fills.ndjson` replay the tests and the README run against.
- `xexec shortfall` and `xexeclab shortfall` on both CLIs, each requiring
  `--parent-qty` and `--arrival` explicitly.

### Changed
- The cross-language equivalence suite gains its **eleventh** test, and the most
  numerically fragile one: an attribution is a difference of two numbers of
  similar size, so a last-place disagreement in either leg surfaces whole in
  `residual_bps`. Both legs are asserted non-zero so the two engines cannot pass
  by agreeing on a trivial attribution.

## [0.12.0] - 2026-09-02

### Added
- **The execution schedule itself -- `schedule` / `optimal_schedule`.** Every
  release so far *measured* an execution: `sweep` prices the book, `calibrate`
  and `curve` recover the impact coefficients, `impact` prices a participation
  schedule someone else chose. None of them chose one. This release closes the
  loop. Trading a parent order quickly concentrates size into few intervals and
  pays more impact; trading it slowly leaves inventory exposed to the mid
  wandering away. Almgren-Chriss is the statement that those two costs trade off
  and the total has a minimum, and `optimal_schedule` finds it: a candidate
  trajectory is an exponential front-load with urgency `k` -- slice `i` of `n`
  weighted by `exp(-k * i / n)`, normalised, so `k = 0` is exactly a TWAP -- and
  each candidate on a fixed grid is priced with the *same* two-term law the rest
  of the repo uses (`coef_bps * sqrt(participation)` temporary,
  `perm_coef_bps * participation` permanent, each weighted by the fraction of the
  parent that slice trades so the totals are in bps of the parent) plus the
  timing-risk term `sigma_bps * sqrt(mean(remaining^2))`. The summary reports the
  chosen `urgency`, the `impact_bps` / `risk_bps` split, the TWAP it was measured
  against and the `saving_bps` between them, and the whole per-slice trajectory:
  `weight`, `size`, `participation`, `temp_bps`, `perm_bps`, and the `remaining`
  inventory the risk term prices.

  The **grid search is deliberate**, not a shortcut. The classic closed form is
  derived under *linear* temporary impact -- an assumption this repo's own
  measured cost curve contradicts -- so the trajectory is searched under the
  concave law the book actually charges rather than inherited from a solution
  that does not apply. A candidate that overruns the volume available in an
  interval is infeasible, not free: it is skipped, and if even the uniform
  schedule overruns, the call is **refused** rather than reporting a cheap
  schedule that cannot be traded. With `sigma_bps = 0` the concave law makes
  uniform trading strictly cheapest and the optimiser returns the TWAP, so a
  spurious front-load is impossible.

  Implemented in the Rust crate (`src/schedule.rs`) and Python (`engine.py`),
  held identical by a **tenth** cross-language equivalence test -- the first over
  a *decision* rather than a measurement: both engines price 41 candidates and
  pick one, so agreeing means agreeing on every candidate to 8dp and on the
  tie-break, since a single candidate off in the last place returns a wholly
  different schedule. New `xexec schedule` / `xexeclab schedule` subcommands
  (`--slices`, `--total-size`, `--slice-volume`, `--coef-bps`,
  `--perm-coef-bps`, `--sigma-bps`) -- the first command that plans rather than
  measures, and so the only one that reads no replay file.

### Changed
- README architecture diagram and value prop now carry the schedule stage.
- Honest disclaimer records what the optimiser is not: a grid search over a fixed
  urgency ladder under this repo's own cost model, only as good as the three
  coefficients fed to it, with the per-interval volume taken as a constant rather
  than forecast -- and a reported urgency of 4.0 means the optimum sits at the
  edge of the grid.

## [0.11.0] - 2026-08-31

### Added
- **Impact calibration from the book alone -- `curve` / `sweep_curve`.**
  `calibrate` fits the Almgren-Chriss coefficients from a desk's own realised
  fills. A new venue, a new product, or a pre-trade "what would this cost us
  here?" question has no fills to fit. This release recovers the temporary
  coefficient from an L2 capture alone: a ladder of order sizes is swept through
  the book by `sweep_cost`, each cost is expressed against the mean resting depth
  on the swept side as a participation rate, and the concave law
  `measured_bps = coef_bps * sqrt(participation)` is fitted through the origin
  over those points. The summary reports `coef_bps`, `rmse_bps`, `r_squared`,
  `avg_depth`, and the whole `curve` -- every rung with its `participation`,
  `measured_bps`, the fitted `modelled_bps`, and the `residual_bps` between them.
  So the fit **tests** the square-root law rather than assuming it: a book that
  charges a different shape shows up as a low `r_squared` and a visible residual
  pattern instead of being averaged away. A size the captured book cannot fill
  paid only for the liquidity that was there, so it is reported with its short
  `fill_ratio` and **excluded from the fit**, never quietly regressed. Implemented
  in the Rust crate (`src/curve.rs`) and Python (`engine.py`), held identical by a
  **ninth** cross-language equivalence test -- the deepest yet: a ladder of full
  book walks, a separate depth aggregation, a filter that drops the short fills,
  and a least-squares solve on top, any of which would move the coefficient if the
  two engines diverged. New `xexec curve` / `xexeclab curve` subcommands
  (`--side`, `--sizes`) over the existing `data/sample_book.ndjson` fixture.

### Changed
- README architecture diagram now shows the `sweep` and `curve` stages, which the
  book-sweep release left out.
- Honest disclaimer updated: the fitted coefficient inherits the sweep's static
  book -- it measures what liquidity is *showing*, not what would refill during a
  real execution -- and a low `r_squared` means the single coefficient is a poor
  summary of that book, not that the book is wrong.

## [0.10.0] - 2026-08-28

### Added
- **Book-sweep cost -- `sweep` / `sweep_cost`.** `depth` answers "how much size is
  standing" and `queue` answers "how long is the passive line"; neither prices a
  **taker**. An order larger than the touch eats level 0, then level 1, then level
  2, and its realised price is the size-weighted average of the levels it
  consumed. That consumption cost is exactly what the Almgren-Chriss impact model
  parameterises -- this release measures it **directly off the book** instead of
  modelling it, so the two can be compared. `sweep_cost` walks each snapshot in
  the order the taker meets it (asks cheapest first for a `buy`, bids dearest
  first for a `sell`) using a Polars `cum_sum` window over `ts_ns` for the size
  resting ahead of each level, allocates the order across levels, then prices the
  fill against the touch it started from: `avg_sweep_vwap`, `avg_slippage_bps`
  (signed so a larger number is always worse on either side), `avg_levels_consumed`,
  `avg_fill_ratio`, and `filled_snapshots`. A book too thin to complete the order
  reports the **short fill**, never a silent full one. Implemented in the Rust
  crate (`src/sweep.rs`) and Python (`engine.py`), held identical by an **eighth**
  cross-language equivalence test -- the first over a metric that depends on a
  *within-snapshot* order, so a divergence in sort order or in the running total
  would change the allocation itself. New `xexec sweep` / `xexeclab sweep`
  subcommands (`--side`, `--size`) over the existing `data/sample_book.ndjson`
  fixture.

### Changed
- Honest disclaimer updated: the sweep prices a **static** book -- it does not
  model replenishment or other participants reacting while the order executes, so
  it is the cost of taking the visible liquidity, not a full execution simulation.

## [0.9.0] - 2026-08-19

### Added
- **Top-of-book queue-position metrics — `queue` / `queue_metrics`.** The `depth`
  command sums resting size across *all* captured levels, which answers "how much
  liquidity is standing" but not "how long is the line I'd join." Passive fill
  priority is governed by the size at the **touch** alone: a maker joins the back
  of the best-level queue and only fills once the size ahead of it trades through.
  This release adds a distinct session summary — `avg_bid_queue` / `avg_ask_queue`
  (mean resting size at the best bid / ask) and `avg_queue_imbalance`
  (`(bid_queue - ask_queue) / (bid_queue + ask_queue)` in `[-1, 1]`, the
  fill-priority signal: positive means a longer queue on the bid, so a passive bid
  waits behind more size than a passive ask). Same two-stage Polars reduction as
  `depth` — collapse each snapshot to its level-0 size per side, then average over
  the window — in the Rust crate (`src/depth.rs`) and Python (`engine.py`), held
  identical by a **seventh** cross-language equivalence test. A dedicated test in
  both languages asserts the intent that separates queue from depth: a large
  level-1 order that would dominate `depth` must leave the queue metrics
  untouched. New `xexec queue` / `xexeclab queue` subcommands over the existing
  `data/sample_book.ndjson` fixture.

### Changed
- Honest disclaimer updated: the reconstructed book now backs **top-of-book
  queue-size** analytics, framed as a session average of touch size — explicitly
  **not** an order-by-order queue-position simulation.

## [0.8.0] - 2026-08-06

### Added
- **Robust / regularised calibration — `calibrate_impact_robust`.** The v0.7 fit
  is plain least squares, so a single bad print (a fat-finger fill, a mis-tagged
  participation) drags both coefficients toward itself, and a design clustered at
  one participation level barely separates the two basis functions. This variant
  adds the two standard defences: **Huber** (`huber_delta`) runs iteratively
  reweighted least squares, re-weighting every sample by `min(1, delta/|residual|)`
  so a gross outlier's pull decays as `1/|residual|`; **ridge** (`ridge_lambda`)
  adds an L2 penalty to the normal-matrix diagonal, shrinking toward zero and
  making a single-participation-level design solvable rather than rejected. With
  `huber_delta=None` and `ridge_lambda=0` it reproduces `calibrate_impact`
  bit-for-bit. Both defences are the same weighted Polars sums plus 2x2 solve in
  the Rust crate (`src/calibrate.rs`) and Python (`engine.py`), held identical by
  a **sixth** cross-language equivalence test — the iteratively reweighted fit,
  every reweight and every scalar step, matches to the bit. New checked-in
  `data/sample_calibration_noisy.ndjson` (the clean design plus one gross outlier)
  on which plain OLS blows out to `coef≈80 / perm≈-24` while the Huber fit holds
  near the true `10 / 20`.
- **`--huber-delta` / `--ridge-lambda` / `--max-iters`** on both `calibrate` CLIs
  (`xexec` / `xexeclab`): either robustness flag switches to the robust fit.
- **Outlier injection in `synthetic_calibration`** (`--outlier-frac` /
  `--outlier-bps`): corrupt a share of generated fills with a shock, so the
  synthetic replay exercises the robust fit end to end. `outlier_frac=0` leaves the
  draw sequence unchanged (back-compat).

### Changed
- Test suite grows to 77 (24 Rust + 53 Python): a sixth cross-language
  equivalence test plus robust-calibration unit tests (Huber recovers the sign OLS
  flips, ridge makes a thin design solvable, and the no-option path reproduces OLS
  exactly) and the outlier-generator round trips.
- **Honest disclaimer** updated: the robust fit **bounds** an outlier's influence
  rather than rejecting it, so under one-sided contamination it lands much closer
  to the truth than OLS but not exactly on it — stated plainly.
- Rust `polars` dependency gains the `abs` feature (used by the Huber residual
  weighting); no new crates.

## [0.7.0] - 2026-08-05

### Added
- **Calibration harness — fit the impact coefficients from realised fills.**
  `impact_curve` consumes the two Almgren-Chriss coefficients; `calibrate_impact`
  is the other half that recovers them. Given realised fills, each tagged with the
  fraction of volume it took (`participation`) and the cost it actually paid
  (`realised_bps`), it fits `realised_bps ~ coef_bps * sqrt(participation) +
  perm_coef_bps * participation` as an ordinary-least-squares regression through
  the origin, and reports the fitted `coef_bps` and `perm_coef_bps` plus
  `rmse_bps` and `r_squared` diagnostics. Every quantity the normal equations need
  is a sum, so the fit is a shared Polars aggregation plus a 2x2 solve, computed
  with the same expressions in the Rust crate (`src/calibrate.rs`) and Python
  (`engine.py`) and held identical by a **fifth** cross-language equivalence test
  — the recovered coefficients *and* the diagnostics match bit-for-bit. New
  `CalibrationSample` schema and a checked-in `data/sample_calibration.ndjson`
  (costs are exactly `10*sqrt(p) + 20*p`, so the fit recovers 10 and 20). A
  near-singular design (a single participation level, which cannot separate the
  two terms) is refused rather than returning a blown-up coefficient.
- **`calibrate`** subcommand on both CLIs (`xexec calibrate` / `xexeclab
  calibrate`): read a realised-fill replay, print the fitted `CalibrationSummary`.
- **`synth-calibration`** CLI + `synthetic_calibration` generator: write a
  deterministic realised-fill replay from known coefficients (plus optional
  Gaussian noise), so the harness runs end to end — with zero noise the fit
  recovers the generating coefficients to floating-point precision.

### Changed
- Test suite grows to 66 (20 Rust + 46 Python): a fifth cross-language
  equivalence test plus calibration unit and round-trip tests.
- **Honest disclaimer** updated: the impact coefficients are **no longer
  external-only** — `calibrate` fits them from a desk's own realised fills. The
  remaining limitation is that the fit is only as good as the realised costs fed
  in, and it calibrates the two-coefficient Almgren-Chriss model rather than
  discovering the model.

## [0.6.0] - 2026-08-04

### Added
- **Permanent-impact term — the impact model is now the full two-term
  Almgren-Chriss cost.** `impact_curve` gains a `perm_coef_bps` argument that
  prices each slice's *permanent* impact, a lasting shift of the mid linear in
  size (`perm_bps = perm_coef_bps * participation`), alongside the existing
  *temporary* square-root term. The summary now reports `perm_coef_bps`,
  `avg_perm_impact_bps`, `total_perm_impact_bps`, and `total_cost_bps` (temporary
  + permanent round-trip cost); with `perm_coef_bps = 0` the permanent fields are
  zero and `total_cost_bps` collapses to `total_impact_bps`, so the pure
  square-root curve stays the default. Computed with the same Polars expressions
  in the Rust crate and Python, and held identical by the **fifth** field group
  of the cross-language equivalence test.
- **`--perm-coef-bps`** on both `impact` CLIs (`xexec impact` / `xexeclab impact`).
- **Permanent price drift in the fill simulator**: `pov_fill` / `twap_fill` accept
  `perm_impact_bps`, so each child order permanently shifts the working price in
  its own direction and every later child fills off the drifted price — the
  schedule pays for the mid it walks away for good. `perm_impact_bps = 0`
  preserves the prior behaviour. Exposed as `xexeclab simulate|eval
  --perm-impact-bps`.

### Changed
- Test suite grows to 55 (16 Rust + 39 Python): the equivalence test now also
  asserts the permanent and total-cost fields under a non-zero `perm_coef_bps`.

## [0.5.0] - 2026-08-03

### Added
- **Calibrated square-root market-impact cost curve** in the shared engine: a new
  canonical `ImpactSlice` schema (`ts_ns`/`product`/`participation`) and
  `impact_curve`, which prices each slice of an execution schedule under the
  concave square-root (Almgren-Chriss-style) law
  `impact_bps = coef_bps * sqrt(participation)` — where `coef_bps` is the
  calibration constant (impact in bps of taking the entire available volume) — and
  summarises the schedule as `avg_impact_bps`, `max_impact_bps`, and
  `total_impact_bps`. Computed with the same Polars expressions in the Rust crate
  (`impact::impact_curve`) and Python, and held identical by a **fourth**
  cross-language equivalence test.
- **`impact` subcommand** in both CLIs (`xexec impact --coef-bps` /
  `xexeclab impact --coef-bps`) plus a checked-in `data/sample_impact.ndjson`
  replay.
- **Selectable impact shape in the fill simulator**: `pov_fill` / `twap_fill` now
  take `impact_model` = `linear` (cost proportional to participation, the prior
  behaviour and default) or `sqrt` (the concave Almgren-Chriss law, so a child
  eating twice the volume pays ~1.41x rather than 2x). Exposed as
  `xexeclab simulate|eval --impact-model {linear,sqrt}`.

### Changed
- Test suite grows to 49 (14 Rust + 35 Python), including a fourth equivalence
  test over the impact-curve engine.

## [0.4.0] - 2026-08-02

### Added
- **L2 order-book depth microstructure** in the shared engine: a new canonical
  `BookLevel` schema (`side`/`level`/`price`/`size` per snapshot) and
  `depth_metrics`, a two-stage Polars pipeline that reduces each snapshot to its
  per-side resting depth and top-of-book spread, then averages over the window —
  reporting `avg_bid_depth`, `avg_ask_depth`, `avg_depth_imbalance` =
  `(bid_depth - ask_depth) / (bid_depth + ask_depth)` in `[-1, 1]`, and
  `avg_spread`. Computed with the same expressions in the Rust crate
  (`depth::depth_metrics`) and Python, and held identical by a **third**
  cross-language equivalence test.
- **`depth` subcommand** in both CLIs (`xexec depth` / `xexeclab depth`) plus a
  checked-in `data/sample_book.ndjson` replay.
- **Live L2 book reconstruction with backfill-on-reconnect**: `xexeclab
  ingest-book` subscribes to Coinbase's `level2_batch` channel, seeds the book
  from the `snapshot`, applies each `l2update` statefully, and writes the top-N
  levels per side; on a dropped connection it reconnects and the fresh snapshot
  re-seeds the book (a clean backfill, logged per reconnect via
  `book_ingest_reconnect`). `xexeclab synth-book` writes a deterministic depth
  replay for offline runs and CI.
- **Linear market-impact model** in the fill simulator: `pov_fill` / `twap_fill`
  accept `impact_bps`, charging a child order a bps cost proportional to the
  fraction of the bar's volume it consumes (a buy pays up, a sell receives less);
  `impact_bps=0` preserves the pure-VWAP benchmark. Exposed as
  `xexeclab simulate|eval --impact-bps`.

### Changed
- Test suite grows to 38 (10 Rust + 28 Python), including a third equivalence
  test over the depth engine.

## [0.3.0] - 2026-08-01

### Added
- **Top-of-book quote microstructure** in the shared engine: a new canonical
  `Quote` schema (`bid`/`bid_size`/`ask`/`ask_size`) and `quote_metrics`
  reporting mean spread, mid, size-weighted **microprice**, and **book
  imbalance** = `(bid_size - ask_size) / (bid_size + ask_size)` in `[-1, 1]`.
  Computed with the same Polars expressions in the Rust crate (`quote::quote_metrics`)
  and Python (`quote_metrics`), and held identical by a second cross-language
  equivalence test.
- **`book` subcommand** in both CLIs (`xexec book` / `xexeclab book`) plus a
  checked-in `data/sample_quotes.ndjson` replay.
- **Live top-of-book ingest with auto-reconnect**: `xexeclab ingest-quotes`
  subscribes to Coinbase's `ticker` channel and resumes the capture across
  dropped connections (logged per reconnect); `xexeclab synth-quotes` writes a
  deterministic quote replay for offline runs and CI.

### Changed
- Test suite grows to 26 (7 Rust + 19 Python), including a second equivalence
  test over the quote engine.

## [0.2.0] - 2026-07-31

### Added
- **Order-flow imbalance** in the shared engine: `summary` now reports
  `buy_volume`, `sell_volume`, and `imbalance` = `(buy - sell) / (buy + sell)`
  in `[-1, 1]`. Computed with the same Polars expressions in the Rust crate
  (`order_flow`) and Python (`order_flow`), and covered by the cross-language
  equivalence test.
- **Parquet sink**: `read_ticks` and `write_ticks` select NDJSON or Parquet by
  file extension, and a new `xexeclab convert` subcommand moves a replay between
  the two. NDJSON stays the language-neutral contract; Parquet is a compact
  columnar option for large captures.
- **Ingest normalization tests**: `match_to_tick` / `_iso_to_ns` are now unit
  tested offline (the pure part of the live collector).

### Changed
- Test suite grows to 17 (4 Rust + 13 Python), including a Parquet round-trip
  equivalence test.

## [0.1.0] - 2026-07-30

### Added
- Initial release: one Polars execution-analytics engine run natively from both
  Rust and Python, proven byte-identical on the same replay.
- OHLCV/VWAP bars, session VWAP, session TWAP; POV/TWAP fill simulation with
  implementation-shortfall and slippage evaluation.
- Live Coinbase WebSocket ingest, deterministic synthetic generator, JSONL
  event log, and a two-job CI (Rust + Python) enforcing the equivalence test.
