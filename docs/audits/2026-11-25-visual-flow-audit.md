# Visual, flow and detail audit, 25 November 2026

**Date:** 25 November 2026. Consolidated 26 November 2026.
**Reviewed commit:** `a216d8e`, with the pages last generated from `843ec5c`.
`a216d8e` changed only the price watcher, two ledger entries and its tests,
and the build regenerates the same pages.
**Scope:** all six category pages, the 404 page and the legacy alias, at
1440x900, 1280, 1200, 1101, 1000, 900, 821, 390x844 and 320x640.
**Supersedes:** `2026-10-28-design-critique.md`,
`2026-11-07-impeccable-route-critique.md`, `2026-11-11-visual-audit.md` and
`2026-11-15-modern-web-scan.md`, all deleted on 26 November 2026. Every
open finding from those four is a numbered task below, once. The
`2026-11-07-deep-app-audit.md` remains, and it corroborates tasks 1, 11,
29 and 30.
**Method:** read-only. The local build was served under its real
`/subfree-uk/` base path and inspected in Playwright Chromium at 1x on
desktop and 2x on phones. Light and dark themes were both measured. No
general sub-agent was available, so the design review and the detector
evidence ran in one context. The Impeccable detector ran over all seven
HTML files.

The consolidation pass read the four earlier documents, checked each
finding against the build at `a216d8e`, and kept one task per distinct
problem. A finding that had been fixed, declined or not reproduced is in
the closed table rather than in the numbered list. Findings measured on
25 November keep their measurements. Findings that only the earlier documents
carried were re-checked statically against the CSS, the script or the
check source, and say so where no fresh browser measurement was taken.

The detector could not read the linked stylesheet, because it resolved
`/subfree-uk/assets/page.css` against the repository root twice. Its colour
and custom-property rules are therefore incomplete, and every contrast
figure below comes from a direct sweep of the rendered page, not from the
detector.

Screenshots are in `docs/audits/screenshots-2026-11-25/`. The repository's
`.gitignore` excludes `*.png` and the root `screenshots/` folder, so the
images and the harness stay local and only this document is versioned. The
older `screenshots-2026-11-11/` folder stays on disk, unversioned.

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
- The 404 page now loads the site stylesheet, so it is no longer rendered
  in the browser's default serif.

## Closed, declined or not reproduced

These were findings in one of the four earlier audits. They are recorded
here so a later pass does not reopen them as new work.

| Finding | Source | Status on 26 November |
|---|---|---|
| Move the comparison labels to 12px sentence case | 28 Oct, task 9 | Folded into task 14, which raises the same labels |
| Reduce the coloured side rule to three verdicts | 28 Oct, task 8 | Declined in ADR 22. The rule is the verdict mark, not decoration |
| Make the column handle visible before hover | 28 Oct, task 10 | Fixed. `.cmp-move .grip` is a bordered 26x18 pill painted at rest. Hover changes its fill only |
| Say "no affiliate links" once | 28 Oct, minor | Fixed. `category records` fails a page that still claims there are no affiliate links |
| Stop repeating the count three times | 28 Oct, minor | Fixed for the meta line. The dek and the count line still name it, which is the pair doing work |
| The short-answer rail is clipped at 1440 | 7 Nov, finding 4 | Not reproduced. The rail ends inside the viewport and wraps, as `home-desktop-1440.png` shows |
| Give the legacy redirect the site shell | 7 Nov, finding 6 | Deliberate. It is a 487-byte redirect, and `generated alias` holds it there |
| Explain the row colours and badges | 11 Nov, task 6 | The badge text carries the meaning. Not re-raised |
| Tone down white photo tiles in dark | 11 Nov, task 13 | Fixed. The photo filter dims every tile |
| Say which column the bold figure comes from | 11 Nov, task 15 | Folded into task 14, which raises the 12px caption |
| Detector `icon-tile-stack`, 6 findings | 25 Nov, detector | False positive. No `h2` has a 28 to 48px block as its previous sibling |
| Detector `side-tab`, 6 findings | 25 Nov, detector | The 3px verdict rule. Declined in ADR 22 |
| Detector `flat-type-hierarchy`, 6 findings | 25 Nov, detector | Compares 12px and 13px labels and ignores the 50px `h1`. Declined in ADR 22 |
| Detector `aphoristic-cadence`, 3 findings | 25 Nov, detector | Factual disclosures in the row copy. Declined in ADR 22 |

