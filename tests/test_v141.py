"""Test v1.4.1: bỏ account trùng giữa các trang, tổng vượt cung vẫn lưu (CHƯA ĐỦ), phân trang cursor,
kết luận không nói "đang gom" khi số dư ví thường giảm ròng, hiển thị "<0.01%".
Chỉ dùng địa chỉ GIẢ, thư mục tạm, không gọi mạng, không đụng holder_data thật."""
import json
from datetime import datetime

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import _g
from test_holder_tracker import FakeResp, FakeSession, accounts, rpc_ok, wallet


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    c = ht.Config()
    c.helius_api_key = "TESTKEY_NOT_REAL_123"
    c.data_dir = tmp_path / "holder_data"
    c.export_dir = tmp_path / "wallet_exports"
    c.exclude_file = tmp_path / "exclude_wallets.txt"
    c.tokens_file = tmp_path / "tokens.json"
    c.min_valid_holders = 3
    return c


def rpc_cur(batch, cursor=None):
    res = {"token_accounts": batch}
    if cursor is not None:
        res["cursor"] = cursor
    return FakeResp(200, {"result": res})


SUPPLY_RESP = {"result": {"value": {"amount": "100000000", "decimals": 6}}}


def full_run(cfg, batch, t, supply=SUPPLY_RESP):
    s = FakeSession([FakeResp(200, supply), rpc_ok(batch),
                     FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
    return ht.process_token(s, cfg, "TST", "m", ht.CreditCounter(), t)


# ---------- a. trùng account giữa các trang ----------
def test_build_snapshot_counts_each_token_account_once():
    o = wallet(1)
    accs = [
        {"address": "taA", "owner": o, "amount": 10},
        {"address": "taA", "owner": o, "amount": 10},   # trả trùng ở trang khác
        {"address": "taB", "owner": o, "amount": 5},
        {"address": "taC", "owner": wallet(2), "amount": 7},
        {"address": "taC", "owner": wallet(2), "amount": 9},  # trùng nhưng số dư khác -> giữ bản đầu, đếm xung đột
    ]
    snap = ht.build_snapshot("m", accs, True, 10_000, 6, {}, 2)
    assert int(snap["holders"][o]) == 15 and int(snap["holders"][wallet(2)]) == 7
    assert snap["fetched_accounts"] == 5 and snap["unique_accounts"] == 3
    assert snap["duplicate_accounts"] == 2 and snap["duplicate_conflicts"] == 1


def test_same_owner_many_accounts_still_summed_without_duplicates():
    o = wallet(3)
    accs = [{"address": f"t{i}", "owner": o, "amount": 4} for i in range(5)]
    snap = ht.build_snapshot("m", accs, True, 10_000, 6, {}, 1)
    assert int(snap["holders"][o]) == 20 and snap["duplicate_accounts"] == 0


def test_pagination_overlap_does_not_inflate_total(cfg):
    """Trang 2 lặp lại 3 account của trang 1: tổng không được vượt cung nếu bỏ trùng."""
    cfg.page_limit = 4
    p1 = accounts(4, 0, 1000)
    p2 = p1[:3] + accounts(1, 10, 1000)  # 3 trùng + 1 mới
    p3 = accounts(1, 20, 1000)           # trang ngắn -> đủ
    s = FakeSession([rpc_ok(p1), rpc_ok(p2), rpc_ok(p3)])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint")
    assert complete and pages == 3
    snap = ht.build_snapshot("m", accs, complete, 6000, 6, {}, pages)
    assert snap["duplicate_accounts"] == 3 and snap["holder_count"] == 6
    assert sum(int(v) for v in snap["holders"].values()) == 6000
    assert ht.mark_oversupply(snap) is None and snap["complete"] is True


# ---------- phân trang cursor ----------
def test_cursor_used_when_api_returns_cursor(cfg):
    cfg.page_limit = 3
    stats = {}
    s = FakeSession([rpc_cur(accounts(3, 0), "c1"), rpc_cur(accounts(3, 3), "c2"), rpc_cur(accounts(2, 6))])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert complete and pages == 3 and len(accs) == 8
    p = [k["json"]["params"] for _, _, k in s.calls]
    assert p[0] == {"mint": "mint", "page": 1, "limit": 3}
    assert p[1] == {"mint": "mint", "limit": 3, "cursor": "c1"} and "page" not in p[1]
    assert p[2] == {"mint": "mint", "limit": 3, "cursor": "c2"}
    assert stats["mode"] == "cursor" and stats["stop"] == "short_page" and stats["requested"] == "auto"


def test_page_mode_kept_when_no_cursor(cfg):
    cfg.page_limit = 3
    stats = {}
    s = FakeSession([rpc_ok(accounts(3, 0)), rpc_ok(accounts(3, 3)), rpc_ok(accounts(1, 6))])
    ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert [k["json"]["params"]["page"] for _, _, k in s.calls] == [1, 2, 3]
    assert stats["mode"] == "page"


def test_full_page_with_nothing_new_stops_incomplete(cfg):
    """API bỏ qua cursor và trả lại đúng trang cũ: không lặp tới MAX_PAGES, dừng và đánh dấu CHƯA ĐỦ."""
    cfg.page_limit = 3
    cfg.max_pages = 40
    stats = {}
    same = accounts(3, 0)
    s = FakeSession([rpc_cur(same, "c1"), rpc_cur(same, "c2"), rpc_cur(accounts(3, 9), "c3")])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert not complete and pages == 2 and stats["stop"] == "no_new" and len(s.calls) == 2


def test_repeated_cursor_stops_incomplete(cfg):
    cfg.page_limit = 3
    stats = {}
    s = FakeSession([rpc_cur(accounts(3, 0), "c1"), rpc_cur(accounts(3, 3), "c1"), rpc_cur(accounts(3, 6), "c1")])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert not complete and stats["stop"] == "cursor_repeat" and pages == 2


# ---------- b. tổng vượt cung: vẫn lưu, đánh dấu CHƯA ĐỦ ----------
def test_mark_oversupply_downgrades_snapshot(cfg):
    snap = ht.build_snapshot("m", [{"address": f"t{i}", "owner": wallet(i), "amount": 30} for i in range(5)],
                             True, 100, 6, {}, 1)
    over = ht.mark_oversupply(snap)
    assert abs(over - 50.0) < 1e-9
    assert snap["complete"] is False and snap["incomplete_reason"] == "oversupply" and snap["oversupply_pct"] == 50.0
    assert ht.check_new_snapshot(snap, None, cfg)[0] is True   # không còn bị bỏ
    assert ht.snapshot_is_valid(snap)


def test_oversupply_run_is_saved_incomplete_with_warning_and_diagnostic(cfg, capsys):
    batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 30_000_000} for i in range(5)]  # 150% cung
    assert full_run(cfg, batch, datetime(2026, 1, 1, 10, 0, 0)) is None  # mốc đầu
    out = capsys.readouterr().out
    assert "LỚN HƠN tổng cung" in out and "CHƯA ĐỦ" in out and "file chẩn đoán" in out
    d = cfg.data_dir / "TST"
    snaps = ht.snapshot_files(d)
    assert len(snaps) == 1
    saved = json.loads(snaps[0].read_text(encoding="utf-8"))
    assert saved["complete"] is False and saved["incomplete_reason"] == "oversupply"
    assert saved["oversupply_pct"] == 50.0
    diag = list(d.glob("diagnostic_oversupply_*.json"))
    assert len(diag) == 1 and diag[0] not in snaps
    dd = json.loads(diag[0].read_text(encoding="utf-8"))
    assert dd["oversupply_pct"] == 50.0 and len(dd["top_owners"]) == 5
    assert set(dd) <= {"mint", "timestamp_local", "reason", "oversupply_pct", "supply_raw", "total_raw", "pages",
                       "fetched_accounts", "unique_accounts", "duplicate_accounts", "duplicate_conflicts",
                       "holder_count", "pagination", "top_owners", "coverage", "undersupply_pct",
                       "accounts_without_address"}


