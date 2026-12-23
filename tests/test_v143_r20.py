"""Test v1.4.3 r20 (chỉ đổi chữ): câu mở đầu kết luận "Không thấy cờ đỏ, nhưng cả cửa sổ ... giảm ròng ...,
nhưng khoảng mới nhất ... tăng ..." đổi "nhưng" thứ hai thành "còn". Áp dụng cho console Kết luận, export
KẾT LUẬN NHANH, KẾT LUẬN và Telegram. PENGUIN (lý do khác) giữ nguyên. Chỉ dữ liệu giả / dict dựng sẵn, không mạng."""
import holder_tracker as ht
from test_v143_r19 import OLD, _g, _verdict

import pytest

NEW = ("🟡 Vàng: Không thấy cờ đỏ, nhưng cả cửa sổ 15/12 20:45 -> 23/12 14:28 giảm ròng -3.64%, "
       "còn khoảng mới nhất 23/12 08:02 -> 14:28 tăng +0.54%.")


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def test_opening_uses_con_not_second_nhung(cfg):
    v = _verdict(cfg)["verdict"]
    assert v["level"] == "vang"
    assert v["line"].startswith(NEW)
    assert v["line_ref"].startswith(NEW)
    assert "nhưng khoảng mới nhất" not in v["line"]
    assert v["line"].count("nhưng") == 1
    assert OLD not in v["line"]


def test_outputs_console_export_telegram_use_con(cfg):
    g = _verdict(cfg)
    line = g["verdict"]["line_ref"]
    # console và Telegram dùng cùng line_ref của verdict; kiểm tra trực tiếp chuỗi kết luận
    assert "còn khoảng mới nhất 23/12 08:02 -> 14:28 tăng +0.54%" in line
    # export KẾT LUẬN / KẾT LUẬN NHANH và Telegram dùng cùng line_ref; báo cáo thật kiểm tra bằng replay vòng 20.


def test_penguin_style_reason_unchanged(cfg):
    g, tr = _g()
    g["top10_real_pct"] = 30.5
    ht.add_trend_context(g, tr, cfg, False, -0.43)
    assert g["verdict"]["line"].startswith("🟡 Vàng: Top 10 ví thật cầm 30.5% tổng cung.")
    assert "còn khoảng mới nhất" not in g["verdict"]["line"]


def test_latest_not_up_keeps_old_opening(cfg):
    assert OLD in _verdict(cfg, last_net=-0.5)["verdict"]["line"]
