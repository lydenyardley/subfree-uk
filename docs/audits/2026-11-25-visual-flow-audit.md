# Visual, flow and detail audit, 25 November 2026

**Date:** 25 November 2026
**Reviewed commit:** `843ec5c` `chore(prices): apply the 23 November price
watch readings`, 23 November 2026, plus the uncommitted price-watch changes
in the tree at the time (the ledger, the watcher and its tests). The pages
were served from a local build of that tree.
**Scope:** all six category pages, the 404 page and the legacy alias, at
1440x900, 1280, 1200, 1101, 1000, 900, 821, 390x844 and 320x640.
**Method:** read-only. The local build was served under its real
`/subfree-uk/` base path and inspected in Playwright Chromium at 1x on
desktop and 2x on phones. Light and dark themes were both measured. No
general sub-agent was available, so the design review and the detector
evidence ran in one context. The Impeccable detector ran over all seven
HTML files.

The detector could not read the linked stylesheet, because it resolved
`/subfree-uk/assets/page.css` against the repository root twice. Its colour
and custom-property rules are therefore incomplete, and every contrast
figure below comes from a direct sweep of the rendered page, not from the
detector.

Screenshots are in `docs/audits/screenshots-2026-11-25/`. The repository's
`.gitignore` excludes `*.png` and the root `screenshots/` folder, so the
images and the harness stay local and only this document is versioned.

## Severity key

- **P1:** blocks a reading of the page's main evidence.
- **P2:** costs a shopper time or confidence on a common path.
- **P3:** polish. Cheap to fix, no lost task.

## What holds up

- No horizontal overflow at any measured width, from 320 to 1440. The
  document width equals the viewport on all six category pages, the 404
  and the alias.
- No WCAG AA contrast failure in either theme. The rendered text of all
  six category pages was measured against its painted background.
- Every control that is not a text link is at least 24x24 CSS pixels. The
  compare boxes are 44x44, the filter labels 24px tall, and every 404
  link 44px tall.
- One `h1` per page, no image without an `alt` attribute.
- These flows work end to end: a short-answer jump link (scrolls to the
  row, flashes it, focuses its compare box), sort by price (ascending:
  29.99, 39.99, 42.69, 45.99), the Records-free filter (16 of 28 shown,
  no non-conforming row visible), the nearest-match recovery, the tray
  and its three-model cap, compare open and close with focus returned to
  the tray button, the theme toggle and its persistence across a reload,
  the category menu and its navigation, the source card on desktop and
  phone, and the photo lightbox.

## Recommendations

Each heading carries `[carried over, task N]` when the 11 November audit
already raised the same problem, or `[new]` when this pass measured it
for the first time. Eleven are carried over and six are new.

### 1. [P1] [new] The comparison loses its column names while it is still being read

**Screens.** `compare-3-desktop.png`, `compare-3-mobile.png`.

**Measured.** At 1440 the comparison panel is 979px tall and its table
904px. After scrolling 700px into the panel the header's top is -642px
and its bottom -511px, with `position: static`. The cost row is pinned at
the top of the table, so the names leave before the first specification
row.

**Why it matters.** A reader at `Plans` or `Storage` sees three values
and no model names. The page's whole job is comparing those three
columns, and the column order can be changed by the reader, which makes
memory the only way to tell Tapo from Reolink from EZVIZ. The phone
version loses the names at the same point, and the cue above the table
does not repeat them.

**Fix.** Make the comparison its own scroll area with a header that
stays. Cap `.cmp-scroll` at about `70vh` on desktop and `60vh` on a
phone, give it `overflow-y: auto`, and make its `thead th` sticky with
`top: 0`. The page keeps its horizontal swipe and the column rules stay
attached to their cells.

**Command.** `$impeccable adapt`

### 2. [P2] [carried over, task 4] Five rows offer "Check price" where the sorted figure belongs

**Screens.** `home-desktop-1440.png`, `home-mobile-390.png`.

**Measured.** Five of the 28 doorbells carry no confirmed price. Each
shows `Check price` in the price cell and in both 3-year cells. Under the
default order they are the last five visible rows. On a phone three
cards repeat the phrase three times, so one card shows it in the price,
the no-plan total and the with-plan total.

**Why it matters.** The bold figure is the order. A row with no figure
sits at the bottom of a cost-ranked list and reads as the most
expensive, when it means the opposite. Three identical labels in one
card also read as a rendering fault rather than a data state.

**Fix.** Keep the last known price and its date, as "£59.99 on 2 Nov",
or move the five rows under one "Price not confirmed" heading below the
ranked list. On a phone replace the three labels with one note in the
card, for example "Price not confirmed. Last checked 2 November."

**Command.** `$impeccable clarify`

### 3. [P2] [carried over, task 2] The phone comparison is still not side by side

