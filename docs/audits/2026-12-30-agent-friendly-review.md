# SubFree UK agent-friendly review, 30 December 2026: open items

Reviewed at `167c4ce` on `main`. Items 1, 3, 4 and 5 were implemented on
30 December 2026, and items 2 and 7 were dropped. The commit that adds this
trimmed file records why each one was removed. Only item 6 remains open.

## 6. Choose how the Sunday local refresh and Monday hosted report coexist

- **Tier:** 2.
- **Verdict:** DECIDED IN PART. On 30 December 2026 Lyden decided that the
  Monday GitHub workflow should file its report only. It no longer opens
  price pull requests (`74716d9`).
- **Still open:** Confirm one complete weekly cycle after that change is
  pushed: the Sunday local refresh applies prices and pushes to `main`, and
  the Monday workflow files its weekly issue without opening a pull request.
  Keep the Monday due list, brand feed and citation report.
- **Existing pull requests:** Pull requests #2, #3 and #4 conflicted with
  `main` when this review was written. Do not close or delete pull requests
  or branches without Lyden's approval.