Declined and not reopened: stacking the comparison at phone width (ADR 7
and 8, reopened by task 6 with new measurements), the Popover API for the
source card (ADR 24), and `light-dark()` for images (too new for a public
page, per the 15 November scan).

## Tasks

There are 30. Each has one number. The source line names the earlier
documents that raised it, and the task that absorbs the duplicates.

### 1. [P1] The comparison loses its column names while it is still being read

**Source.** 28 Oct, task 1. 7 Nov, finding 1. 25 Nov, task 1. All three
measured the same header.

**Screens.** `compare-3-desktop.png`, `compare-3-mobile.png`.

**Measured.** At 1440 the comparison panel is 979px tall and its table
904px. After scrolling 700px into the panel the header's top is -642px
and its bottom -511px. The header is not sticky. The cost row is pinned
at the top of the table, so the names leave before the first
specification row. `.cmp-t thead th` is still `position: relative` in
`build/page.css`.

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

### 2. [P1] The score is the only figure with no source card

**Source.** 28 Oct, task 2. Not raised again by the later audits.

**Measured.** The score cell prints `<b>6</b>/8` with no `a.src` anchor.
`CLAIM_WHAT` has six keys, `rec`, `price`, `nosub`, `plan`, `history` and
`ha`, and no score key. The breakdown appears only in the row's details
panel, under `Costs & sources`.

**Why it matters.** The score is the page's own judgement, and it is the
one number a reader cannot open. Its method sits in the section below the
table. A reader who wants to know why a product lost a point has to open
the panel and hold the parts in their head. On a site whose promise is that every figure can be checked, the
only unexplained figure is the one the page invented.

**Fix.** Add a score claim, with the row's breakdown sentence and the
method as its source, and let the score in the table open it. This is a
new claim key, so the key, the source and the check assertion land
together, as `AGENTS.md` requires.

**Command.** `$impeccable clarify`

### 3. [P2] The desktop short answer reads as three paragraphs, not a recommendation

**Source.** 28 Oct, task 3. Not re-measured by the later audits.

**Screens.** `home-desktop-1440.png`.

**Measured.** `aside.verdict` holds three `<p>` elements at 14px, each
with a bold label and the product name bolded mid-sentence. In the 1440
capture each is two lines of body text, with the name the same size as
the sentence around it. The phone's `.vshort` version is three one-line
spans, which is the denser shape.

**Why it matters.** The rail is the first thing a deciding reader reads,
and at 1440 the product names look like text rather than the three
answers. The phone version solves the same content in three lines.

**Fix.** Give each line the same shape. A small caps label, the product
as the first words at 16px, then one line of reason, and the avoid line
naming the three products without a sentence around them. Match the
phone's density.

**Command.** `$impeccable typeset`

### 4. [P2] Selection and verdict share one green

**Source.** 28 Oct, task 4. Not raised again.

**Measured.** `input[type=checkbox]` uses `accent-color: var(--acc)`.
In light mode `--acc` is `#0f5c4d` and `--v-best` is `#17694a`; in dark
mode they are `#62c2a8` and `#5fc896`. A ticked Reolink row therefore
shows four greens, and none of them means the same thing.

**Why it matters.** Selection is state. A verdict is a judgement. One
colour for both makes a ticked row read as four verdicts.

**Fix.** Make selection neutral, for example a tick in ink on a paper box
with the accent only as a border, and keep green for verdicts.

**Command.** `$impeccable polish`

### 5. [P2] Five rows offer "Check price" where the sorted figure belongs

**Source.** 11 Nov, task 4. 25 Nov, task 2.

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

### 6. [P2] The phone comparison is still not side by side

**Source.** 11 Nov, task 2. 25 Nov, task 3.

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
decision with new measurements, not with a new structure.

### 7. [P2] The phone list is 15,632px long and the catch starts below the fold

**Source.** 11 Nov, task 3. 28 Oct, task 12. 25 Nov, task 4.

**Screens.** `home-mobile-390.png`, `home-mobile-rows.png`.