**Screens.** `compare-3-mobile.png`, `compare-3-mobile-scrolled.png`.

**Measured.** At 390 the label column is 96px and the three model columns
are 156px, 212px and 140px. The scroller is 605px wide inside a 356px
box, so one model and about 104px of the next are visible. The panel is
1,662px tall. The cue correctly reads "Swipe to see Reolink Video
Doorbell PoE".

**Why it matters.** The feature is named "Side by side". A shopper swipes
between models and must remember each value, which is the cost the
comparison exists to remove. The panel is also two phone screens tall.

**Fix.** Below 430px drop the label column to 64px and the model columns
to about 120px, so two products fit at once and the third stays a swipe
away. Move the three long prose rows (`Best for`, `Main catch`,
`Storage`) into a stacked block under the short values, where a full
width sentence beats a 120px column.

**Command.** `$impeccable adapt`

**Note.** ADR 7 and ADR 8 declined stacking this table. This reopens the
decision with new measurements, not with a new structure. The table now
carries three columns and 18 rows, and the measured panel is two screens
tall.

### 4. [P2] [carried over, task 3] The phone list is 15,632px long with no way back to Filters or Sort

**Screens.** `home-mobile-390.png`, `home-mobile-rows.png`.

**Measured.** The doorbell page is 15,632px at 390, 18.5 phone screens.
Cards measure 464 to 576px across the six categories, and the five
doorbell cards without a confirmed price are 478 to 543px. The first
card starts at 616px. Once past the controls
there is no Filters, Sort or count until the reader scrolls back to the
top. The back-to-top button appears but does not filter or sort.

**Why it matters.** A reader who wants to narrow the list after seeing
three cards has to scroll 10,000px or more back to the controls. On the
page's main device this is the most common detour.

**Fix.** Cut the card to the photo, name, verdict, records state, price,
the two 3-year figures and a two-line catch, and move `Free features`
and the rest of the catch into `Costs & sources`. Add a 44px sticky bar
at the top of the list with `Filters`, `Sort` and the count, shown once
the table starts and hidden when the comparison is open.

**Command.** `$impeccable distill`

### 5. [P2] [new] A plan's source card claims a date on which the plan was not checked

**Screens.** `source-card-plan-desktop.png`.

**Measured.** The card for "TP-Link Tapo TD21, the 3-year cost with a
plan" reads "Prices and plans checked 23 November 2026." The page's own
meta line reads "Last checked 2 November 2026." The 23rd is the row's
price-ledger read. The plan price behind the card was checked on the
category date, 2 November.

**Why it matters.** The source card is the page's evidence surface. On a
site whose promise is that every figure can be checked, a card that
moves the plan 21 days closer to now is the one kind of error the whole
design exists to prevent.

**Fix.** Give each claim its own date. Price claims use the row's ledger
date. Plan and fact claims use the category's `checked_iso`. When the two
differ, print both, as "Price checked 23 November. Plan checked 2
November." The card already knows which claim it opened.

**Command.** `$impeccable clarify`

### 6. [P2] [carried over, task 11] Back to top covers the catch column and a row button

**Screens.** `home-desktop-totop-overlap.png`.

**Measured.** At 1440 and scrollY 2,200 the button occupies x 1,380 to
1,424 and y 784 to 828. It intersects the Hikvision row's catch text
("Discontinued by Hikvision...") and its `Costs & sources` button.

**Why it matters.** The last words of the catch column are the ones the
reader needs, and they are exactly where a fixed control lands. On a
1280 screen the catch column is 256px, so the button covers a larger
share.

**Fix.** Reserve a 56px right gutter inside the catch column above 821px,
or show the button only while the table is not underneath it. Moving the
control to the footer and showing it near the bottom is the smaller
change.

**Command.** `$impeccable layout`

### 7. [P2] [new] The printers page spends its first screen on advice

**Screens.** `printers-mobile-390.png`, `printers-mobile-320.png`.

**Measured.** The first printer row starts at 725px at 390 and 828px at
320. Its first card is 576px tall. At 390 that leaves 119px of the first
product, which is its header and photo. The other five categories start
their first row between 613 and 646px.

**Why it matters.** A printer shopper arrives with a model in mind. The
five-piece rail is specific and useful, but it is the only page where a
phone's first screen contains no product at all.

**Fix.** Keep the top two picks and the avoid line above the table, and
move the remaining three into a "More picks" disclosure directly under
them. Target a first row at or above 650px, the band the other pages
already hold.

**Command.** `$impeccable distill`

### 8. [P2] [carried over, task 1] Six categories are still one small disclosure

**Screens.** `category-menu-desktop.png`, `category-menu-mobile.png`.