def test_next_run_after_oversupply_snapshot_is_treated_as_incomplete_pair(cfg):
    bad = [{"address": f"t{i}", "owner": wallet(i), "amount": 30_000_000} for i in range(5)]
    full_run(cfg, bad, datetime(2026, 1, 1, 10, 0, 0))
    good = [{"address": f"t{i}", "owner": wallet(i), "amount": 1_000_000 * (i + 1)} for i in range(5)]
    r = full_run(cfg, good, datetime(2026, 1, 1, 14, 0, 0))
    assert r["cur_complete"] is True and r["prev_complete"] is False
    assert r["top_accumulating"] == [] and r["top_distributing"] == [] and r["summary"] is None
    assert r["unknown_count"] >= 1
    assert r["trend"]["chain_len"] == 0 or r["trend"]["enough"] is False   # snapshot lỗi không vào chuỗi xu hướng


def test_oversupply_due_only_to_duplicates_is_saved_complete(cfg):
    ok = [{"address": f"t{i}", "owner": wallet(i), "amount": 10_000_000} for i in range(5)]  # 50% cung
    batch = ok + ok[:3] + ok[:3]  # trùng làm tổng thành 100%+ nếu không bỏ trùng
    batch += [{"address": "tx", "owner": wallet(9), "amount": 49_000_000}]
    assert full_run(cfg, batch, datetime(2026, 1, 1, 10, 0, 0)) is None
    saved = json.loads(ht.snapshot_files(cfg.data_dir / "TST")[0].read_text(encoding="utf-8"))
    assert saved["complete"] is True and saved["duplicate_accounts"] == 6 and "incomplete_reason" not in saved


