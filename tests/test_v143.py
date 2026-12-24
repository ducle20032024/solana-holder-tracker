"""Test v1.4.3: nhãn gom/xả theo GMGN, tiềm năng nhóm đang gom, 3 dòng tóm tắt, kết luận hai lớp,
cửa sổ có ngày, lịch sử lỗ rõ, phân loại ví bị loại thống nhất.
Chỉ dùng dữ liệu GIẢ (địa chỉ giả từ test_groups), thư mục tạm, không gọi mạng."""
import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, gm_body, gm_row, snap


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c


def flow_row(addr, buy=0, sell=0, nbuy=0, nsell=0, sold_pct=0.0, tin=0, tout=0, funder="", start=1000, **kw):
    r = gm_row(addr, funder=funder, start=start)
    r.update(buy_amount_cur=buy, sell_amount_cur=sell, buy_tx_count_cur=nbuy, sell_tx_count_cur=nsell,
             sell_amount_percentage=sold_pct, history_transfer_in_amount=tin, history_transfer_out_amount=tout,
             last_active_timestamp=start + 10)
    r.update(kw)
    return r


def lab(**kw):
    return hg.flow_label(hg.parse_flow(flow_row(fw(1), **kw)))


# ---------------- phân tích số liệu ----------------
def test_parse_keeps_flow_fields_defensively():
    rows = [flow_row(fw(1), buy="100", sell=None, nbuy="x", sold_pct="0.2", tin=-5),
            gm_row(fw(2))]
    p = hg.parse_gmgn_holders(gm_body(rows))
    a = p[fw(1)]
    assert a["buy_amount_cur"] == 100.0 and a["sell_amount_cur"] is None and a["buy_tx_count_cur"] is None
    assert a["sell_amount_percentage"] == 0.2 and a["history_transfer_in_amount"] is None
    assert a["funder"] is None and a["start"] == 1000          # trường cũ vẫn giữ
    assert p[fw(2)]["has_flow"] is False and p[fw(2)]["buy_amount_cur"] is None
    assert hg.flow_label(p[fw(2)])["code"] == "chua_ro"


def test_saved_scale_is_fraction():
    # sell_amount_percentage trên dữ liệu GMGN đã lưu nằm trong 0..1 -> 10% = 0.10
    assert hg.FLOW_SOLD_MIN == 0.10 and hg.FLOW_OUT_MIN == 0.30


# ---------------- từng nhãn ----------------
def test_label_transfer_in_not_bought_is_never_gom():
    x = lab(buy=0, sell=0, tin=240000000)
    assert x["code"] == "nhan_chuyen" and x["text"] == "nhận chuyển vào, không tự mua"
    assert x["code"] not in hg.FLOW_ACCUM


def test_label_sold_some():
    assert lab(buy=1000, sell=150, nbuy=3, sold_pct=0.15)["code"] == "ban_bot"
    assert lab(buy=1000, sell=100, nbuy=3, sold_pct=0.10)["code"] == "ban_bot"
    assert lab(buy=1000, sell=50, nbuy=3, sold_pct=0.05)["code"] == "mua_them"


def test_label_bought_then_transferred_out_shows_share_and_never_says_xa():
    # giống GSiqvK: mua ~679M, chuyển đi ~609M, bán 0
    x = lab(buy=679069051.83, sell=0, nbuy=8, sold_pct=0, tout=609165097.36)
    assert x["code"] == "chuyen_di"
    t = hg.flow_text(x)
    assert t.startswith("đã mua rồi chuyển bớt đi") and "đã chuyển đi 90% lượng đã mua" in t
    assert "xả" not in t and "chưa bán" not in t
    # chuyển đi ít (< 30%) thì không gắn nhãn này
    assert lab(buy=1000, nbuy=1, tout=200)["code"] == "chua_ban"


def test_label_bought_more_and_bought_not_sold():
    assert lab(buy=1000, nbuy=2, tout=10)["code"] == "mua_them"
    assert lab(buy=1000, nbuy=1, tout=10)["code"] == "chua_ban"


def test_label_unknown_cases():
    assert lab(buy=0, tin=0)["code"] == "chua_ro"
    assert lab(buy=1000, nbuy=0)["code"] == "chua_ro"
    r = flow_row(fw(1), buy=1000, nbuy=2)
    del r["history_transfer_out_amount"]
    assert hg.flow_label(hg.parse_flow(r))["code"] == "chua_ro"


# ---------------- nhóm, ví ngoài danh sách ----------------
def _holders(**kw):
    h = {fw(i): 10000 for i in range(1, 9)}
    h.update(kw)
    return h


