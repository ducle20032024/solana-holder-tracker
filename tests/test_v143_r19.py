"""Test v1.4.3 r19 (chỉ đổi chữ):
(2) Kết luận mở đầu bằng "Không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" trong khi khoảng mới nhất
    tăng -> mở đầu nói cả hai vế kèm ngày giờ. Khoảng mới nhất không tăng, hoặc lý do khác -> giữ nguyên.
(3) Dòng tóm tắt "Gom hay xả (so sánh số dư giữa các lần quét)": ghi lệch GMGN cạnh "N nhóm cùng chủ đang gom" và số ví
    đứng riêng đang gom theo số dư mà GMGN ghi khác. Chỉ khi căn cứ là so sánh số dư.
(4) Dòng tóm tắt "Nhóm đang gom có tiềm năng không" thêm "theo nhãn GMGN" chỉ khi gom/xả theo nhãn GMGN.
Chỉ dữ liệu giả / dict dựng sẵn, không mạng."""

import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143 import _holders, _run, flow_row

import pytest

M12 = 12 / 60
OLD = "số dư ví thường giảm ròng theo cả cửa sổ"


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def _g(window_net=-3.6435785, last_net=0.5377737, groups=None, fa=None):
    g = {"dev_pct": 0.0, "bundle_pct": 0.0, "devbundle_move": {"status": "yen"}, "dev_move": {"status": "yen"},
         "complete_scans": 4, "top10_real_pct": 26.0, "groups": groups or [], "data_ok": True, "complete": True,
         "independent_move": {"status": "gom"}}
    tr = {"enough": True, "accumulator_count": 3,
          "bands": [{"label": "hạng 1–50", "series_pct": [33.91, 43.31, 47.29, 47.94]}],
          "window": {"from": "2026-12-15_20-45-06+0700", "to": "2026-12-23_14-28-21+0700", "net_pct": window_net},
          "last": {"from": "2026-12-23_08-02-54+0700", "to": "2026-12-23_14-28-21+0700", "net_pct": last_net}}
    if fa is not None:
        g["flow_analysis"] = fa
    return g, tr


def _verdict(cfg, **kw):
    g, tr = _g(**kw)
    ht.add_trend_context(g, tr, cfg, False, kw.get("window_net", -3.6435785))
    return g


# ---- (2) mở đầu kết luận nói cả hai vế ----
def test_opening_states_window_down_and_latest_up(cfg):
    g = _verdict(cfg)
    v = g["verdict"]
    assert v["level"] == "vang"
    assert v["line"].startswith("🟡 Vàng: Không thấy cờ đỏ, nhưng cả cửa sổ 15/12 20:45 -> 23/12 14:28 giảm ròng "
                                "-3.64%, còn khoảng mới nhất 23/12 08:02 -> 14:28 tăng +0.54%.")
    assert OLD not in v["line"]
    assert "khoảng mới nhất 23/12 08:02 -> 23/12 14:28: +0.54% supply" in v["line"]   # phần sau giữ nguyên


def test_opening_kept_when_latest_interval_not_up(cfg):
    g = _verdict(cfg, last_net=-0.5)
    assert g["verdict"]["level"] == "vang" and OLD in g["verdict"]["line"]
    g = _verdict(cfg, last_net=0.0)
    assert OLD in g["verdict"]["line"]


def test_opening_other_reason_unchanged(cfg):
    # PENGUIN: lý do Vàng là "Top 10 ví thật cầm ...", không phải câu giảm ròng -> không đổi
    g, tr = _g()
    g["top10_real_pct"] = 30.5
    ht.add_trend_context(g, tr, cfg, False, -0.43)
    assert g["verdict"]["line"].startswith("🟡 Vàng: Top 10 ví thật cầm 30.5% tổng cung.")
    assert "khoảng mới nhất" not in g["verdict"]["line"].split(". ")[0]


def test_opening_latest_end_keeps_date_when_other_day():
    assert hg._end_stamp("2026-12-22_08-02-54+0700", "2026-12-23_14-28-21+0700") == "23/12 14:28"
    assert hg._end_stamp("2026-12-23_08-02-54+0700", "2026-12-23_14-28-21+0700") == "14:28"


def test_opening_level_unchanged_vs_base(cfg):
    g = _verdict(cfg)
    base, tr = _g()
    assert g["verdict"]["level"] == hg.verdict(base, cfg, False, -3.6435785)["level"] == "vang"


# ---- (3) lệch GMGN trong dòng tóm tắt gom/xả ----
def _ent(kind, name, pct, code, agree, accum=True, sold=None, basis="so sánh số dư"):
    return {"kind": kind, "name": name, "pct": pct, "members": [], "move": {"status": "gom" if accum else "yen"},
            "flow": {"code": code, "sold_pct": sold}, "accum": accum, "agree": agree, "basis": basis,
            "potential": {"status": "lo", "label": "lịch sử lỗ"}}