def test_complete_snapshot_with_oversupply_still_rejected_if_not_marked(cfg):
    snap = ht.build_snapshot("m", [{"address": f"t{i}", "owner": wallet(i), "amount": 30} for i in range(5)],
                             True, 100, 6, {}, 1)
    assert ht.check_new_snapshot(snap, None, cfg)[0] is False


# ---------- c. kết luận ----------
def test_verdict_green_gom_downgraded_when_ordinary_net_negative(cfg):
    v = hg.verdict(_g(), cfg, False, -7.7113)
    assert v["level"] == "vang" and "🟢" not in v["line"]
    assert v["line"].startswith("🟡 Vàng: Không thấy cờ đỏ, nhưng số dư ví thường đang giảm ròng (-7.71% supply)")
    assert "đang gom" not in v["line"]
    assert v["line_ref"].endswith("(tham khảo, không phải tín hiệu mua)")
    assert v["yellow"] and not v["red"]


def test_verdict_unchanged_when_net_not_negative_or_unknown(cfg):
    for n in (None, 0.0, 1.5):
        v = hg.verdict(_g(), cfg, False, n)
        assert v["level"] == "xanh" and "ví độc lập đang gom" in v["line"].lower()


def test_verdict_net_negative_never_hides_red_or_changes_non_gom_green(cfg):
    assert hg.verdict(_g(top10_real_pct=55.0), cfg, False, -5.0)["level"] == "do"
    v = hg.verdict(_g(independent_move={"status": "yen"}), cfg, False, -5.0)
    assert v["level"] == "xanh"  # không nói "đang gom" nên không cần hạ


def test_ordinary_net_pct_matches_trend_rule():
    tr = {"window": {"net_pct": 2.0}, "last": {"net_pct": -0.4}}
    assert ht.ordinary_net_pct({}, tr) == -0.4
    assert ht.ordinary_net_pct({"summary": {"net_pct": -3.0}}, {"window": None, "last": None}) == -3.0
    assert ht.ordinary_net_pct({}, {}) is None


def test_run_groups_passes_net_pct_to_verdict(cfg, monkeypatch):
    monkeypatch.setattr(hg, "analyze_groups", lambda *a, **k: _g())
    s = FakeSession([])
    g = ht.run_groups(s, cfg, "TST", "m", [("n", {})], set(), set(), None, False, None, net_pct=-2.0)
    assert g["verdict"]["level"] == "vang"
    g2 = ht.run_groups(s, cfg, "TST", "m", [("n", {})], set(), set(), None, False, None)
    assert g2["verdict"]["level"] == "xanh"


# ---------- d. hiển thị phần trăm ----------
def test_fmt_pct_small_values():
    assert ht.fmt_pct(0.0002) == "<0.01%" and ht.fmt_pct(0.0049) == "<0.01%"
    assert ht.fmt_pct(0.005) == "0.01%" and ht.fmt_pct(0.29) == "0.29%"
    assert ht.fmt_pct(0) == "0.00%" and ht.fmt_pct(12.3456) == "12.35%"
    assert ht.fmt_pct(None) == "?" and ht.fmt_pct(0.00004, 4) == "<0.0001%"