def _run(cfg, entries, rows, wallets=None):
    getter = Getter(holders=rows, wallets=wallets or {})
    g = ht.run_groups(None, cfg, "VIDU", "mint", entries, set(), {}, getter=getter)
    return g, getter


def test_group_sums_members_and_reports_coverage(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=1, funder=fw(60)),
            flow_row(fw(2), buy=1000, nbuy=1, funder=fw(60), tout=100)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["flow"]["code"] == "mua_them" and grp["flow"]["n_buy"] == 2 and grp["flow"]["buy"] == 2000
    # nhóm có thành viên ngoài danh sách GMGN
    rows2 = [flow_row(fw(1), buy=1000, nbuy=1, funder=fw(60))]
    g2, _ = _run(cfg, [snap(_holders(), 0)], rows2)
    grp2 = [x for x in g2["groups"] if fw(1) in x["members"]][0]
    assert grp2["flow_cov"] == 1 and len(grp2["members"]) == 2
    text = "\n".join(hg.group_lines(g2))
    assert "GMGN chỉ có 1/2 ví: chưa đủ để gắn nhãn nhóm" in text  # r4: không gắn nhãn nhóm từ một phần ví


def test_group_transferred_out_line_shows_share(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=2, funder=fw(60), tout=500),
            flow_row(fw(2), buy=1000, nbuy=2, funder=fw(60), tout=400)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)
    text = "\n".join(hg.group_lines(g))
    line = [x for x in text.splitlines() if "Nhóm cùng nguồn tiền 2 ví" in x and "GMGN:" in x][0]
    assert "đã mua rồi chuyển bớt đi (đã chuyển đi 45% lượng đã mua)" in line
    assert "xả" not in line


def test_wallet_outside_gmgn_list_is_unknown_with_actual_n(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=2)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)
    text = "\n".join(hg.group_lines(g))
    assert "ngoài danh sách GMGN (1 ví đầu)" in text and "top 100" not in text
    ents = {e["members"][0]: e for e in g["flow_analysis"]["entities"] if e["kind"] == "wallet"}
    assert ents[fw(3)]["flow"] is None


def test_transfer_wording_only_says_xa_when_balance_fell(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=2, tout=600)]
    before = _holders(**{fw(1): 30000})
    after = _holders(**{fw(1): 20000})
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    line = [x for x in "\n".join(hg.group_lines(g)).splitlines() if short_in(x, fw(1)) and "GMGN:" in x][0]
    assert "đã mua rồi chuyển bớt đi (đã chuyển đi 60% lượng đã mua)" in line
    assert "đang xả" in line and "số dư giảm giữa các lần quét" in line
    # số dư không giảm: không có chữ xả trên dòng đó
    g2, _ = _run(cfg, [snap(before, 0), snap(before, 6)], rows)
    line2 = [x for x in "\n".join(hg.group_lines(g2)).splitlines() if short_in(x, fw(1)) and "GMGN:" in x][0]
    assert "chuyển" in line2 and "xả" not in line2


def short_in(line, w):
    return hg.short(w) in line


def test_scan_comparison_wins_when_two_complete_scans(cfg):
    # GMGN nói "mua thêm" nhưng số dư giữa 2 lần quét giảm -> vẫn là đang xả, hiện cả hai, ghi lệch
    rows = [flow_row(fw(1), buy=1000, nbuy=5, sold_pct=0.0)]
    g, _ = _run(cfg, [snap(_holders(**{fw(1): 30000}), 0), snap(_holders(**{fw(1): 10000}), 6)], rows)
    fa = g["flow_analysis"]
    assert fa["has_pair"]
    e = [x for x in fa["entities"] if x["members"] == [fw(1)]][0]
    assert e["flow"]["code"] == "mua_them" and e["move"]["status"] == "xa"
    assert e["accum"] is False and e["agree"] is False
    line = [x for x in "\n".join(hg.group_lines(g)).splitlines() if short_in(x, fw(1)) and "GMGN:" in x][0]
    assert "đang xả" in line and "theo so sánh số dư" in line and "mua thêm" in line and "lệch nhau" in line


def test_labels_do_not_change_verdict(cfg):
    rows_a = [flow_row(fw(i), buy=1000, nbuy=3) for i in range(1, 9)]
    rows_b = [flow_row(fw(i), buy=0, tin=5000) for i in range(1, 9)]
    ga, _ = _run(cfg, [snap(_holders(), 0)], rows_a)
    gb, _ = _run(cfg, [snap(_holders(), 0)], rows_b)
    assert ga["verdict"]["level"] == gb["verdict"]["level"]
    assert ga["verdict"]["line"] == gb["verdict"]["line"]