def _summary_g(has_pair=True, groups_ent=None, solo_ent=None):
    ents = (groups_ent or []) + (solo_ent or [])
    fa = {"entities": ents, "accum": [e for e in ents if e["accum"]], "has_pair": has_pair,
          "gmgn_list_ok": True, "n_rows": 100, "short_pair": not has_pair}
    groups = [{"kind": "funder", "pct": e["pct"], "move": {"status": e["move"]["status"]},
               "track": {"status": "lo"}} for e in (groups_ent or [])]
    g, _ = _g(groups=groups, fa=fa)
    g["top10_real_pct"] = 26.0
    return g


def _l2(g):
    return [x for x in hg.summary3_lines(g) if x.startswith("  - Gom hay xả")][0]


def _l3(g):
    return [x for x in hg.summary3_lines(g) if x.startswith("  - Nhóm đang gom có tiềm năng không")][0]


def test_summary_notes_gmgn_disagreement_for_groups_and_standalone():
    groups = [_ent("group", "N1", 4.85, "ban_bot", False, sold=72.88),
              _ent("group", "N2", 3.38, "ban_bot", False, sold=31.95296),
              _ent("group", "N3", 2.21, "ban_bot", False, sold=41.94)]
    solo = [_ent("wallet", f"W{i}", 1.0 - i / 100, "ban_bot", False) for i in range(12)]
    solo += [_ent("wallet", f"A{i}", 0.5 - i / 100, "mua_them", True) for i in range(5)]
    line = _l2(_summary_g(True, groups, solo))
    assert "3 nhóm cùng chủ đang gom (GMGN ghi khác: đã bán bớt 72.9%, 32.0% và 41.9%)" in line
    assert "17 ví đứng riêng trong top đang gom (12 ví GMGN ghi khác)" in line


def test_summary_standalone_only_counts_disagreement():
    solo = [_ent("wallet", "2Ejn", 3.57, "nhan_chuyen", False)]
    solo += [_ent("wallet", f"D{i}", 1.0 - i / 100, "ban_bot", False) for i in range(8)]
    solo += [_ent("wallet", f"A{i}", 0.5 - i / 100, "mua_them", True) for i in range(7)]
    line = _l2(_summary_g(True, [], solo))
    assert "16 ví đứng riêng trong top đang gom (9 ví GMGN ghi khác)" in line
    assert "2Ejn" not in line


def test_summary_no_note_when_gmgn_agrees():
    groups = [_ent("group", "N1", 4.0, "mua_them", True)]
    solo = [_ent("wallet", "W1", 1.0, "chua_ban", True)]
    line = _l2(_summary_g(True, groups, solo))
    assert "GMGN ghi khác" not in line


def test_summary_partial_group_disagreement_shows_fraction():
    groups = [_ent("group", "N1", 4.0, "ban_bot", False, sold=20.0), _ent("group", "N2", 3.0, "mua_them", True)]
    line = _l2(_summary_g(True, groups, []))
    assert "2 nhóm cùng chủ đang gom (1/2 nhóm GMGN ghi khác: đã bán bớt 20.0%)" in line


def test_summary_gmgn_basis_has_no_balance_trend_note():
    groups = [_ent("group", "N1", 4.0, "mua_them", None, basis="nhãn GMGN")]
    line = _l2(_summary_g(False, groups, []))
    assert "GMGN ghi khác" not in line and "so sánh số dư" not in line


# ---- (4) "theo nhãn GMGN" ở dòng tiềm năng ----
def test_potential_line_marks_gmgn_basis():
    g = _summary_g(False, [_ent("group", "N1", 1.88, "mua_them", None, basis="nhãn GMGN")],
                   [_ent("wallet", "W1", 1.0, "mua_them", None, basis="nhãn GMGN")])
    assert "1 nhóm và 1 ví đứng riêng đang gom theo nhãn GMGN: " in _l3(g)


def test_potential_line_balance_basis_unchanged():
    g = _summary_g(True, [_ent("group", "N1", 1.88, "mua_them", True)],
                   [_ent("wallet", "W1", 1.0, "mua_them", True)])
    l3 = _l3(g)
    assert "1 nhóm và 1 ví đứng riêng đang gom: " in l3 and "theo nhãn GMGN" not in l3


def test_pipeline_short_pair_marks_gmgn_and_balance_does_not(cfg):
    rows = [flow_row(fw(1), buy=1000, nbuy=3), flow_row(fw(2), buy=1000, nbuy=2)]
    g_short, _ = _run(cfg, [snap(_holders(), 0), snap(_holders(), M12)], rows)
    assert g_short["flow_analysis"]["short_pair"] is True
    if g_short["flow_analysis"]["accum"]:
        assert "đang gom theo nhãn GMGN" in _l3(g_short)
    g_far, _ = _run(cfg, [snap(_holders(), 0), snap(_holders(), 3)], rows)
    assert g_far["flow_analysis"]["has_pair"] is True
    assert "theo nhãn GMGN" not in _l3(g_far)