def test_near_exit_line_shows_less_than_001_percent():
    w = {"wallet": wallet(1), "status": "giam", "notes": [], "near_exit": True, "remaining_pct": 0.0002,
         "diff": -4868.26, "pct_supply_diff": -0.0232, "prev": 4868.27, "current": 0.01,
         "pct_supply_current": 0.0, "suspect": True}
    txt = "\n".join(ht._fmt_row_lines(w, "TKN", "Giảm"))
    assert "GẦN NHƯ BÁN SẠCH - còn <0.01% số dư cũ" in txt and "0.00% số dư cũ" not in txt


MV = {"status": "yen", "net_pct": 0.0, "series_pct": [0.0, 0.0], "last_pct": 0.0}


def test_group_lines_use_less_than_001_percent(cfg):
    g = _g(real_count=5, removed={}, removed_total=0, top10_raw_pct=15.0, top_k=50, topk_real_pct=0.0003,
           dev_count=0, bundle_count=1, bundle_first_seconds=30, bundle_min_hold_pct=0.2, devbundle_count=1,
           devbundle_pct=0.004, dev_move=MV, bundle_move=MV,
           devbundle_move=MV, creator_exited=0, creator_count=0, gmgn_ok=True, known_funders=0)
    txt = "\n".join(hg.group_lines(g, "TKN"))
    assert "top 50 ví thật cầm <0.01%" in txt


def test_version_is_141():
    assert ht.VERSION == "1.4.3"


def test_process_token_end_to_end_green_gom_becomes_yellow_when_ordinary_net_declines(tmp_path, monkeypatch):
    """3 lần quét thật qua process_token: ví top độc lập tăng, nhưng nhiều ví nhỏ bán -> số dư ví thường giảm ròng."""
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    real = hg.analyze_groups

    def wrapped(*a, **k):
        g = real(*a, **k)
        g["data_ok"] = True   # chỉ để kiểm tra nhánh Xanh/Vàng; dữ liệu nguồn tiền không phải trọng tâm ở đây
        return g

    monkeypatch.setattr(hg, "analyze_groups", wrapped)
    c = ht.Config()
    c.helius_api_key = "TESTKEY_NOT_REAL"
    c.data_dir = tmp_path / "d"
    c.export_dir = tmp_path / "e"
    c.exclude_file = tmp_path / "x.txt"
    c.min_valid_holders = 3
    c.group_top_k = 5
    mint = wallet(960)
    supply = FakeResp(200, {"result": {"value": {"amount": "100000000", "decimals": 6}}})

    def run(top, small, t):
        batch = [{"address": "t0", "owner": wallet(0), "amount": top}]
        batch += [{"address": f"t{i}", "owner": wallet(i), "amount": 1_000_000} for i in range(1, 5)]
        batch += [{"address": f"t{i}", "owner": wallet(i), "amount": small} for i in range(10, 40)]
        s = FakeSession([supply, FakeResp(200, {"result": {"token_accounts": batch}}),
                         FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
        return ht.process_token(s, c, "TST", mint, ht.CreditCounter(), t)

    run(5_000_000, 1_000_000, datetime(2026, 1, 1, 0))
    run(7_000_000, 600_000, datetime(2026, 1, 1, 3))
    r = run(9_000_000, 200_000, datetime(2026, 1, 1, 6))
    assert ht.ordinary_net_pct(r, r["trend"]) < 0
    assert r["groups"]["independent_move"]["status"] == "gom"
    v = r["groups"]["verdict"]
    # r13: có số cả cửa sổ -> "giảm ròng theo cả cửa sổ"
    assert v["level"] == "vang" and "số dư ví thường giảm ròng theo cả cửa sổ" in v["line"] and "🟢" not in v["line"]
    txt = ht.export_wallets_to_file([r], c, datetime(2026, 1, 1, 6, 0, 5)).read_text(encoding="utf-8")
    assert "KẾT LUẬN NHANH: 🟡 Vàng: Không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" in txt



# ======================= v1.4.1 vòng 2 (sau duyệt chéo) =======================
def mk_cov_cfg(cfg, limit):
    cfg.page_limit = limit
    cfg.coverage_min = 0.995
    return cfg


def acc12():
    return [{"address": f"tA{i}", "owner": wallet(100 + i), "amount": 10} for i in range(12)]


SUP120 = {"result": {"value": {"amount": "120", "decimals": 0}}}


def run_pages(cfg, page_batches, t, supply=SUP120, cursors=None):
    rs = [FakeResp(200, supply)]
    for i, b in enumerate(page_batches):
        rs.append(rpc_cur(b, (cursors or [None] * len(page_batches))[i]))
    rs += [FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})]
    s = FakeSession(rs)
    r = ht.process_token(s, cfg, "TST", "m", ht.CreditCounter(), t)
    return r, s