**Measured.** The doorbell page is 15,632px at 390, 18.5 phone screens.
Cards measure 464 to 576px across the six categories, and the five
doorbell cards without a confirmed price are 478 to 543px. The first
card starts at 616px. The card order puts `Main catch` after the two
3-year figures and `Free features`, so the sentence that decides between
two similar products is below the fold in every card. Once past the
controls there is no Filters, Sort or count until the reader scrolls
back to the top.

**Why it matters.** A reader who wants to narrow the list after seeing
three cards has to scroll 10,000px or more back to the controls. On the
main device this is the most common detour, and the deciding sentence is
never on the first screen.

**Fix.** Cut the card to the photo, name, verdict, records state, price,
the two 3-year figures and a two-line catch, and move `Free features`
and the rest of the catch into `Costs & sources`. Put one clamped catch
line under the name. Add a 44px sticky bar at the top of the list with
`Filters`, `Sort` and the count, shown once the table starts and hidden
when the comparison is open.

**Command.** `$impeccable distill`

### 8. [P2] Back to top covers the catch column and a row button

**Source.** 28 Oct, task 5. 11 Nov, task 11. 25 Nov, task 6.

**Screens.** `home-desktop-totop-overlap.png`.

**Measured.** At 1440 and scrollY 2,200 the button occupies x 1,380 to
1,424 and y 784 to 828. It intersects the Hikvision row's catch text
("Discontinued by Hikvision...") and its `Costs & sources` button. At
1280 the catch column is 256px, so the button covers a larger share.
`.catch-t` still has no right gutter.

**Why it matters.** The last words of the catch column are the ones the
reader needs, and they are exactly where a fixed control lands.

**Fix.** Reserve a 56px right gutter inside the catch column above 821px,
or show the button only while the table is not underneath it. Moving the
control to the footer and showing it near the bottom is the smaller
change.

**Command.** `$impeccable layout`

### 9. [P2] The printers page spends its first screen on advice

**Source.** 7 Nov, finding 2. 25 Nov, task 7.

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

### 10. [P2] Six categories are still one small disclosure

**Source.** 11 Nov, task 1. 25 Nov, task 8.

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

### 11. [P2] The 404 recovery links are a ragged, seamless green block

**Source.** 7 Nov, finding 5. 11 Nov, task 7. 25 Nov, task 9.

**Screens.** `404-desktop-styled.png`, `404-mobile-styled.png`.

**Measured.** Six links at 1440 are 344 to 380px wide, all 44px tall, at
y positions 333, 377, 421, 465, 509 and 553. The vertical step is exactly
44px, so they share edges with no gap. At 390 four labels wrap to two
lines and two do not. The page has no theme button and no category
control. The description paragraph names all six categories in prose
immediately before six buttons that say the same thing.

**Why it matters.** The page is the one place a lost reader arrives, and
it looks less finished than the pages it links to.

**Fix.** Give every link one shared width, a 100% block, and 8px between
them. Cut the paragraph to one sentence. Reuse the normal masthead, with
the theme and category controls, so the 404 belongs to the site.

**Command.** `$impeccable layout`

### 12. [P2] A plan's source card claims a date on which the plan was not checked

**Source.** 25 Nov, task 5. Not raised by the earlier audits.

**Screens.** `source-card-plan-desktop.png`.

**Measured.** The card for "TP-Link Tapo TD21, the 3-year cost with a
plan" reads "Prices and plans checked 23 November 2026." The page's own
meta line reads "Last checked 2 November 2026." The 23rd is the row's
price-ledger read. The plan price behind the card was checked on the
category date, 2 November. The card sets its date from `d.checked ||
CHECKED` for every claim.

**Why it matters.** The source card is the page's evidence surface. On a
site whose promise is that every figure can be checked, a card that
moves the plan 21 days closer to now is the one kind of error the whole
design exists to prevent.

**Fix.** Give each claim its own date. Price claims use the row's ledger
date. Plan and fact claims use the category's `checked_iso`. When the two
differ, print both, as "Price checked 23 November. Plan checked 2
November." The card already knows which claim it opened.

**Command.** `$impeccable clarify`

### 13. [P2] The theme toggle stops following the system after one tap

**Source.** 15 Nov, scan 1. Not raised by the other audits.