# ---------------- thứ tự tra lịch sử, tiềm năng ----------------
class OrderGetter(Getter):
    def __init__(self, holders, wallets):
        super().__init__(holders=holders, wallets=wallets)
        self.wallet_calls = []

    def __call__(self, url):
        if "walletNew" in url:
            self.wallet_calls.append(url)
        return super().__call__(url)


def test_accumulating_groups_looked_up_first(cfg):
    # 6 nhóm cùng nguồn tiền; nhóm nhỏ nhất (fw 11,12) đang gom, các nhóm lớn đứng yên
    groups = [(1, 2, 60, 90000), (3, 4, 61, 80000), (5, 6, 62, 70000), (7, 8, 63, 60000),
              (9, 10, 64, 50000), (11, 12, 65, 20000)]
    before, after, rows = {}, {}, []
    for a, b, f, amt in groups:
        before[fw(a)] = before[fw(b)] = amt
        after[fw(a)] = after[fw(b)] = amt
        rows += [gm_row(fw(a), funder=fw(f)), gm_row(fw(b), funder=fw(f))]
    after[fw(11)] += 30000
    cfg.track_max_lookups = 2
    getter = OrderGetter(rows, {})
    g = ht.run_groups(None, cfg, "VIDU", "mint", [snap(before, 0), snap(after, 6)], set(), {}, getter=getter)
    assert len(g["groups"]) == 6
    first = getter.wallet_calls[0]
    assert fw(11) in first or fw(12) in first
    assert len(getter.wallet_calls) <= 2
    small = [x for x in g["groups"] if fw(11) in x["members"]][0]
    assert small["move"]["status"] == "gom"
    assert "vượt giới hạn" not in " ".join(small["track"]["notes"])


def test_potential_clearly_losing_is_not_mixed(cfg):
    # giống nhóm 5,04% của Warren: 0/2 ví lời, lời/lỗ đã chốt cộng lại -$26,882
    before = _holders(**{fw(1): 20000, fw(2): 20000})
    after = dict(before, **{fw(1): 30000})
    rows = [gm_row(fw(1), funder=fw(60)), gm_row(fw(2), funder=fw(60))]
    stats = {fw(1): {"winrate": 0.45, "buy_30d": 10, "sell_30d": 9, "realized_profit_30d": -20000},
             fw(2): {"winrate": 0.4, "buy_30d": 8, "sell_30d": 8, "realized_profit_30d": -6882}}
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows, stats)
    grp = g["groups"][0]
    assert grp["move"]["status"] == "gom"
    assert grp["track"]["status"] == "lo"
    text = "\n".join(hg.group_lines(g))
    assert "lịch sử lẫn lộn" not in text and "lịch sử lỗ" in text
    # r4: in lời/lỗ từng ví thay cho tổng
    assert "-$20,000" in text and "-$6,882" in text and "lời/lỗ đã chốt từng ví" in text
    pot = [e for e in g["flow_analysis"]["accum"] if e["kind"] == "group"][0]
    assert pot["potential"]["status"] == "lo"


def test_missing_history_says_why(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=3)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)   # Getter trả {} cho walletNew -> không có số liệu
    text = "\n".join(hg.group_lines(g))
    assert "TIỀM NĂNG NHÓM ĐANG GOM" in text
    assert "GMGN có số liệu ví nhưng quá ít giao dịch" in text


def test_losing_history_does_not_change_verdict_level(cfg):
    # nhóm cầm >= 8% (ngưỡng "nhóm chuyên xả" -> Đỏ): trạng thái "lo" không được đổi mức so với "trung_tinh" của 1.4.2
    before = _holders(**{fw(1): 50000, fw(2): 45000})
    after = dict(before, **{fw(1): 60000})
    rows = [gm_row(fw(1), funder=fw(60)), gm_row(fw(2), funder=fw(60))]
    losing = {fw(1): {"winrate": 0.45, "buy_30d": 10, "sell_30d": 9, "realized_profit_30d": -20000},
              fw(2): {"winrate": 0.4, "buy_30d": 8, "sell_30d": 8, "realized_profit_30d": -6882}}
    mixed = {fw(1): {"winrate": 0.45, "buy_30d": 10, "sell_30d": 9, "realized_profit_30d": 100},
             fw(2): {"winrate": 0.4, "buy_30d": 8, "sell_30d": 8, "realized_profit_30d": 100}}
    g_lo, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows, losing)
    # thư mục dữ liệu riêng: bộ đệm ví GMGN của lần chạy trước không được dùng lại
    cfg2 = ht.Config(); cfg2.data_dir = cfg.data_dir.parent / 'other'; cfg2.labels_dir = cfg.labels_dir
    g_mx, _ = _run(cfg2, [snap(before, 0), snap(after, 6)], rows, mixed)
    assert g_lo["groups"][0]["pct"] >= cfg.verdict_yellow_group_pct
    assert g_lo["groups"][0]["track"]["status"] == "lo"
    assert g_mx["groups"][0]["track"]["status"] == "trung_tinh"   # như 1.4.2
    assert g_lo["verdict"]["level"] == g_mx["verdict"]["level"]
    assert g_lo["verdict"]["red"] == g_mx["verdict"]["red"]
    assert g_lo["verdict"]["yellow"] == g_mx["verdict"]["yellow"]
    assert "chuyên xả" not in g_lo["verdict"]["line"]