**Measured.** The only route between the six pages is the `CATEGORIES`
summary at the top right. At 390 it takes a second masthead row. The home
page's `h1`, dek and short answer all speak about doorbells, and nothing
on the first screen names the other five comparisons.

**Why it matters.** A reader who lands on doorbells from search has no
visible sign that cameras, rings, printers, pet trackers or baby
monitors exist. The disclosure works, but it asks the reader to look for
navigation before they know there is any.

**Fix.** Show the six categories as a visible row under the wordmark,
scrolling horizontally at 390 with the current one marked. Keep the
disclosure for overflow at 320 if the row cannot fit, or drop it once
the row exists.

**Command.** `$impeccable layout`

**Note.** The disclosure has not changed since 11 November.

### 9. [P2] [carried over, task 7] The 404 recovery links are a ragged, seamless green block

**Screens.** `404-desktop-styled.png`, `404-mobile-styled.png`.

**Measured.** Six links at 1440 are 344 to 380px wide, all 44px tall, at
y positions 333, 377, 421, 465, 509 and 553. The vertical step is exactly
44px, so they share edges with no gap. At 390 four labels wrap to two
lines and two do not. The page has no theme button and no category
control.

**Why it matters.** The page is the one place a lost reader arrives, and
it looks less finished than the pages it links to. The paragraph above
the links also names all six categories in prose immediately before six
buttons that say the same thing.

**Fix.** Give every link one shared width, a 100% block, and 8px between
them. Cut the paragraph to one sentence. Reuse the normal masthead, with
the theme and category controls, so the 404 belongs to the site.

**Command.** `$impeccable layout`

### 10. [P3] [carried over, task 5] Half the phone's visible text is 12px or 13px

**Screens.** `home-mobile-390.png`, `printers-mobile-390.png`.

**Measured.** At 390, 250 of 487 visible text runs are 12px or 13px.
Seven are 11px. On desktop the table body is 14px and the notes are
12px. Contrast passes in both themes, so size is the issue and not
colour.

**Why it matters.** The audience includes people buying a doorbell for a
parent. Labels and notes are the parts that explain the bold figures,
and they are the smallest type on the page.

**Fix.** Raise the uppercase labels from 12 to 13px and the secondary
notes from 12.5 and 13 to 14px. Leave the data at 14 and 15px. The
density is deliberate and a blanket 16px would break the table's
columns.

**Command.** `$impeccable typeset`

### 11. [P3] [new] On a phone the brand and tagline read as one name

**Measured.** `.mast-short` is `display: inline` at 390 and starts at
x=97 on the wordmark's baseline. It shares the 12px size, 600 weight and
grey colour, so the first line reads "SUBFREE UK NO SUBSCRIPTIONS" as a
single brand string. The masthead is 107px tall.

**Why it matters.** The wordmark stops being a name. The desktop version
keeps the remit on its own line, where it reads as a description rather
than part of the logo.

**Fix.** Put the short tagline on its own line, or drop it at 390. If it
stays inline, set it in sentence case and a lighter weight so it cannot
be mistaken for the name.

**Command.** `$impeccable typeset`

**Note.** The 11 November audit noticed that the strapline changed
between viewports. The inline setting and the shared type are new
measurements.

### 12. [P3] [new] The phone's four short-answer rules merge into one bar

**Screens.** `pet-mobile-390.png`, `baby-mobile-390.png`.

**Measured.** At 520px and below `.vshort span` has `margin: 0`, and each
line carries a 3px left border in its verdict colour. Adjacent lines
share an edge, so the green, blue, green and red segments paint as one
continuous four-colour rule.

**Why it matters.** The colour is meant to mark each situation's
verdict. As one bar it reads as decoration, and the red segment at the
bottom can look like a gradient rather than a warning.

**Fix.** Leave 2 to 3px between the lines, or draw the rule against the
text's line box rather than the full line height, so each verdict has its
own mark.

**Command.** `$impeccable polish`

### 13. [P3] [carried over, task 10] Sources come before the specs in a phone's details panel

**Screens.** `details-open-mobile.png`.

**Measured.** In the open panel the sources block starts at y=593 and
the specification list at y=645. The panel is 1,142px tall. The sources
are the first thing under the photo.

**Why it matters.** A shopper opens `Costs & sources` to read what the
product does. The panel leads with a list of links and pushes the first
specification below the fold.

**Fix.** Move `Sources` below the score breakdown at 820px and narrower,
where the panel is one column. The desktop placement under the photo
already works and can stay.

**Command.** `$impeccable layout`

### 14. [P3] [carried over, task 12] "NO PHOTO" tiles still look like broken images

**Screens.** `cameras-desktop-1440.png`, `home-desktop-totop-overlap.png`.

