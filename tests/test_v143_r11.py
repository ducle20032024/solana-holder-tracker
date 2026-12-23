"""Test v1.4.3 r11: câu 'Không bật cảnh báo xả' ghi đúng lý do; nhãn hiển thị tiềm năng theo lời/lỗ đã chốt
khi ví ít giao dịch và không có tỷ lệ thắng; phần trăm 'đã chuyển đi' trên 100% lượng đã mua.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import holder_groups as hg
import holder_tracker as ht
from test_accumulation import chain3, _dump_changes, wallet, base_holders  # noqa: F401
from test_groups import fw, snap
from test_v143 import _holders, _run, flow_row
from test_v143_r4 import _wallet_cache

import pytest


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    return c


# ---------------- 1. câu "Không bật cảnh báo xả" ----------------
def _no_dump_changes():
    a = wallet(5)
    hs = base_holders()
    return [{}, {}, {a: hs[a] + 1000}]   # số dư ví thường tăng


def test_no_warning_price_not_risen_but_net_down(cfg):
    tr = ht.analyze_trend(chain3(_dump_changes(), prices=(1.0, 1.0, 0.9804)), {}, cfg)
    assert not tr["dist_warning"] and tr["last"]["net_pct"] < 0
    s = tr["dist_status"]
    assert s.startswith("Không bật cảnh báo xả: giá khoảng mới nhất thay đổi -1.96%, chưa tăng đủ ngưỡng 5%")
    assert "VÀ" in s and "hoặc" not in s
    assert f"Số dư ví thường khoảng này: {tr['last']['net_pct']:+.2f}% supply." in s
    assert "không giảm ròng" not in s
    assert s in tr["conclusion"]


def test_no_warning_price_risen_but_net_not_down(cfg):
    tr = ht.analyze_trend(chain3(_no_dump_changes(), prices=(1.0, 1.0, 1.10)), {}, cfg)
    assert not tr["dist_warning"] and tr["last"]["net_pct"] > 0
    s = tr["dist_status"]
    assert "đã tăng đủ ngưỡng 5%" in s and "không giảm ròng" in s and "chưa tăng đủ" not in s
    assert "hoặc" not in s


def test_no_warning_both_fail(cfg):
    tr = ht.analyze_trend(chain3(_no_dump_changes(), prices=(1.0, 1.0, 1.01)), {}, cfg)
    assert not tr["dist_warning"]
    s = tr["dist_status"]
    assert "chưa tăng đủ ngưỡng 5%" in s and "không giảm ròng" in s and "hoặc" not in s


def test_warning_condition_unchanged(cfg):
    tr = ht.analyze_trend(chain3(_dump_changes(), prices=(1.0, 1.0, 1.05)), {}, cfg)
    assert tr["dist_warning"] and tr["dist_status"] == ht.MSG_DIST_WARN


def test_old_ambiguous_sentence_gone():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "holder_tracker.py").read_text(encoding="utf-8")
    assert "giá chưa tăng đủ ngưỡng hoặc số dư ví thường không giảm ròng" not in src


# ---------------- 2. tiềm năng theo lời/lỗ đã chốt khi ít giao dịch ----------------
def _tr(stats, cfg=None):
    cfg = cfg or ht.Config()
    ws = [fw(1)]
    return hg.track_record({"members": ws}, {fw(1): 100}, stats, {}, set(), cfg)


def test_few_trades_negative_realized_shows_loss():
    tr = _tr({fw(1): {"winrate": None, "realized_profit_30d": -1628831, "buy_30d": 0, "sell_30d": 1}})
    assert tr["status"] == "chua_du"                 # đầu vào kết luận không đổi
    assert tr["display_status"] == "lo" and hg.track_label(tr) == "lịch sử lỗ"
    assert "chưa đủ dữ liệu" not in tr["notes"]


def test_few_trades_positive_realized_shows_profit():
    tr = _tr({fw(1): {"winrate": None, "realized_profit_30d": 5000, "buy_30d": 1, "sell_30d": 0}})
    assert tr["status"] == "chua_du"
    assert tr["display_status"] == "tiem_nang" and hg.track_label(tr) == "có lịch sử lời"


def test_few_trades_zero_or_missing_realized_stays_insufficient():
    for prof in (0, None):
        tr = _tr({fw(1): {"winrate": None, "realized_profit_30d": prof, "buy_30d": 0, "sell_30d": 0}})
        assert tr["status"] == "chua_du" and tr["display_status"] == "chua_du"
        assert hg.track_label(tr) == "chưa đủ dữ liệu"


def test_few_trades_report_line_and_level_unchanged(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "hd"
    c.labels_dir = tmp_path / "lb"
    before = _holders(**{fw(1): 20000})
    after = _holders(**{fw(1): 30000})
    rows = [flow_row(fw(i), buy=1000, nbuy=3, start=1000 + i * 100000) for i in range(1, 9)]
    _wallet_cache(c, {fw(1): {"winrate": None, "realized_profit_30d": -1628831, "buy_30d": 0, "sell_30d": 1}})
    g, _ = _run(c, [snap(before, 0), snap(after, 6)], rows)
    text = "\n".join(hg.group_lines(g))
    line = [x for x in text.splitlines() if "Ví độc lập" in x and "(đang gom theo" in x]
    assert line and "): lịch sử lỗ (" in line[0] and "chưa đủ dữ liệu" not in line[0]
    ents = [e for e in g["flow_analysis"]["entities"] if fw(1) in e["members"]]
    assert ents and ents[0]["kind"] == "wallet"
    assert g["verdict"]["level"] in ("do", "vang", "xanh")


# ---------------- 3. phần trăm đã chuyển đi trên 100% ----------------
def test_transfer_out_over_100pct_uses_buy_plus_transfer_in():
    lab = hg.flow_label(hg.parse_flow(flow_row(fw(1), buy=16940, nbuy=2, sell=2880, sold_pct=0.17,
                                               tin=10_280_000, tout=4_910_000)))
    assert lab["code"] == "ban_bot"
    d = hg.flow_detail(lab)
    assert "28984%" not in d
    assert "đã chuyển đi 4.91M (48% lượng đã mua cộng nhận chuyển vào)" in d


def test_transfer_out_over_100pct_without_transfer_in_drops_percent():
    lab = hg.flow_label(hg.parse_flow(flow_row(fw(1), buy=1000, nbuy=2, sold_pct=0.2, tout=3000)))
    d = hg.flow_detail(lab)
    assert "300%" not in d and "đã chuyển đi 3.00K" in d


def test_transfer_out_under_100pct_unchanged():
    lab = hg.flow_label(hg.parse_flow(flow_row(fw(1), buy=1000, nbuy=2, sold_pct=0.2, tout=240)))
    assert "(24% lượng đã mua)" in hg.flow_detail(lab)
