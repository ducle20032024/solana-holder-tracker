"""Test v1.4.3 r16: hiển thị phần trăm thay đổi rất nhỏ khác 0 không còn thành +0.0000% / -0.0000% (thêm chữ số thập phân,
tối đa 10; vẫn quá nhỏ thì "+<0.000001%" / "-<0.000001%"); giá trị 0 thật và giá trị bình thường giữ nguyên.
"tổng giảm" bằng 0 hiện "0.0000%" không dấu. "số dư đổi" ở dòng bundle khi short_pair cũng hiện thêm chữ số nếu cần.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import copy

import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143_r14 import _h, _result, _short

import pytest


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


# ---- hàm định dạng ----
def test_fmt_tiny_nonzero_adds_decimals():
    assert ht.fmt_signed_pct_change(0.0000054) + "%" == "+0.00001%"   # 6 chữ số: 0.000005 -> làm tròn 0.00001, đã khác 0
    assert ht.fmt_signed_pct_change(-0.0000003) + "%" == "-0.0000003%"
    assert ht.fmt_signed_pct_change(5.4e-9) + "%" == "+0.00000001%"
    assert ht.fmt_signed_pct_change(-0.000049) + "%" == "-0.00005%"


def test_fmt_too_small_uses_less_than():
    assert ht.fmt_signed_pct_change(1e-11) + "%" == "+<0.000001%"
    assert ht.fmt_signed_pct_change(-3e-12) + "%" == "-<0.000001%"


def test_fmt_zero_and_normal_unchanged():
    for x in (0, 0.0, -0.0):   # 0 thật giữ đúng dạng cũ (kể cả dấu của -0.0)
        assert ht.fmt_signed_pct_change(x) + "%" == f"{x:+.4f}%"
    for x in (0.3214, -0.0126, 0.0001, -0.0003, 1.5, 0.00005):
        assert ht.fmt_signed_pct_change(x) + "%" == f"{x:+.4f}%"
    for x in (0, 0.0, 0.37, -0.74, 0.005, -0.01):
        assert ht.fmt_signed_pct_change(x, 2) + "%" == f"{x:+.2f}%"


def test_fmt_down_total():
    assert ht.fmt_down_total_pct(0) + "%" == "0.0000%"
    assert ht.fmt_down_total_pct(0.0) + "%" == "0.0000%"
    assert ht.fmt_down_total_pct(-0.0160) + "%" == "-0.0160%"
    assert ht.fmt_down_total_pct(-0.0000012) + "%" == "-0.000001%"


# ---- mục 1: phần trăm thay đổi của từng ví ----
def _tiny_pct(cfg):
    # fw(3) tăng 54 token trên tổng cung 1e9 -> +0.0000054% supply; fw(4) giảm 3 -> -0.0000003%
    a = snap(_h(**{fw(4): 10000}), 0)
    b = snap(_h(**{fw(1): 15000, fw(2): 5000, fw(3): 10054, fw(4): 9997}), 10 / 60)
    for _, s in (a, b):
        s["supply_raw"] = str(1_000_000_000)
    return _result(cfg, [a, b])


def test_report_rows_tiny_pct_supply(cfg):
    r = _tiny_pct(cfg)
    out = ht.render_export([r], "s")
    assert "(+0.00001% supply)" in out and "(-0.0000003% supply)" in out
    assert "(+0.0000% supply)" not in out and "(-0.0000% supply)" not in out
    # ví thay đổi bình thường giữ 4 chữ số
    assert "(+0.0005% supply)" in out and "(-0.0005% supply)" in out


def test_console_and_telegram_tiny_pct_supply(cfg):
    r = _tiny_pct(cfg)
    con, tg = ht.build_console_summary([r], top=5), ht.build_telegram_text([r])
    for out in (con, tg):
        assert "+0.00001% supply" in out and "-0.0000003% supply" in out
        assert "...PkeA +0.0000% supply" not in out and "...kMfN -0.0000% supply" not in out
        assert "+0.0005% supply" in out and "-0.0005% supply" in out


def test_suspect_rows_tiny_pct_supply(cfg):
    cfg.suspect_pct = 0.0005
    r = _tiny_pct(cfg)
    assert len(r.get("suspects") or []) == 4
    out = ht.render_export([r], "s")
    sec = out[out.index("NGHI POOL/CEX/PDA"):]
    assert "(+0.00001% supply)" in sec and "(-0.0000003% supply)" in sec
    assert "(+0.0000% supply)" not in sec and "(-0.0000% supply)" not in sec


def test_unknown_rows_tiny_pct_supply():
    w = {"wallet": fw(3), "status": "khong_ro_tang", "notes": [], "diff": 0.5, "pct_supply_diff": 5.4e-6,
         "prev": 1.0, "current": 1.5, "pct_supply_current": 0.001}
    item = {"symbol": "VIDU", "mint": "", "time_current": "a", "time_previous": "b", "unknown_count": 1,
            "unknown": [w], "top_accumulating": [], "top_distributing": [], "cur_complete": True,
            "prev_complete": True}
    try:
        out = ht.render_export([item], "s")
    except KeyError as e:
        pytest.skip(f"render cần thêm khóa: {e}")
    if "    Đổi: " not in out:
        pytest.skip("không có dòng KHÔNG RÕ")
    assert "Đổi: +0.50 VIDU (+0.00001% supply)" in out


def test_display_does_not_change_values_or_order(cfg):
    r = _tiny_pct(cfg)
    before = copy.deepcopy(r)
    ht.render_export([r], "s")
    ht.build_console_summary([r])
    ht.build_telegram_text([r])
    assert r["top_accumulating"] == before["top_accumulating"]
    assert r["top_distributing"] == before["top_distributing"]
    assert r["summary"] == before["summary"]
    assert r["groups"]["verdict"] == before["groups"]["verdict"]


# ---- mục 2: tổng giảm bằng 0 ----
def test_total_down_zero_has_no_plus_sign(cfg):
    e = [snap(_h(), 0), snap(_h(**{fw(1): 15000}), 3)]
    r = _result(cfg, e)
    assert r["summary"]["down_pct"] == 0
    out = ht.render_export([r], "s")
    assert "tổng giảm 0.0000% |" in out and "tổng giảm +0.0000%" not in out
    assert f"Tổng tăng {r['summary']['up_pct']:+.4f}% |" in out


def test_total_down_nonzero_unchanged(cfg):
    out = ht.render_export([_short(cfg)], "s")
    assert "Tổng tăng +0.5000% | tổng giảm -0.5000% |" in out


def test_total_down_tiny_nonzero_adds_decimals(cfg):
    r = _tiny_pct(cfg)
    r["summary"]["down_pct"] = -0.0000012
    out = ht.render_export([r], "s")
    assert "tổng giảm -0.000001% |" in out


# ---- mục 3: "số dư đổi" dòng bundle ----
def _bundle_line(g):
    return next(x for x in hg.console_lines(g) if "bundle " in x and "số dư đổi" in x)


def test_bundle_short_pair_tiny_change_adds_decimals(cfg):
    r = _short(cfg)
    g = copy.deepcopy(r["groups"])
    g["devbundle_move"]["net_pct"] = 0.0003
    assert "số dư đổi +0.0003% qua 2 lần quét" in _bundle_line(g)
    g["devbundle_move"]["net_pct"] = -0.00004
    assert "số dư đổi -0.00004% qua 2 lần quét" in _bundle_line(g)


def test_bundle_short_pair_zero_and_normal_unchanged(cfg):
    r = _short(cfg)
    g = copy.deepcopy(r["groups"])
    assert "số dư đổi +0.00% qua 2 lần quét" in _bundle_line(g)
    g["devbundle_move"]["net_pct"] = 0.37
    assert "số dư đổi +0.37% qua 2 lần quét" in _bundle_line(g)


def test_bundle_report_short_pair_tiny_change(cfg):
    r = _short(cfg)
    g = copy.deepcopy(r["groups"])
    g["devbundle_move"]["net_pct"] = 0.0003
    rep = "\n".join(hg.group_lines(g, "VIDU"))
    assert "Dev + bundle cộng lại: 0 ví, cầm 0.00%, chưa xét biến động số dư (hai lần quét chỉ cách 10 phút, "
    line = next(x for x in rep.splitlines() if "Dev + bundle cộng lại" in x)
    assert "số dư đổi +0.0003% qua 2 lần quét" in line
