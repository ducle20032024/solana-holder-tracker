import pytest

"""Test v1.4.3 r22 (chỉ đổi chữ): bỏ "chưa rõ" lặp / ngoặc lồng khi thiếu dữ liệu nguồn tiền / bundle.
- Console: "bundle chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"; short_pair giữ dạng dấu ":".
- Chi tiết: "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu; chưa có cặp lần quét ĐỦ dữ liệu để so)"; nếu phần
  biến động không phải "chưa rõ (...)" thì giữ nguyên phần biến động.
Điều kiện vòng 21 giữ nguyên. Chỉ dữ liệu GIẢ, thư mục tạm, không mạng."""
import holder_groups as hg
from test_groups import Getter
from test_v143_r21 import MISS, MISS2, run, texts
import holder_tracker as ht


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c

NOPAIR = "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"


def test_console_no_nested_chua_ro(cfg):
    g = run(cfg, Getter(fail=True))
    assert g["data_ok"] is False
    con, _ = texts(g)
    assert "| dev chưa rõ | bundle chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so) | nhóm cùng chủ chưa rõ" in con
    assert "chưa rõ (chưa rõ" not in con


def test_detail_lines_merged(cfg):
    g = run(cfg, Getter(fail=True))
    g["creator_exited"], g["creator_count"] = 1, 1
    rep = "\n".join(hg.group_lines(g, "VIDU"))
    assert f"  - Dev (ví tạo token, ví được dev nạp SOL, ví dev-tracer): {MISS2}; 1/1 ví tạo token không còn giữ" in rep
    assert f"supply): {MISS2}" in rep
    assert f"  - Dev + bundle cộng lại: {MISS2}" in rep
    assert f"{MISS}, {NOPAIR}" not in rep


def test_movement_text_kept_when_not_unknown():
    mv = "đang gom (+1.20% qua 3 lần quét, khoảng mới nhất +0.40%)"
    assert hg._missing_with_move(MISS, mv) == f"{MISS}, {mv}"
    sp = "chưa xét biến động số dư (hai lần quét chỉ cách 11 phút, chưa đủ 2 giờ để kết luận gom hay xả)"
    assert hg._missing_with_move(MISS, sp) == f"{MISS}, {sp}"
    found = "3 ví, cầm 2.50%"
    assert hg._missing_with_move(found, NOPAIR) == f"{found}, {NOPAIR}"
    assert hg._missing_with_move(MISS, NOPAIR) == MISS2


def test_console_short_pair_keeps_colon(cfg):
    g = run(cfg, Getter(fail=True))
    g["flow_analysis"] = dict(g.get("flow_analysis") or {}, short_pair=True, short_pair_seconds=660,
                              short_pair_gap_hours=2.0)
    con = "\n".join(hg.console_lines(g))
    line = [x for x in con.splitlines() if x.startswith("Top 10 ví thật")][0]
    assert "| bundle chưa rõ: " in line   # r15: dạng dấu ":"
    assert "bundle chưa rõ (" not in line


def test_data_ok_true_unchanged(cfg):
    from test_groups import gm_row, fw
    rows = [gm_row(fw(i), funder=fw(70), start=1000 + i) for i in range(1, 13)]
    g = run(cfg, Getter(holders=rows))
    assert g["data_ok"] is True
    con, rep = texts(g)
    assert "| dev 0.0% | bundle 0.0%" in con and "bundle chưa rõ" not in con and "dev chưa rõ" not in con
    assert "0 ví, cầm 0.00%" in rep and MISS2 not in rep