def last_saved(cfg):
    return json.loads(ht.snapshot_files(cfg.data_dir / "TST")[-1].read_text(encoding="utf-8"))


def test_misaligned_pages_skip_account_marked_undersupply(cfg, capsys):
    """Repro duyệt chéo: trang [0..4], [4..8], [10..11] -> bỏ 1 trùng, A9 không bao giờ thấy: 110/120."""
    mk_cov_cfg(cfg, 5)
    a = acc12()
    run_pages(cfg, [a[0:5], a[4:9], a[10:12]], datetime(2026, 1, 1, 10))
    out = capsys.readouterr().out
    s = last_saved(cfg)
    assert s["duplicate_accounts"] == 1 and s["holder_count"] == 11
    assert s["complete"] is False and s["incomplete_reason"] == "undersupply"
    assert abs(s["coverage"] - 110 / 120) < 1e-6 and s["undersupply_pct"] == round(10 / 120 * 100, 4)
    assert "coverage" in out and "thiếu" in out and "CHƯA ĐỦ" in out
    assert list((cfg.data_dir / "TST").glob("diagnostic_undersupply_*.json"))


def test_normal_full_scan_coverage_100_is_complete(cfg):
    mk_cov_cfg(cfg, 5)
    a = acc12()
    run_pages(cfg, [a[0:5], a[5:10], a[10:12]], datetime(2026, 1, 1, 10))
    s = last_saved(cfg)
    assert s["complete"] is True and s["coverage"] == 1.0 and "incomplete_reason" not in s
    assert not list((cfg.data_dir / "TST").glob("diagnostic_*.json"))


def test_coverage_min_threshold_and_env(monkeypatch):
    snap = {"holders": {"a": "996"}, "supply_raw": "1000", "complete": True}
    assert ht.mark_undersupply(snap, 0.995) is None and snap["complete"] is True
    snap2 = {"holders": {"a": "994"}, "supply_raw": "1000", "complete": True}
    assert abs(ht.mark_undersupply(snap2, 0.995) - 0.6) < 1e-9 and snap2["complete"] is False
    monkeypatch.setenv("COVERAGE_MIN", "0.9")
    monkeypatch.setenv("OVERSUPPLY_TOL_PCT", "0.05")
    monkeypatch.setenv("HELIUS_PAGINATION", "CURSOR")
    monkeypatch.setenv("VERDICT_NET_TOL", "0.3")
    c = ht.Config.from_env()
    assert (c.coverage_min, c.oversupply_tol_pct, c.helius_pagination, c.verdict_net_tol) == (0.9, 0.05, "cursor", 0.3)
    monkeypatch.setenv("HELIUS_PAGINATION", "weird")
    monkeypatch.delenv("COVERAGE_MIN")
    c2 = ht.Config.from_env()
    assert c2.helius_pagination == "auto" and c2.coverage_min == 0.995 and c2.keep_diagnostics == 10


def test_truncated_scan_reason_keeps_max_pages(cfg):
    mk_cov_cfg(cfg, 5)
    cfg.max_pages = 1
    a = acc12()
    run_pages(cfg, [a[0:5]], datetime(2026, 1, 1, 10))
    s = last_saved(cfg)
    assert s["complete"] is False and s["incomplete_reason"] == "max_pages,undersupply"
    assert not list((cfg.data_dir / "TST").glob("diagnostic_*.json"))  # cắt MAX_PAGES: không ghi chẩn đoán


def test_oversupply_tolerance():
    ok = {"holders": {"a": "100050"}, "supply_raw": "100000", "complete": True}
    assert ht.mark_oversupply(ok, 0.1) is None and ok["complete"] is True and ok["coverage"] == 1.0005
    bad = {"holders": {"a": "100200"}, "supply_raw": "100000", "complete": True}
    assert abs(ht.mark_oversupply(bad, 0.1) - 0.2) < 1e-9 and bad["complete"] is False