**Measured.** The click handler always writes `"light"` or `"dark"` to
`localStorage` and never clears it. `<meta name="color-scheme">` stays
`light dark` in every page and is never updated, so browser chrome can
disagree with a pinned page. The restore script reads the stored value
and sets `data-theme`.

**Why it matters.** A visitor whose phone switches scheme at night stays
pinned to the opposite theme after a single tap, and the guide's rule is
that an override should exist only while it differs from the system.

**Fix.** Store the override only when it differs from the current system
preference, and remove it when the reader toggles back to what the
system is showing now. On each change, set the meta content to `light`,
`dark` or `light dark`, and keep the CSS `color-scheme` in sync. Keep the
header button. `light-dark()` is optional and can wait, and must not be
used for images.

**Command.** `$impeccable adapt`

### 14. [P3] Half the phone's visible text is 12px or 13px

**Source.** 11 Nov, task 5. 28 Oct, task 9. 11 Nov, task 15. 25 Nov,
task 10.

**Screens.** `home-mobile-390.png`, `printers-mobile-390.png`.

**Measured.** At 390, 250 of 487 visible text runs are 12px or 13px.
Seven are 11px. On desktop the table body is 14px and the notes are
12px. The comparison's 18 row labels are `600 11px` uppercase, and the
sort caption that names the bold figure is 12px. Contrast passes in both
themes, so size is the issue and not colour.

**Why it matters.** The audience includes people buying a doorbell for a
parent. Labels and notes are the parts that explain the bold figures,
and they are the smallest type on the page. Eighteen uppercase labels is
the hardest scan in the comparison.

**Fix.** Raise the uppercase labels from 12 to 13px, the secondary notes
from 12.5 and 13 to 14px, and the sort caption with them. Set the
comparison's row labels to 12px sentence case and keep uppercase for the
table's short column headers. Leave the data at 14 and 15px. The density
is deliberate and a blanket 16px would break the table's columns.

**Command.** `$impeccable typeset`

### 15. [P3] The source card is the narrowest column with the smallest date

**Source.** 28 Oct, task 6. Not re-measured by the later audits.

**Measured.** `#card` is `max-width: min(92vw, 340px)`. Its date line is
12px, against 14px body text, and its arithmetic lines wrap inside those
340px. This was true at `a216d8e`.

**Why it matters.** The card is the page's proof surface. It should not
be the smallest type on the page.

**Fix.** Raise the card's width to about 420px on a desktop, keep the
phone's edge-to-edge dock, and set `.card-date` to 13px.

**Command.** `$impeccable typeset`

### 16. [P3] Section headings are 13px uppercase with no step above the body

**Source.** 28 Oct, task 7. Not re-measured by the later audits.

**Measured.** `section.method h2` is `700 13px` uppercase with 13px
body text. "How we worked it out" and "Sources" therefore read as
labels rather than as sections. This was true at `a216d8e`.

**Why it matters.** The detector's `flat-type-hierarchy` finding was
dismissed because it ignored the 50px `h1`, not because the section step
is right.

**Fix.** Use a serif section size for `section.method h2` and keep the
eyebrow style for labels inside a section.

**Command.** `$impeccable typeset`

### 17. [P3] Filters are open by default on a desktop

**Source.** 28 Oct, task 11. Not raised again.

**Measured.** The filters markup ships `open`, and `fitFilters()` closes
the disclosure only at 520px and below. In the 1440 capture the open band
is roughly 130px tall and shows seven controls before the first row.

**Why it matters.** A reader arriving with no filter in mind pays a
screen band for controls they will not use. The active count in the
summary would still say when a filter is on.

**Fix.** Close the disclosure by default at every width and put the
active filter count in its summary.

**Command.** `$impeccable distill`

### 18. [P3] "Differences only" means the opposite of what it says

**Source.** 28 Oct, task 13. Not raised again.

**Measured.** The control reads `Differences only` followed by
`(2 identical)` when two rows match across the three columns. The script
fills that count from matching rows, not from identical models.

**Why it matters.** "Differences only (2 identical)" is read as two
identical models. It counts rows that match, so the label says the
opposite of what the control does.

**Fix.** Rename it "Hide 2 matching rows" and update the comparison's own
assertion in the same change.

**Command.** `$impeccable clarify`

### 19. [P3] On a phone the brand and tagline read as one name

**Source.** 25 Nov, task 11.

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

