"""Test v1.4.3 r13: câu chữ dễ hiểu nhầm. Chỉ đổi chữ, không đổi mức Đỏ/Vàng/Xanh.
- kết luận xanh nói rõ ngưỡng nhóm cùng chủ (lấy từ cfg);
- quét lại sát nhau: khối AI THẬT SỰ ĐANG CẦM COIN không ghi "gần như đứng yên" như kết luận;
- tiềm năng: "N ảnh chụp ĐỦ dữ liệu đã lưu (kể cả các lần quét sát nhau)";
- vàng vì số dư ví thường giảm ròng: không có số cả cửa sổ thì giữ câu cũ.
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
    return [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60), start=900000),
            flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60), start=950000),
            flow_row(fw(3), buy=1000, nbuy=4, start=1000),
            flow_row(fw(4), buy=1000, sell=500, nbuy=2, sold_pct=0.5, start=500000),
            flow_row(fw(5), buy=1000, nbuy=2, start=300000),
            flow_row(fw(6), buy=1000, nbuy=2, start=700000),
            flow_row(fw(7), buy=1000, nbuy=2, start=1200000),
            flow_row(fw(8), buy=1000, nbuy=2, start=1500000)]


def _green_g():
    return {"dev_pct": 0.0, "bundle_pct": 1.0, "devbundle_pct": 1.0, "top10_real_pct": 16.7,
            "dev_move": {"status": "yen"}, "bundle_move": {"status": "yen"}, "devbundle_move": {"status": "yen"},
            "groups": [], "data_ok": True, "complete": True, "complete_scans": 1,
            "independent_move": {"status": "yen"}}


def test_green_reason_states_group_threshold_from_cfg(cfg):
    v = hg.verdict(_green_g(), cfg)
    assert v["level"] == "xanh"
    assert "không thấy nhóm cùng chủ cầm từ 8% tổng cung trở lên" in v["line"]
    assert "nhóm lớn cùng chủ" not in v["line"]
    cfg.verdict_yellow_group_pct = 6.5
    v2 = hg.verdict(_green_g(), cfg)
    assert v2["level"] == "xanh" and "cầm từ 6.5% tổng cung trở lên" in v2["line"]


def test_short_pair_block_does_not_conclude_standing_still(cfg):
    rows = _rows()
    _run(cfg, [snap(_holders(), 0)], rows)
    again, _ = _run(cfg, [snap(_holders(), 0), snap(_holders(), M13)], rows)
    t = "\n".join(hg.group_lines(again))
    ai = t.split("[GOM HAY XẢ")[0]
    assert again["flow_analysis"]["short_pair"] is True
    assert "gần như đứng yên" not in ai
    assert "chưa xét biến động số dư (hai lần quét chỉ cách 13 phút, chưa đủ 2 giờ để kết luận gom hay xả" in ai
    assert "ảnh chụp ĐỦ dữ liệu đã lưu (kể cả các lần quét sát nhau)" in t
    assert "lần quét đã lưu;" not in t


def test_move_str_short_pair_without_seconds():
    m = {"series_pct": [1.0, 1.0], "net_pct": 0.0, "last_pct": 0.0, "status": "yen"}
    s = hg._move_str(m, True, None)
    assert s.startswith("chưa xét biến động số dư (hai lần quét quá sát nhau")
    assert "gần như đứng yên" not in s
    assert hg._move_str(m) == "gần như đứng yên (+0.00% qua 2 lần quét, khoảng mới nhất +0.00%)"


def test_behavior_note_counts_saved_snapshots():
    b = {"held_s": None, "held_atleast": False, "sold_from_peak_pct": 0.0, "scans": 3}
    assert hg.behavior_notes(b) == [
        "đã giảm 0.0% so với đỉnh trong 3 ảnh chụp ĐỦ dữ liệu đã lưu (kể cả các lần quét sát nhau)"]


def test_yellow_net_decline_without_window_keeps_old_wording(cfg):
    from test_v141 import _g
    v = hg.verdict(_g(), cfg, False, -7.7113)
    assert v["level"] == "vang"
    assert v["line"].startswith("🟡 Vàng: Không thấy cờ đỏ, nhưng số dư ví thường đang giảm ròng (-7.71% supply)")
