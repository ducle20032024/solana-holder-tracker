"""Tests for v1.4.4: KẾT LUẬN HÀNH ĐỘNG block, all decision branches, team strength,
placement (console, WALLETS, FIRST_SCAN, Telegram), and unchanged risk colors."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import holder_tracker as ht


def _w(n):
    # Valid on-curve base58 Solana pubkey (32 bytes, starts with known valid prefix)
    return ht.b58encode(bytes([1] * 30 + [(n >> 8) & 0xFF, n & 0xFF]))


def _snap(holders, ts_utc, supply=100_000, price=1.0, complete=True, incomplete_reason=None):
    return {
        "version": ht.SNAPSHOT_VERSION,
        "mint": _w(999),
        "timestamp_utc": ts_utc,
        "complete": complete,
        "incomplete_reason": incomplete_reason,
        "supply_raw": str(supply),
        "decimals": 0,
        "holder_count": len(holders),
        "holders": {k: str(v) for k, v in holders.items()},
        "excluded_owners": [],
        "price_usd": price,
    }


def _accum_ent(pct, pot_status="tiem_nang", agree=True, series=None, kind="group", name="Nhóm 2 ví"):
    return {
        "kind": kind,
        "name": name,
        "pct": pct,
        "accum": True,
        "basis": "so sánh số dư",
        "agree": agree,
        "move": {"status": "gom", "series_pct": series or [pct - 1.0, pct - 0.5, pct]},
        "potential": {"status": pot_status, "label": pot_status, "notes": []},
    }


def _base_item(
    *,
    chain_len=3,
    top50_series=(40.0, 42.0, 44.0),
    ord_win=1.5,
    ord_last=0.8,
    price_last=1.0,
    dist_warning=False,
    big_sellers=(),
    largest_seller=None,
    accum=(),
    groups=(),
    devbundle_pct=0.0,
    devbundle_status="yen",
    devbundle_series=(0.0, 0.0, 0.0),
    risk_level="xanh",
    data_ok=True,
    has_pair=True,
    short_pair=False,
    cur_complete=True,
    prev_complete=True,
):
    risk_line = {
        "xanh": "🟢 Chưa thấy cờ đỏ. (tham khảo, không phải tín hiệu mua)",
        "vang": "🟡 Vàng: cần lưu ý. (tham khảo, không phải tín hiệu mua)",
        "do": "🔴 Đỏ: rủi ro cao. (tham khảo, không phải tín hiệu mua)",
    }[risk_level]
    return {
        "symbol": "TST",
        "mint": _w(999),
        "time_previous": "2026-12-23_14-00-00+0700",
        "time_current": "2026-12-24_08-00-00+0700",
        "gap_seconds": 18 * 3600,
        "cur_complete": cur_complete,
        "prev_complete": prev_complete,
        "cur_incomplete_reason": None if cur_complete else "max_pages",
        "price_previous": 1.0,
        "price_current": 1.0 * (1.0 + price_last / 100.0),
        "decimals": 0,
        "summary": {
            "up_count": 2, "new_count": 0, "down_count": 1, "exit_count": 0,
            "net_pct": ord_last, "excluded_changed": False, "excluded_net_pct": 0.0,
            "up_pct": 1.0, "down_pct": -1.11, "up_ui": 100.0, "down_ui": -111.0, "supply_change_ui": 0.0,
        },
        "top_accumulating": [],
        "top_distributing": [],
        "suspects": [],
        "suspect_count": 0,
        "unknown": [],
        "unknown_count": 0,
        "trend": {
            "chain_len": chain_len,
            "min_gap_hours": 2.0,
            "current_complete": cur_complete,
            "dist_warning": dist_warning,
            "bands": [{"label": "hạng 1–50", "series_pct": list(top50_series)}],
            "window": {"net_pct": ord_win, "price_pct": price_last},
            "last": {"net_pct": ord_last, "price_pct": price_last},
            "last_big_sellers": list(big_sellers),
            "last_largest_seller": largest_seller,
            "conclusion": ["Chỉ để tham khảo, không phải tín hiệu mua."],
        },
        "groups": {
            "data_ok": data_ok,
            "complete": cur_complete,
            "groups": list(groups),
            "devbundle_pct": devbundle_pct,
            "devbundle_move": {"status": devbundle_status, "series_pct": list(devbundle_series)},
            "verdict": {"level": risk_level, "line": risk_line, "line_ref": risk_line},
            "flow_analysis": {
                "has_pair": has_pair,
                "short_pair": short_pair,
                "short_pair_seconds": 660 if short_pair else None,
                "gmgn_list_ok": data_ok,
                "accum": list(accum),
            },
        },
        "insights": None,
    }


def test_version_is_144():
    assert ht.VERSION == "1.4.5"


def test_first_scan_complete_and_data_ok_false():
    item = {
        "first_scan": True,
        "symbol": "Jimothy",
        "mint": _w(999),
        "time_current": "2026-12-23_22-58-16+0700",
        "complete": True,
        "incomplete_reason": None,
        "groups": {
            "data_ok": False,
            "verdict": {"level": "vang", "line_ref": "🟡 Vàng: thiếu dữ liệu. (tham khảo)"},
            "flow_analysis": {"has_pair": False, "gmgn_list_ok": False, "accum": []},
        },
        "insights": None,
    }
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "chua_ro"
    assert act["action_code"] == "quan_sat"
    assert act["action_color"] == "vang"
    assert "Tiếp tục quan sát" in act["action_text"]
    assert "2 giờ" in act["action_text"]
    assert "không có đội gom" not in act["team_text"].lower()
    assert "chưa rõ" in act["team_text"].lower()

    item_exp = dict(item, groups=None, insights={"final_verdict": {"level": "vang", "added_yellow": ["x"], "line_ref": "🟡 Vàng: thiếu dữ liệu. (tham khảo)"}}, action=act)
    out = ht.render_first_scan_export([item_exp], "2026-12-23 22:58:24")
    assert "holder-tracker v1.4.5" in out
    assert "KẾT LUẬN HÀNH ĐỘNG:" in out
    assert "Rủi ro cấu trúc: 🟡 Vàng" in out
    assert "Chỉ để tham khảo, không phải tín hiệu mua/bán." in out


def test_first_scan_incomplete():
    item = {
        "first_scan": True,
        "symbol": "Jimothy",
        "mint": _w(999),
        "time_current": "2026-12-23_22-56-08+0700",
        "complete": False,
        "incomplete_reason": "max_pages",
        "groups": {
            "data_ok": False,
            "verdict": {"level": "vang", "line_ref": "🟡 Vàng: thiếu dữ liệu."},
            "flow_analysis": {"has_pair": False, "gmgn_list_ok": False, "accum": []},
        },
    }
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "chua_ro"
    assert "MAX_PAGES" in act["action_text"]
    assert "Tiếp tục quan sát" in act["action_text"]


def test_short_pair_without_older_chain_uses_missing_data_and_gmgn_reference_only():
    item = _base_item(
        chain_len=1,
        has_pair=False,
        short_pair=True,
        accum=[_accum_ent(10.0, pot_status="tiem_nang")],
        risk_level="xanh",
    )
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "chua_ro"
    assert "11 phút" in act["trend_text"]
    assert act["action_code"] == "quan_sat"
    assert "Tiếp tục quan sát" in act["action_text"]
    assert "tham khảo nhãn GMGN" in act["team_text"]
    assert act["risk_label"] == "🟢 Xanh"


def test_short_pair_with_older_chain_uses_older_chain():
    # Two latest scans 11 min apart, but an older >=2h chain exists -> analyze_trend has chain_len=3, has_pair=True
    item = _base_item(
        chain_len=3,
        has_pair=True,
        short_pair=False,
        top50_series=(30.0, 35.0, 40.0),
        ord_win=2.0,
        ord_last=1.0,
        accum=[_accum_ent(9.0, pot_status="tiem_nang", agree=True, series=[6.0, 7.5, 9.0])],
        risk_level="xanh",
    )
    item["gap_seconds"] = 660  # latest two snapshots are only 11m apart
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "gom"
    assert act["action_code"] == "vao"
    assert act["action_color"] == "xanh"


def test_incomplete_current_snapshot():
    item = _base_item(cur_complete=False, chain_len=0)
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "chua_ro"
    assert act["action_code"] == "quan_sat"
    assert "chưa đủ dữ liệu" in act["trend_text"].lower()


def test_b1_big_wallet_sold_out_single_vs_multiple():
    seller1 = {
        "wallet": _w(10), "prev_pct": 1.0242, "cur_pct": 0.0, "diff_pct": -1.0242,
        "rank_previous": 12, "rank_current": None, "sold_out": True, "near_exit": False,
    }
    item_one = _base_item(
        chain_len=2,
        top50_series=(38.26, 38.84),
        ord_win=-1.27,
        ord_last=-1.27,
        price_last=-10.68,
        big_sellers=[seller1],
        risk_level="vang",
    )
    act1 = ht.compute_action_conclusion(item_one)
    assert act1["trend_code"] == "xa"
    assert act1["action_color"] == "do"
    assert act1["single_big_seller"] is True
    assert act1["red_branches"] == ["b1_big_seller"]
    assert "Một ví lớn" in act1["trend_text"]
    assert "hạng #12" in act1["trend_text"]
    assert "đã bán sạch -1.02% supply" in act1["trend_text"]
    assert act1["action_text"].startswith("Nếu đang cầm: nên thoát hoặc giảm hàng. Không vào.")

    seller2 = {
        "wallet": _w(11), "prev_pct": 3.60, "cur_pct": 0.03, "diff_pct": -3.57,
        "rank_previous": 1, "rank_current": 90, "sold_out": False, "near_exit": True,
    }
    item_two = _base_item(big_sellers=[seller2, seller1], risk_level="vang")
    act2 = ht.compute_action_conclusion(item_two)
    assert act2["trend_code"] == "xa"
    assert act2["action_color"] == "do"
    assert act2["single_big_seller"] is False
    assert "NÊN THOÁT HÀNG nếu đang cầm, KHÔNG VÀO." == act2["action_text"]


def test_analyze_trend_detects_big_seller_who_sold_out_and_excludes_suspect():
    w_big = _w(1)
    w_suspect = _w(2)
    w_other = _w(3)
    # supply = 100_000 -> w_big has 1500 (1.5%), w_suspect has 6000 (6% >= suspect_pct 5%)
    s1 = _snap({w_big: 1500, w_suspect: 6000, w_other: 1000}, "2026-12-23T06:00:00+00:00", supply=100_000)
    s2 = _snap({w_other: 1000}, "2026-12-23T10:00:00+00:00", supply=100_000)
    tr = ht.analyze_trend([("2026-12-23_13-00-00+0700", s1), ("2026-12-23_17-00-00+0700", s2)], set())
    assert len(tr["last_big_sellers"]) == 1
    sel = tr["last_big_sellers"][0]
    assert sel["wallet"] == w_big
    assert sel["sold_out"] is True
    assert sel["rank_previous"] == 1
    assert sel["diff_pct"] <= -1.5


def test_b2_b3_b4_b5_red_branches():
    # b2: same-owner group >= 8% at previous scan dumping (even if now < 8%)
    grp_dump = {"members": [_w(1), _w(2)], "pct": 7.5, "move": {"status": "xa", "series_pct": [9.0, 8.2, 7.5]}}
    act_b2 = ht.compute_action_conclusion(_base_item(groups=[grp_dump]))
    assert "b2_big_group_dump" in act_b2["red_branches"]
    assert act_b2["action_color"] == "do"

    # b3: dev+bundle >= 5% dumping -> red; < 5% dumping -> not b3
    act_b3 = ht.compute_action_conclusion(
        _base_item(devbundle_pct=5.2, devbundle_status="xa", devbundle_series=(6.0, 5.5, 5.2))
    )
    assert "b3_devbundle_dump" in act_b3["red_branches"]
    act_b3_small = ht.compute_action_conclusion(
        _base_item(devbundle_pct=3.0, devbundle_status="xa", devbundle_series=(3.5, 3.2, 3.0))
    )
    assert "b3_devbundle_dump" not in act_b3_small["red_branches"]

    # b4: price up >= 5% and ordinary net < 0 (dist_warning=True)
    act_b4 = ht.compute_action_conclusion(_base_item(dist_warning=True, price_last=6.5, ord_last=-0.5))
    assert "b4_price_up_ord_down" in act_b4["red_branches"]
    assert act_b4["action_color"] == "do"

    # b5: top 1-50 fell in latest interval AND ordinary net <= -2.0%
    act_b5 = ht.compute_action_conclusion(_base_item(top50_series=(30.0, 32.0, 31.5), ord_last=-2.0))
    assert "b5_top50_down_ord_drop2" in act_b5["red_branches"]
    assert act_b5["action_color"] == "do"

    # Ordinary net -1.5% does NOT trigger b5
    act_b5_no = ht.compute_action_conclusion(_base_item(top50_series=(30.0, 32.0, 31.5), ord_last=-1.5))
    assert "b5_top50_down_ord_drop2" not in act_b5_no["red_branches"]


def test_opposing_layers_and_weak_team_give_chua_nen_vao():
    # Like Warren: top 1-50 rising, but team weak (loss >= half) and ordinary falling
    acc = [
        _accum_ent(5.0, pot_status="lo"),
        _accum_ent(4.0, pot_status="lo"),
        _accum_ent(3.0, pot_status="tiem_nang"),
    ]
    item = _base_item(
        top50_series=(43.0, 47.3, 47.6),
        ord_win=-1.88,
        ord_last=-0.57,
        accum=acc,
        risk_level="vang",
    )
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "gom"
    assert act["team_code"] == "yeu"
    assert act["action_code"] == "chua_vao"
    assert act["action_color"] == "vang"
    assert "CHƯA NÊN VÀO" in act["action_text"]
    assert "Tiếp tục quan sát" not in act["action_text"]


def test_team_strength_tiers_and_caps():
    # Strong: >= 8%, >= 3 scans rising every interval, loss < half, disagree < half
    strong_item = _base_item(
        chain_len=3,
        accum=[
            _accum_ent(5.0, pot_status="tiem_nang", agree=True, series=[3.0, 4.0, 5.0]),
            _accum_ent(4.0, pot_status="trung_tinh", agree=True, series=[2.0, 3.0, 4.0]),
        ],
    )
    act_s = ht.compute_action_conclusion(strong_item)
    assert act_s["team_code"] == "manh"
    assert act_s["action_code"] == "vao"
    assert act_s["action_color"] == "xanh"

    # Capped at trung bình when chain_len == 2 (< 3)
    cap2_item = _base_item(
        chain_len=2,
        top50_series=(40.0, 44.0),
        accum=[_accum_ent(9.0, pot_status="tiem_nang", agree=True, series=[7.0, 9.0])],
    )
    act_c2 = ht.compute_action_conclusion(cap2_item)
    assert act_c2["team_code"] == "trung_binh"
    assert act_c2["action_code"] == "vao"
    assert act_c2["action_color"] == "xanh"

    # Capped at trung bình when GMGN disagree >= half
    dis_item = _base_item(
        chain_len=3,
        accum=[
            _accum_ent(5.0, pot_status="tiem_nang", agree=False, series=[3.0, 4.0, 5.0]),
            _accum_ent(4.0, pot_status="tiem_nang", agree=True, series=[2.0, 3.0, 4.0]),
        ],
    )
    assert ht.compute_action_conclusion(dis_item)["team_code"] == "trung_binh"

    # Weak when < 3%
    small_item = _base_item(accum=[_accum_ent(2.5, pot_status="tiem_nang", agree=True)])
    assert ht.compute_action_conclusion(small_item)["team_code"] == "yeu"


def test_green_action_blocked_by_red_risk_verdict():
    item = _base_item(
        chain_len=3,
        top50_series=(40.0, 42.0, 45.0),
        ord_win=1.0,
        ord_last=0.5,
        accum=[_accum_ent(9.0, pot_status="tiem_nang", agree=True, series=[6.0, 7.5, 9.0])],
        risk_level="do",
    )
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "gom"
    assert act["team_code"] == "manh"
    # v1.4.5: rủi ro cấu trúc Đỏ -> hành động 🔴 KHÔNG VÀO (trước đây 🟡 CHƯA NÊN VÀO)
    assert act["action_code"] == "khong_vao"
    assert act["action_color"] == "do"
    assert "Đỏ" in act["action_text"]
    assert act["risk_label"] == "🔴 Đỏ"


def test_no_accum_no_dump_keeps_green_risk_with_yellow_action_and_placements():
    # Like baton: risk 🟢 Xanh, action 🟡 CHƯA NÊN VÀO
    item = _base_item(
        chain_len=2,
        top50_series=(41.65, 41.51),
        ord_win=-0.11,
        ord_last=-0.11,
        price_last=1.62,
        accum=[],
        risk_level="xanh",
    )
    act = ht.compute_action_conclusion(item)
    assert act["risk_label"] == "🟢 Xanh"
    assert act["trend_code"] == "khong_ro_xu_huong"
    assert act["team_code"] == "khong_co"
    assert act["action_code"] == "chua_vao"
    assert act["action_color"] == "vang"

    # Risk icon & KẾT LUẬN NHANH stay untouched
    assert ht.title_icon(item) == "🟢 "
    qvl = ht.quick_verdict_lines(item)
    assert qvl == ["KẾT LUẬN NHANH: 🟢 Chưa thấy cờ đỏ. (tham khảo, không phải tín hiệu mua)"]

    # WALLETS export placement: right under KẾT LUẬN NHANH
    item_exp = dict(item, groups=None, trend=None, insights={"final_verdict": {"level": "xanh", "added_yellow": ["x"], "line_ref": "🟢 Chưa thấy cờ đỏ. (tham khảo, không phải tín hiệu mua)"}}, action=act)
    exp = ht.render_export([item_exp], "2026-12-24 08:00:00")
    exp_lines = exp.splitlines()
    idx_q = next(i for i, l in enumerate(exp_lines) if l.startswith("KẾT LUẬN NHANH:"))
    assert exp_lines[idx_q + 1] == "KẾT LUẬN HÀNH ĐỘNG:"
    assert "Rủi ro cấu trúc: 🟢 Xanh" in exp_lines[idx_q + 2]
    assert "Hành động: 🟡 CHƯA NÊN VÀO" in exp_lines[idx_q + 5]

    # Console placement: right under 📊 <coin>:
    con = ht.build_console_summary([item_exp])
    con_lines = con.splitlines()
    idx_c = next(i for i, l in enumerate(con_lines) if l.startswith("📊 TST:"))
    assert con_lines[idx_c + 1] == "   KẾT LUẬN HÀNH ĐỘNG:"
    assert "Rủi ro cấu trúc: 🟢 Xanh" in con_lines[idx_c + 2]

    # Telegram placement: right under == TST (...) ==
    tg = ht.build_telegram_text([item_exp])
    tg_lines = tg.splitlines()
    idx_t = next(i for i, l in enumerate(tg_lines) if l.startswith("== TST "))
    assert tg_lines[idx_t + 1] == "KẾT LUẬN HÀNH ĐỘNG:"
    assert "- Rủi ro cấu trúc: 🟢 Xanh" in tg_lines[idx_t + 2]


def test_data_ok_false_with_pair_does_not_say_khong_co_doi_gom():
    item = _base_item(
        chain_len=2,
        top50_series=(40.0, 40.0),
        ord_win=0.0,
        ord_last=0.0,
        accum=[],
        groups=[],
        data_ok=False,
        has_pair=True,
    )
    act = ht.compute_action_conclusion(item)
    assert act["team_code"] == "chua_ro"
    assert "không có đội gom" not in act["team_text"].lower()


# --- Review b3d1bc1: ngoại lệ b1 khi đúng một ví bán >= 1% mà ví thường và hạng 1-50 đều tăng ---
def _seller(n=20, diff=-1.16, prev=1.16, cur=0.0, rank=4, sold_out=True):
    return {
        "wallet": _w(n), "prev_pct": prev, "cur_pct": cur, "diff_pct": diff,
        "rank_previous": rank, "rank_current": None if sold_out else rank + 10,
        "sold_out": sold_out, "near_exit": False,
    }


def test_b1_single_seller_downgraded_when_ordinary_and_top50_both_rise():
    # Like PENGUIN 19/12 19:49: one wallet #4 sold out -1.16%, top 1-50 +10.01%, ordinary +1.85%
    item = _base_item(
        chain_len=2, top50_series=(25.09, 35.10), ord_win=1.85, ord_last=1.85, price_last=-8.02,
        big_sellers=[_seller()], risk_level="vang",
    )
    act = ht.compute_action_conclusion(item)
    assert act["action_color"] != "do"
    assert act["trend_code"] != "xa"
    assert act["red_branches"] == []
    assert act["single_big_seller"] is False
    assert "lưu ý: một ví lớn (" in act["trend_text"]
    assert "lần trước hạng #4) đã bán sạch -1.16% supply" in act["trend_text"]
    assert act["risk_label"] == "🟡 Vàng"

    # Same case on branch (c) ĐANG ĐƯỢC GOM: note still present, not red
    item_c = _base_item(
        chain_len=2, top50_series=(25.09, 35.10), ord_win=1.85, ord_last=1.85,
        big_sellers=[_seller()], accum=[_accum_ent(4.0)], risk_level="vang",
    )
    act_c = ht.compute_action_conclusion(item_c)
    assert act_c["trend_code"] == "gom"
    assert act_c["action_color"] != "do"
    assert "lưu ý: một ví lớn (" in act_c["trend_text"]

    # Top 1-50 flat (not > 0) -> still red
    act_flat = ht.compute_action_conclusion(_base_item(
        chain_len=2, top50_series=(25.09, 25.09), ord_last=1.85, big_sellers=[_seller()],
    ))
    assert act_flat["action_color"] == "do"
    assert act_flat["red_branches"] == ["b1_big_seller"]


def test_b1_single_seller_stays_red_when_ordinary_falls():
    # Like Warren 07/12: one wallet sold -1.20%, top 1-50 +1.78%, ordinary -2.24%
    act = ht.compute_action_conclusion(_base_item(
        chain_len=2, top50_series=(41.95, 43.73), ord_win=-2.24, ord_last=-2.24,
        big_sellers=[_seller(diff=-1.20, prev=1.20, rank=12)],
    ))
    assert act["trend_code"] == "xa"
    assert act["action_color"] == "do"
    assert act["red_branches"] == ["b1_big_seller"]
    assert "lưu ý" not in act["trend_text"]

    # Ordinary flat (0) is not > 0 -> still red
    act0 = ht.compute_action_conclusion(_base_item(
        chain_len=2, top50_series=(41.95, 43.73), ord_last=0.0, big_sellers=[_seller()],
    ))
    assert act0["action_color"] == "do"

    # Missing ordinary net -> still red
    act_none = ht.compute_action_conclusion(_base_item(
        chain_len=2, top50_series=(41.95, 43.73), ord_win=None, ord_last=None, big_sellers=[_seller()],
    ))
    assert act_none["action_color"] == "do"


def test_b1_two_sellers_stay_red_even_when_both_rise():
    act = ht.compute_action_conclusion(_base_item(
        chain_len=2, top50_series=(25.09, 35.10), ord_win=1.85, ord_last=1.85,
        big_sellers=[_seller(), _seller(n=21, diff=-1.05, prev=1.05, rank=9)],
    ))
    assert act["trend_code"] == "xa"
    assert act["action_color"] == "do"
    assert "lưu ý" not in act["trend_text"]


def test_b1_single_seller_with_other_red_branch_stays_red():
    grp_dump = {"members": [_w(1), _w(2)], "pct": 7.5, "move": {"status": "xa", "series_pct": [9.0, 8.2, 7.5]}}
    act = ht.compute_action_conclusion(_base_item(
        top50_series=(30.0, 32.0, 33.0), ord_last=1.0, big_sellers=[_seller()], groups=[grp_dump],
    ))
    assert act["action_color"] == "do"
    assert "b1_big_seller" in act["red_branches"] and "b2_big_group_dump" in act["red_branches"]
