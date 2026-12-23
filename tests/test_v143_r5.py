"""Test v1.4.3 r5: nhãn lịch sử theo lời/lỗ từng ví khi thiếu tỷ lệ thắng, ở phần nhóm cũ, tiềm năng và tóm tắt.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143 import _holders, _run, flow_row
from test_v143_r4 import _wallet_cache


def _scenario(tmp_path, name, p1, p2):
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


def _older_history_line(g):
    lines = hg.group_lines(g)
    return [x for x in lines if x.startswith("    Lịch sử:")]


def test_older_group_section_uses_realized_profit_when_winrate_missing(tmp_path):
    g = _scenario(tmp_path, "win", 2589, 4868)   # giống nhóm 7AmF/CNf7 của Warren
    old = _older_history_line(g)
    assert old and "Lịch sử: có lịch sử lời" in old[0] and "lẫn lộn" not in old[0]
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["track"]["status"] == "trung_tinh"          # đầu vào kết luận giữ như cũ
    assert grp["track"]["display_status"] == "tiem_nang"
    pot = [e for e in g["flow_analysis"]["accum"] if e["kind"] == "group"][0]
    assert pot["potential"]["status"] == "tiem_nang"       # tiềm năng cùng nhãn
    summ = [x for x in hg.group_lines(g) if x.startswith("    · ")]
    assert summ and "có tiềm năng theo lịch sử lời" in summ[0]


def test_display_status_does_not_change_verdict(tmp_path):
    a = _scenario(tmp_path, "a", 2589, 4868)
    b = _scenario(tmp_path, "b", 2589, -4868)
    la = a["verdict"]["level"] if isinstance(a["verdict"], dict) else a["verdict"]
    lb = b["verdict"]["level"] if isinstance(b["verdict"], dict) else b["verdict"]
    assert la == lb
