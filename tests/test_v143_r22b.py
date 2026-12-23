"""Test v1.4.3 vòng 22 (bổ sung), chỉ đổi chữ: console short_pair khi bundle là "chưa rõ" và biến động là
MSG_MOVE_NO_PAIR thì bỏ "chưa rõ" lặp: "bundle chưa rõ: chưa có cặp lần quét ĐỦ dữ liệu để so".
Các biến động short_pair khác giữ nguyên. Chỉ dữ liệu GIẢ, thư mục tạm, không mạng."""
import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, snap
from test_v143_r21 import MISS2, holders, run, CREATOR

M11 = 11 / 60
NEW = "bundle chưa rõ: chưa có cặp lần quét ĐỦ dữ liệu để so"
OLD = "bundle chưa rõ: chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    c.gmgn_enabled = True
    return c


def _top_line(g):
    return [x for x in hg.console_lines(g) if x.startswith("Top 10 ví thật")][0]


def _flag_short_pair(g):
    g["flow_analysis"] = dict(g.get("flow_analysis") or {}, short_pair=True, short_pair_seconds=660,
                              short_pair_gap_hours=2.0)
    return g


def test_short_pair_no_pair_move_drops_repeated_chua_ro(cfg):
    g = run(cfg, Getter(fail=True))   # lần quét đầu: devbundle_move status None -> mv = MSG_MOVE_NO_PAIR
    assert g["data_ok"] is False and g["devbundle_move"]["status"] is None
    _flag_short_pair(g)
    line = _top_line(g)
    assert f"| dev chưa rõ | {NEW} | nhóm cùng chủ chưa rõ" in line
    assert OLD not in line and "chưa rõ: chưa rõ" not in line
    assert g["verdict"]["level"] == "vang"


def test_short_pair_real_two_scans_movement_unchanged(cfg):
    # Hai lần quét ĐỦ cách 11 phút, GMGN lỗi, không có nguồn nạp: short_pair thật, biến động là
    # "chưa xét biến động số dư (...)" -> giữ nguyên như vòng 22.
    g = ht.run_groups(None, cfg, "VIDU", "mint", [snap(holders(), 0), snap(holders(), M11)], set(),
                      {CREATOR: "ví tạo token (creator)"}, getter=Getter(fail=True))
    g["verdict"] = hg.verdict(g, cfg, False, None)
    assert g["data_ok"] is False and g["flow_analysis"]["short_pair"] is True
    mv = hg._move_str(g["devbundle_move"], True, g["flow_analysis"]["short_pair_seconds"], 2.0)
    assert mv.startswith("chưa xét biến động số dư (hai lần quét chỉ cách 11 phút")
    assert f"| bundle chưa rõ: {mv} |" in _top_line(g)
    assert NEW not in _top_line(g)




def test_short_pair_other_movements_unchanged_unit(cfg):
    g = run(cfg, Getter(fail=True))
    _flag_short_pair(g)
    # biến động short_pair khác: giả lập bằng cách thay devbundle_move có status (đi qua _move_str short_pair)
    g["devbundle_move"] = {"series_pct": [1.0, 1.0], "net_pct": 0.0, "last_pct": 0.0, "status": "yen"}
    line = _top_line(g)
    assert "| bundle chưa rõ: chưa xét biến động số dư (hai lần quét chỉ cách 11 phút" in line
    assert NEW not in line


def test_not_short_pair_no_pair_unchanged(cfg):
    g = run(cfg, Getter(fail=True))
    assert "| bundle chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so) |" in _top_line(g)


def test_short_pair_data_ok_true_unchanged(cfg):
    from test_groups import gm_row
    rows = [gm_row(fw(i), funder=fw(70), start=1000 + i) for i in range(1, 13)]
    g = run(cfg, Getter(holders=rows))
    assert g["data_ok"] is True
    _flag_short_pair(g)
    line = _top_line(g)
    assert "bundle chưa rõ" not in line and "| bundle 0.0%: " in line


def test_detail_lines_short_pair_unchanged(cfg):
    g = run(cfg, Getter(fail=True))
    _flag_short_pair(g)
    # dòng chi tiết không thuộc thay đổi này: vẫn là câu gộp của vòng 22
    rep = "\n".join(hg.group_lines(g, "VIDU"))
    assert f"  - Dev + bundle cộng lại: {MISS2}" in rep
