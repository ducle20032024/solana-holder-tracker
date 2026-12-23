"""Test v1.4.3 r21 (chỉ đổi chữ): khi data_ok=False (thiếu dữ liệu nguồn tiền / bundle) không ghi
"dev 0.0% | bundle 0.0% | 0 nhóm cùng chủ", "0 ví, cầm 0.00%", "Không thấy nhóm ví cùng chủ" hay "Ví độc lập"
như thể đã xét. Khi data_ok=True (GMGN có dữ liệu, hoặc GMGN lỗi nhưng Helius/bộ đệm đủ nguồn nạp) giữ chữ cũ.
Chỉ dữ liệu GIẢ, thư mục tạm, không mạng."""
import json
import time

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, gm_row, snap

CREATOR = fw(90)
MISS = "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu)"
MISS2 = "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu; chưa có cặp lần quét ĐỦ dữ liệu để so)"  # r22


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c


def holders():
    return {fw(i): 30000 - i * 1000 for i in range(1, 13)}


def run(cfg, getter, creators=None):
    creators = {CREATOR: "ví tạo token (creator)"} if creators is None else creators
    g = ht.run_groups(None, cfg, "VIDU", "mint", [snap(holders(), 0)], set(), creators, getter=getter)
    g["verdict"] = hg.verdict(g, cfg, False, None)
    return g


def texts(g):
    return "\n".join(hg.console_lines(g)), "\n".join(hg.group_lines(g, "VIDU"))


def seed_funders(cfg, n):
    d = hg.cache_dir(cfg)
    d.mkdir(parents=True, exist_ok=True)
    (d / "funders.json").write_text(json.dumps(
        {fw(i): {"funder": fw(50 + i), "note": "helius", "t": time.time()} for i in range(1, n + 1)}))


def test_missing_funding_data_uses_unknown_wording(cfg):
    g = run(cfg, Getter(fail=True))
    assert g["data_ok"] is False
    con, rep = texts(g)
    assert "| dev chưa rõ | bundle chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so) | nhóm cùng chủ chưa rõ" in con  # r22
    assert "dev 0.0%" not in con and "bundle 0.0%" not in con and "0 nhóm cùng chủ" not in con
    assert f"  - Dev (ví tạo token, ví được dev nạp SOL, ví dev-tracer): {MISS2}" in rep  # r22 gộp ngoặc
    assert f"supply): {MISS2}" in rep
    assert f"  - Dev + bundle cộng lại: {MISS2}" in rep
    assert "0 ví, cầm 0.00%" not in rep
    assert "  - Chưa xét được nhóm ví cùng chủ trong top ví thật (nguồn tiền / bundle chưa đủ dữ liệu)." in rep
    assert "Không thấy nhóm ví cùng chủ" not in rep
    assert "Ví chưa rõ nhóm" in rep and "Ví độc lập" not in rep
    ai = [x for x in rep.splitlines() if "Ai đang cầm:" in x][0]
    assert "Ví chưa rõ nhóm" in ai


def test_missing_funding_keeps_creator_exited_suffix(cfg):
    g = run(cfg, Getter(fail=True))
    g["creator_exited"], g["creator_count"] = 1, 1
    rep = "\n".join(hg.group_lines(g, "VIDU"))
    assert f"  - Dev (ví tạo token, ví được dev nạp SOL, ví dev-tracer): {MISS2}" in rep
    assert "; 1/1 ví tạo token không còn giữ" in rep


def test_missing_funding_incomplete_scan_console(cfg):
    g = ht.run_groups(None, cfg, "VIDU", "mint", [snap(holders(), 0, complete=False)], set(), {},
                      getter=Getter(fail=True))
    assert g["data_ok"] is False
    con = "\n".join(hg.console_lines(g))
    assert "dev chưa rõ | bundle chưa rõ" in con and "nhóm cùng chủ chưa rõ" in con


def test_gmgn_ok_keeps_old_wording(cfg):
    rows = [gm_row(fw(i), funder=fw(70), start=1000 + i) for i in range(1, 13)]
    g = run(cfg, Getter(holders=rows))
    assert g["data_ok"] is True
    con, rep = texts(g)
    assert "| dev 0.0% | bundle 0.0%" in con and "dev chưa rõ" not in con
    assert "0 ví, cầm 0.00%" in rep and MISS not in rep
    assert "Ví chưa rõ nhóm" not in rep and "Chưa xét được nhóm" not in rep


def test_gmgn_failed_but_helius_fallback_enough_keeps_old_wording(cfg):
    seed_funders(cfg, 12)   # mọi ví top có nguồn nạp từ bộ đệm Helius -> known_funders đủ
    g = run(cfg, Getter(fail=True))
    assert g["gmgn_ok"] is False and g["data_ok"] is True
    con, rep = texts(g)
    assert "| dev 0.0% | bundle 0.0%" in con
    assert "dev chưa rõ" not in con and "nhóm cùng chủ chưa rõ" not in con
    assert "0 ví, cầm 0.00%" in rep and MISS not in rep
    assert "Chưa xét được nhóm ví cùng chủ" not in rep
    assert "Ví độc lập" in rep and "Ví chưa rõ nhóm" not in rep


def test_levels_unchanged_when_missing(cfg):
    g = run(cfg, Getter(fail=True))
    assert g["verdict"]["level"] == "vang"
    assert "Chưa đủ dữ liệu nguồn tiền / bundle" in g["verdict"]["line"]



def test_saved_gmgn_list_with_found_group_keeps_found_numbers(cfg):
    # GMGN lỗi nhưng dùng danh sách GMGN đã lưu: data_ok=False nhưng vẫn gộp được nhóm bundle.
    # Số đã tìm thấy (bundle khác 0) giữ nguyên; chỉ dev = 0 mới ghi "chưa rõ". "Ví chưa rõ nhóm" không dùng
    # khi vẫn gộp được nhóm.
    import time as _t
    from test_v143 import flow_row
    d = cfg.data_dir / "VIDU"
    d.mkdir(parents=True)
    rows = hg.parse_gmgn_holders({"code": 0, "data": {"list": [
        flow_row(fw(i), buy=1000, sell=800, nbuy=3, sold_pct=0.8) for i in range(1, 13)]}})
    (d / hg.GMGN_SAVED_FILE).write_text(json.dumps({"scan": "x", "saved_at": _t.time(), "n_rows": len(rows),
                                                    "holders": rows}))
    g = run(cfg, Getter(fail=True))
    assert g["data_ok"] is False and g["groups"] and g["bundle_count"]
    con, rep = texts(g)
    assert "Ví chưa rõ nhóm" not in rep
    assert "bundle chưa rõ" not in con
    assert "supply): " + str(g["bundle_count"]) + " ví" in rep
    assert "  - Dev (ví tạo token, ví được dev nạp SOL, ví dev-tracer): " + MISS2 in rep
