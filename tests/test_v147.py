"""Tests for v1.4.7 (wording only, colours and action codes unchanged):
- baton 31/12: quick conclusion said "số dư ví thường giảm ròng theo cả cửa sổ" while the window was +1.01% and the
  latest interval -0.07% (inside the 0.15% noise band); the same sentence then said "không giảm ròng".
- baton 31/12: chase text "giá đã tăng mạnh (+0.87% khoảng mới nhất / +73.20% cả cửa sổ)" -> say the window rose strongly.
- Trend line "hạng 1–50: a -> b" -> "các ví đang ở hạng 1–50: a -> b" (cohort of wallets now ranked 1-50).
Synthetic dicts only, no network."""

import holder_groups as hg
import holder_tracker as ht
from test_v143_r19 import OLD, _g
from test_v144 import _base_item
from test_v145 import _green_item, _set_prices

import pytest


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def _verdict(cfg, window_net, last_net):
    g, tr = _g(window_net=window_net, last_net=last_net)
    ht.add_trend_context(g, tr, cfg, False, min(window_net, last_net))
    return g["verdict"]


def test_version_is_147():
    assert ht.VERSION == "1.4.8"


def test_baton_window_up_latest_noise_drop_not_called_window_drop(cfg):
    v = _verdict(cfg, 1.0137, -0.0695)
    assert v["level"] == "vang"
    assert OLD not in v["line"]
    assert "số dư ví thường giảm nhẹ trong vùng nhiễu (khoảng mới nhất -0.07%, cả cửa sổ +1.01%)" in v["line"]


def test_window_noise_drop_latest_up_not_called_net_drop(cfg):
    v = _verdict(cfg, -0.07, 0.30)
    assert OLD not in v["line"]
    assert "giảm nhẹ trong vùng nhiễu (cả cửa sổ -0.07%)" in v["line"]


def test_window_flat_latest_real_drop_names_latest_interval(cfg):
    v = _verdict(cfg, 0.40, -0.80)
    assert OLD not in v["line"]
    assert "số dư ví thường giảm ròng ở khoảng mới nhất" in v["line"]
    assert "(-0.80%), cả cửa sổ không giảm (+0.40%)" in v["line"]


def test_real_window_drop_keeps_old_wording(cfg):
    v = _verdict(cfg, -3.64, -0.5)
    assert OLD in v["line"]
    # r19 case (window down, latest up) unchanged
    v2 = _verdict(cfg, -3.6435785, 0.5377737)
    assert "cả cửa sổ 15/12 20:45 -> 23/12 14:28 giảm ròng -3.64%" in v2["line"]


def test_chase_text_when_only_window_rose_strongly():
    act = ht.compute_action_conclusion(_set_prices(_green_item(), 0.87, 73.20))
    assert act["action_code"] == "chua_vao" and act["action_color"] == "vang"
    assert "giá cả cửa sổ đã tăng mạnh (+73.20%), khoảng mới nhất +0.87%" in act["action_text"]
    assert "giá đã tăng mạnh (+0.87% khoảng mới nhất" not in act["action_text"]


def test_chase_text_when_latest_rose_strongly_unchanged():
    act = ht.compute_action_conclusion(_set_prices(_green_item(), 33.30, 27.23))
    assert act["action_code"] == "chua_vao"
    assert "giá đã tăng mạnh (+33.30% khoảng mới nhất / +27.23% cả cửa sổ)" in act["action_text"]


def test_trend_line_names_current_top_1_50_cohort():
    item = _set_prices(_green_item(), 5.0, 10.0)
    act = ht.compute_action_conclusion(item)
    assert "các ví đang ở hạng 1–50: " in act["trend_text"]
    assert "(hạng 1–50" not in act["trend_text"]

@pytest.mark.parametrize("window_net", [-0.07, -0.15])
def test_window_noise_drop_latest_real_drop_names_latest_interval(cfg, window_net):
    v = _verdict(cfg, window_net, -3.00)
    assert v["level"] == "vang"
    assert OLD not in v["line"]
    expected = (f"số dư ví thường giảm ròng ở khoảng mới nhất 23/12 08:02 -> 14:28 (-3.00%); "
                f"cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu ({window_net:+.2f}%)")
    assert expected in v["line"]
    assert "cả cửa sổ không giảm" not in v["line"]
    assert v["yellow"] == ["không thấy cờ đỏ, nhưng " + expected]
    assert v["red"] == []


@pytest.mark.parametrize("window_net,last_net,expected", [
    (-0.15, -0.07, "số dư ví thường giảm nhẹ trong vùng nhiễu (cả cửa sổ -0.15%, khoảng mới nhất -0.07%)"),
    (1.01, -0.15, "số dư ví thường giảm nhẹ trong vùng nhiễu (khoảng mới nhất -0.15%, cả cửa sổ +1.01%)"),
    (1.01, -0.1501, "số dư ví thường giảm ròng ở khoảng mới nhất 23/12 08:02 -> 14:28 (-0.15%), cả cửa sổ không giảm (+1.01%)"),
    (-0.1501, -3.00, OLD),
    (-0.1501, -0.07, OLD),
    (-0.1501, 0.30, "cả cửa sổ 15/12 20:45 -> 23/12 14:28 giảm ròng -0.15%, còn khoảng mới nhất 23/12 08:02 -> 14:28 tăng +0.30%"),
])
def test_window_noise_boundaries(cfg, window_net, last_net, expected):
    v = _verdict(cfg, window_net, last_net)
    assert v["level"] == "vang"
    assert v["line"].startswith("🟡 Vàng: Không thấy cờ đỏ, nhưng " + expected + ".")


