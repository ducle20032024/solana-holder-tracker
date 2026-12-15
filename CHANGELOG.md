# Changelog

## 1.4.1

Fixes found after a real run (a large token's scan was thrown away, and one report contradicted itself). Code only; no data.

- **Duplicate token accounts.** A token account is now counted once even if Helius returns it on more than one page.
  Snapshots record `unique_accounts`, `duplicate_accounts`, `duplicate_conflicts` (same address, different balance;
  the first one is kept) and `pagination` (`page` or `cursor`). The console prints how many duplicates were dropped.
- **Pagination.** The first call is unchanged (`page=1`). If Helius returns a `cursor`, the next calls follow the cursor
  (keyset paging, which does not shift or repeat on unsorted data); otherwise `page=2,3,...` as before. A full page with no
  new account, or a repeated cursor, stops the scan and marks it incomplete instead of looping until `MAX_PAGES`.
- **Holders add up to more than the supply.** The scan is no longer discarded. After removing duplicates, if the total is still
  above the supply the snapshot is saved with `complete: false`, `incomplete_reason`, `oversupply_pct`, a clear Vietnamese
  warning is printed and a small `diagnostic_oversupply_<time>.json` (public addresses and totals only) is written next to it.
  Incomplete snapshots are never ranked as accumulating/distributing and are left out of the multi-scan trend.
- **Conclusion line.** The green "independent wallets are accumulating" line is now yellow ("no red flag seen, but ordinary
  holders' balance is falling net") when the ordinary-holder net change is negative (same rule as the trend paragraph).
- **Tiny percentages.** A positive value below 0.005% shows as `<0.01%` (for example "almost sold out - <0.01% of the old
  balance left") instead of `0.00%`.
- **Holders add up to less than the supply (cross-review fix).** Misaligned pages can skip accounts while the last page still
  looks short. Every scan now stores `coverage` = holders' total ÷ supply; below `COVERAGE_MIN` (default 0.995) the snapshot is
  saved as incomplete with `incomplete_reason` `undersupply` and `undersupply_pct`, plus a diagnostic file (not for plain
  `MAX_PAGES` cuts). Over-supply now has a small tolerance, `OVERSUPPLY_TOL_PCT` (default 0.1).
- **Previous scan for comparison.** When the current scan is complete, the newest *complete* snapshot is used as "previous";
  the newest valid one only if there is no complete snapshot.
- **Paging modes and stops.** `HELIUS_PAGINATION=auto|page|cursor` (default `auto`). In `cursor` mode the first call has no
  `page`; if Helius returns no cursor the scan switches to page numbers and records it. In page mode one all-duplicate page is
  allowed; two in a row stop the scan. Snapshots record `pagination`, `pagination_stop`, `pagination_switched_to_page`;
  the console prints the mode, and early stops no longer blame `MAX_PAGES`.
- Duplicates with a different owner also count as conflicts; accounts without an address are counted
  (`accounts_without_address`) and warned about; only the newest `KEEP_DIAGNOSTICS` (default 10) diagnostic files are kept per token.
- `VERDICT_NET_TOL` (default 0): how far ordinary holders must fall before the green "accumulating" line turns yellow.
- 40 new tests (offline, fake addresses only). Suite: 225 passed. Old test fixtures do not model 100% of the supply, so the
  test configuration turns the coverage check off by default; the new tests turn it on.

## 1.4.0

Who really holds the coin: real-holder view, same-owner groups, group track record, dev/bundle split and a red/yellow/green line.