### 20. [P3] The phone's four short-answer rules merge into one bar

**Source.** 25 Nov, task 12.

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

### 21. [P3] Sources come before the specs in a phone's details panel

**Source.** 11 Nov, task 10. 25 Nov, task 13.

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

### 22. [P3] "NO PHOTO" tiles still look like broken images

**Source.** 11 Nov, task 12. 25 Nov, task 14.

**Screens.** `cameras-desktop-1440.png`, `home-desktop-totop-overlap.png`.

**Measured.** Two tiles on the cameras page and one on the doorbell page
are a grey box reading `NO PHOTO` in 11px uppercase, beside real product
photographs.

**Why it matters.** A missing image and a broken image look the same. The
cell is in the model column, where the reader is matching a product.

**Fix.** Use a simple outline drawing of the product type with a caption
"No official photo" in sentence case. Keep the tile's size and ground so
the column's rhythm does not change.

**Command.** `$impeccable polish`

### 23. [P3] The empty state says "between £20 and £20"

**Source.** 11 Nov, task 8. 25 Nov, task 15.

**Screens.** `empty-state-desktop.png`, `empty-state-mobile.png`.

**Measured.** With both handles at the minimum the sentence reads "No
doorbell costs between £20 and £20. The closest is Ring Wired Video
Doorbell 2K at £29.99."

**Why it matters.** It reads as a template that did not notice both ends
are the same number, in the one moment the reader is already stuck.

**Fix.** When the two ends match, say "No doorbell costs £20 or less with
these filters." Keep the current sentence when they differ.

**Command.** `$impeccable clarify`

### 24. [P3] The empty state sits in the middle of the page, away from the filters

**Source.** 28 Oct, minor observations. Not raised again.

**Measured.** `.empty` is `margin: 0 auto` with centred text. At 1440 the
message and its recovery buttons sit in the middle of the table's width,
while the price handles that emptied it are at the left.

**Why it matters.** The fix and its cause are a screen apart.

**Fix.** Left-align the empty state with the table so the recovery action
sits beside the controls that caused it.

**Command.** `$impeccable layout`

### 25. [P3] The MODEL header sits 61px left of the names it labels

**Source.** 25 Nov, task 16.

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

### 26. [P3] The short-answer box has two names

**Source.** 11 Nov, task 9. 25 Nov, task 17.

**Measured.** The home page heads it "Short answer: which to buy". The
other five category pages head it "The short answer".

**Why it matters.** Six pages written from one template should not
rename their most prominent element. A reader crossing categories sees
the page change voice for no reason.

**Fix.** Use "The short answer" on all six, or "Short answer: which to
buy" on all six. Keep the home page's question if that is the intended
voice.

**Command.** `$impeccable clarify`

### 27. [P3] A click on the source card's own padding does not close it

**Source.** 15 Nov, scan 2. Not raised by the other audits.

**Measured.** The card has a custom close test, `if (ev.target === card)
card.close()`. A click on the dialog's padding hits the dialog's inner
box, not the element, so it does not dismiss. The card also has a close
button and Escape, and it returns focus on close.

**Why it matters.** Light dismiss is inconsistent. The guide's
`closedby="any"` makes an outside click correct and removes part of the
custom logic.

**Fix.** Add `closedby="any"` in the emitter. Behind a feature test,
ship the guide's pointer-position fallback, because Safari does not
support it. Keep the close button, Escape and the focus return.

**Command.** `$impeccable adapt`

### 28. [P3] The photo lightbox keeps a custom outside-click test

**Source.** 15 Nov, scan 3. Not raised by the other audits.

**Measured.** The lightbox closes on its own background, on a tap
anywhere off the photo, and on Escape. Its bar stays, because the name is
there to be read. The listener is custom, and the dialog has no
`closedby`.

**Why it matters.** The backdrop click is the part a browser attribute
can own. The rest has to stay, because a tap on the padding around the
photo and the bar exemption are the behaviour ADR 8 fixed.

**Fix.** Add `closedby="any"` with the same Safari fallback as task 27.
Keep the click listener, or a tap on the padding around the photo stops
closing it and the `photo lightbox` check fails.

**Command.** `$impeccable adapt`

### 29. [P3] The phone first-paint check accepts a row at the fold

