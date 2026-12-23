"""Test v1.4.3 r12: quét lại quá sát lần trước (< CHAIN_MIN_GAP_HOURS) khi chưa có cặp cách đủ xa
-> gom/xả và tiềm năng theo nhãn GMGN như lần quét đầu; không in cửa sổ "X -> X"; tiêu đề TOKEN đúng màu kết luận;
số lời/lỗ nhỏ không làm tròn thành "-$0 (lỗ)"; nói rõ "đang gom" tính qua cả chuỗi.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143 import _holders, _run, flow_row

import pytest

M13 = 13 / 60


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def _rows():
    # nhóm cùng nguồn fw(60): fw(1), fw(2) mua thêm; fw(3) mua thêm; fw(4) đã bán bớt. start khác xa nhau để không bị gộp bundle.
    return [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60), start=900000),
            flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60), start=950000),
            flow_row(fw(3), buy=1000, nbuy=4, start=1000),
            flow_row(fw(4), buy=1000, sell=500, nbuy=2, sold_pct=0.5, start=500000),
            flow_row(fw(5), buy=1000, nbuy=2, start=300000),
            flow_row(fw(6), buy=1000, nbuy=2, start=700000),
            flow_row(fw(7), buy=1000, nbuy=2, start=1200000),
            flow_row(fw(8), buy=1000, nbuy=2, start=1500000)]


def _pair_text(g):
    return "\n".join(hg.group_lines(g))


def test_short_pair_detected_only_without_far_pair(cfg):
    a, b = snap(_holders(), 0), snap(_holders(), M13)
    assert hg._short_pair_seconds([a, b], cfg)[1] is True
    assert hg._short_pair_seconds([a], cfg)[1] is False
    far = snap(_holders(), 0)
    mid = snap(_holders(), 5)
    cur = snap(_holders(), 5 + M13)
    assert hg._short_pair_seconds([far, mid, cur], cfg)[1] is False     # có ảnh cách >= 2 giờ
    assert hg._short_pair_seconds([a, snap(_holders(), 3)], cfg)[1] is False


def test_rescan_13_minutes_uses_gmgn_labels_like_first_scan(cfg):
    h = _holders(**{fw(1): 20000, fw(2): 20000, fw(3): 15000})
    first, _ = _run(cfg, [snap(h, 0)], _rows())
    again, _ = _run(cfg, [snap(h, 0), snap(h, M13)], _rows())
    fa1, fa2 = first["flow_analysis"], again["flow_analysis"]
    assert fa1["has_pair"] is False
    assert fa2["short_pair"] is True and fa2["has_pair"] is False
    names1 = [(e["name"], (e["flow"] or {}).get("code")) for e in fa1["accum"]]
    names2 = [(e["name"], (e["flow"] or {}).get("code")) for e in fa2["accum"]]
    assert names1 and names1 == names2
    assert all(e["basis"] == "nhãn GMGN" for e in fa2["accum"])
    t2 = _pair_text(again)
    assert "Lần quét trước chỉ cách 13 phút, chưa đủ 2 giờ để so sánh số dư; gom/xả dưới đây theo số liệu GMGN" in t2
    assert "Không thấy nhóm hay ví độc lập nào đang gom (theo so sánh số dư)" not in t2
    assert "không thấy nhóm đang gom nên chưa đánh giá" not in t2
    assert "Có từ 2 lần quét ĐỦ dữ liệu: so sánh số dư" not in t2
    assert "(theo so sánh số dư)" not in t2
    assert "chưa xét biến động số dư (hai lần quét chỉ cách 13 phút" in t2   # r13
    assert "gần như đứng yên" not in t2 and "[khoảng ngắn giữa hai lần quét sát nhau]" not in t2
    assert "Gom hay xả (số liệu GMGN, lần quét trước chỉ cách 13 phút)" in t2
    # mức kết luận không đổi so với lần quét đầu
    assert again["verdict"]["level"] == first["verdict"]["level"]
    assert "Nhóm/ví lớn đang gom: không thấy" not in again["verdict"]["line"]
    assert "cửa sổ" not in again["verdict"]["line"]


def test_pair_far_enough_keeps_balance_comparison(cfg):
    h0 = _holders(**{fw(1): 20000, fw(2): 20000})
    h1 = _holders(**{fw(1): 30000, fw(2): 30000})
    g, _ = _run(cfg, [snap(h0, 0), snap(h1, 3)], _rows())
    fa = g["flow_analysis"]
    assert fa["has_pair"] is True and not fa.get("short_pair")
    t = _pair_text(g)
    assert "Có từ 2 lần quét ĐỦ dữ liệu: so sánh số dư giữa các lần quét là căn cứ chính" in t
    assert "chỉ cách" not in t and "khoảng ngắn" not in t


def test_trend_window_not_printed_as_same_time(cfg):
    tr = ht.analyze_trend([snap(_holders(), 0), snap(_holders(), M13)], set(), cfg)
    assert tr["chain_len"] == 1
    txt = "\n".join(ht.trend_lines({"trend": tr}, "VIDU"))
    assert "dưới 1 phút" not in txt
    assert "Cả cửa sổ: chưa đủ lần quét ĐỦ dữ liệu cách nhau ít nhất 2 giờ để so sánh." in txt
    tr3 = ht.analyze_trend([snap(_holders(), 0), snap(_holders(), 3), snap(_holders(), 6)], set(), cfg)
    assert "  - Cả cửa sổ 20" in "\n".join(ht.trend_lines({"trend": tr3}, "VIDU"))


def test_title_icon_matches_verdict():
    assert ht.title_icon({"groups": {"verdict": {"level": "vang"}}}) == "🟡 "
    assert ht.title_icon({"groups": {"verdict": {"level": "do"}}}) == "🔴 "
    assert ht.title_icon({"groups": {"verdict": {"level": "xanh"}}}) == "🟢 "
    assert ht.title_icon({}) == ""
    fv = {"level": "do", "added_red": ["x"]}
    assert ht.title_icon({"groups": {"verdict": {"level": "xanh"}}, "insights": {"final_verdict": fv}}) == "🔴 "


def test_small_profit_not_rounded_to_zero_dollars():
    assert hg._usd_signed(-0.15825801582973933) == "-$0.16"
    assert hg._usd_signed(0.13) == "+$0.13"
    assert hg._usd_signed(-0.001) == "-$0.001"
    assert hg._usd_signed(0) == "$0"
    assert hg._usd_signed(-232) == "-$232" and hg._usd_signed(7272) == "+$7,272"


def test_move_str_says_whole_chain_when_latest_opposite():
    m = {"series_pct": [1.0, 3.0, 5.0, 4.82], "net_pct": 3.82 + 0.24, "last_pct": -0.18, "status": "gom"}
    assert hg._move_str(m) == "đang gom (tính qua cả chuỗi: +4.06% qua 4 lần quét, khoảng mới nhất -0.18%)"
    m2 = {"series_pct": [1.0, 2.0], "net_pct": 1.0, "last_pct": 1.0, "status": "gom"}
    assert hg._move_str(m2) == "đang gom (+1.00% qua 2 lần quét, khoảng mới nhất +1.00%)"
    assert hg._move_str(m2, True, 13 * 60) == (
        "chưa xét biến động số dư (hai lần quét chỉ cách 13 phút, chưa đủ 2 giờ để kết luận gom hay xả; "
        "số dư đổi +1.00% qua 2 lần quét)")   # r13