def test_check_new_snapshot_respects_oversupply_tolerance(cfg):
    snap = ht.build_snapshot("m", [{"address": f"t{i}", "owner": wallet(i), "amount": 20010} for i in range(5)],
                             True, 100000, 6, {}, 1)   # 100.05%
    cfg.oversupply_tol_pct = 0.1
    assert ht.check_new_snapshot(snap, None, cfg)[0] is True
    cfg.oversupply_tol_pct = 0.0
    assert ht.check_new_snapshot(snap, None, cfg)[0] is False


# ---------- prev đúng ----------
def test_prev_is_latest_complete_when_current_complete(cfg):
    mk_cov_cfg(cfg, 5)
    cfg.suspect_pct = 50.0  # bộ giả nhỏ: mỗi ví ~8% cung, không coi là pool
    a = acc12()
    run_pages(cfg, [a[0:5], a[5:10], a[10:12]], datetime(2026, 1, 1, 10))           # ĐỦ
    run_pages(cfg, [a[0:5], a[4:9], a[10:12]], datetime(2026, 1, 1, 12))            # CHƯA ĐỦ (thiếu)
    b = [dict(x) for x in a]
    b[0]["amount"], b[1]["amount"] = 15, 5
    r, _ = run_pages(cfg, [b[0:5], b[5:10], b[10:12]], datetime(2026, 1, 1, 14))  # ĐỦ
    assert r["prev_complete"] is True and r["cur_complete"] is True
    assert r["time_previous"] == ht.format_filename_stamp(datetime(2026, 1, 1, 10))
    assert r["top_accumulating"] and r["top_accumulating"][0]["wallet"] == wallet(100)


def test_prev_falls_back_to_latest_valid_when_no_complete(tmp_path):
    d = tmp_path / "T"
    base = {"version": ht.SNAPSHOT_VERSION, "decimals": 0, "supply_raw": "100",
            "holders": {wallet(1): "10"}}
    ht.save_snapshot(d, {**base, "complete": False}, datetime(2026, 1, 1, 10))
    ht.save_snapshot(d, {**base, "complete": False}, datetime(2026, 1, 1, 11))
    snap, name = ht.load_last_valid_snapshot(d, 1, prefer_complete=True)
    assert name == ht.format_filename_stamp(datetime(2026, 1, 1, 11))
    ht.save_snapshot(d, {**base, "complete": True}, datetime(2026, 1, 1, 9))
    snap, name = ht.load_last_valid_snapshot(d, 1, prefer_complete=True)
    assert snap["complete"] is True and name == ht.format_filename_stamp(datetime(2026, 1, 1, 9))
    snap, name = ht.load_last_valid_snapshot(d, 1)
    assert name == ht.format_filename_stamp(datetime(2026, 1, 1, 11))


# ---------- phân trang: trang trùng, chế độ, cảnh báo ----------
def test_page_mode_allows_one_all_duplicate_page(cfg):
    cfg.page_limit = 3
    stats = {}
    s = FakeSession([rpc_ok(accounts(3, 0)), rpc_ok(accounts(3, 0)), rpc_ok(accounts(3, 3)), rpc_ok(accounts(1, 6))])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert complete and pages == 4 and stats["dup_pages"] == 1 and stats["stop"] == "short_page"


def test_page_mode_two_duplicate_pages_in_row_stop(cfg):
    cfg.page_limit = 3
    stats = {}
    s = FakeSession([rpc_ok(accounts(3, 0)), rpc_ok(accounts(3, 0)), rpc_ok(accounts(3, 0)), rpc_ok(accounts(3, 9))])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert not complete and pages == 3 and stats["stop"] == "no_new" and len(s.calls) == 3


def test_cursor_mode_first_call_has_no_page_param(cfg):
    cfg.page_limit = 3
    cfg.helius_pagination = "cursor"
    stats = {}
    s = FakeSession([rpc_cur(accounts(3, 0), "c1"), rpc_cur(accounts(1, 3))])
    ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    p = [k["json"]["params"] for _, _, k in s.calls]
    assert p[0] == {"mint": "mint", "limit": 3} and p[1] == {"mint": "mint", "limit": 3, "cursor": "c1"}
    assert stats["mode"] == "cursor" and stats["requested"] == "cursor" and not stats["switched_to_page"]


