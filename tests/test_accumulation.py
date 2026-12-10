"""Test xu hướng nhiều lần quét (gom dần, nhóm hạng, giá, cảnh báo xả). Dữ liệu giả, không gọi mạng."""
from datetime import datetime, timedelta, timezone

import pytest

import holder_tracker as ht
from test_holder_tracker import FakeResp, FakeSession, wallet

T0 = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
SUPPLY = 10_000_000


def snap(holders, hours, price=None, complete=True, supply=SUPPLY, excluded=()):
    t = T0 + timedelta(hours=hours)
    s = {
        "version": ht.SNAPSHOT_VERSION, "mint": "m", "timestamp_utc": t.isoformat(),
        "complete": complete, "pages": 1, "fetched_accounts": len(holders), "holder_count": len(holders),
        "decimals": 0, "supply_raw": str(supply), "excluded_owners": list(excluded),
        "holders": {k: str(v) for k, v in holders.items()},
    }
    if price is not None:
        s["price_usd"] = price
    return (t.strftime("%Y-%m-%d_%H-%M-%S+0000"), s)


def base_holders(n=120, amount=1000):
    """n ví thường, số dư giảm dần để hạng cố định (ví 0 lớn nhất)."""
    return {wallet(i): amount + (n - i) * 10 for i in range(n)}


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    return c


def chain3(changes, prices=(1.0, 1.0, 1.0), hours=(0, 3, 6)):
    """changes: list (theo thời gian) các dict {ví: số dư} đè lên base."""
    out = []
    for h, p, ch in zip(hours, prices, changes):
        hs = base_holders()
        hs.update(ch)
        out.append(snap(hs, h, p))
    return out


# ---------- giá DexScreener ----------
def test_price_from_highest_liquidity_pair():
    mint = wallet(900)
    pairs = [
        {"pairAddress": wallet(901), "baseToken": {"address": mint}, "priceUsd": "0.001", "liquidity": {"usd": 500}},
        {"pairAddress": wallet(902), "baseToken": {"address": mint}, "priceUsd": "0.002", "liquidity": {"usd": 90000}},
        {"pairAddress": wallet(903), "baseToken": {"address": wallet(1)}, "priceUsd": "9", "liquidity": {"usd": 10**9}},
        {"pairAddress": wallet(904), "baseToken": {"address": mint}, "priceUsd": None, "liquidity": {"usd": 10**8}},
    ]
    s = FakeSession([FakeResp(200, {"pairs": pairs})])
    price = {}
    excl = ht.fetch_dexscreener_pairs(s, mint, price)
    assert price["price_usd"] == pytest.approx(0.002)
    assert price["price_pair"] == wallet(902)
    assert wallet(902) in excl  # vẫn loại pool như cũ


