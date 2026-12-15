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
- 22 new tests (offline, fake addresses only). Suite: 207 passed.

## 1.4.0

Who really holds the coin: real-holder view, same-owner groups, group track record, dev/bundle split and a red/yellow/green line.
