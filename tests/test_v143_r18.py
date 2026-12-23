"""Test v1.4.3 r18: (1) cảnh báo "⚠️ Hai lần quét chỉ cách ..." khi KHÔNG phải short_pair (đã có chuỗi lần quét cách
>= CHAIN_MIN_GAP_HOURS) nhưng hai lần quét gần nhất cách < 2 giờ: thêm ghi chú "(kết luận và mục GOM HAY XẢ bên dưới dựa
trên chuỗi lần quét cách nhau ít nhất 2 giờ)"; short_pair giữ câu cũ. Báo cáo và console.
(2) short_pair: lý do kết luận Đỏ/Vàng thay "đang gom"/"đang xả"/"gần như đứng yên" (trạng thái biến động của dev,
dev+bundle, nhóm tính từ khoảng ngắn) bằng "chưa xét biến động số dư (hai lần quét chỉ cách N phút, chưa đủ 2 giờ...)";
lý do chỉ tồn tại vì trạng thái biến động ("giá tăng nhưng nhóm lớn đang xả") giữ chữ; mức màu không đổi.
Không short_pair thì giữ nguyên. (3) Lý do Vàng của Warren dùng independent_move tính theo chuỗi >= 2 giờ.
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import copy

import holder_groups as hg
import holder_tracker as ht
from test_groups import fw, snap
from test_v143_r14 import _h, _result

import pytest

M12 = 12 / 60
WARN = "thay đổi số dư trong khoảng này chưa đủ để kết luận gom hay xả; gom/xả xem ở mục GOM HAY XẢ."
SUF = " (kết luận và mục GOM HAY XẢ bên dưới dựa trên chuỗi lần quét cách nhau ít nhất 2 giờ)"
PHRASE = "chưa xét biến động số dư (hai lần quét chỉ cách 12 phút, chưa đủ 2 giờ để kết luận gom hay xả)"
MOVES = ("đang gom", "đang xả", "gần như đứng yên")


@pytest.fixture
def cfg():
    c = ht.Config()
    c.suspect_pct = 5.0
    c.gmgn_enabled = True
    return c


def _short(cfg):
    r = _result(cfg, [snap(_h(), 0), snap(_h(), M12)])
    assert r["groups"]["flow_analysis"]["short_pair"] is True
    return r


def _close_not_short(cfg):
    r = _result(cfg, [snap(_h(), 0), snap(_h(), 3), snap(_h(), 3 + M12)])
    assert r["groups"]["flow_analysis"]["short_pair"] is False
    return r


def _far(cfg):
    r = _result(cfg, [snap(_h(), 0), snap(_h(), 3)])
    assert r["groups"]["flow_analysis"]["short_pair"] is False
    return r


# ---- mục 1: ghi chú chuỗi >= 2 giờ trong cảnh báo ----
def test_warning_not_short_pair_adds_chain_note(cfg):
    r = _close_not_short(cfg)
    frag = "⚠️ Hai lần quét chỉ cách 12 phút: " + WARN + SUF
    assert frag in ht.render_export([r], "s")
    assert "   " + frag in ht.build_console_summary([r])


def test_warning_short_pair_keeps_current_sentence(cfg):
    r = _short(cfg)
    old = "⚠️ Hai lần quét chỉ cách 12 phút: " + WARN
    rep, con = ht.render_export([r], "s"), ht.build_console_summary([r])
    assert old in rep and "   " + old in con
    assert "dựa trên chuỗi lần quét cách nhau" not in rep + con


def test_warning_gap_lines_by_short_pair_flag():
    sp = {"gap_seconds": 660, "groups": {"flow_analysis": {"short_pair": True, "short_pair_gap_hours": 2.0}}}
    ns = {"gap_seconds": 660, "groups": {"flow_analysis": {"short_pair": False, "short_pair_gap_hours": 2.0}}}
    assert ht.gap_lines(sp)[1] == "⚠️ Hai lần quét chỉ cách 11 phút: " + WARN
    assert ht.gap_lines(ns)[1] == "⚠️ Hai lần quét chỉ cách 11 phút: " + WARN + SUF


def test_warning_chain_note_uses_configured_gap_hours():
    item = {"gap_seconds": 660, "trend": {"min_gap_hours": 3.0},
            "groups": {"flow_analysis": {"short_pair": False}}}
    assert ht.gap_lines(item)[1].endswith("(kết luận và mục GOM HAY XẢ bên dưới dựa trên chuỗi lần quét cách nhau "
                                          "ít nhất 3 giờ)")


def test_no_warning_when_gap_two_hours_or_more(cfg):
    r = _far(cfg)
    assert "Hai lần quét chỉ cách" not in ht.render_export([r], "s") + ht.build_console_summary([r])


# ---- mục 2: lý do Đỏ/Vàng khi short_pair ----
def _mv(st, net=0.0):
    return {"series_pct": [1.0, 1.0 + net], "net_pct": net, "last_pct": net, "status": st}


def _variant(cfg, **kw):
    g = copy.deepcopy(_short(cfg)["groups"])
    for k, v in kw.items():
        if k == "groups":
            g["groups"] = v
        else:
            g[k] = v
    return g


def _grp(kind, pct, st):
    return {"kind": kind, "pct": pct, "move": _mv(st), "track": {"status": "trung_tinh"}}


def _as_not_short(g):
    g = copy.deepcopy(g)
    g["flow_analysis"] = dict(g["flow_analysis"], short_pair=False)
    return g


CASES = {
    "yellow_dev": (dict(dev_pct=6.0, dev_move=_mv("gom", 1)), False, "vang",
                   "ví dev (tạo token / được dev nạp / dev-tracer) cầm 6.0%, đang gom"),
    "red_dev": (dict(dev_pct=12.0, dev_move=_mv("xa", -1)), False, "do",
                "ví dev (tạo token / được dev nạp / dev-tracer) cầm 12.0%, đang xả"),
    "yellow_group": (dict(groups=[_grp("funder", 9.0, "gom")]), False, "vang",
                     "nhóm cùng nguồn tiền cầm 9.0%, đang gom"),
    "red_funder_group": (dict(groups=[_grp("funder", 16.0, "yen")]), False, "do",
                         "một nhóm cùng nguồn tiền cầm 16.0%, gần như đứng yên"),
    "red_devbundle_xa": (dict(bundle_pct=12.0, devbundle_pct=12.0, devbundle_move=_mv("xa", -1)), False, "do",
                         "nhóm dev+bundle cầm 12.0% (dev 0.0%, bundle 12.0%), đang xả (dựa trên nhãn GMGN)"),
    "yellow_devbundle": (dict(bundle_pct=12.0, devbundle_pct=12.0, devbundle_move=_mv("yen")), False, "vang",
                         "nhóm dev+bundle cầm 12.0% (dev 0.0%, bundle 12.0%), gần như đứng yên (dựa trên nhãn GMGN)"),
}


@pytest.mark.parametrize("name", sorted(CASES))
def test_short_pair_red_yellow_reason_replaces_move_words(cfg, name):
    kw, dw, level, old_first = CASES[name]
    g = _variant(cfg, **kw)
    before = hg.verdict(_as_not_short(g), cfg, dw, None)
    assert before["level"] == level and before["red" if level == "do" else "yellow"][0] == old_first
    v = hg.verdict(g, cfg, dw, None)
    assert v["level"] == level                      # mức màu không đổi
    assert len(v["red"]) == len(before["red"]) and len(v["yellow"]) == len(before["yellow"])
    hits = [(", " + w, w) for w in MOVES if ", " + w in old_first]
    assert len(hits) == 1
    i = old_first.index(hits[0][0]) + 2
    word = hits[0][1]
    assert v["red" if level == "do" else "yellow"][0] == old_first[:i] + PHRASE + old_first[i + len(word):]
    assert not any(w in x for x in v["red"] + v["yellow"] for w in MOVES)


def test_short_pair_reason_shown_in_report_and_console(cfg):
    r = _short(cfg)
    g = _variant(cfg, groups=[dict(_grp("funder", 9.0, "gom"), members=[fw(1), fw(2)], holding=2, reasons=[], track={"status": "trung_tinh", "notes": []})])
    r["groups"] = g
    g["verdict"] = hg.verdict(g, cfg, False, None)
    assert g["verdict"]["level"] == "vang"
    want = "🟡 Vàng: Nhóm cùng nguồn tiền cầm 9.0%, " + PHRASE + "."
    assert want in ht.render_export([r], "s")
    assert want in ht.build_console_summary([r])


def test_short_pair_reasons_without_move_words_unchanged(cfg):
    for t10, level in ((35.0, "vang"), (55.0, "do")):
        g = _variant(cfg, top10_real_pct=t10)
        v, b = hg.verdict(g, cfg, False, None), hg.verdict(_as_not_short(g), cfg, False, None)
        assert v["level"] == b["level"] == level
        assert v["red"] == b["red"] and v["yellow"] == b["yellow"]


def test_short_pair_reason_existing_only_because_of_move_keeps_text_and_level(cfg):
    # "giá tăng nhưng nhóm lớn đang xả" chỉ có khi dev+bundle/nhóm đang xả theo khoảng ngắn: giữ chữ, giữ mức Đỏ
    g = _variant(cfg, bundle_pct=12.0, devbundle_pct=12.0, devbundle_move=_mv("xa", -1))
    v, b = hg.verdict(g, cfg, True, None), hg.verdict(_as_not_short(g), cfg, True, None)
    assert v["level"] == b["level"] == "do"
    assert "giá tăng nhưng nhóm lớn đang xả" in v["red"] and "giá tăng nhưng nhóm lớn đang xả" in b["red"]


def test_short_pair_green_unchanged(cfg):
    g = _short(cfg)["groups"]
    assert g["verdict"]["line"].startswith("🟢 Chưa thấy cờ đỏ: không thấy nhóm cùng chủ cầm từ 8% tổng cung trở lên")


def test_not_short_pair_red_yellow_keep_move_words(cfg):
    for r in (_close_not_short(cfg), _far(cfg)):
        g = copy.deepcopy(r["groups"])
        g["groups"] = [_grp("funder", 9.0, "gom")]
        v = hg.verdict(g, cfg, False, None)
        assert v["level"] == "vang" and v["yellow"][0] == "nhóm cùng nguồn tiền cầm 9.0%, đang gom"
        assert "chưa xét biến động số dư" not in v["line"]


# ---- mục 3: lý do Vàng của Warren ----
def test_yellow_net_decline_uses_independent_move_of_chain_not_latest_short_gap(cfg):
    # kiểu Warren: chuỗi cách >= 2 giờ có ví độc lập fw(3) tăng dần ("gom"), khoảng gần nhất 12 phút fw(3) giảm
    up = [snap(_h(), 0), snap(_h(**{fw(3): 20000}), 3), snap(_h(**{fw(3): 30000}), 6)]
    r_chain_gom = _result(cfg, up + [snap(_h(**{fw(3): 25000}), 6 + M12)])
    g = r_chain_gom["groups"]
    assert g["flow_analysis"]["short_pair"] is False
    # chuỗi neo ở ảnh hiện tại: 0 giờ, 3 giờ, 6 giờ 12 phút (ảnh 6 giờ cách ảnh hiện tại 12 phút nên bị bỏ)
    assert r_chain_gom["trend"]["chain_names"] == [up[0][0], up[1][0], r_chain_gom["time_current"]]
    assert len(g["independent_move"]["series_pct"]) == 3 and g["independent_move"]["status"] == "gom"
    # khoảng ngắn 6 giờ -> 6 giờ 12 phút: fw(3) giảm 30000 -> 25000, nhưng chuỗi vẫn "gom"
    v = hg.verdict(g, cfg, False, -1.0)
    assert v["level"] == "vang" and v["yellow"][0].startswith("không thấy cờ đỏ, nhưng số dư ví thường")

    # trạng thái lấy theo chuỗi: số điểm của independent_move bằng số ảnh trong chuỗi >= 2 giờ
    flat = [snap(_h(), 0), snap(_h(), 3), snap(_h(), 6)]
    r2 = _result(cfg, flat + [snap(_h(**{fw(3): 30000}), 6 + M12)])
    assert len(r2["groups"]["independent_move"]["series_pct"]) == len(r2["trend"]["chain_names"]) == 3
    assert r2["time_previous"] not in r2["trend"]["chain_names"]   # ảnh liền trước (cách 12 phút) không nằm trong chuỗi
