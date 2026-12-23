[English](README.md) | [Tiếng Việt](README.vi.md)

# solana-holder-tracker

Take a full snapshot of a Solana token's holders and show which wallets accumulated or distributed between two complete runs.

[![tests](https://github.com/ducle20032024/solana-holder-tracker/actions/workflows/tests.yml/badge.svg)](https://github.com/ducle20032024/solana-holder-tracker/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
[![license: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

![Example report built from synthetic data, with an English reading guide](docs/sample-output.en.png)

*Example data: synthetic wallets (the demo wallets start with `Fake`; the pool line shows the public Raydium authority address) and balances, rendered by the real report formatter (`python tools/make_demo.py`). The report itself is in Vietnamese; the English glossary under the terminal is hand-written documentation added outside the program's output. It is not program output and not Grok output. The plain Vietnamese render is [`docs/sample-output.png`](docs/sample-output.png) and an animated version is [`docs/sample-output.gif`](docs/sample-output.gif). Not real holders, not a buy/sell signal.*

> Research data only. **Not financial advice.** A wallet accumulating or distributing does not tell you where the price will go.

## Built with Grok

The author does not code. This tool was specified in plain language and built, reviewed and tested by Grok-based assistants, with tests, CI and privacy scans as gates (see [docs/BUILT_WITH_GROK.md](docs/BUILT_WITH_GROK.md)). At runtime, an optional Grok summary can be switched on with `XAI_API_KEY`, in Vietnamese (default) or English (`AI_LANG=en` or `--ai-lang en`).

## Why / What it does

Raw holder lists are huge and noisy. Pools and vaults look like whales, and a truncated scan can make any wallet look "new". This tool is conservative about what it claims.

- **Full holder snapshots.** For each token in `tokens.json` it downloads every holder through [Helius](https://www.helius.dev/) (`getTokenAccounts`, paginated), saves a snapshot, and compares it with the last valid snapshot.
- **Accumulation and distribution.** It ranks the wallets that added or reduced the most (in tokens and in % of total supply), with a Solscan link for each. The first run only stores a baseline; comparisons start from the second complete run.
- **It refuses to guess on bad data.** Rankings, "new wallet", "sold out" and "almost sold out" (`GẦN NHƯ BÁN SẠCH`) labels are produced only when **both** snapshots are complete. A snapshot that looks broken (too few holders, a sudden drop) is never saved. Incomplete results are labelled as unknown / low confidence.
- **Whole-picture summary.** Besides the top N lists, the report totals every wallet that changed (wallets up/down, new and sold-out wallets, net % of supply), shows the time gap between the two scans, and shows the net movement of the excluded pool/vault wallets. A short version is also printed in the console.
- **Holder rank on every row.** Each accumulate / distribute row shows the wallet's rank among ordinary holders now and in the previous scan (a wallet can jump, e.g. from #5645 to #46). Ordinary holders = excluded pool/vault wallets and suspected pool/CEX wallets removed.
- **Trend over several scans, with price.** Each new snapshot also stores the DexScreener price (`priceUsd` of the pair with the largest `liquidity.usd` among pairs where this token is the `baseToken` (a pair where it is the quote token is ignored, because its `priceUsd` is the other token's price), plus that pair address; empty if DexScreener fails, the holder snapshot is still saved). The report adds a multi-scan block built from complete snapshots at least `CHAIN_MIN_GAP_HOURS` apart (closer ones are skipped): rank-band totals (wallets ranked 1–50, 51–70, 71–100 and above 100 **now**, with the balances of those same wallets in earlier scans), wallets whose balance rose gradually (up in at least 2 intervals, including the latest, and above the chain start; a brand-new wallet counts as one rise only), groups of wallets that rose in the same scans (may still be one person with several wallets), and the price change over the whole window with its time span. If no wallet balance changed since the previous scan, the report is still written (trend block, price line and conclusions) as long as a previous scan exists; only the very first scan, which has nothing to compare, produces no comparison report; since v1.4.3 (round 8) the first scan prints to the screen and saves separately to `wallet_exports/FIRST_SCAN_<time>.txt` the "who really holds the coin" block, the GMGN accumulate/sell labels, the potential of accumulating groups, the 3 summary lines and the contract-safety block.
- **Conservative conclusions.** "có ví hoặc nhóm đang tăng số dư, giá chưa tăng nhiều" (a wallet or group is increasing its balance and the price has not risen much) is printed only with at least 3 such snapshots, a gradual riser or rising rank band, price change ≤ `ACCUM_MAX_PRICE_RISE_PCT`, and no net decrease of ordinary wallets. A fall of `PRICE_DROP_STRONG_PCT` or more is flagged as a strong drop. Old snapshots have no price and DexScreener cannot return past prices, so until two priced snapshots exist the report says the price change is unknown. Separately, if the price rose at least `DIST_PRICE_RISE_PCT` since the previous kept scan while ordinary wallets' net balance fell below `DIST_NET_PCT`, it warns "Giá đang tăng nhưng số dư các ví thường đang giảm, có thể đang bị xả." (possible distribution, not proof of selling). A balance rise may be a transfer, not a buy: transactions are not read. Reference only, not a buy signal.
- **Per-token pool and vault filters.** Pools and vaults are detected dynamically (DexScreener pairs, RugCheck known accounts, program-derived addresses, plus your optional `exclude_wallets.txt`). Wallets that merely look like pools (program-derived addresses, or holding more than `SUSPECT_PCT` of supply) are listed in a separate section and are never ranked as accumulators or distributors. There is no hard-coded exchange wallet list.
- **Who really holds the coin (v1.4.0).** Drops pool, bonding-curve and exchange/service wallets and recomputes the share the top real holders control; clusters same-owner wallets (shared SOL funder, same-second entry, creator link); shows whether each group is accumulating or dumping and a light track record; reports **dev% and bundle% separately**, and ends with **one red / yellow / "no red flag seen" line** and its main reason. See the section below.
- **Optional summary and alerts.** After a comparison you can ask **Grok (xAI)** or Gemini to write a short plain-language summary, and optionally send the report to Telegram. Each run also prints a Helius credit estimate before and after.

## Who really holds the coin (v1.4.0)

Every report now has a block that answers "are the wallets that accumulate really different people?", plus a one-line **KẾT LUẬN NHANH** (quick verdict) under each token header. The report text itself is Vietnamese. The first scan of a token also prints the verdict to the console (without accumulate/dump, since there is nothing to compare yet).

1. **Real holders.** Removes pool/infrastructure wallets (DexScreener, RugCheck, `exclude_wallets.txt`), PDA addresses (pools, bonding curves), exchange/service wallets from **your own label files**, and wallets GMGN marks as pools, then recomputes the top-10 share. The report shows how many wallets were excluded. *Assumption:* a GMGN holder with `addr_type == 2` or an `exchange` name is treated as a pool; that is our reading of GMGN data, not documented behaviour.
2. **Same-owner groups** among the `GROUP_TOP_K` largest real holders (plus the creator and dev wallets even outside the top): shared first SOL funder or one wallet funding another (funders named by GMGN, listed in your labels, or funding more than `FUNDER_MAX_WALLETS`=8 top wallets are ignored); at least `BUNDLE_MIN_WALLETS` wallets that started holding within `BUNDLE_WINDOW_SECONDS`, only within the first `BUNDLE_FIRST_SECONDS`. Groups joined through two or more different links are labelled "nhóm gộp gián tiếp" (indirect, lower confidence). Accumulate/dump only compares scans that are **complete**; a wallet missing from a truncated scan is never treated as zero, and with no complete pair the status is "chưa rõ" (unknown).
3. **Dev% and bundle% are separate.** Dev = creator, wallets the creator funded, wallets in dev-tracer's `dev_wallets.json`. Bundle = single wallets tagged bundler/sniper by GMGN or in a same-second cluster, counted only if they entered within `BUNDLE_FIRST_SECONDS` (30) **and** still hold at least `BUNDLE_MIN_HOLD_PCT` (0.2%) of supply. One wallet's tag never colours its whole funder cluster.
4. **Light track record.** Up to `TRACK_MAX_LOOKUPS` GMGN wallet lookups per token (30-day PnL, win rate, holding time; cached `TRACK_CACHE_HOURS`), plus wallets seen in other coins you scanned and dev-tracer's dev list. Missing data is reported as "chưa đủ dữ liệu" (not enough data), never guessed.
5. **Verdict**, red / yellow / "Chưa thấy cờ đỏ" (no red flag seen; this is NOT "safe" or a buy signal). Red from dev+bundle >= 20% needs at least 2 complete scans or a dev% over its own threshold; if the evidence is GMGN tags alone with fewer scans the verdict is capped at yellow and says "dựa trên nhãn GMGN" (based on GMGN tags). The funder-group red rule checks every group. Every verdict line ends with "(tham khảo, không phải tín hiệu mua)" (reference only, not a buy signal). Thresholds: `VERDICT_RED_DEV_PCT=10`, `VERDICT_YELLOW_DEV_PCT=5`, `VERDICT_RED_DEVBUNDLE_PCT=20`, `VERDICT_YELLOW_DEVBUNDLE_PCT=10` (red already at 10% when that group is dumping and 2 scans exist), `VERDICT_RED_GROUP_PCT=15`, `VERDICT_YELLOW_GROUP_PCT=8`, `VERDICT_RED_TOP10_PCT=50`, `VERDICT_YELLOW_TOP10_PCT=30` (see `.env.example` and the Vietnamese README for the full rules).

**Does the verdict line leave the machine?** It is in the report file, console and Telegram (if you enabled Telegram). It is only sent to Grok when you have turned Grok on (`XAI_API_KEY` / `AI_PROVIDER=grok`), as part of the AI summary payload; it contains percentages and reasons, never wallet addresses.

**Data and credits.** GMGN public data is the main source (**0 Helius credits**; needs `curl_cffi`, included in `requirements.txt` and **not yet tested on Python 3.14**; if it cannot be installed the group block says "chưa đủ dữ liệu"). A circuit breaker stops GMGN calls for a coin after HTTP 403/429, 2 consecutive errors, or `GMGN_MAX_SECONDS` (60) seconds. Helius is only a fallback for missing funders: at most `FUNDER_HELIUS_MAX` (default 10) wallets per token at 2 credits each; successes are cached forever and failures for `FUNDER_FAIL_TTL_HOURS` (24), and a Helius error pauses lookups for that period. Set `FUNDER_HELIUS_MAX=0` for zero extra credits. Caches live under `holder_data/` (git-ignored): `<SYMBOL>/groups_cache.json`, `_cache/funders.json`, `_cache/gmgn_wallets.json`. Exchange/service labels are never hard-coded; put your own JSON files in `labels/` (git-ignored), `LABEL_FILES`, or point `DEV_TRACER_DIR` at a dev-tracer folder (read-only).

**Limits.** Groups are a heuristic: one person can use many funders, and strangers can share an intermediary. GMGN's "bundler" tag is broad. Reference only, not a buy signal.

## Quick start

You need **Python 3.10 or newer** and a Helius API key ([dashboard.helius.dev](https://dashboard.helius.dev)). A key is required; this tool does not fall back to the public Solana RPC.

**Linux / macOS:**

```bash
git clone https://github.com/ducle20032024/solana-holder-tracker.git
cd solana-holder-tracker
python3 -m venv venv && source venv/bin/activate && pip install -r requirements.txt
cp .env.example .env && cp tokens.example.json tokens.json
```

Open `.env` and set `HELIUS_API_KEY=` **before you run the tool**. Also edit `tokens.json` to `{"SYMBOL": "<token mint address>"}`. `tokens.example.json` holds a placeholder mint, not a token you should track. Never commit `.env` or `tokens.json` (both are git-ignored).

Then:

```bash
python holder_tracker.py --once
```

**Windows** (PowerShell):

```powershell
git clone https://github.com/ducle20032024/solana-holder-tracker.git
cd solana-holder-tracker
py -3 -m venv venv; .\venv\Scripts\Activate.ps1; pip install -r requirements.txt
copy .env.example .env; copy tokens.example.json tokens.json
```

Open `.env` and set `HELIUS_API_KEY=` **before you run the tool**. Also edit `tokens.json` as above. Then:

```powershell
python holder_tracker.py --once
```

To run on a schedule: `python holder_tracker.py --loop 3600` (minimum interval is 60 seconds). Results go to `holder_data/` (snapshots) and `wallet_exports/` (the report). `python holder_tracker.py --version` prints the program version; the same version also appears in the report header.

Optional: set `XAI_API_KEY=` in `.env` for a Grok summary (`python holder_tracker.py --once --ai-lang en` for an English summary; the default is Vietnamese), or see the variables below for Gemini and Telegram.

## Contract safety and real-holder distribution (v1.4.2)

A new block in the report, right below "Who really holds the coin". The first scan also prints it to the screen. Reference only, not a buy signal. Turn the whole block off with `INSIGHTS_ENABLED=0`.

1. **Contract safety**, read from the RugCheck report the program already fetches to exclude pools (no second call, 0 Helius credits):
   - **Mint authority** and **freeze authority**: if either is still active the conclusion is **red**. If RugCheck does not return the field, or RugCheck failed, the report says "chưa kiểm tra được" (could not check) and the conclusion is not changed.
   - **LP locked/burned**: if the market with the largest liquidity is `pump_fun_amm`, `raydium_cpmm` or `raydium_clmm`, that market is used. Otherwise the largest market of those three types is used, but only if it holds at least 10% of total liquidity. Otherwise the report says the locked LP could not be determined. If the checked pool is under 50% locked, the result is **yellow** (never red because of LP). No 80% threshold, and no lock ratio summed over all pools, because some pool types (for example Meteora DLMM) are reported by RugCheck as 0% locked.
   - **Token-2022**: a non-zero **transfer fee** makes the result **yellow** and the fee is shown. A **permanentDelegate** makes it **red**. `transferHook`, `pausableConfig` and `defaultAccountState` are shown when set.
   - RugCheck `score_normalised` and risk names are shown for reference only.
2. **0.3%–1% supply band** (real wallets only): number of wallets, total % held, and clusters of 3 or more wallets with nearly equal balances (sorted descending; a new cluster starts when a balance is more than 1% below the largest balance of the cluster). If the clusters together hold at least `BAND_YELLOW_PCT` (default 8%), the result is **yellow**. A large band alone is never treated as bad.
3. **Top 20 and top 50 real wallets** next to top 10, display only.
4. **RugCheck insider networks**: the public graph `/v1/tokens/{mint}/insiders/graph` (0 Helius credits) is fetched and the members' **current** balances are summed from this scan (a wallet in several networks counts once). If the graph cannot be fetched, only the network count is shown, with a note that RugCheck's insider data may be stale. Reference only; not added to dev/bundle.
5. **Program-owned accounts** (on by default): `getMultipleAccounts` for the `PROGRAM_OWNER_TOP` (default 200) largest owners, 100 per call, about **2 Helius credits per token**. An owner account that exists and belongs to a program other than the System Program is labelled "do chương trình sở hữu" (program-owned), separated from real wallets but still listed. A missing account is not treated as a vault. Turn off with `CHECK_PROGRAM_OWNERS=0`. If the call fails, the scan continues and says it could not be checked.

New red/yellow flags are merged into the conclusion: it can stay the same or become more severe, never less.

| Variable | Default | Meaning |
|---|---|---|
| `INSIGHTS_ENABLED` | `1` | `0` = turn off the whole v1.4.2 block. |
| `CHECK_PROGRAM_OWNERS` | `1` | `0` = skip the program-owned account check (saves about 2 credits per token). |
| `PROGRAM_OWNER_TOP` | `200` | Largest owners checked (max 1000). |
| `INSIDER_GRAPH` | `1` | `0` = do not fetch the RugCheck insider graph. |
| `BAND_YELLOW_PCT` | `8` | Near-equal clusters in the 0.3%–1% band holding at least this % of supply -> yellow. |

## Accumulation, distribution and potential of accumulating groups (v1.4.3)

- **From the first scan**, the program reads the buy/sell/transfer fields GMGN already returns in the holder list (no extra Helius credits) and labels each real wallet and same-owner group: *nhận chuyển vào, không tự mua* (received by transfer, did not buy; never called accumulation), *đã bán bớt* (sold at least 10%; GMGN's sell_amount_percentage is a fraction 0..1), *đã mua rồi chuyển bớt đi* (bought, sold little, transferred out at least 30% of what was bought; the share is printed; transferring out is not the same as selling, since tokens may go to another wallet of the same owner), *mua thêm* (bought more), *đã mua và chưa bán* (bought and not sold), *chưa rõ* (unknown).
- Saved GMGN lists hold 50 rows even when the URL asks for limit=100, so uncovered wallets are reported as *ngoài danh sách GMGN (N ví đầu)* with the actual N.
- With at least 2 complete scans, the balance comparison stays the main basis and the GMGN label is shown next to it as a cross-check. GMGN labels do not change the red/yellow/green level.
- **Potential of accumulating groups**: one line per accumulating group or standalone wallet, using GMGN 30-day history, time held on this coin and % sold on this coin. Accumulating groups are looked up first; TRACK_MAX_LOOKUPS stays 12. A group whose checked wallets have no profitable wallet and a negative total realized profit now gets its own status *lịch sử lỗ* (losing history) instead of *lịch sử lẫn lộn*. This status is not used by any verdict rule, so the red/yellow/green level stays as in 1.4.2.
- **The conclusion states both layers**: large groups/wallets that are accumulating, and ordinary-wallet balances (whole window and latest interval, with dates).
- The excluded-wallet split is now the same in the group block and the v1.4.2 block (PDA checked before the exclusion list).
- The block ends with **3 summary lines**: who is holding, accumulating or distributing, and whether the accumulating groups have potential. Reference only, not a buy signal.

## How it works

```mermaid
flowchart LR
  A[tokens.json] --> B[Fetch all holders via Helius]
  B --> C[Save snapshot only if it looks complete]
  C --> D[Compare with last valid snapshot]
  D --> E[Rank accumulators and distributors]
  E --> F[Optional Grok or Gemini summary]
  E --> G[Optional Telegram]
```

Useful settings in `.env` (only `HELIUS_API_KEY` is required):

| Variable | Default | Meaning |
|---|---|---|
| `HELIUS_API_KEY` | (required) | Your Helius key. Never commit it. |
| `AI_PROVIDER` | empty (auto-select) | Only `grok`, `gemini` or `none`. Leave it empty to auto-select: `grok` if `XAI_API_KEY` is set, else `gemini` if legacy `USE_GEMINI=1`, else `none`. Do not set it to `auto` — that is not a valid value and the tool will turn AI off. |
| `AI_LANG` | `vi` | Language of the AI summary: `vi` (default) or `en`. The CLI flag `--ai-lang vi` or `--ai-lang en` overrides it. Only the instructions and the requested reply language change; the data sent is the same. |
| `XAI_API_KEY` / `XAI_MODEL` | model `grok-4.7` | xAI key and model for Grok summaries ([console.x.ai](https://console.x.ai)). |
| `GEMINI_API_KEY` / `GEMINI_MODEL` | — | Only if `AI_PROVIDER=gemini` (`pip install -r requirements-gemini.txt`). You must set the model name yourself. |
| `TELEGRAM_BOT_TOKEN` / `TELEGRAM_CHAT_ID` | empty = off | Optional Telegram delivery. |
| `MAX_PAGES` | `20` | Pages per token (1 page = 1000 token accounts = 10 Helius credits). |
| `KEEP_SNAPSHOTS` | `48` | Snapshots kept per token. |
| `TOP_N` | `10` | Wallets listed in each accumulate / distribute table. |
| `SUSPECT_PCT` | `5` | Wallets holding more than this % of supply are labelled "suspected pool/CEX". |
| `EXCLUDE_SUSPECTS` | `0` | `1` = hide those suspected wallets completely (by default they are listed in a separate section, not ranked). |
| `HELIUS_PAGINATION` | `auto` | `auto`: page 1, then follow Helius' `cursor` if it returns one. `cursor`: cursor only (falls back to page numbers if no cursor). `page`: page numbers only. The mode used is printed and saved in the snapshot. |
| `COVERAGE_MIN` | `0.995` | Holders' total ÷ supply below this marks the snapshot **incomplete** (`undersupply`): misaligned pages can skip accounts. |
| `OVERSUPPLY_TOL_PCT` | `0.1` | Holders' total above supply by more than this % marks the snapshot **incomplete** (`oversupply`). It is saved, never discarded. |
| `VERDICT_NET_TOL` | `0` | The green "independent wallets accumulating" line turns yellow when ordinary holders fall by more than this % of supply. |
| `KEEP_DIAGNOSTICS` | `10` | Diagnostic files kept per token (`diagnostic_<kind>_<time>.json`, public addresses only). |
| `CHAIN_MIN_GAP_HOURS` | `2` | Multi-scan trend: skip a snapshot taken less than this many hours from the previously kept one. Separate from the short-gap warning (10 minutes). |
| `CHAIN_MAX_SNAPSHOTS` | `4` | Most snapshots in the trend chain (minimum 3 = 2 intervals). |
| `ACCUM_MAX_PRICE_RISE_PCT` | `15` | "Price has not risen much" = price change over the trend window ≤ this %. A fall also qualifies. |
| `PRICE_DROP_STRONG_PCT` | `30` | A fall of this % or more is labelled "giá đã giảm mạnh". |
| `DIST_PRICE_RISE_PCT` | `5` | Distribution warning: price rose at least this % since the previous kept scan... |
| `DIST_NET_PCT` | `0` | ...and ordinary wallets' net change is below this % of supply. |

A single-run lock file stops two processes from overwriting each other.

## How Grok is used

This project was designed and built with Grok-powered AI coding agents. The author is not a programmer: they wrote the specifications, ran the tool, and reported problems; the agents wrote, reviewed, and tested the code.

At runtime it can also **call the Grok API (xAI)** to write an optional short summary of a finished report, when `AI_PROVIDER=grok` or when `XAI_API_KEY` is set and `AI_PROVIDER` is empty. The call is `POST https://api.x.ai/v1/chat/completions` (OpenAI-compatible). The default model is `grok-4.7` (override with `XAI_MODEL`). The tracker itself works without any AI key. Gemini is a separate optional provider.

What is sent to the AI provider: public on-chain aggregates only (token symbol, public wallet addresses, balance changes, % of supply). No API keys, no file paths, no local personal data. The prompt tells the model to describe the data, note its limits, and give **no price prediction and no investment advice**. Only `https://api.x.ai` is allowed for Grok (host check, redirects refused, timeouts and retry). Keys are redacted from log lines. If the AI call fails, the summary is skipped and the tracker keeps working.

The unit tests mock this API. This repository has not been live-tested with a real xAI key, so try it on one small token first.

## Safety and privacy

- **Research only, not financial advice.** People split funds across many wallets, so a "new accumulator" may not be a new person. Snapshots are point-in-time: buying and selling between two runs is invisible. Pool and exchange detection is a heuristic and can miss or mislabel wallets.
- Keys stay in `.env` (already git-ignored). `.env.example` has placeholders only. A unit test scans the repo for key-shaped strings.
- If you turn AI on, public wallet addresses and % of supply in the report are sent to that provider (xAI or Google). Do not enable it if you do not want that.
- Only public blockchain data and public APIs (Helius, DexScreener, RugCheck, GMGN since v1.4.0, and optionally xAI, Google, or Telegram) are contacted.
- If a token has more than `MAX_PAGES × 1000` token accounts, the snapshot is truncated and the tool **refuses to rank**. Helius pages are not sorted by balance, so a wallet with many token accounts can be under-counted when the cap is hit. Token-2022 tokens with special extensions may also behave differently.
- The tool does not sign or send transactions and never asks for a private key or seed phrase.

## Tests and CI

```bash
pip install -r requirements-dev.txt
pytest -q
```

Every HTTP call is mocked: tests run offline and do not need a key. On this tree the suite reports **260 passed**.

CI is [`.github/workflows/tests.yml`](.github/workflows/tests.yml): `ruff check .` and `pytest -q` on Python **3.10** and **3.12**.

To regenerate the sample image: `pip install -r requirements-demo.txt && python tools/make_demo.py`.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## Roadmap

There is no separate public roadmap file. Sensible next steps, with no promise of dates:

- Optional Windows runner in CI (CI today is Ubuntu only).
- Flag wallets that accumulate or distribute across several snapshots, not only the last two, and add summary totals in the report.

## License

[MIT](LICENSE). Copyright (c) 2026 ducle20032024. Use at your own risk. Memecoins are extremely risky and you can lose everything.

v1.4.3: the GMGN holder list used for labels is saved to `holder_data/<token>/gmgn_holders_latest.json` (label fields only, git-ignored).
