"""Test v1.4.3 r4: chủ yếu nhận chuyển vào, nhóm thiếu ví GMGN, lời/lỗ từng ví, mâu thuẫn hành vi,
nguồn thời gian giữ, câu chữ hạng 1–50, câu tiềm năng từng nhóm, tuổi danh sách GMGN đã lưu.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import json
import time

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, snap
from test_v143 import _holders, _run, flow_row, lab


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c


# 1
def test_mostly_transfer_in_label():
    x = lab(buy=1794, nbuy=1, sold_pct=0.035, tin=48259)
    assert x["code"] == "chu_yeu_chuyen_vao" and x["code"] not in hg.FLOW_ACCUM
    assert lab(buy=0, tin=5000)["code"] == "nhan_chuyen"
    assert lab(buy=5000, nbuy=1, tin=100)["code"] == "chua_ban"
    d = hg.flow_detail(x)
    assert "tự mua" in d and "nhận chuyển vào" in d


def test_mostly_transfer_in_group_and_not_accum_on_first_scan(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=1, tin=9000, funder=fw(60)),
            flow_row(fw(2), buy=1000, nbuy=1, tin=9000, funder=fw(60)),
            flow_row(fw(3), buy=1794, nbuy=1, tin=48259)]
    g, _ = _run(cfg, [snap(_holders(), 0)], rows)
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["flow"]["code"] == "chu_yeu_chuyen_vao"
    acc = [e["members"] for e in g["flow_analysis"]["accum"]]
    assert [fw(3)] not in acc and grp["members"] not in acc
    assert "chủ yếu nhận chuyển vào" in "\n".join(hg.group_lines(g))


# 2
def test_partial_group_not_labelled_and_not_disagreement(cfg):
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    # lần đầu GMGN có cả 2 ví (để bộ đệm biết fw(2) cùng nguồn), lần sau chỉ còn fw(1) trong danh sách
    both = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    _run(cfg, [snap(before, 0)], both)
    rows = [flow_row(fw(1), buy=1000, sell=500, nbuy=3, sold_pct=0.5, funder=fw(60))]
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["flow"]["code"] == "chua_du_nhom"
    text = "\n".join(hg.group_lines(g))
    line = [x for x in text.splitlines() if "Nhóm cùng nguồn tiền 2 ví" in x and "chưa đủ để gắn nhãn nhóm" in x][0]
    assert "GMGN chỉ có 1/2 ví: chưa đủ để gắn nhãn nhóm" in line
    assert "GMGN: GMGN" not in line and "đã bán bớt" not in line and "lệch nhau" not in line


# 3
def _wallet_cache(cfg, stats):
    d = hg.cache_dir(cfg)
    d.mkdir(parents=True, exist_ok=True)
    (d / "gmgn_wallets.json").write_text(json.dumps({w: {"t": time.time(), "stats": s} for w, s in stats.items()}))


def test_per_wallet_realized_profit_and_missing_winrate(cfg):
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    rows = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    _wallet_cache(cfg, {fw(1): {"winrate": None, "realized_profit_30d": 7272, "buy_30d": 20, "sell_30d": 20},
                        fw(2): {"winrate": None, "realized_profit_30d": -232, "buy_30d": 20, "sell_30d": 20}})
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    text = "\n".join(hg.group_lines(g))
    assert "lời/lỗ đã chốt từng ví" in text and "+$7,272 (lời)" in text and "-$232 (lỗ)" in text
    assert "GMGN không có tỷ lệ thắng, nên xét lời/lỗ theo lời/lỗ đã chốt" in text
    assert "0/2 ví lời" not in text
    grp = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert grp["track"]["status"] in ("trung_tinh", "chua_du", "lo", "tiem_nang", "chuyen_xa")


def test_per_wallet_text_does_not_change_verdict(cfg, tmp_path):
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    rows = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    levels = []
    for i, prof in enumerate(((7272, -232), (-7272, -232))):
        c = ht.Config()
        c.data_dir = tmp_path / f"d{i}"
        c.labels_dir = tmp_path / f"l{i}"
        _wallet_cache(c, {fw(1): {"winrate": None, "realized_profit_30d": prof[0], "buy_30d": 20, "sell_30d": 20},
                          fw(2): {"winrate": None, "realized_profit_30d": prof[1], "buy_30d": 20, "sell_30d": 20}})
        g, _ = _run(c, [snap(before, 0), snap(after, 6)], rows)
        levels.append(g["verdict"]["level"] if isinstance(g["verdict"], dict) else g["verdict"])
    assert levels[0] == levels[1]


# 4
def test_behavior_not_unsold_when_gmgn_sold_10pct():
    b = {"held_s": 20 * 86400, "held_atleast": False, "sold_from_peak_pct": 0.0, "scans": 8}
    n = hg.behavior_notes(b, 14.2)
    assert not any("chưa bán" in x for x in n)
    assert any("GMGN ghi đã bán 14.2%" in x for x in n)
    assert any("giữ lâu, chưa bán" in x for x in hg.behavior_notes(b, 3.0))


# 5
def test_holding_time_names_source():
    assert "giữ 20.5 ngày (theo GMGN)" in hg.behavior_notes(
        {"held_s": 20.5 * 86400, "held_atleast": False, "sold_from_peak_pct": 0.0, "scans": 3})
    assert "giữ ít nhất 7.4 ngày (từ lần quét đã lưu đầu tiên)" in hg.behavior_notes(
        {"held_s": 7.4 * 86400, "held_atleast": True, "sold_from_peak_pct": 0.0, "scans": 3})


def test_group_uses_earliest_member_start():
    now = 1_000_000_000
    cur = {"holders": {fw(1): 1, fw(2): 1}, "timestamp_utc": "2001-09-09T01:46:40+00:00", "complete": True}
    flow = {fw(1): {"start": now - 5 * 86400}, fw(2): {"start": now - 200 * 86400}}
    b = hg.coin_behavior([fw(1), fw(2)], [cur], cur, flow)
    assert not b["held_atleast"] and b["held_s"] == pytest.approx(200 * 86400, abs=5)


# 6
def test_rank_wording_everywhere():
    import pathlib
    root = pathlib.Path(hg.__file__).parent
    for f in ("holder_groups.py", "holder_tracker.py", "holder_insights.py"):
        src = (root / f).read_text(encoding="utf-8")
        assert 'f"hạng 1–50 tăng' not in src and '''f"{top['label']} tăng''' not in src


# 7
def test_summary_has_sentence_per_accumulating_group(cfg):
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    rows = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    lines = hg.group_lines(g)
    i = [n for n, x in enumerate(lines) if "Nhóm đang gom có tiềm năng không" in x][0]
    sent = [x for x in lines[i + 1:i + 4] if x.startswith("    · ")]
    assert sent and "Nhóm cùng nguồn tiền" in sent[0]
    assert "chưa đánh giá được tiềm năng" in sent[0]
    assert sent[-1].endswith(hg.MSG_REF)


# small: saved list age
def _save(cfg, age_s):
    d = cfg.data_dir / "VIDU"
    d.mkdir(parents=True, exist_ok=True)
    rows = {fw(1): dict(hg.parse_flow(flow_row(fw(1), buy=1000, nbuy=3)), start=1000)}
    (d / hg.GMGN_SAVED_FILE).write_text(json.dumps({"scan": "s", "saved_at": time.time() - age_s,
                                                    "n_rows": 1, "holders": rows}))


def test_saved_list_age_warning_and_limit(cfg, tmp_path):
    outs = {}
    for name, age in (("fresh", 3600), ("old", 2 * 86400), ("too_old", 8 * 86400)):
        c = ht.Config()
        c.data_dir = tmp_path / name
        c.labels_dir = tmp_path / (name + "l")
        _save(c, age)
        g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(fail=True))
        outs[name] = "\n".join(hg.group_lines(g))
    assert "Ngày lưu:" in outs["fresh"] and "cũ hơn 24 giờ" not in outs["fresh"]
    assert "Ngày lưu:" in outs["old"] and "cũ hơn 24 giờ" in outs["old"]
    assert "cũ hơn 7 ngày nên không dùng" in outs["too_old"] and "dùng danh sách GMGN đã lưu" not in outs["too_old"]


def test_missing_winrate_potential_judged_by_realized_profit(cfg):
    before = _holders(**{fw(1): 5000, fw(2): 5000})
    after = _holders(**{fw(1): 9000, fw(2): 9000})
    rows = [flow_row(fw(1), buy=1000, nbuy=3, funder=fw(60)), flow_row(fw(2), buy=1000, nbuy=3, funder=fw(60))]
    _wallet_cache(cfg, {fw(1): {"winrate": None, "realized_profit_30d": 2589, "buy_30d": 20, "sell_30d": 20},
                        fw(2): {"winrate": None, "realized_profit_30d": 4868, "buy_30d": 20, "sell_30d": 20}})
    g, _ = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    pot = [e for e in g["flow_analysis"]["accum"] if e["kind"] == "group"][0]
    assert pot["potential"]["status"] == "tiem_nang"