**Source.** 7 Nov, finding 3. Corroborated by the 7 November deep audit.

**Measured.** `phone_first_paint()` passes when
`phone["firstRowTop"] <= phone["viewport"]`. A row starting at y=843 in
an 844px viewport passes, with almost none of the card visible.

**Why it matters.** The check proves the row begins on screen, not that
a visitor can engage with a result. A later copy change could push
nearly the whole first product below the fold while the check stays
green.

**Fix.** Require a useful visible portion of the first card at a
realistic phone height, measured after a fresh load at phone width. Keep
the bound data-driven.

**Command.** `$impeccable polish`

### 30. [P3] Route review is thinner than the root review

**Source.** 7 Nov, finding 7. Corroborated by the 7 November deep audit.

**Measured.** `category page behaviour` opens each non-root route at
1280px and checks the row count, one price sort, the comparison, a
source card, assets and the console. It does not run the phone, axe,
keyboard, details, share or print suite on the other five categories.

**Why it matters.** A category-specific content shape can regress in an
interaction state that only the doorbell route exercises, while the full
suite stays green. This is a coverage gap, not an observed route
failure.

**Fix.** Parameterise the shared browser suite over representative
category traits, or add small data-driven route checks for the states
that differ. Reuse property-selected fixtures so a new row does not
become an expected value.

**Command.** `$impeccable polish`

## Status of the 11 November audit

| 11 November task | Status on 26 November |
|---|---|
| 1. Show six categories at the top | Open, task 10 |
| 2. Let a phone compare two at once | Open, task 6 |
| 3. Cut the phone list's length | Open and longer, task 7 |
| 4. Give "Check price" rows a figure | Open, task 5 |
| 5. Raise the small type | Open, task 14 |
| 6. Explain row colours and badges | Badge text carries the meaning. Closed, not a task |
| 7. Make the 404 match the site | Styled now, links and controls open, task 11 |
| 8. Fix the empty-state sentence | Open, task 23 |
| 9. One name for the short answer | Open, task 26 |
| 10. Separate Sources from specs | Open, task 21 |
| 11. Keep back to top off the content | Open, and now also at 1440, task 8 |
| 12. Replace "No photo" tiles | Open, task 22 |
| 13. Tone down white tiles in dark | Fixed. Closed |
| 14. Plain words in compare and details | Not re-measured. See Not checked |
| 15. Say which column the bold figure comes from | Folded into task 14 |

## Where the earlier findings live

| Earlier audit | Findings | Now |
|---|---|---|
| 28 October design critique | 13 numbered, 3 minor | Tasks 1 to 4, 8, 14 to 18, 24. Task 8 declined, task 10 fixed, two minor notes fixed |
| 7 November route critique | 7 | Tasks 1, 9, 11, 29, 30. Finding 4 not reproduced, finding 6 deliberate |
| 11 November visual audit | 15 | The table above |
| 15 November modern web scan | 3 | Tasks 13, 27, 28 |
| 25 November visual and flow audit | 17 | Tasks 1, 5 to 12, 14, 19 to 26 |

Every task above has one number. No earlier numbering is reused.

## Not checked

- The copy-shortlist success message. Headless Chromium blocks the
  clipboard, and the fallback path was not exercised.
- Column dragging with a pointer. The keyboard alternative and the
  rebuild code were read but not driven.
- The print stylesheet. No page was printed to paper or PDF.
- Firefox and Safari rendering. All measurements are Chromium, and the
  browser-support figures in task 13 and tasks 27 to 28 come from the
  guides, not from a test on those engines.
- A screen reader. Landmarks, names and focus order were checked in the
  DOM and in axe's previous runs, not with assistive technology.
- The live GitHub Pages origin. The local build was served under the
  same `/subfree-uk/` base path the live site uses.
- Retailer pages behind the prices and Amazon links.
- The reduced-motion state.
- Plain wording in compare and details (11 November task 14). It was
  not re-measured in this pass.

## If only three are taken

1. Task 1, because the comparison stops working as a comparison on
   scroll.
2. Task 2, because the one figure the page invented is the one the
   reader cannot open.
3. Task 12, because the source card is the page's proof and it carries
   the wrong date for a plan. Task 5 is the next one, because a missing
   figure at the bottom of a cost ranking reads as the dearest product.
