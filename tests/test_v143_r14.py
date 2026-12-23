"""Test v1.4.3 r14: quét lại sát nhau (short_pair) - các chỗ khác không còn gọi thay đổi số dư trong vài phút là
"Gom"/"Xả": console, Telegram, tiêu đề và dòng TOP VÍ GOM/XẢ trong file, dòng bundle trên console.
Câu xu hướng "hiện có N" nói rõ là chuỗi cách nhau ít nhất 2 giờ. Không short_pair thì giữ chữ cũ.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import holder_groups as hg
import holder_tracker as ht
from test_groups import MINT, fw, snap
from test_v143 import _run
from test_v143_r12 import _rows

import pytest

M10 = 10 / 60


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def _h(**kw):
    h = {fw(i): 10000 for i in range(1, 9)}
    h.update(kw)
    return h


def _result(cfg, entries):
    names = [n for n, _ in entries]
    (pn, prev), (cn, cur) = entries[-2], entries[-1]
    res = ht.compare_snapshots(cur, prev, set(), {}, cfg)
    res.update({"symbol": "VIDU", "mint": MINT, "time_current": cn, "time_previous": pn,
                "trend": ht.analyze_trend([(n, s) for n, s in entries], set(), cfg)})
    g, _ = _run(cfg, entries, _rows())
    res["groups"] = g
    assert names[-1] == cn
    return res


def _short(cfg):
    # hai ảnh chụp ĐỦ cách 10 phút, fw(1) tăng, fw(2) giảm
    e = [snap(_h(), 0), snap(_h(**{fw(1): 15000, fw(2): 5000}), M10)]
    r = _result(cfg, e)
    assert r["groups"]["flow_analysis"]["short_pair"] is True
    assert r["top_accumulating"] and r["top_distributing"]
    return r


def _far(cfg):
    # có cặp cách 3 giờ -> không short_pair
    e = [snap(_h(), 0), snap(_h(**{fw(1): 15000, fw(2): 5000}), 3)]
    r = _result(cfg, e)
    assert r["groups"]["flow_analysis"]["short_pair"] is False
    assert r["top_accumulating"] and r["top_distributing"]
    return r


UP = "Số dư tăng (10 phút, chưa đủ 2 giờ để gọi là gom)"
DOWN = "Số dư giảm (10 phút, chưa đủ 2 giờ để gọi là xả)"


def test_console_short_pair_relabels_gom_xa(cfg):
    out = ht.build_console_summary([_short(cfg)])
    assert f"   {UP}: " in out and f"   {DOWN}: " in out
    assert "   Gom:" not in out and "   Xả:" not in out


def test_console_not_short_pair_keeps_gom_xa(cfg):
    out = ht.build_console_summary([_far(cfg)])
    assert "   Gom: " in out and "   Xả: " in out
    assert "Số dư tăng" not in out and "Số dư giảm" not in out


def test_telegram_short_pair_relabels_gom_xa(cfg):
    out = ht.build_telegram_text([_short(cfg)])
    assert f"\n{UP}: " in out and f"\n{DOWN}: " in out
    assert "\nGom:" not in out and "\nXả:" not in out


def test_telegram_not_short_pair_keeps_gom_xa(cfg):
    out = ht.build_telegram_text([_far(cfg)])
    assert "\nGom: " in out and "\nXả: " in out
    assert "Số dư tăng" not in out and "Số dư giảm" not in out


def test_console_bundle_short_pair_says_not_assessed(cfg):
    g = _short(cfg)["groups"]
    line = hg.console_lines(g)[1]
    assert "bundle" in line
    assert "chưa xét biến động số dư (hai lần quét chỉ cách 10 phút, chưa đủ 2 giờ để kết luận gom hay xả" in line
    assert "gần như đứng yên" not in line and "đang gom" not in line and "đang xả" not in line


def test_console_bundle_not_short_pair_keeps_move_text(cfg):
    g = _far(cfg)["groups"]
    line = hg.console_lines(g)[1]
    assert f"({hg.MOVE_TEXT[g['devbundle_move']['status']]})" in line
    assert "chưa xét biến động số dư" not in line


def test_report_top_sections_short_pair_relabelled(cfg):
    out = ht.render_export([_short(cfg)], "stamp")
    assert "  [VÍ TĂNG SỐ DƯ NHIỀU NHẤT trong 10 phút - chưa đủ 2 giờ để gọi là gom]:" in out
    assert "  [VÍ GIẢM SỐ DƯ NHIỀU NHẤT trong 10 phút - chưa đủ 2 giờ để gọi là xả]:" in out
    assert "[TOP VÍ GOM MẠNH" not in out and "[TOP VÍ XẢ MẠNH" not in out
    assert "\n    Tăng: +" in out and "\n    Giảm: -" in out
    assert "Gom thêm" not in out and "Xả bớt" not in out


def test_report_top_sections_not_short_pair_keep_old_titles(cfg):
    out = ht.render_export([_far(cfg)], "stamp")
    assert "  [TOP VÍ GOM MẠNH (ACCUMULATING)]:" in out and "  [TOP VÍ XẢ MẠNH (DISTRIBUTING)]:" in out
    assert "\n    Gom thêm: +" in out and "\n    Xả bớt: -" in out
    assert "VÍ TĂNG SỐ DƯ NHIỀU NHẤT" not in out and "VÍ GIẢM SỐ DƯ NHIỀU NHẤT" not in out


def test_short_pair_labels_without_seconds():
    up, down = ht.short_pair_move_labels((None, 2.0))
    assert up == "Số dư tăng (hai lần quét sát nhau, chưa đủ 2 giờ để gọi là gom)"
    assert down == "Số dư giảm (hai lần quét sát nhau, chưa đủ 2 giờ để gọi là xả)"
    assert ht._short_pair_when(None) == "giữa hai lần quét sát nhau"


def test_trend_sentence_says_chain_of_snapshots_two_hours_apart(cfg):
    r = _short(cfg)
    c = [x for x in r["trend"]["conclusion"] if x.startswith("Chưa đủ lần quét để xét gom dần")]
    assert c == ["Chưa đủ lần quét để xét gom dần: cần ít nhất 3 ảnh chụp ĐỦ dữ liệu, cách nhau ít nhất 2 giờ "
                 "(2 khoảng); hiện có 1 ảnh chụp trong chuỗi cách nhau ít nhất 2 giờ "
                 "(các lần quét sát nhau không tính). Chưa kết luận."]
    assert "hiện có 1. Chưa kết luận." not in ht.build_console_summary([r])


def test_trend_sentence_changed_also_when_not_short_pair(cfg):
    # hai ảnh cách 3 giờ: chuỗi có 2 ảnh, vẫn chưa đủ 3
    r = _far(cfg)
    c = [x for x in r["trend"]["conclusion"] if x.startswith("Chưa đủ lần quét để xét gom dần")]
    assert len(c) == 1 and "hiện có 2 ảnh chụp trong chuỗi cách nhau ít nhất 2 giờ (các lần quét sát nhau không tính)" in c[0]


def test_short_pair_wording_does_not_change_verdict_level(cfg):
    a, b = _short(cfg), _far(cfg)
    assert a["groups"]["verdict"]["level"] in ("xanh", "vang", "do")
    assert b["groups"]["verdict"]["level"] in ("xanh", "vang", "do")