**Measured.** Two tiles on the cameras page and one on the doorbell page
are a grey box reading `NO PHOTO` in 11px uppercase, beside real product
photographs.

**Why it matters.** A missing image and a broken image look the same. The
cell is in the model column, where the reader is matching a product.

**Fix.** Use a simple outline drawing of the product type with a caption
" No official photo" in sentence case. Keep the tile's size and ground so
the column's rhythm does not change.

**Command.** `$impeccable polish`

### 15. [P3] [carried over, task 8] The empty state says "between £20 and £20"

**Screens.** `empty-state-desktop.png`, `empty-state-mobile.png`.

**Measured.** With both handles at the minimum the sentence reads "No
doorbell costs between £20 and £20. The closest is Ring Wired Video
Doorbell 2K at £29.99."

**Why it matters.** It reads as a template that did not notice both ends
are the same number, in the one moment the reader is already stuck.

**Fix.** When the two ends match, say "No doorbell costs £20 or less with
these filters." Keep the current sentence when they differ.

**Command.** `$impeccable clarify`

### 16. [P3] [new] The MODEL header sits 61px left of the names it labels

**Measured.** At 1440 the header cell starts at x=63 and its label at
x=79, the photo starts at 79, and the product name starts at x=140. The
header aligns with the photo, not with the name.

**Why it matters.** The column's label points at a picture. The names
form a second left edge 61px to its right, so the header reads as
belonging to a column that is not quite the one beneath it.

**Fix.** Indent the `MODEL` label by the photo's 45px plus its gap, or
give the photo its own narrow track so the header and the names share
one edge.

**Command.** `$impeccable layout`

### 17. [P3] [carried over, task 9] The short-answer box has two names

**Measured.** The home page heads it "Short answer: which to buy". The
other five category pages head it "The short answer".

**Why it matters.** Six pages written from one template should not
rename their most prominent element. A reader crossing categories sees
the page change voice for no reason.

**Fix.** Use "The short answer" on all six, or "Short answer: which to
buy" on all six. Keep the home page's question if that is the intended
voice.

**Command.** `$impeccable clarify`

## Status of the 11 November audit

| Task | Status on 25 November |
|---|---|
| 1. Show six categories at the top | Still open, R8 |
| 2. Let a phone compare two at once | Still open, R3 |
| 3. Cut the phone list's length | Still open and longer, R4 |
| 4. Give "Check price" rows a figure | Still open, R2 |
| 5. Raise the small type | Still open, R10 |
| 6. Explain row colours and badges | Unchanged. The badge text carries the meaning, so not re-raised |
| 7. Make the 404 match the site | Styled now, links and controls still open, R9 |
| 8. Fix the empty-state sentence | Still open, R15 |
| 9. One name for the short answer | Still open, R17 |
| 10. Separate Sources from specs | Still open, R13 |
| 11. Keep back to top off the content | Still open, and now also at 1440, R6 |
| 12. Replace "No photo" tiles | Still open, R14 |
| 13. Tone down white tiles in dark | Fixed. The photo filter dims every tile |
| 14. Plain words in compare and details | Not re-measured in this pass |
| 15. Say which column the bold figure comes from | The 12px caption remains, folded into R10 |

## Deterministic detector

The detector returned 21 findings across the six category pages and none
on the 404.

| Finding | Count | Verdict |
|---|---|---|
| `icon-tile-stack` | 6 | False positive. No `h2` on any page has a 28 to 48px block as its previous sibling. Checked on all six pages |
| `side-tab` | 6 | The 3px verdict rule on the compare cell. Declined in ADR 22 |
| `flat-type-hierarchy` | 6 | Compares 12px and 13px labels and ignores the 50px `h1`. Declined in ADR 22 |
| `aphoristic-cadence` | 3 | Factual disclosures in the row copy. Declined in ADR 22 |

The stylesheet warning above means the detector's colour rules did not
run. The direct sweep found no contrast failure, so the gap did not hide
one.

## Not checked

- The copy-shortlist success message. Headless Chromium blocks the
  clipboard, and the fallback path was not exercised.
- Column dragging with a pointer. The keyboard alternative and the
  rebuild code were read but not driven.
- The print stylesheet. No page was printed to paper or PDF.
- Firefox and Safari rendering. All measurements are Chromium.
- A screen reader. Landmarks, names and focus order were checked in the
  DOM and in axe's previous runs, not with assistive technology.
- The live GitHub Pages origin. The local build was served under the
  same `/subfree-uk/` base path the live site uses.
- Retailer pages behind the prices and Amazon links.
- The reduced-motion state.

## If only three are taken

1. R1, because the comparison stops working as a comparison on scroll.
2. R2, because a missing figure at the bottom of a cost ranking reads as
   the dearest product.
3. R5, because the source card is the page's proof and it carries the
   wrong date.
