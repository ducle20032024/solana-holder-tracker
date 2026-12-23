"""Test v1.4.3 r17: (1) short_pair: kết luận Xanh không còn nói "ví độc lập đang gom" (gom đó chỉ tính từ khoảng ngắn),
dùng câu của nhánh else như baton; không short_pair giữ "ví độc lập đang gom"; mức màu không đổi.
(2) Cảnh báo "⚠️ Hai lần quét chỉ cách ..." hiện khi hai lần quét gần nhất cách < CHAIN_MIN_GAP_HOURS (2 giờ), báo cáo và
console; >= 2 giờ thì không. (3) Các dòng tổng trong khối TỔNG KẾT (chênh lệch ví thường, ví nghi pool/CEX, ví pool/hạ tầng
đã loại) khác 0 nhưng làm tròn thành 0.0000 thì hiện thêm chữ số. Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import copy

import holder_tracker as ht
from test_groups import fw, snap
from test_v143_r14 import _h, _result

import pytest

M12 = 12 / 60
WARN = "thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả; gom/xả xem ở mục GOM HAY XẢ."
SUF18 = " (kết luận và mục GOM HAY XẢ bên dưới dựa trên chuỗi lần quét cách nhau ít nhất 2 giờ)"
ELSE = "không thấy nhóm cùng chủ cầm từ 8% tổng cung trở lên; top 10 ví thật cầm"


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def _short_indep(cfg):
    # kiểu testicle: hai ảnh chụp ĐỦ cách 12 phút, ví độc lập fw(3) tăng -> short_pair, independent_move = gom
    r = _result(cfg, [snap(_h(), 0), snap(_h(**{fw(3): 15000}), M12)])
    assert r["groups"]["flow_analysis"]["short_pair"] is True
    assert r["groups"]["independent_move"]["status"] == "gom"
    return r


def _far_indep(cfg):
    r = _result(cfg, [snap(_h(), 0), snap(_h(**{fw(3): 15000}), 3)])
    assert r["groups"]["flow_analysis"]["short_pair"] is False
    assert r["groups"]["independent_move"]["status"] == "gom"
    return r


def _close_not_short_indep(cfg):
    # kiểu Warren/PENGUIN: đã có cặp cách >= 2 giờ nhưng hai lần quét gần nhất cách 12 phút
    r = _result(cfg, [snap(_h(), 0), snap(_h(), 3), snap(_h(**{fw(3): 15000}), 3 + M12)])
    assert r["groups"]["flow_analysis"]["short_pair"] is False
    assert r["groups"]["independent_move"]["status"] == "gom"
    return r


# ---- mục 1: kết luận Xanh khi short_pair ----
def test_short_pair_green_does_not_say_independent_accumulating(cfg):
    r = _short_indep(cfg)
    v = r["groups"]["verdict"]
    assert v["level"] == "xanh"
    assert "ví độc lập đang gom" not in v["line"]
    assert v["line"] == ("🟢 Chưa thấy cờ đỏ: không thấy nhóm cùng chủ cầm từ 8% tổng cung trở lên; "
                        "top 10 ví thật cầm 8.5%, dev 0.0%, bundle 0.0%.")
    rep, con = ht.render_export([r], "s"), ht.build_console_summary([r])
    assert "ví độc lập đang gom" not in rep and "ví độc lập đang gom" not in con
    assert "KẾT LUẬN NHANH: 🟢 Chưa thấy cờ đỏ: " + ELSE in rep


def test_not_short_pair_green_keeps_independent_accumulating(cfg):
    for r in (_far_indep(cfg), _close_not_short_indep(cfg)):
        v = r["groups"]["verdict"]
        assert v["level"] == "xanh" and "ví độc lập đang gom" in v["line"]
        assert "KẾT LUẬN NHANH: 🟢 Chưa thấy cờ đỏ: ví độc lập đang gom" in ht.render_export([r], "s")


def test_short_pair_green_without_independent_gom_unchanged(cfg):
    r = _result(cfg, [snap(_h(), 0), snap(_h(**{fw(1): 15000, fw(2): 5000}), M12)])
    assert r["groups"]["flow_analysis"]["short_pair"] is True
    assert r["groups"]["verdict"]["line"].startswith("🟢 Chưa thấy cờ đỏ: " + ELSE)


def test_short_pair_yellow_downgrade_unchanged(cfg):
    # nhánh Vàng "số dư ví thường đang giảm ròng" không phụ thuộc chữ của nhánh Xanh
    import holder_groups as hg
    g = copy.deepcopy(_short_indep(cfg)["groups"])
    v = hg.verdict(g, cfg, False, -1.0)
    assert v["level"] == "vang" and "số dư ví thường đang giảm ròng" in v["line"]


# ---- mục 2: cảnh báo khoảng cách < 2 giờ ----
def test_warning_for_gap_between_10_minutes_and_2_hours():
    for gap in (720, 600, 7199):
        lines = ht.gap_lines({"gap_seconds": gap})
        # r18: item không có groups -> không phải short_pair -> thêm ghi chú chuỗi >= 2 giờ
        assert lines == [f"Khoảng cách giữa hai lần quét: {ht.format_gap(gap)}",
                         f"⚠️ Hai lần quét chỉ cách {ht.format_gap(gap)}: " + WARN + SUF18]
    assert "12 phút" in ht.gap_lines({"gap_seconds": 720})[1]


def test_no_warning_for_gap_two_hours_or_more():
    for gap in (7200, 7201, 3 * 3600, 26 * 3600):
        assert len(ht.gap_lines({"gap_seconds": gap})) == 1
    assert ht.gap_lines({"gap_seconds": None}) == []


def test_warning_uses_configured_chain_min_gap():
    item = {"gap_seconds": 9000, "trend": {"min_gap_hours": 3.0}}
    assert len(ht.gap_lines(item)) == 2
    assert len(ht.gap_lines({"gap_seconds": 9000, "trend": {"min_gap_hours": 2.0}})) == 1
    assert len(ht.gap_lines({"gap_seconds": 9000,
                             "groups": {"flow_analysis": {"short_pair_gap_hours": 3.0}}})) == 2


def test_warning_in_report_and_console_for_12_minutes(cfg):
    for r in (_short_indep(cfg), _close_not_short_indep(cfg)):
        frag = "⚠️ Hai lần quét chỉ cách 12 phút: " + WARN
        assert frag in ht.render_export([r], "s")
        assert "   " + frag in ht.build_console_summary([r])


def test_no_warning_in_report_and_console_for_3_hours(cfg):
    r = _far_indep(cfg)
    assert "Hai lần quét chỉ cách" not in ht.render_export([r], "s")
    assert "Hai lần quét chỉ cách" not in ht.build_console_summary([r])


# ---- mục 3: dòng tổng trong TỔNG KẾT ----
def _summary_block(r):
    out = ht.render_export([r], "s")
    i = out.index("[TỔNG KẾT")
    return out[i:out.index("\n\n", i)]


def test_summary_totals_tiny_nonzero_add_decimals(cfg):
    r = copy.deepcopy(_short_indep(cfg))
    r["suspect_count"] = 4
    r["summary"].update(suspect_net_pct=2.7757312730310552e-08, net_pct=-0.0000012,
                        excluded_changed=2, excluded_net_pct=0.0000054)
    blk = _summary_block(r)
    assert "Ví nghi pool/CEX (4 ví, tách riêng): +0.00000003% supply" in blk
    assert "chênh lệch ví thường -0.000001% supply" in blk
    assert "Ví pool/hạ tầng đã loại (2 ví đổi số dư): +0.00001% supply" in blk
    assert "0.0000% supply" not in blk


def test_summary_totals_zero_and_normal_unchanged(cfg):
    r = copy.deepcopy(_short_indep(cfg))
    r["suspect_count"] = 4
    r["summary"].update(suspect_net_pct=0, net_pct=0.0, excluded_changed=2, excluded_net_pct=-0.21063)
    blk = _summary_block(r)
    assert "Ví nghi pool/CEX (4 ví, tách riêng): +0.0000% supply" in blk
    assert "chênh lệch ví thường +0.0000% supply" in blk
    assert "Ví pool/hạ tầng đã loại (2 ví đổi số dư): -0.2106% supply" in blk
    r2 = _short_indep(cfg)
    assert f"chênh lệch ví thường {r2['summary']['net_pct']:+.4f}% supply" in _summary_block(r2)
