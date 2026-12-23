"""Test v1.4.3 r3: thứ tự tra lịch sử, liệt kê mọi nhóm đang gom, hành vi trên coin, lưu danh sách GMGN.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import json

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, gm_row, snap
from test_v143 import _holders, _run, flow_row


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c


class OrderGetter(Getter):
    def __init__(self, holders, wallets=None):
        super().__init__(holders=holders, wallets=wallets or {})
        self.wallet_calls = []

    def __call__(self, url):
        if "walletNew" in url:
            self.wallet_calls.append(url)
        return super().__call__(url)


def _order_scenario():
    # 3 nhóm: A (fw1,2) lớn đứng yên; B (fw3,4) vừa đứng yên; C (fw5,6) nhỏ ĐANG GOM.
    # ví đứng riêng: fw7 đang gom, fw8 đứng yên.
    groups = [(1, 2, 60, 90000), (3, 4, 61, 60000), (5, 6, 62, 20000)]
    before, after, rows = {}, {}, []
    for a, b, f, amt in groups:
        before[fw(a)] = before[fw(b)] = amt
        after[fw(a)] = after[fw(b)] = amt
        rows += [gm_row(fw(a), funder=fw(f)), gm_row(fw(b), funder=fw(f))]
    after[fw(5)] += 30000
    before[fw(7)] = after[fw(7)] = 50000
    after[fw(7)] += 20000
    before[fw(8)] = after[fw(8)] = 40000
    rows += [gm_row(fw(7)), gm_row(fw(8))]
    return [snap(before, 0), snap(after, 6)], rows


def test_lookup_order_accum_groups_then_groups_then_accum_wallets(cfg):
    entries, rows = _order_scenario()
    getter = OrderGetter(rows)
    g = ht.run_groups(None, cfg, "VIDU", "mint", entries, set(), {}, getter=getter)
    order = g["flow_analysis"]["lookup_order"]
    first_wallet = [ms[0] for ms in order]
    pos = {}
    for n, ms in enumerate(order):
        for w in ms:
            pos[w] = n
    assert pos[fw(5)] < pos[fw(1)] < pos[fw(7)]      # nhóm đang gom trước nhóm khác trước ví đứng riêng đang gom
    assert pos[fw(3)] < pos[fw(7)]
    assert pos[fw(7)] < pos[fw(8)]                   # ví đứng riêng đang gom trước phần còn lại
    assert len(getter.wallet_calls) <= cfg.track_max_lookups == 12
    assert first_wallet


def test_potential_lists_every_accumulating_group_before_wallets(cfg):
    # nhiều ví đứng riêng đang gom + một nhóm nhỏ đang gom
    before, after, rows = {}, {}, []
    for i in range(10, 26):
        before[fw(i)] = 10000 + i * 100
        after[fw(i)] = before[fw(i)] + 5000
        rows.append(gm_row(fw(i)))
    before[fw(1)] = before[fw(2)] = 3000
    after[fw(1)] = after[fw(2)] = 6000
    rows += [gm_row(fw(1), funder=fw(60)), gm_row(fw(2), funder=fw(60))]
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    lines = hg.group_lines(g)
    a = lines.index("  [TIỀM NĂNG NHÓM ĐANG GOM - chỉ để tham khảo]:")
    b = lines.index("  [TÓM TẮT]:")
    sec = lines[a + 1:b]
    gi = [n for n, x in enumerate(sec) if "Nhóm cùng nguồn tiền" in x]
    wi = [n for n, x in enumerate(sec) if x.startswith("  - Ví")]
    assert len(gi) == 1 and wi and gi[0] < min(wi)
    assert any("ví đứng riêng đang gom nhỏ hơn" in x for x in sec)


def test_behavior_from_scans_when_wallet_history_missing(cfg):
    # ví tăng rồi giảm nhẹ: đỉnh ở lần 2; không có số liệu ví GMGN
    h1 = _holders(**{fw(1): 10000})
    h2 = _holders(**{fw(1): 30000})
    h3 = _holders(**{fw(1): 36000})
    rows = [gm_row(fw(1))]
    g, _ = _run(cfg, [snap(h1, 0), snap(h2, 24 * 8), snap(h3, 24 * 10)], rows)
    e = [x for x in g["flow_analysis"]["accum"] if x["members"] == [fw(1)]]
    assert e, "ví fw(1) phải được coi là đang gom"
    b = e[0]["behavior"]
    assert b["sold_from_peak_pct"] == pytest.approx(0.0)
    assert b["held_atleast"] and b["held_s"] == pytest.approx(24 * 10 * 3600)
    text = "\n".join(hg.group_lines(g))
    assert "lịch sử lời/lỗ: chưa đủ dữ liệu" in text
    assert "giữ ít nhất 10.0 ngày (từ lần quét đã lưu đầu tiên)" in text  # r4: ghi nguồn
    assert "hành vi: giữ lâu, chưa bán" in text


def test_behavior_sold_from_peak(cfg):
    b = hg.coin_behavior([fw(1)], [{"complete": True, "holders": {fw(1): 100}, "timestamp_utc": "2026-01-01T00:00:00+00:00"},
                                   {"complete": True, "holders": {fw(1): 70}, "timestamp_utc": "2026-01-03T00:00:00+00:00"}],
                         {"holders": {fw(1): 70}, "timestamp_utc": "2026-01-03T00:00:00+00:00"}, {})
    assert b["sold_from_peak_pct"] == pytest.approx(30.0)
    assert any("đã bán bớt 30.0% từ đỉnh" in n for n in hg.behavior_notes(b))


def test_gmgn_holder_list_saved_and_reused_offline(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=3), flow_row(fw(2), buy=0, tin=5000)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)
    saved = cfg.data_dir / "VIDU" / hg.GMGN_SAVED_FILE
    assert saved.exists()
    d = json.loads(saved.read_text())
    assert d["holders"][fw(1)]["buy_amount_cur"] == 1000 and d["n_rows"] == 2
    assert "native_transfer" not in json.dumps(d)
    # lần sau GMGN lỗi: dùng danh sách đã lưu
    g2 = ht.run_groups(None, cfg, "VIDU", "mint", [snap(_holders(), 6)], set(), {}, getter=Getter(fail=True))
    text = "\n".join(hg.group_lines(g2))
    assert "dùng danh sách GMGN đã lưu" in text
    assert "GMGN: mua thêm" in text and "nhận chuyển vào, không tự mua" in text