def test_price_empty_when_dexscreener_fails(monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    price = {}
    assert ht.fetch_dexscreener_pairs(FakeSession([FakeResp(503)] * 4), "m", price) == {}
    assert price["price_usd"] is None and price["price_pair"] is None


def test_snapshot_saved_with_price_and_without_price(tmp_path, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    c = ht.Config()
    c.helius_api_key = "TESTKEY_NOT_REAL"
    c.data_dir = tmp_path / "d"
    c.export_dir = tmp_path / "e"
    c.exclude_file = tmp_path / "x.txt"
    c.min_valid_holders = 3
    supply = FakeResp(200, {"result": {"value": {"amount": "100000000", "decimals": 6}}})
    batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(5)]
    mint = wallet(950)
    dex_ok = FakeResp(200, {"pairs": [{"pairAddress": wallet(951), "dexId": "raydium", "baseToken": {"address": mint},
                                       "priceUsd": "0.5", "liquidity": {"usd": 1000}}]})
    s = FakeSession([supply, FakeResp(200, {"result": {"token_accounts": batch}}), dex_ok,
                     FakeResp(200, {"knownAccounts": {}})])
    ht.process_token(s, c, "TST", mint, ht.CreditCounter(), datetime(2026, 1, 1, 10))
    s2 = FakeSession([supply, FakeResp(200, {"result": {"token_accounts": batch}})] + [FakeResp(503)] * 4
                     + [FakeResp(200, {"knownAccounts": {}})])
    ht.process_token(s2, c, "TST", mint, ht.CreditCounter(), datetime(2026, 1, 1, 13))
    files = ht.snapshot_files(c.data_dir / "TST")
    first, second = (ht.load_snapshot(p) for p in files)
    assert first["price_usd"] == 0.5 and first["price_pair"] == wallet(951)
    assert second["price_usd"] is None and len(second["holders"]) == 5  # ảnh chụp vẫn được lưu


# ---------- lọc ảnh chụp sát nhau ----------
def test_two_hour_filter_drops_close_and_incomplete_snapshots(cfg):
    hs = base_holders()
    entries = [snap(hs, 0), snap(hs, 1), snap(hs, 2.5), snap(hs, 3, complete=False),
               snap(hs, 4), snap(hs, 4.5), snap(hs, 5)]
    kept = ht.select_chain(entries, 2 * 3600, 10)
    hours = [(ht.snapshot_time(s) - T0).total_seconds() / 3600 for _, s in kept]
    # neo ở 5h: 4.5 và 4 sát quá (<2h), 3 chưa đủ, 2.5 giữ; 1 và 0 cách 2.5 < 2h... 0 cách 2.5h -> giữ
    assert hours == [0, 2.5, 5]


def test_filter_gap_is_separate_setting(cfg, monkeypatch):
    monkeypatch.setenv("CHAIN_MIN_GAP_HOURS", "3")
    c = ht.Config.from_env()
    assert c.chain_min_gap_hours == 3.0 and ht.SHORT_GAP_SECONDS == 600


def test_not_enough_scans_says_what_is_missing(cfg):
    hs = base_holders()
    tr = ht.analyze_trend([snap(hs, 0, 1.0), snap(hs, 1, 1.0), snap(hs, 3, 1.0)], {}, cfg)
    assert not tr["enough"] and tr["chain_len"] == 2
    assert any("cần ít nhất 3 ảnh chụp" in c for c in tr["conclusion"])
    assert not any(ht.MSG_ACCUM in c.lower() for c in tr["conclusion"])


# ---------- gom dần ----------
def test_rose_gradually_rules():
    assert ht.rose_gradually([100, 200, 300])
    assert ht.rose_gradually([100, 90, 120, 150])
    assert not ht.rose_gradually([100, 200, 300, 250])   # khoảng cuối giảm
    assert not ht.rose_gradually([100, 200])             # chưa đủ 2 khoảng
    assert not ht.rose_gradually([0, 0, 500])            # ví mới: chỉ 1 lần tăng
    assert ht.rose_gradually([0, 500, 800])              # xuất hiện rồi tăng tiếp: 2 lần tăng
    assert not ht.rose_gradually([300, 100, 200])        # tăng 1 lần và thấp hơn đầu


def test_gom_dan_wallets_and_new_wallet(cfg):
    a, b, c_, new = wallet(5), wallet(60), wallet(80), wallet(3000)
    hs = base_holders()
    changes = [{}, {a: hs[a] + 500, b: hs[b] + 300, c_: hs[c_] + 400},
               {a: hs[a] + 900, b: hs[b] + 600, c_: hs[c_] + 100, new: 5000}]
    tr = ht.analyze_trend(chain3(changes), {}, cfg)
    got = {x["wallet"] for x in tr["accumulators"]}
    assert got == {a, b}            # c_ giảm ở khoảng cuối, ví mới chỉ tăng 1 lần
    row = next(x for x in tr["accumulators"] if x["wallet"] == b)
    assert row["rank_start"] == 61 and row["rank_current"] >= 1
    # a và b cùng tăng ở cùng các lần quét -> một nhóm, kèm câu "có thể là một người"
    assert tr["groups"] and tr["groups"][0]["count"] == 2
    txt = "\n".join(ht.trend_lines({"trend": tr}, "TST"))
    assert ht.MSG_SPLIT in txt and "đã mua" not in txt.replace("không nói là đã mua", "")


# ---------- nhóm hạng ----------
def test_rank_bands_use_current_membership(cfg):
    hs = base_holders(120)
    jumper = wallet(119)  # hạng 120 lúc đầu
    s0 = dict(hs)
    s1 = dict(hs)
    s1[jumper] = 2000
    s2 = dict(hs)
    s2[jumper] = 3000  # nhảy lên top 50
    tr = ht.analyze_trend([snap(s0, 0, 1.0), snap(s1, 3, 1.0), snap(s2, 6, 1.0)], {}, cfg)
    band1 = tr["bands"][0]
    assert band1["label"] == "hạng 1–50" and band1["count"] == 50
    # nhóm 1–50 hiện tại có chứa jumper: số dư của chính các ví đó ở lần trước thấp hơn
    assert band1["series_raw"][0] < band1["series_raw"][1] < band1["series_raw"][2]
    assert band1["rising"]
    # bốn dòng (3 nhóm + trên 100) cộng lại = tổng ví thường hiện tại
    total_now = sum(int(v) for v in snap(s2, 6)[1]["holders"].values())
    assert sum(b["series_raw"][-1] for b in tr["bands"]) == total_now
    assert sum(b["count"] for b in tr["bands"]) == 120


def test_rank_bands_skip_pool_and_suspects(cfg):
    hs = base_holders(60)
    pool, whale = wallet(4000), wallet(4001)
    hs[pool] = 2_000_000
    hs[whale] = 900_000  # 9% supply -> nghi pool/CEX
    tr = ht.analyze_trend([snap(hs, 0, excluded=[pool]), snap(hs, 3), snap(hs, 6)], {}, cfg)
    assert sum(b["count"] for b in tr["bands"]) == 60


def test_row_shows_current_and_previous_rank(cfg):
    hs = base_holders(100)
    jumper = wallet(5645)
    prev = snap({**hs, jumper: 1}, 0)[1]
    cur = snap({**hs, jumper: 50_000}, 3)[1]
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    row = next(r for r in res["top_accumulating"] if r["wallet"] == jumper)
    assert row["rank_current"] == 1 and row["rank_previous"] == 101
    lines = ht._fmt_row_lines(row, "TST", "Gom thêm")
    assert any("nay #1 (lần trước #101)" in x for x in lines)


# ---------- kết luận gom ----------
def _accum_changes():
    a, b = wallet(5), wallet(60)
    hs = base_holders()
    return [{}, {a: hs[a] + 500, b: hs[b] + 300}, {a: hs[a] + 900, b: hs[b] + 600}]


def test_accum_conclusion_when_price_flat(cfg):
    tr = ht.analyze_trend(chain3(_accum_changes(), prices=(1.0, 1.05, 1.10)), {}, cfg)
    assert tr["accum_ok"]
    assert any(ht.MSG_ACCUM in c.lower() for c in tr["conclusion"])
    assert ht.MSG_REFERENCE in tr["conclusion"]


def test_accum_conclusion_blocked_when_price_rose_too_much(cfg):
    tr = ht.analyze_trend(chain3(_accum_changes(), prices=(1.0, 1.02, 1.20)), {}, cfg)
    assert not tr["accum_ok"]
    assert any("giá đã tăng +20.0%" in c for c in tr["conclusion"])
    assert ht.MSG_REFERENCE in tr["conclusion"]


def test_price_drop_30_still_qualifies_and_flagged(cfg):
    tr = ht.analyze_trend(chain3(_accum_changes(), prices=(1.0, 0.8, 0.65)), {}, cfg)
    assert tr["accum_ok"]
    line = next(c for c in tr["conclusion"] if ht.MSG_ACCUM in c.lower())
    assert "-35.0%" in line and "giá đã giảm mạnh" in line
    txt = "\n".join(ht.trend_lines({"trend": tr}, "TST"))
    assert "(giá đã giảm mạnh)" in txt


def test_missing_old_price_is_not_price_not_risen(cfg):
    tr = ht.analyze_trend(chain3(_accum_changes(), prices=(None, None, 1.0)), {}, cfg)
    assert not tr["accum_ok"]
    assert any(ht.MSG_NO_OLD_PRICE in c for c in tr["conclusion"])
    assert not any(ht.MSG_ACCUM in c.lower() for c in tr["conclusion"])


def test_no_signal_no_accum_conclusion(cfg):
    tr = ht.analyze_trend(chain3([{}, {}, {}]), {}, cfg)
    assert not tr["accum_ok"] and not tr["accumulators"]
    assert any("Chưa thấy ví hoặc nhóm" in c for c in tr["conclusion"])


def test_negative_net_suppresses_accum_conclusion(cfg):
    a, b, dumper = wallet(5), wallet(60), wallet(1)
    hs = base_holders()
    changes = [{}, {a: hs[a] + 500, b: hs[b] + 300},
               {a: hs[a] + 900, b: hs[b] + 600, dumper: 100}]  # dumper xả nhiều hơn phần tăng
    tr = ht.analyze_trend(chain3(changes, prices=(1.0, 1.0, 1.0)), {}, cfg)  # giá không tăng -> không cảnh báo
    assert tr["accumulators"] and not tr["dist_warning"]
    assert not tr["accum_ok"]
    assert any("giảm ròng" in c for c in tr["conclusion"])


# ---------- cảnh báo xả ----------
def _dump_changes():
    d = wallet(1)
    hs = base_holders()
    return [{}, {}, {d: hs[d] - 1000}]


def test_distribution_warning_at_5pct_rise_and_negative_net(cfg):
    tr = ht.analyze_trend(chain3(_dump_changes(), prices=(1.0, 1.0, 1.05)), {}, cfg)
    assert tr["dist_warning"]
    assert ht.MSG_DIST_WARN in tr["conclusion"]
    assert not any(ht.MSG_ACCUM in c.lower() for c in tr["conclusion"])
    txt = "\n".join(ht.trend_lines({"trend": tr}, "TST"))
    assert "Cả cửa sổ" in txt and "Khoảng mới nhất" in txt  # in cả số của cửa sổ để đối chiếu


def test_no_distribution_warning_below_5pct(cfg):
    tr = ht.analyze_trend(chain3(_dump_changes(), prices=(1.0, 1.0, 1.04)), {}, cfg)
    assert not tr["dist_warning"]


def test_distribution_uses_latest_interval_not_whole_window(cfg):
    """Gom nhiều ở khoảng đầu, xả ở khoảng cuối: cả cửa sổ vẫn dương nhưng vẫn phải cảnh báo."""
    a, d = wallet(5), wallet(1)
    hs = base_holders()
    changes = [{}, {a: hs[a] + 5000}, {a: hs[a] + 5000, d: hs[d] - 1000}]
    tr = ht.analyze_trend(chain3(changes, prices=(1.0, 1.0, 1.10)), {}, cfg)
    assert tr["window"]["net_pct"] > 0 and tr["last"]["net_pct"] < 0
    assert tr["dist_warning"]


def test_distribution_missing_previous_price(cfg):
    tr = ht.analyze_trend(chain3(_dump_changes(), prices=(1.0, None, 1.2)), {}, cfg)
    assert not tr["dist_warning"]
    assert any(c.startswith(ht.MSG_NO_DIST_PRICE) for c in tr["conclusion"])


def test_distribution_current_incomplete(cfg):
    hs = base_holders()
    entries = [snap(hs, 0, 1.0), snap(hs, 3, 1.0), snap(hs, 6, 2.0, complete=False)]
    tr = ht.analyze_trend(entries, {}, cfg)
    assert any(c.startswith(ht.MSG_NO_DIST_PRICE) for c in tr["conclusion"])


def test_distribution_prints_supply_change(cfg):
    out = chain3(_dump_changes(), prices=(1.0, 1.0, 1.10))
    out[-1][1]["supply_raw"] = str(SUPPLY - 5000)
    tr = ht.analyze_trend(out, {}, cfg)
    txt = "\n".join(ht.trend_lines({"trend": tr}, "TST"))
    assert "Tổng cung đổi -5,000.00 TST" in txt


def test_new_settings_from_env(monkeypatch):
    for k, v in {"CHAIN_MAX_SNAPSHOTS": "6", "ACCUM_MAX_PRICE_RISE_PCT": "10", "PRICE_DROP_STRONG_PCT": "25",
                 "DIST_PRICE_RISE_PCT": "8", "DIST_NET_PCT": "-0.5"}.items():
        monkeypatch.setenv(k, v)
    c = ht.Config.from_env()
    assert (c.chain_max_snapshots, c.accum_max_price_rise_pct, c.price_drop_strong_pct,
            c.dist_price_rise_pct, c.dist_net_pct) == (6, 10.0, 25.0, 8.0, -0.5)


def test_process_token_three_runs_produces_trend(tmp_path, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    c = ht.Config()
    c.helius_api_key = "TESTKEY_NOT_REAL"
    c.data_dir = tmp_path / "d"
    c.export_dir = tmp_path / "e"
    c.exclude_file = tmp_path / "x.txt"
    c.min_valid_holders = 3
    mint = wallet(960)
    supply = FakeResp(200, {"result": {"value": {"amount": "100000000", "decimals": 6}}})

    def run(amount0, price, t):
        batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(6)]
        batch[0]["amount"] = amount0
        dex = FakeResp(200, {"pairs": [{"pairAddress": wallet(961), "baseToken": {"address": mint},
                                        "priceUsd": str(price), "liquidity": {"usd": 5000}}]})
        s = FakeSession([supply, FakeResp(200, {"result": {"token_accounts": batch}}), dex,
                         FakeResp(200, {"knownAccounts": {}})])
        return ht.process_token(s, c, "TST", mint, ht.CreditCounter(), t)

    run(1000, 1.0, datetime(2026, 1, 1, 0))
    run(2000, 1.0, datetime(2026, 1, 1, 3))
    r = run(3000, 1.05, datetime(2026, 1, 1, 6))
    assert r["trend"]["accum_ok"]
    path = ht.export_wallets_to_file([r], c, datetime(2026, 1, 1, 6, 0, 5))
    txt = path.read_text(encoding="utf-8")
    assert "XU HƯỚNG NHIỀU LẦN QUÉT" in txt and ht.MSG_REFERENCE in txt
    assert "Giá DexScreener" in txt and "Hạng nắm giữ" in txt


def test_process_token_unchanged_balances_still_reports_trend_and_dump_warning(tmp_path, monkeypatch, capsys):
    """Lần 3 chạy lại ngay sau lần 2 (số dư y hệt), nhưng so với ảnh giữ liền trước (lần 1, cách >= 2 giờ)
    ví thường đã giảm ròng và giá tăng: báo cáo vẫn phải có khối xu hướng, giá và cảnh báo xả."""
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    c = ht.Config()
    c.helius_api_key = "TESTKEY_NOT_REAL"
    c.data_dir = tmp_path / "d"
    c.export_dir = tmp_path / "e"
    c.exclude_file = tmp_path / "x.txt"
    c.min_valid_holders = 3
    mint = wallet(960)
    supply = FakeResp(200, {"result": {"value": {"amount": "100000000", "decimals": 6}}})

    def run(amount0, price, t):
        batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(6)]
        batch[0]["amount"] = amount0
        dex = FakeResp(200, {"pairs": [{"pairAddress": wallet(961), "baseToken": {"address": mint},
                                        "priceUsd": str(price), "liquidity": {"usd": 5000}}]})
        s = FakeSession([supply, FakeResp(200, {"result": {"token_accounts": batch}}), dex,
                         FakeResp(200, {"knownAccounts": {}})])
        return ht.process_token(s, c, "TST", mint, ht.CreditCounter(), t)

    assert run(3000, 1.0, datetime(2026, 1, 1, 0)) is None          # mốc đầu vẫn trả None
    assert run(1000, 1.0, datetime(2026, 1, 1, 3)) is not None
    r = run(1000, 1.10, datetime(2026, 1, 1, 3, 0, 30))             # số dư không đổi so với lần trước
    assert r is not None
    assert r["changed_count"] == 0 and r["unknown_count"] == 0
    assert r["trend"]["dist_warning"] is True
    out = capsys.readouterr().out
    assert "Không có ví nào đổi số dư" in out
    path = ht.export_wallets_to_file([r], c, datetime(2026, 1, 1, 3, 0, 35))
    txt = path.read_text(encoding="utf-8")
    assert "XU HƯỚNG NHIỀU LẦN QUÉT" in txt and "Giá DexScreener" in txt and ht.MSG_DIST_WARN in txt
    assert ht.build_console_summary([r]) and ht.build_telegram_text([r])