def test_cursor_mode_switches_to_page_when_no_cursor(cfg):
    cfg.page_limit = 3
    cfg.helius_pagination = "cursor"
    stats = {}
    s = FakeSession([rpc_cur(accounts(3, 0)), rpc_cur(accounts(3, 3)), rpc_cur(accounts(1, 6))])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    p = [k["json"]["params"] for _, _, k in s.calls]
    assert p[0] == {"mint": "mint", "limit": 3}
    assert p[1]["page"] == 2 and p[2]["page"] == 3 and complete
    assert stats["mode"] == "cursor->page" and stats["switched_to_page"] is True
    snap = ht.build_snapshot("m", accs, complete, 10**6, 6, {}, pages, meta=stats)
    assert snap["pagination"] == "cursor->page" and snap["pagination_switched_to_page"] is True
    assert snap["pagination_stop"] == "short_page"


def test_page_mode_ignores_cursor(cfg):
    cfg.page_limit = 3
    cfg.helius_pagination = "page"
    stats = {}
    s = FakeSession([rpc_cur(accounts(3, 0), "c1"), rpc_cur(accounts(3, 3), "c2"), rpc_cur(accounts(1, 6), "c3")])
    ht.fetch_token_accounts(s, cfg, "mint", None, stats)
    assert [k["json"]["params"].get("page") for _, _, k in s.calls] == [1, 2, 3]
    assert all("cursor" not in k["json"]["params"] for _, _, k in s.calls) and stats["mode"] == "page"


def test_early_stop_warning_does_not_blame_max_pages(cfg, capsys):
    cfg.page_limit = 3
    cfg.helius_pagination = "cursor"
    same = accounts(3, 0)
    s = FakeSession([FakeResp(200, SUPPLY_RESP), rpc_cur(same, "c1"), rpc_cur(same, "c2"),
                     FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
    ht.process_token(s, cfg, "TST", "m", ht.CreditCounter(), datetime(2026, 1, 1, 10))
    out = capsys.readouterr().out
    assert "dừng sớm" in out and "MAX_PAGES=" not in out and "Phân trang Helius: cursor" in out
    s2 = last_saved(cfg)
    assert s2["complete"] is False and s2["incomplete_reason"].startswith("no_new")
    assert s2["pagination_stop"] == "no_new"


# ---------- xung đột khác chủ, account không địa chỉ, giữ 10 file chẩn đoán ----------
def test_duplicate_with_different_owner_is_conflict():
    accs = [{"address": "tz", "owner": wallet(1), "amount": 10}, {"address": "tz", "owner": wallet(2), "amount": 10}]
    snap = ht.build_snapshot("m", accs, True, 100, 0, {}, 1)
    assert snap["duplicate_accounts"] == 1 and snap["duplicate_conflicts"] == 1
    assert wallet(2) not in snap["holders"]


def test_account_without_address_counted_and_warned(cfg, capsys):
    batch = [{"owner": wallet(i), "amount": 1000} for i in range(4)]
    full_run(cfg, batch, datetime(2026, 1, 1, 10))
    out = capsys.readouterr().out
    assert "không có địa chỉ" in out
    assert last_saved(cfg)["accounts_without_address"] == 4


def test_diagnostics_pruned_to_keep(tmp_path):
    d = tmp_path / "T"
    snap = {"holders": {wallet(1): "200"}, "supply_raw": "100", "mint": "m"}
    for i in range(13):
        assert ht.write_oversupply_diagnostic(d, snap, {}, datetime(2026, 1, 1, 10, 0, i), keep=10)
    left = sorted(p.name for p in d.glob("diagnostic_*.json"))
    assert len(left) == 10 and left[0].startswith("diagnostic_oversupply_2026-01-01_10-00-03")
    (d / "2026-01-01_09-00-00+0000.json").write_text("{}", encoding="utf-8")
    ht.prune_diagnostics(d, 2)
    assert len(list(d.glob("diagnostic_*.json"))) == 2 and (d / "2026-01-01_09-00-00+0000.json").exists()


def test_verdict_net_tolerance(cfg):
    cfg.verdict_net_tol = 0.5
    assert hg.verdict(_g(), cfg, False, -0.3)["level"] == "xanh"
    assert hg.verdict(_g(), cfg, False, -0.6)["level"] == "vang"
