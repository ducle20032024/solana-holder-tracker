"""Test v1.4.3 r6: đã bán >= 10% trước quy tắc nhận chuyển vào, bản GMGN lưu không có ngày lưu,
câu tiềm năng nhóm lẫn lộn, câu xu hướng chung. Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import json

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, snap
from test_v143 import _holders, _run, flow_row, lab
from test_v143_r4 import _wallet_cache


def test_sold_first_wallet():
    # giống F3BDug của PENGUIN: đã bán 76.9%, nhận chuyển vào > tự mua
    x = lab(buy=2_720_000, nbuy=3, sold_pct=0.769, tin=5_230_000)
    assert x["code"] == "ban_bot"
    d = hg.flow_detail(x)
    assert "đã bán 76.9%" in d and "nhận chuyển vào" in d
    # nhận chuyển vào, không tự mua nhưng đã bán >= 10%
    assert lab(buy=0, tin=5000, sold_pct=0.5)["code"] == "ban_bot"
    # đã bán dưới 10%: quy tắc chuyển vào vẫn áp dụng
    assert lab(buy=1794, nbuy=1, sold_pct=0.035, tin=48259)["code"] == "chu_yeu_chuyen_vao"
    assert lab(buy=0, tin=5000, sold_pct=0.0)["code"] == "nhan_chuyen"


def test_sold_first_group(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "d"
    c.labels_dir = tmp_path / "l"
    rows = [flow_row(fw(1), buy=1000, sell=800, nbuy=3, sold_pct=0.8, tin=3000, funder=fw(60)),
            flow_row(fw(2), buy=1000, sell=700, nbuy=3, sold_pct=0.7, tin=3000, funder=fw(60))]
    g, _ = _run(c, [snap(_holders(), 0)], rows)
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["flow"]["code"] == "ban_bot"
    assert "đã bán bớt" in "\n".join(hg.group_lines(g))


def test_saved_list_without_saved_at_not_used(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "d"
    c.labels_dir = tmp_path / "l"
    d = c.data_dir / "VIDU"
    d.mkdir(parents=True)
    rows = {fw(1): dict(hg.parse_flow(flow_row(fw(1), buy=1000, nbuy=3)), start=1000)}
    (d / hg.GMGN_SAVED_FILE).write_text(json.dumps({"scan": "s", "n_rows": 1, "holders": rows}))
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(fail=True))
    text = "\n".join(hg.group_lines(g))
    assert "không có ngày lưu" in text and "không dùng" in text
    assert "dùng danh sách GMGN đã lưu" not in text
    assert "GMGN: mua thêm" not in text


def _mixed(tmp_path, name, p1, p2):
    c = ht.Config()
    c.data_dir = tmp_path / name
    c.labels_dir = tmp_path / (name + "l")
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    rows = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    _wallet_cache(c, {fw(1): {"winrate": None, "realized_profit_30d": p1, "buy_30d": 20, "sell_30d": 20},
                      fw(2): {"winrate": None, "realized_profit_30d": p2, "buy_30d": 20, "sell_30d": 20}})
    g, _ = _run(c, [snap(before, 0), snap(after, 6)], rows)
    return g


def test_mixed_group_sentence_says_larger_side(tmp_path):
    g = _mixed(tmp_path, "m", 7272, -232)
    pot = [e for e in g["flow_analysis"]["accum"] if e["kind"] == "group"][0]
    assert pot["potential"]["status"] == "trung_tinh"
    sent = [x for x in hg.group_lines(g) if x.startswith("    · ")]
    assert sent and "lịch sử nghiêng về lời: +$7,272 so với -$232" in sent[0]
    assert "giữ" in sent[0]
    g2 = _mixed(tmp_path, "n", 100, -900)
    s2 = [x for x in hg.group_lines(g2) if x.startswith("    · ")]
    if s2 and "nghiêng" in s2[0]:
        assert "nghiêng về lỗ" in s2[0]


def test_summary_trend_sentence_uses_conclusion_facts():
    g = {"complete_scans": 3, "groups": [{"move": {"status": "gom"}}],
         "flow_analysis": {"accum": [{"kind": "wallet"}]},
         "trend_ctx": {"window": {"from": "a", "to": "b", "net_pct": -5.0}, "last": None}}
    t = hg.overall_trend_sentence(g)
    assert "1 nhóm cùng chủ đang gom" in t and "giảm ròng" in t and "hai lớp đi ngược nhau" in t
    assert hg.overall_trend_sentence({"complete_scans": 1}) == ""