# ---------------- 3 dòng tóm tắt ----------------
def test_three_summary_lines_at_end(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=3), flow_row(fw(2), buy=0, tin=900)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)
    lines = hg.group_lines(g)
    i = lines.index("  [TÓM TẮT]:")
    tail = [x for x in lines[i + 1:] if x.strip()]
    assert len(tail) == 3
    assert tail[0].startswith("  - Ai đang cầm:")
    assert tail[1].startswith("  - Gom hay xả")
    assert tail[2].startswith("  - Nhóm đang gom có tiềm năng không:")
    assert tail[2].endswith("(tham khảo, không phải tín hiệu mua)")
    assert lines[-1] == "" and lines[-2] == tail[2]


# ---------------- kết luận hai lớp, cửa sổ có ngày ----------------
def _trend():
    return {"enough": True, "accumulator_count": 48,
            "bands": [{"label": "hạng 1–50", "series_pct": [18.1365, 34.1678, 43.5723, 47.5523]}],
            "window": {"from": "2026-12-07_16-34-54+0700", "to": "2026-12-23_08-02-54+0700", "net_pct": -11.8927},
            "last": {"from": "2026-12-19_19-47-58+0700", "to": "2026-12-23_08-02-54+0700", "net_pct": -1.8509}}


def test_verdict_states_both_layers_with_dated_windows(cfg):
    grp = {"kind": "funder", "pct": 5.04, "move": {"status": "gom"}, "track": {"status": "trung_tinh"}}
    g = {"dev_pct": 0.0, "bundle_pct": 0.0, "devbundle_move": {"status": "yen"}, "dev_move": {"status": "yen"},
         "complete_scans": 4, "top10_real_pct": 26.0, "groups": [grp], "data_ok": True, "complete": True,
         "independent_move": {"status": "gom"}}
    base = hg.verdict(dict(g), cfg, False, -11.8927)
    ht.add_trend_context(g, _trend(), cfg, False, -11.8927)
    v = g["verdict"]
    assert v["level"] == base["level"] == "vang"
    line = v["line"]
    assert "số dư ví thường giảm ròng theo cả cửa sổ" in line   # r13
    assert "1 nhóm cùng chủ đang gom (cầm 5.04%)" in line
    assert "hạng 1–50 tăng 18.14% -> 47.55% qua 4 lần quét" in line and "48 ví gom dần" in line
    assert "cả cửa sổ 07/12 16:34 -> 23/12 08:02: -11.89%" in line
    assert "khoảng mới nhất 19/12 19:47 -> 23/12 08:02: -1.85%" in line


def test_trend_conclusion_does_not_suppress_accumulation(cfg):
    # 3 lần quét: ví lớn tăng dần, nhiều ví nhỏ giảm -> số dư ví thường giảm ròng nhưng ví lớn đang gom
    e = []
    for k, (big, small) in enumerate([(10000, 3000), (20000, 2000), (30000, 1000)]):
        h = {fw(1): big, fw(2): big // 2}
        h.update({fw(10 + i): small for i in range(30)})
        e.append(snap(h, 24 * k))
    tr = ht.analyze_trend(e, set(), cfg)
    text = " ".join(tr["conclusion"])
    assert "không đưa nhận định gom" not in text
    assert tr["window"]["net_pct"] < 0
    assert "đang gom" in text and "cả cửa sổ" in text and "khoảng mới nhất" in text


# ---------------- phân loại ví bị loại thống nhất ----------------
def test_pda_in_exclusion_list_counted_as_pda_everywhere():
    pda = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"  # địa chỉ PDA công khai (không phải ví)
    assert ht._is_pda(pda)
    s = snap({pda: 100, fw(1): 100}, 0)[1]
    _, removed_groups = hg.real_holder_view(s, {pda}, {}, {})
    _, removed_insights = hg.real_holder_view(s, set(), {}, {})
    assert removed_groups == removed_insights == {"pool/bonding curve (địa chỉ PDA)": 1}


def test_version_is_143():
    assert ht.VERSION == "1.4.4"