@pytest.mark.parametrize("window_net", [0.0, -0.0])
@pytest.mark.parametrize("last_net,expected", [
    (-3.00, "số dư ví thường giảm ròng ở khoảng mới nhất 23/12 08:02 -> 14:28 (-3.00%), cả cửa sổ không giảm (+0.00%)"),
    (-0.07, "số dư ví thường giảm nhẹ trong vùng nhiễu (khoảng mới nhất -0.07%, cả cửa sổ +0.00%)"),
])
def test_window_exactly_zero_is_not_a_drop(cfg, window_net, last_net, expected):
    v = _verdict(cfg, window_net, last_net)
    assert v["level"] == "vang"
    assert v["line"].startswith("🟡 Vàng: Không thấy cờ đỏ, nhưng " + expected + ".")
    assert "cả cửa sổ chỉ giảm nhẹ" not in v["line"]


@pytest.mark.parametrize("window_net,last_net", [(-0.07, -0.05), (-0.15, -0.15), (-0.10, -0.15)])
def test_both_intervals_inside_noise(cfg, window_net, last_net):
    v = _verdict(cfg, window_net, last_net)
    assert v["level"] == "vang"
    assert OLD not in v["line"]
    expected = f"số dư ví thường giảm nhẹ trong vùng nhiễu (cả cửa sổ {window_net:+.2f}%, khoảng mới nhất {last_net:+.2f}%)"
    assert expected in v["line"]
    assert v["yellow"] == ["không thấy cờ đỏ, nhưng " + expected]


def test_two_snapshot_window_noise_and_real_window_drop(cfg):
    for wn, expected in [
        (-0.15, "số dư ví thường giảm nhẹ trong vùng nhiễu (cả cửa sổ -0.15%)"),
        (-0.1501, OLD),
    ]:
        g, tr = _g(window_net=wn, last_net=wn)
        tr["last"]["from"] = tr["window"]["from"]
        ht.add_trend_context(g, tr, cfg, False, wn)
        assert g["verdict"]["level"] == "vang"
        assert g["verdict"]["line"].startswith("🟡 Vàng: Không thấy cờ đỏ, nhưng " + expected + ".")


@pytest.mark.parametrize("last_price,window_price,expected", [
    (15.0, 30.0, "giá cả cửa sổ đã tăng mạnh (+30.00%), khoảng mới nhất +15.00%, chờ chỉnh để tránh mua đuổi"),
    (15.01, 30.0, "giá đã tăng mạnh (+15.01% khoảng mới nhất / +30.00% cả cửa sổ), chờ chỉnh để tránh mua đuổi"),
    (15.0, 25.01, "giá cả cửa sổ đã tăng mạnh (+25.01%), khoảng mới nhất +15.00%, chờ chỉnh để tránh mua đuổi"),
    (1.0, 25.01, "giá cả cửa sổ đã tăng mạnh (+25.01%), khoảng mới nhất +1.00%, chờ chỉnh để tránh mua đuổi"),
    (15.0, 25.0, None),
    (1.0, 25.0, None),
    (0.0, 25.01, None),
    (0.001, 30.0, "giá cả cửa sổ đã tăng mạnh (+30.00%), khoảng mới nhất +0.001%, chờ chỉnh để tránh mua đuổi"),
])
def test_chase_text_at_price_boundaries(last_price, window_price, expected):
    act = ht.compute_action_conclusion(_set_prices(_green_item(), last_price, window_price))
    if expected is None:
        assert act["action_code"] == "vao" and act["action_color"] == "xanh"
        assert "tăng mạnh" not in act["action_text"]
    else:
        assert act["action_code"] == "chua_vao" and act["action_color"] == "vang"
        assert expected in act["action_text"]


def test_two_snapshot_trend_line_names_current_top_1_50_cohort():
    item = _green_item(chain_len=2, top50_series=(40.0, 42.0))
    act = ht.compute_action_conclusion(_set_prices(item, 5.0, 5.0))
    assert "các ví đang ở hạng 1–50: 40.00% -> 42.00%, +2.00%" in act["trend_text"]
    assert "(hạng 1–50" not in act["trend_text"]
    plain = _base_item(chain_len=2, top50_series=(40.0, 39.0))
    summary = ht._fmt_numbers_summary(plain["trend"], plain["trend"]["bands"][0])
    assert "các ví đang ở hạng 1–50: 40.00% -> 39.00%, -1.00%" in summary


@pytest.mark.parametrize("window_net,last_net,expected", [
    (-0.001, -3.00, "cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu (-0.001%)"),
    (1.01, -0.001, "giảm nhẹ trong vùng nhiễu (khoảng mới nhất -0.001%, cả cửa sổ +1.01%)"),
    (-0.001, 0.30, "giảm nhẹ trong vùng nhiễu (cả cửa sổ -0.001%)"),
    (-0.001, -0.002, "giảm nhẹ trong vùng nhiễu (cả cửa sổ -0.001%, khoảng mới nhất -0.002%)"),
    (0.001, -3.00, "cả cửa sổ không giảm (+0.001%)"),
    (0.001, -0.07, "cả cửa sổ +0.001%"),
    (-1e-12, -3.00, "cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu (-<0.000001%)"),
])
def test_new_window_phrases_show_tiny_nonzero_values(cfg, window_net, last_net, expected):
    v = _verdict(cfg, window_net, last_net)
    assert v["level"] == "vang"
    opening = v["line"].split(". ")[0]
    assert expected in opening
    assert "-0.00%" not in opening and "+0.00%" not in opening
    assert all(OLD not in x for x in v["red"] + v["yellow"])


def test_wording_pct_normalizes_negative_zero():
    assert hg._wording_pct(-0.0) == "+0.00"
    assert hg._wording_pct(0.0) == "+0.00"
