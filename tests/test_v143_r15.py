"""Test v1.4.3 r15: danh sách ví thay đổi giữa HAI LẦN QUÉT GẦN NHẤT dùng nhãn tăng/giảm số dư khi cặp đó cách
< CHAIN_MIN_GAP_HOURS, kể cả khi không short_pair (đã có cặp cách >= 2 giờ); cặp cách >= 2 giờ giữ "Gom"/"Xả";
không biết khoảng cách thì như r14. Cảnh báo cách nhau rất ngắn đổi chữ. Dòng bundle console không ngoặc lồng.
Thay đổi rất nhỏ khác 0 không còn hiện +0.00. Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import copy

import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143_r14 import DOWN, UP, _far, _h, _result, _short

import pytest


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c

M10 = 10 / 60


def _close_not_short(cfg):
    # kiểu Warren: có cặp cách >= 2 giờ (0h -> 3h) nhưng hai lần quét gần nhất chỉ cách 10 phút -> không short_pair
    e = [snap(_h(), 0), snap(_h(), 3), snap(_h(**{fw(1): 15000, fw(2): 5000}), 3 + M10)]
    r = _result(cfg, e)
    assert r["groups"]["flow_analysis"]["short_pair"] is False
    assert 590 < r["gap_seconds"] < 610
    assert r["top_accumulating"] and r["top_distributing"]
    return r


def _two_hours(cfg):
    e = [snap(_h(), 0), snap(_h(**{fw(1): 15000, fw(2): 5000}), 2)]
    r = _result(cfg, e)
    assert r["gap_seconds"] == 7200
    return r


# ---- mục 1: nhãn theo khoảng cách hai lần quét gần nhất ----
def test_console_close_not_short_pair_relabels(cfg):
    out = ht.build_console_summary([_close_not_short(cfg)])
    assert f"   {UP}: " in out and f"   {DOWN}: " in out
    assert "   Gom:" not in out and "   Xả:" not in out


def test_telegram_close_not_short_pair_relabels(cfg):
    out = ht.build_telegram_text([_close_not_short(cfg)])
    assert f"\n{UP}: " in out and f"\n{DOWN}: " in out
    assert "\nGom:" not in out and "\nXả:" not in out


def test_report_close_not_short_pair_relabels(cfg):
    out = ht.render_export([_close_not_short(cfg)], "stamp")
    assert "  [VÍ TĂNG SỐ DƯ NHIỀU NHẤT trong 10 phút - chưa đủ 2 giờ để gọi là gom]:" in out
    assert "  [VÍ GIẢM SỐ DƯ NHIỀU NHẤT trong 10 phút - chưa đủ 2 giờ để gọi là xả]:" in out
    assert "[TOP VÍ GOM MẠNH" not in out and "[TOP VÍ XẢ MẠNH" not in out
    assert "\n    Tăng: +" in out and "\n    Giảm: -" in out
    assert "Gom thêm" not in out and "Xả bớt" not in out
    assert "  DANH SÁCH VÍ GOM/XẢ" in out   # mục 5: tiêu đề chung giữ nguyên


def test_short_pair_still_relabelled(cfg):
    r = _short(cfg)
    assert f"   {UP}: " in ht.build_console_summary([r])
    assert "[VÍ TĂNG SỐ DƯ NHIỀU NHẤT trong 10 phút" in ht.render_export([r], "s")


def test_gap_two_hours_or_more_keeps_gom_xa(cfg):
    for r in (_far(cfg), _two_hours(cfg)):
        c, t, e = ht.build_console_summary([r]), ht.build_telegram_text([r]), ht.render_export([r], "s")
        assert "   Gom: " in c and "   Xả: " in c and "Số dư tăng (" not in c
        assert "\nGom: " in t and "\nXả: " in t and "Số dư tăng (" not in t
        assert "  [TOP VÍ GOM MẠNH (ACCUMULATING)]:" in e and "  [TOP VÍ XẢ MẠNH (DISTRIBUTING)]:" in e
        assert "\n    Gom thêm: +" in e and "\n    Xả bớt: -" in e
        assert "VÍ TĂNG SỐ DƯ NHIỀU NHẤT" not in e


def test_unknown_gap_keeps_current_behaviour(cfg):
    far = _far(cfg)
    far["gap_seconds"] = None
    assert ht.close_pair_of(far) is None
    assert "   Gom: " in ht.build_console_summary([far])
    short = _short(cfg)
    short["gap_seconds"] = None
    assert ht.close_pair_of(short) == ht.short_pair_of(short) and ht.close_pair_of(short) is not None
    assert f"   {UP}: " in ht.build_console_summary([short])


def test_close_pair_uses_configured_chain_min_gap(cfg):
    cfg.chain_min_gap_hours = 3.0
    e = [snap(_h(), 0), snap(_h(**{fw(1): 15000, fw(2): 5000}), 2.5)]
    r = _result(cfg, e)
    assert r["gap_seconds"] == 9000
    assert "chưa đủ 3 giờ để gọi là gom" in ht.build_console_summary([r])


# ---- mục 2: cảnh báo cách nhau < 10 phút ----
def test_short_gap_warning_new_wording_report_and_console():
    item = {"gap_seconds": 573}
    new = ("⚠️ Hai lần quét chỉ cách 9 phút: thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả; "
           "gom/xả xem ở mục GOM HAY XẢ.")
    # r18: item không có groups -> không phải short_pair -> thêm ghi chú chuỗi >= 2 giờ
    suf18 = " (kết luận và mục GOM HAY XẢ bên dưới dựa trên chuỗi lần quét cách nhau ít nhất 2 giờ)"
    assert ht.gap_lines(item) == ["Khoảng cách giữa hai lần quét: 9 phút", new + suf18]
    assert "rất ngắn" not in new and "vài giờ" not in new
    # r17: cảnh báo khi cách < CHAIN_MIN_GAP_HOURS (2 giờ), nên 10 phút cũng có cảnh báo; >= 2 giờ thì không
    assert ht.gap_lines({"gap_seconds": 600}) == ["Khoảng cách giữa hai lần quét: 10 phút",
        "⚠️ Hai lần quét chỉ cách 10 phút: thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả; "
        "gom/xả xem ở mục GOM HAY XẢ." + suf18]
    assert ht.gap_lines({"gap_seconds": 7200}) == ["Khoảng cách giữa hai lần quét: 2 giờ 0 phút"]


def test_short_gap_warning_in_export_and_console_output(cfg):
    e = [snap(_h(), 0), snap(_h(**{fw(1): 15000}), 9 / 60)]
    r = _result(cfg, e)
    frag = "⚠️ Hai lần quét chỉ cách 9 phút: thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả"
    rep, con = ht.render_export([r], "s"), ht.build_console_summary([r])
    assert frag in rep and "   " + frag in con
    assert "rất ngắn" not in rep + con


# ---- mục 3: dòng bundle console ----
def test_console_bundle_short_pair_no_nested_parentheses(cfg):
    line = hg.console_lines(_short(cfg)["groups"])[1]
    assert "| bundle " in line and "%: chưa xét biến động số dư (hai lần quét chỉ cách 10 phút, " in line
    assert "% (chưa xét" not in line and "))" not in line


def test_console_bundle_not_short_pair_keeps_parentheses(cfg):
    g = _close_not_short(cfg)["groups"]
    line = hg.console_lines(g)[1]
    assert f"bundle {g['bundle_pct']:.1f}% ({hg.MOVE_TEXT[g['devbundle_move']['status']]}) | " in line


# ---- mục 4: thay đổi rất nhỏ hiện +0.00 ----
def _tiny(cfg):
    # decimals 6: fw(3) 112 -> 115 raw = 0.000112 -> 0.000115 (như baton F5NrBg)
    a = snap(_h(**{fw(3): 112}), 0)
    b = snap(_h(**{fw(1): 15000, fw(3): 115}), M10)
    for _, s in (a, b):
        s["decimals"] = 6
        s["supply_raw"] = str(int(s["supply_raw"]) * 10**6)
    for _, s in (a, b):
        s["holders"] = {k: str(int(v)) for k, v in s["holders"].items()}
    r = _result(cfg, [a, b])
    return r


def test_tiny_nonzero_change_shows_enough_decimals(cfg):
    r = _tiny(cfg)
    row = next(w for w in r["top_accumulating"] if w["wallet"] == fw(3))
    assert row["diff_raw"] == 3 and round(row["diff"], 2) == 0
    out = ht.render_export([r], "s")
    assert "Tăng: +0.000003 VIDU" in out and "Trước: 0.000112 -> Nay: 0.000115" in out
    assert "Tăng: +0.00 VIDU" not in out
    # ví thay đổi lớn vẫn 2 chữ số như cũ
    assert "Tăng: +0.01 VIDU" in out or "+0.015000" not in out


def test_tiny_change_does_not_change_list_or_order(cfg):
    r = _tiny(cfg)
    before = [w["wallet"] for w in r["top_accumulating"]]
    ht.render_export([r], "s")
    assert [w["wallet"] for w in r["top_accumulating"]] == before and fw(3) in before


def test_row_amount_decimals_rules():
    assert ht._row_amount_decimals({"diff": 1.5, "diff_raw": 1500000}, 6) == 2
    assert ht._row_amount_decimals({"diff": 0.000003, "diff_raw": 3}, 6) == 6
    assert ht._row_amount_decimals({"diff": 0.004, "diff_raw": 4000}, 6) == 3
    assert ht._row_amount_decimals({"diff": 0.001769, "diff_raw": 1769}, 6) == 3  # +0.002 đã thấy thay đổi
    assert ht._row_amount_decimals({"diff": 0.0, "diff_raw": 0}, 6) == 2


def test_normal_rows_unchanged_two_decimals(cfg):
    out = ht.render_export([_far(cfg)], "s")
    assert "Gom thêm: +5,000.00 VIDU" in out
    row = _far(cfg)["top_accumulating"][0]
    assert ht._row_amount_decimals(row, _far(cfg).get("decimals")) == 2


def test_r15_does_not_change_verdicts(cfg):
    r = _close_not_short(cfg)
    r2 = copy.deepcopy(r)
    ht.render_export([r2], "s")
    assert r2["groups"]["verdict"] == r["groups"]["verdict"]
    assert r2["top_accumulating"] == r["top_accumulating"]
