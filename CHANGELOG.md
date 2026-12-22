# Changelog

## 1.4.2

### 1.4.2 review fixes (r2)

- **Mint/freeze authority as an object.** Some RugCheck reports put an account-info object (lamports, owner, data...) in the
  top-level `mintAuthority` / `freezeAuthority`; the real address is in `token.mintAuthority` / `token.freezeAuthority`.
  The address is now read from there: null = revoked, an address = active, absent or unusable = "chưa kiểm tra được"
  (verdict unchanged). The object is never printed. Before this fix such a token was shown as active but printed the object.
- **defaultAccountState.** Reads `state` (RugCheck format, e.g. `{"state": 1}`), falling back to `accountState`, and explains
  the value (0 = uninitialized, 1 = initialized, 2 = frozen). Unknown values are no longer printed as "None".
- **Worst-case credit estimate** for the program-owner check now uses ceil(`PROGRAM_OWNER_TOP` / 100) calls per token
  (up to 10 when `PROGRAM_OWNER_TOP=1000`), only when the block and the check are enabled.
- README.vi.md and README.md: removed a stray backtick in the `CHECK_PROGRAM_OWNERS` row.
- 6 new tests. Suite: 260 passed.


More useful results per credit. Reference only, not a buy signal. Code only; no data.

- **Contract safety block** from the RugCheck report already fetched (no second call, 0 Helius credits): mint and freeze
  authority (active -> red; missing field or RugCheck failure -> "chưa kiểm tra được", conclusion unchanged); LP locked of the
  largest reliable pool (`pump_fun_amm`, `raydium_cpmm`, `raydium_clmm`), falling back to the largest reliable pool holding at
  least 10% of liquidity when the largest pool is another type, otherwise "chưa xác định được LP khóa"; under 50% locked -> yellow,
  never red. Token-2022: non-zero transfer fee -> yellow with the fee shown; permanentDelegate -> red; transferHook,
  pausableConfig and defaultAccountState shown when set. RugCheck score and risk names for reference.
- **0.3%–1% supply band** of real wallets: wallet count, total %, clusters of 3+ wallets within 1% of the cluster's largest
  balance; clusters together holding >= `BAND_YELLOW_PCT` (8%) -> yellow. A large band alone is never red.
- **Top 20 and top 50 real wallets** shown next to top 10 (display only).
- **RugCheck insider networks**: fetches the public insider graph and sums members' current balances from this scan,
  deduplicated across networks. If the graph is unavailable, only the network count is shown with a note that RugCheck data may
  be stale. RugCheck's recorded holding is never shown as the current %.
- **Program-owned accounts**: optional `getMultipleAccounts` on the `PROGRAM_OWNER_TOP` (200) largest owners (`2 credits per
  token, counted in the credit estimate). Owner accounts owned by a program other than the System Program are labelled
  "do chương trình sở hữu", removed from real wallets (group analysis too) and listed separately. Missing accounts are not
  vaults. `CHECK_PROGRAM_OWNERS=0` turns it off; on failure the scan continues and says it could not be checked.
- New flags are merged into the conclusion and the "KẾT LUẬN NHANH" line; the level can only stay or become more severe.
- New settings: `INSIGHTS_ENABLED`, `CHECK_PROGRAM_OWNERS`, `PROGRAM_OWNER_TOP`, `INSIDER_GRAPH`, `BAND_YELLOW_PCT`.
- 29 new tests (offline, synthetic addresses only). Suite: 254 passed. The shared fake HTTP session in the tests answers the
  two new calls with an error unless a test provides a response, so older queued responses are not consumed.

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
