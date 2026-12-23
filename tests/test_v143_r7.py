"""Test v1.4.3 r7: chữ "nghiêng về lời/lỗ" thống nhất ở mọi chỗ in lịch sử "lẫn lộn".
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143 import _holders, _run, flow_row
from test_v143_r4 import _wallet_cache


def _mixed(tmp_path, name, stats):
    c = ht.Config()
    c.data_dir = tmp_path / name
    c.labels_dir = tmp_path / (name + "l")
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    rows = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    _wallet_cache(c, stats)
    g, _ = _run(c, [snap(before, 0), snap(after, 6)], rows)
    return g


def test_lean_label_same_everywhere_338_case(tmp_path):
    g = _mixed(tmp_path, "a", {fw(1): {"winrate": None, "realized_profit_30d": 7272, "buy_30d": 20, "sell_30d": 20},
                               fw(2): {"winrate": None, "realized_profit_30d": -232, "buy_30d": 20, "sell_30d": 20}})
    lines = hg.group_lines(g)
    older = [x for x in lines if x.startswith("    Lịch sử:")]
    pot = [x for x in lines if "cầm" in x and "(đang gom theo" in x and "Nhóm cùng nguồn tiền" in x]
    sent = [x for x in lines if x.startswith("    · ")]
    count = [x for x in lines if "Nhóm đang gom có tiềm năng không" in x]
    assert older and "Lịch sử: lịch sử nghiêng về lời" in older[0]
    assert pot and "): lịch sử nghiêng về lời (" in pot[0]
    assert sent and "lịch sử nghiêng về lời: +$7,272 so với -$232" in sent[0]
    assert count and "1 lịch sử nghiêng về lời" in count[0]
    assert not any("lẫn lộn" in x for x in older + pot + sent + count)
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["track"]["status"] == "trung_tinh"   # đầu vào kết luận không đổi


def test_lean_toward_loss_and_equal_stays_mixed(tmp_path):
    assert hg.lean_label([100, -900]) == "lịch sử nghiêng về lỗ"
    assert hg.lean_label([500, -500]) is None
    assert hg.lean_label([]) is None
    g = _mixed(tmp_path, "b", {fw(1): {"winrate": 0.5, "realized_profit_30d": 500, "buy_30d": 20, "sell_30d": 20},
                               fw(2): {"winrate": 0.5, "realized_profit_30d": -500, "buy_30d": 20, "sell_30d": 20}})
    older = [x for x in hg.group_lines(g) if x.startswith("    Lịch sử:")]
    assert older and "lẫn lộn" in older[0]
