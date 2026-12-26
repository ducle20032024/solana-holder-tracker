"""Tests for v1.4.5: red risk -> KHÔNG VÀO, chase-price guard, movement() peak drop, team whale cap,
'Rủi ro cấu trúc' wording, tiny PnL display, ordinary-wallet dead-zone, incomplete-data advice."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import holder_groups as hg
import holder_tracker as ht
from test_v144 import _accum_ent, _base_item, _w


def _seller(diff=-1.49, rank=9):
    return {"wallet": _w(77), "prev_pct": 1.5, "cur_pct": 1.5 + diff, "diff_pct": diff,
            "rank_previous": rank, "rank_current": None, "sold_out": True, "near_exit": False}


def _first(risk="do", complete=True, reason=None):
    return {
        "first_scan": True, "symbol": "TST", "mint": _w(999), "time_current": "2026-12-23_22-58-16+0700",
        "complete": complete, "incomplete_reason": reason,
        "groups": {"data_ok": True, "verdict": {"level": risk, "reason": "Nhóm dev+bundle cầm 22.1%",
                                                "line_ref": "x"},
                   "flow_analysis": {"has_pair": False, "gmgn_list_ok": True, "accum": []}},
        "insights": None,
    }


# ---------- version ----------
def test_version_is_145():
    assert ht.VERSION == "1.4.5"


# ---------- Mục 1: rủi ro Đỏ ----------
def test_red_risk_no_trend_is_khong_vao():
    item = _base_item(top50_series=(42.71, 42.66, 42.66), ord_win=-0.10, ord_last=0.20, price_last=-1.69,
                      accum=[], risk_level="do")
    item["groups"]["verdict"]["reason"] = "Nhóm dev+bundle cầm 22.1% (dev 0.0%, bundle 22.1%), gần như đứng yên."
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "khong_ro_xu_huong"
    assert act["action_code"] == "khong_vao" and act["action_color"] == "do"
    assert act["action_text"].startswith("KHÔNG VÀO")
    assert "dev+bundle cầm 22.1%" in act["action_text"]
    assert "CHƯA NÊN VÀO" not in act["action_text"]


def test_non_red_risk_no_trend_stays_yellow():
    for lvl in ("vang", "xanh"):
        item = _base_item(top50_series=(42.0, 42.0, 42.0), accum=[], risk_level=lvl)
        act = ht.compute_action_conclusion(item)
        assert act["action_code"] == "chua_vao" and act["action_color"] == "vang"


def test_red_risk_accum_is_khong_vao():
    item = _base_item(accum=[_accum_ent(9.0)], risk_level="do")
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "gom"
    assert act["action_code"] == "khong_vao" and act["action_color"] == "do"
    assert "KHÔNG VÀO" in act["action_text"] and "Đỏ" in act["action_text"]


def test_red_risk_missing_data_keeps_observe_with_note():
    act = ht.compute_action_conclusion(_first(risk="do"))
    assert act["action_code"] == "quan_sat" and act["action_color"] == "vang"
    assert "Tiếp tục quan sát" in act["action_text"]
    assert "(lưu ý: rủi ro cấu trúc đang 🔴 Đỏ)" in act["action_text"]
    act2 = ht.compute_action_conclusion(_first(risk="vang"))
    assert "rủi ro cấu trúc đang" not in act2["action_text"]
    sp = _base_item(chain_len=1, has_pair=False, short_pair=True, risk_level="do")
    act3 = ht.compute_action_conclusion(sp)
    assert act3["action_code"] == "quan_sat"
    assert "lưu ý: rủi ro cấu trúc đang 🔴 Đỏ" in act3["action_text"]


# ---------- Mục 2: chặn mua đuổi ----------
def _green_item(**kw):
    base = dict(accum=[_accum_ent(9.0, series=[8.0, 8.5, 9.0])], risk_level="xanh", ord_win=1.0, ord_last=0.5)
    base.update(kw)
    return _base_item(**base)


def _set_prices(item, last, win):
    item["trend"]["last"]["price_pct"] = last
    item["trend"]["window"]["price_pct"] = win
    return item


def test_baseline_green_without_chase():
    act = ht.compute_action_conclusion(_set_prices(_green_item(), 5.0, 10.0))
    assert act["action_code"] == "vao" and act["action_color"] == "xanh"


def test_chase_latest_over_15_blocks_green():
    act = ht.compute_action_conclusion(_set_prices(_green_item(), 28.66, 36.89))
    assert act["action_code"] == "chua_vao" and act["action_color"] == "vang"
    assert "chờ chỉnh để tránh mua đuổi" in act["action_text"]
    assert "+28.66% khoảng mới nhất / +36.89% cả cửa sổ" in act["action_text"]


def test_chase_window_over_25_and_latest_positive_blocks_green():
    act = ht.compute_action_conclusion(_set_prices(_green_item(), 3.0, 26.0))
    assert act["action_code"] == "chua_vao"
    assert "mua đuổi" in act["action_text"]


def test_window_over_25_but_latest_not_rising_is_not_chase():
    for last in (0.0, -2.0):
        act = ht.compute_action_conclusion(_set_prices(_green_item(), last, 30.0))
        assert act["action_code"] == "vao", last
    # đúng ngưỡng: 15% và 25% không chặn (điều kiện là >)
    act = ht.compute_action_conclusion(_set_prices(_green_item(), 15.0, 25.0))
    assert act["action_code"] == "vao"


def test_chase_reason_added_when_already_yellow():
    item = _green_item(accum=[_accum_ent(0.4, kind="wallet"), _accum_ent(0.45, kind="wallet")])
    act = ht.compute_action_conclusion(_set_prices(item, 22.25, 25.33))
    assert act["action_code"] == "chua_vao"
    assert "đội gom yếu" in act["action_text"]
    assert "+22.25% khoảng mới nhất / +25.33% cả cửa sổ" in act["action_text"]
    assert "mua đuổi" in act["action_text"]


def test_chase_does_not_override_red_risk():
    act = ht.compute_action_conclusion(_set_prices(_green_item(risk_level="do"), 28.0, 30.0))
    assert act["action_code"] == "khong_vao" and act["action_color"] == "do"


# ---------- Mục 3: movement() rơi từ đỉnh ----------
def _snaps(series_raw, supply=100_000):
    out = []
    for i, v in enumerate(series_raw):
        out.append({"complete": True, "holders": {"W": int(round(v / 100.0 * supply))}})
    return out


def test_movement_peak_drop_is_xa():
    cfg = ht.Config()
    mv = hg.movement(["W"], _snaps([0.61, 5.11, 0.85, 0.75]), 100_000, cfg)
    assert mv["status"] == "xa"


def test_movement_mild_pullback_stays_gom():
    cfg = ht.Config()
    mv = hg.movement(["W"], _snaps([1.0, 2.0, 1.9]), 100_000, cfg)
    assert mv["status"] == "gom"


def test_movement_bmdy_exact_series_is_xa():
    cfg = ht.Config()
    snaps = [{"complete": True, "holders": {"W": v}} for v in (6066, 51085, 8465, 7493)]
    mv = hg.movement(["W"], snaps, 1_000_000, cfg)
    assert [round(x, 4) for x in mv["series_pct"]] == [0.6066, 5.1085, 0.8465, 0.7493]
    assert mv["last_pct"] < 0 and mv["series_pct"][-1] <= 0.5 * max(mv["series_pct"])
    assert mv["status"] == "xa"


def test_movement_peak_drop_flat_is_yen():
    cfg = ht.Config()
    mv = hg.movement(["W"], _snaps([0.60, 5.00, 0.80, 0.80]), 100_000, cfg)
    assert mv["last_pct"] == 0
    assert mv["status"] == "yen"


def test_movement_peak_drop_but_buying_back_stays_gom():
    cfg = ht.Config()
    mv = hg.movement(["W"], _snaps([0.60, 5.00, 0.80, 0.90]), 100_000, cfg)
    assert mv["last_pct"] > 0
    assert mv["status"] == "gom"
    # đứng yên nhưng chưa rơi 50% từ đỉnh -> vẫn gom (cả cửa sổ còn dương)
    mv2 = hg.movement(["W"], _snaps([0.5, 2.0, 1.5, 1.5]), 100_000, cfg)
    assert mv2["status"] == "gom"


def test_movement_plain_cases_unchanged():
    cfg = ht.Config()
    assert hg.movement(["W"], _snaps([1.0, 1.5]), 100_000, cfg)["status"] == "gom"
    assert hg.movement(["W"], _snaps([1.5, 1.0]), 100_000, cfg)["status"] == "xa"
    assert hg.movement(["W"], _snaps([1.0, 1.02]), 100_000, cfg)["status"] == "yen"


# ---------- Mục 4: đội gom ----------
def _team(accum, chain_len=3):
    g = {"data_ok": True, "groups": [], "flow_analysis": {"has_pair": True, "accum": accum}}
    return ht._eval_team_strength(g, {"chain_len": chain_len, "min_gap_hours": 2.0})


def test_team_wording_gmgn_lifetime_and_largest_side():
    acc = [_accum_ent(3.0, agree=False, pot_status="lo"), _accum_ent(2.0, agree=False, kind="wallet", pot_status="lo")]
    code, txt, _ = _team(acc)
    assert "nhãn GMGN cả đời coin ghi khác" in txt
    assert "bên lớn nhất 3.00%" in txt


def test_single_whale_70pct_caps_strong_at_medium():
    # CLNE kiểu: 1 ví 11.23% trên đội 14.11% = 79.6%
    acc = [_accum_ent(11.23, kind="wallet", name="Ví độc lập CLNE", series=[10.0, 10.5, 11.23])]
    for i, p in enumerate((0.8, 0.7, 0.7, 0.68)):
        acc.append(_accum_ent(p, kind="wallet", series=[p - 0.2, p - 0.1, p]))
    acc.append(_accum_ent(0.0 + 0.0, kind="wallet", series=[0.0, 0.0, 0.0]))
    # tổng = 11.23 + 2.88 = 14.11
    code, txt, _ = _team(acc)
    assert code == "trung_binh"
    assert "1 ví đơn lẻ chiếm 79.6% đội" in txt
    assert "bên lớn nhất 11.23%" in txt


def test_two_side_60_40_team_can_be_strong():
    acc = [_accum_ent(6.0, kind="wallet", series=[5.0, 5.5, 6.0]),
           _accum_ent(4.0, kind="wallet", series=[3.0, 3.5, 4.0])]
    code, txt, _ = _team(acc)
    assert code == "manh"
    assert "đơn lẻ chiếm" not in txt
    assert "bên lớn nhất 6.00%" in txt


def test_group_side_over_70pct_not_capped():
    acc = [_accum_ent(9.0, kind="group", series=[8.0, 8.5, 9.0]),
           _accum_ent(1.0, kind="wallet", series=[0.5, 0.7, 1.0])]
    code, txt, _ = _team(acc)
    assert code == "manh"
    assert "đơn lẻ chiếm" not in txt


# ---------- Mục 5: Rủi ro cấu trúc ----------
def test_risk_line_labeled_structural_in_all_styles():
    item = _base_item(risk_level="vang")
    for style, prefix in (("export", "  - "), ("console", "     "), ("telegram", "- ")):
        lines = ht.action_conclusion_lines(item, style=style)
        assert f"{prefix}Rủi ro cấu trúc: 🟡 Vàng" in lines


def test_b1_red_action_explains_vs_structural_risk():
    s = _seller()
    item = _base_item(big_sellers=[s], largest_seller=s, ord_last=-2.56, ord_win=-3.41, risk_level="vang")
    act = ht.compute_action_conclusion(item)
    assert act["action_color"] == "do" and act["single_big_seller"] is True
    assert "một ví lớn đã thoát" in act["action_text"]
    assert "ví thường giảm -2.56%" in act["action_text"]
    assert "rủi ro cấu trúc không phải Đỏ" in act["action_text"]


# ---------- Mục 6 ----------
def test_usd_signed_tiny_values_no_trailing_dot():
    assert hg._usd_signed(2.81147273303e-09) == "+<$0.01"
    assert hg._usd_signed(-2.8e-9) == "-<$0.01"
    assert not hg._usd_signed(2.8e-9).endswith(".")
    assert hg._usd_signed(-0.001) == "-$0.001"
    assert hg._usd_signed(0.13) == "+$0.13"
    assert hg._usd_signed(0) == "$0"
    assert hg._usd_signed(7272) == "+$7,272"


def _stats(prof, wr=None, trades=100):
    return {"winrate": wr, "realized_profit_30d": prof, "buy_30d": trades, "sell_30d": 3}


def test_tiny_profit_not_labeled_co_lich_su_loi():
    cfg = ht.Config()
    w = _w(5)
    for prof in (2.8e-9, 0.37):
        tr = hg.track_record({"members": [w]}, {w: 100}, {w: _stats(prof)}, {}, set(), cfg)
        assert tr["display_label"] != "có lịch sử lời", prof
    tr = hg.track_record({"members": [w]}, {w: 100}, {w: _stats(7.0)}, {}, set(), cfg)
    assert tr["display_status"] == "tiem_nang"
    pw = hg.per_wallet_history([w], {w: 100}, {w: _stats(2.8e-9)}, cfg)
    assert "(lời)" not in pw["text"] and "+$0." not in pw["text"]
    pw = hg.per_wallet_history([w], {w: 100}, {w: _stats(0.37)}, cfg)
    assert "(lời)" not in pw["text"]
    pw = hg.per_wallet_history([w], {w: 100}, {w: _stats(5.0)}, cfg)
    assert "(lời)" in pw["text"]


def test_ordinary_deadzone_wording():
    assert ht.ord_net_down(-0.10) is False
    assert ht.ord_net_down(-0.15) is False
    assert ht.ord_net_down(-0.16) is True
    assert ht.ord_net_down(0.20) is False
    g = {"complete_scans": 2, "groups": [], "flow_analysis": {},
         "trend_ctx": {"window": {"from": "2026-12-25_09-00-59+0700", "to": "2026-12-26_20-39-17+0700", "net_pct": -0.10},
                       "last": {"from": "2026-12-25_21-21-40+0700", "to": "2026-12-26_20-39-17+0700", "net_pct": 0.20}}}
    txt = hg.layers_text(g)
    assert "không giảm ròng" in txt
    g["trend_ctx"]["window"]["net_pct"] = -0.50
    assert "Số dư ví thường giảm ròng" in hg.layers_text(g)


# ---------- Mục 7 ----------
def test_incomplete_advice_oversupply_vs_max_pages():
    a = ht.compute_action_conclusion(_first(risk="vang", complete=False, reason="oversupply"))
    assert "MAX_PAGES" not in a["action_text"] and "quét lại sau vài phút" in a["action_text"]
    b = ht.compute_action_conclusion(_first(risk="vang", complete=False, reason="max_pages"))
    assert "tăng MAX_PAGES" in b["action_text"]
    c = _base_item(cur_complete=False)
    c["cur_incomplete_reason"] = "oversupply"
    act = ht.compute_action_conclusion(c)
    assert "MAX_PAGES" not in act["action_text"] and "quét lại sau vài phút" in act["action_text"]
    d = _base_item(cur_complete=False)
    act = ht.compute_action_conclusion(d)
    assert "MAX_PAGES" in act["action_text"]


def test_warning_block_advice():
    over = [{"symbol": "P", "cur_complete": False, "prev_complete": True, "cur_incomplete_reason": "oversupply"}]
    lines = ht._incomplete_warning_advice(over)
    assert not any("tăng MAX_PAGES trong .env" in x for x in lines)
    assert any("quét lại sau vài phút" in x for x in lines)
    mp = [{"symbol": "P", "cur_complete": False, "prev_complete": True, "cur_incomplete_reason": "max_pages"}]
    lines = ht._incomplete_warning_advice(mp)
    assert any("tăng MAX_PAGES trong .env" in x for x in lines)
    assert not any("quét lại sau vài phút" in x for x in lines)
