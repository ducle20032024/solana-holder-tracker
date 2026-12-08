# Built with Grok

This page explains how `solana-holder-tracker` was made. In short: **the author does not write code.** They describe what they want in plain language, and Grok-based assistants do the programming, reviewing and testing. The author decides, runs the tool, and reports what they see.

## How the work is steered

The author works only with plain-language requests, in a chat. Typical requests look like this (generic examples, not real messages and not real data):

- "I want a tool that takes a full list of a token's holders twice and shows which wallets bought more or sold some between the two runs."
- "If a scan looks broken or incomplete, don't guess. Say the result is unknown."
- "Add an option so the AI summary can be written in English or Vietnamese. Vietnamese stays the default."
- "The README says one test count but I see another when I run it. Please fix the README."
- "Before this goes public, check that no real wallets, keys or token names are anywhere in the repo."

The assistants turn requests like these into code, tests and documentation. When something is unclear, they ask a question or state an assumption, and the author answers in plain words.

## Two assistants, one writes and one reviews

Work goes through a simple loop with two assistants:

1. **Writer.** One assistant makes the change on a local copy: code, tests, docs.
2. **Reviewer.** A second assistant reads the result with fresh eyes. It checks the diff, runs the checks, and lists problems.
3. **Must-fixes block.** Anything the reviewer marks as a *must-fix* stops the change. The writer fixes it and the reviewer checks again. Smaller suggestions are noted but do not block.
4. Only after the reviewer approves does the author decide whether the change is published.

The point is that the person who wrote a change is never the only one who checked it, and the author does not need to read the code to get that safety.

## Gates every change must pass

- **Tests.** The unit test suite runs fully offline. Every HTTP call is mocked, so tests need no network and no API keys.
- **CI.** GitHub Actions runs `ruff` (syntax and undefined-name checks) and `pytest` on Python 3.10 and 3.12.
- **Privacy scans.** A test scans the whole repository for key-shaped strings and for a denylist stored as one-way hashes, so the test itself never spells out a forbidden name. A separate scan checks the git history before anything is published.
- **Synthetic data only.** Examples, fixtures, screenshots and docs use made-up wallets and balances, clearly marked as examples. No real wallets, token names, measurements or keys belong in the public repository.

## What Grok does at runtime

The tracker can optionally call the xAI API (`https://api.x.ai/v1/chat/completions`) to write a short, plain-language summary of a finished report. It sends only public aggregates (token symbol, public wallet addresses, balance changes, % of supply), never keys or local paths. The summary language is `vi` (default) or `en`, chosen with `AI_LANG` or `--ai-lang`. The tool works fully without any AI key.

The unit tests mock the xAI API. This project has not been live-tested with a real xAI key, so try it on one small token first.

## Limits

This is research tooling and **not financial advice**. A wallet accumulating or distributing says nothing about where a price will go.
