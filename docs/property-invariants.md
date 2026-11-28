# Property invariants

The audit checks the page. This document records the properties the data and
price logic must hold, how each one is proved or searched, and which part of
the fix history each guard covers.

## What is proved and what is searched

The finite half enumerates the live dataset, 78 rows, 12 offers, 203 sources
and 6 categories. A property over those sets is proved by exhaustion. A new
row joins the proof without an expected value to edit.

The algebraic half uses Hypothesis. Each property is given 150 generated
cases, wider than the authored data: any price, any stock state, any age and
any pay rank. A failure is a counterexample, not a mood about a fixture.

## Run

```bash
python -m unittest build.tests.test_properties
```

The whole suite, including the browser fixtures, is
`python -m unittest discover -s build/tests`.

## Properties

| Id | Statement | Method | Test |
| --- | --- | --- | --- |
| P1 | The offer winner is one of the offers it considered | Search | `test_the_winner_is_always_one_of_the_offers_it_considered` |
| P2 | A fresh in-stock offer beats every stale or sold-out one | Search | `test_an_available_offer_always_beats_a_stale_or_sold_out_one` |
| P3 | The winner is the best payer only inside the £5 window, then the cheapest, then the first shop name | Search | `test_the_winner_is_the_best_payer_only_inside_the_window` |
| P4 | The winner does not depend on the order of the offer list | Search | `test_the_winner_does_not_depend_on_the_order_of_the_list` |
| P5 | Amazon may win the link but never supplies the figure | Search | `test_amazon_can_win_the_link_but_never_supplies_the_figure` |
| P6 | Staleness starts the day after the 30-day window, and a bad date is stale | Search | `test_staleness_starts_the_day_after_the_window` |
| P7 | Recording the same reading twice writes nothing the second time | Search | `test_recording_the_same_reading_twice_writes_nothing_the_second_time` |
| P8 | A later read with no stock state keeps the last known stock | Search | `test_a_later_read_without_stock_keeps_the_last_known_stock` |
| P9 | A reading never edits another row | Search | `test_a_reading_never_edits_another_row` |
| P10 | An observed price moves the authored price only while its base still matches | Search | `test_the_authored_price_moves_only_while_its_base_still_matches` |
| P11 | A page naming the recorded size satisfies the offer note | Search | `test_a_page_naming_the_size_satisfies_the_offer_note` |
| P12 | Another size, or a stray price equal to the size, never satisfies the note | Search | `test_another_size_or_a_stray_price_never_satisfies_the_size` |
| P13 | A multi-pack is a different product, and a zoom multiplier is not a pack | Search | `test_a_multi_pack_card_is_a_different_product`, `test_a_zoom_feature_is_not_a_bundle` |
| P14 | A grouped sterling price reads back to its pence | Search | `test_a_grouped_sterling_price_reads_back_to_its_pence` |
| P15 | A lineup pair is either a row or a reason, and a verified absence ends in `True` | Exhaustive over the shapes | `test_a_absent_last_model_still_needs_a_reason`, `test_a_bad_verified_flag_is_named` |
| P16 | Every row passes its category guard | Exhaustive | `test_every_row_passes_its_category_guard` |
| P17 | Scores sum to their parts and stay inside the scale | Exhaustive | `test_scores_sum_to_their_parts_and_stay_inside_the_scale` |
| P18 | The three-year sums match their authored inputs, and `keep3` is the cheaper route | Exhaustive | `test_the_three_year_sums_follow_their_authored_inputs` |
| P19 | A Check price row prints no total | Exhaustive | `test_a_check_price_row_prints_no_total` |
| P20 | The printed arithmetic ends on the figure the row sorted by | Exhaustive | `test_a_printable_row_ends_its_maths_on_the_figure_it_sorted_by` |
| P21 | An Amazon figure is never shown | Exhaustive | `test_an_amazon_figure_is_never_shown` |
| P22 | Every authored price sits inside its slider ends | Exhaustive | `test_every_authored_price_sits_inside_its_slider` |
| P23 | Every claim key is in the source register and in the row's own list | Exhaustive | `test_every_claim_key_has_a_page_and_a_membership_in_the_row` |
| P24 | Every source is an https page | Exhaustive | `test_every_source_is_an_https_page` |
| P25 | Row ids are unique and owned by one category | Exhaustive | `test_row_ids_are_unique_and_owned_by_one_category` |
| P26 | An offer row authors no second price, no duplicate shop and a configuration for every offer | Exhaustive | `test_an_offer_row_never_authors_a_second_price` |
| P27 | A cost that buys kit names the page it bought | Exhaustive | `test_a_cost_that_buys_kit_names_the_page_it_bought` |
| P28 | The source card answers the question its title asks | Exhaustive | `test_the_source_card_answers_the_question_its_title_asks` |
| P29 | Footnote numbers are contiguous and follow first use | Exhaustive | `test_footnote_numbers_are_contiguous_and_in_first_use_order` |
| P30 | A Check price CSV row prints no figure | Exhaustive | `test_a_check_price_csv_row_prints_no_figure` |
| P31 | Every CSV is LF only, rectangular and one line per row | Exhaustive | `test_every_csv_is_lf_only_and_rectangular` |
| P32 | One read is singular and more than one is plural | Direct | `test_one_read_is_singular_and_more_are_plural` |
| P33 | An external link opens a new tab, keeps a paid rel and is left alone when it already names a target | Direct | `test_an_external_link_opens_a_new_tab`, `test_a_paid_rel_is_kept_and_noopener_is_added`, `test_an_internal_link_or_a_named_target_is_left_alone`, `test_the_link_transform_is_idempotent` |
| P34 | A check date appears once in a note, whatever the note's original wording | Search | `test_a_note_keeps_one_check_date_however_often_it_is_stamped`, `test_a_note_without_a_date_gains_one`, `test_a_note_with_a_date_moves_it` |

## The counterexample

P12 failed on the first run. The old matcher read the size as a bare number
anywhere in the page text:

```
note:  Titanium Black, size 1
page:  Galaxy Ring, Titanium Black, size 2, £1
```

That returned true, because the £1 matched `\b1\b`. A page listing size 2
could have written the size 2 price onto the size 1 offer. Hypothesis shrank
the case to `size=1, listed=2, price=1`.

The matcher now requires the phrase `size 1`, not the number alone. P11 and
P12 hold on both sides of the boundary.

P34 found a second counterexample. `note_with_date` writes a year without
padding, but the date pattern required four digits, so `1 January 999` was
stamped a second time. The pattern now accepts one to four digits, which is
the range the formatter can print.

## Finite proofs

The exhaustive tests are proofs over the current dataset, not samples.

- Every row is checked against its category guard, score scale, arithmetic,
  claim sources, slider ends and unique id.
- Every offer is checked for a positive price, a unique shop, a configuration
  and a source in the row and the register.
- Every category's CSV is parsed back. The row count, the column count and
  the line terminator are asserted, and a Check price row must print no
  figure in the price, no-plan and keep columns.
- The source card is checked against the row's own words, claim by claim. The
  recording claim prints `history`, not `storage`, which was the 15 November
  card fix.

## Assumptions the properties rely on

- `offer_winner` is called with at least one offer, which every caller does.
- `_derive` runs once per category. It adds card costs to `extra`, so a
  second run would add them twice.
- `apply_to_rows` starts from fresh authored rows. It sets `price_check` for
  an out-of-stock read and does not clear it on a later in-stock read, because
  each build imports the authored dicts once.
- `card_price` reads the first sterling figure on a card, so the card's own
  text order is part of the adapter contract.

## Fix history coverage

The history has 64 `fix` commits. One further commit whose body matches
`^fix` is a feature and is not counted. Scope is the commit's own label, so a
few tooling fixes sit under `prices`.

| Area | Fixes | Guard |
| --- | --- | --- |
| Prices, sources and facts | 27 | `python build/check.py` data checks and the sourcing rules. A property cannot decide whether a price is true. |
| Layout, colour and interaction | 24 | The full audit, at every breakpoint. Its checks are property-shaped: every route, every width, every row. |
| Audit and tooling | 7 | The audit run itself. These commits change the measuring tool, not the page. |
| Price logic and data model | 6 | This suite and the adapter fixtures. Examples: the zoom figure read as a bundle, the skipped out-of-stock offer, the stale unread offer, the CRLF CSV, the lineup pair shape and the singular report. |

The layout fixes are not repeated as unit properties. They are geometry and
colour claims about a rendered page, and the browser audit already measures
them on every route and breakpoint. A unit test would assert the same pixels
through a second, slower path.

## What a property cannot decide

- Whether a cited price is still true. That is a report from the shop page,
  not an invariant.
- Whether a layout reads well. Contrast and overflow are measured, taste is
  not.
- Whether a new product belongs in a lineup. The feed is a nudge and a person
  decides.
