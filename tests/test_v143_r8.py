"""Test v1.4.3 r8: lần quét đầu in và lưu đủ báo cáo (gom hay xả, tiềm năng, tóm tắt);
không có danh sách GMGN thì ghi rõ thiếu dữ liệu thay vì "không thấy nhóm đang gom".
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
import json
from datetime import datetime

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, snap
from test_holder_tracker import FakeResp, FakeSession, rpc_ok, wallet
from test_v143 import _holders, flow_row


def _cfg(tmp_path, name="d"):
    c = ht.Config()
    c.data_dir = tmp_path / name
    c.labels_dir = tmp_path / (name + "l")
    c.export_dir = tmp_path / (name + "x")
    return c


def _sold_rows():
    # mọi ví đều đã bán bớt -> không có ai "đang gom", nhưng nhãn vẫn có
    return [flow_row(fw(i), buy=1000, sell=800, nbuy=3, sold_pct=0.8) for i in range(1, 9)]


# ---------------- 2. câu chữ khi thiếu danh sách GMGN ----------------
def test_no_gmgn_list_says_missing_data(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(fail=True))
    assert g["flow_analysis"]["gmgn_list_ok"] is False
    text = "\n".join(hg.group_lines(g))
    assert "Chưa xác định được nhóm hay ví nào đang gom: GMGN không trả danh sách holder nên nhãn gom/xả đều là chưa rõ." in text
    assert "Nhóm đang gom có tiềm năng không: chưa xác định được ai đang gom (không có nhãn GMGN) nên chưa đánh giá." in text
    assert "Không thấy nhóm hay ví độc lập nào đang gom" not in text
    assert "không thấy nhóm đang gom nên chưa đánh giá" not in text


def test_gmgn_disabled_says_missing_data(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {})
    text = "\n".join(hg.group_lines(g))
    assert hg.MSG_NO_GMGN_LIST_ACCUM in text


def test_with_gmgn_list_keeps_old_wording_when_nobody_accumulates(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(holders=_sold_rows()))
    assert g["flow_analysis"]["gmgn_list_ok"] is True and not g["flow_analysis"]["accum"]
    text = "\n".join(hg.group_lines(g))
    assert "Không thấy nhóm hay ví độc lập nào đang gom (theo nhãn GMGN)." in text
    assert "không thấy nhóm đang gom nên chưa đánh giá" in text
    assert hg.MSG_NO_GMGN_LIST_ACCUM not in text


def test_saved_gmgn_list_keeps_old_wording(tmp_path):
    c = _cfg(tmp_path)
    d = c.data_dir / "VIDU"
    d.mkdir(parents=True)
    rows = hg.parse_gmgn_holders({"code": 0, "data": {"list": _sold_rows()}})
    (d / hg.GMGN_SAVED_FILE).write_text(json.dumps({"scan": "2026-12-22_10-00-00+0700", "saved_at": __import__("time").time(),
                                                    "n_rows": len(rows), "holders": rows}))
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(fail=True))
    text = "\n".join(hg.group_lines(g))
    assert "dùng danh sách GMGN đã lưu" in text
    assert "Không thấy nhóm hay ví độc lập nào đang gom (theo nhãn GMGN)." in text
    assert hg.MSG_NO_GMGN_LIST_ACCUM not in text


def test_missing_wording_does_not_change_verdict(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(fail=True))
    assert g["verdict"]["level"] in ("do", "vang", "xanh")
    assert "Chưa xác định" not in g["verdict"]["line_ref"]


# ---------------- 1. lần quét đầu in và lưu đủ báo cáo ----------------
SUPPLY = {"result": {"value": {"amount": "100000000", "decimals": 6}}}


def _session(batch):
    return FakeSession([FakeResp(200, SUPPLY), rpc_ok(batch),
                        FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])


def _batch():
    return [{"address": f"t{i}", "owner": wallet(i), "amount": 1000 * (i + 1)} for i in range(6)]


def _use_gmgn(monkeypatch, rows):
    getter = Getter(holders=rows)
    monkeypatch.setattr(hg, "make_gmgn_getter", lambda cfg, *a, **k: getter)


def test_first_scan_prints_full_group_report(tmp_path, monkeypatch, capsys):
    c = _cfg(tmp_path)
    c.min_valid_holders = 3
    c.gmgn_enabled = True
    _use_gmgn(monkeypatch, [flow_row(wallet(i), buy=1000, nbuy=3) for i in range(6)])
    r = ht.process_token(_session(_batch()), c, "TST", "m", ht.CreditCounter(), datetime(2026, 1, 1, 10))
    out = capsys.readouterr().out
    assert r is None
    for head in ("[AI THẬT SỰ ĐANG CẦM COIN", "[GOM HAY XẢ", "[TIỀM NĂNG NHÓM ĐANG GOM", "[TÓM TẮT]"):
        assert head in out, head
    assert "Đây là mốc đầu tiên" in out
    assert out.index("[AI THẬT SỰ ĐANG CẦM COIN") < out.index("[GOM HAY XẢ") < out.index("[TIỀM NĂNG NHÓM ĐANG GOM") \
        < out.index("[TÓM TẮT]") < out.index("[AN TOÀN HỢP ĐỒNG") if "[AN TOÀN HỢP ĐỒNG" in out else True
    files = sorted(p.name for p in c.export_dir.glob("*.txt"))
    assert len(files) == 1 and files[0].startswith("FIRST_SCAN_")
    saved = (c.export_dir / files[0]).read_text(encoding="utf-8")
    assert "[GOM HAY XẢ" in saved and "[TÓM TẮT]" in saved and "Đây là mốc đầu tiên" in saved


def test_run_once_first_scan_saves_one_report(tmp_path, monkeypatch, capsys):
    c = _cfg(tmp_path)
    c.min_valid_holders = 3
    c.ai_provider = "none"
    monkeypatch.setattr(ht, "load_tokens", lambda p: {"TST": "m"})
    monkeypatch.setattr(ht, "new_session", lambda: _session(_batch()))
    ht.run_once(c, session=_session(_batch()), now=datetime(2026, 1, 1, 10))
    out = capsys.readouterr().out
    files = sorted(p.name for p in c.export_dir.glob("*.txt"))
    assert len(files) == 1 and files[0].startswith("FIRST_SCAN_")
    assert "Chưa có dữ liệu đối soát" not in out
    assert "[GOM HAY XẢ" in out
    saved = (c.export_dir / files[0]).read_text(encoding="utf-8")
    # không có danh sách GMGN (conftest tắt GMGN): báo cáo lưu phải ghi thiếu dữ liệu
    assert hg.MSG_NO_GMGN_LIST_ACCUM in saved


def test_second_scan_still_writes_comparison_report_only(tmp_path, monkeypatch):
    c = _cfg(tmp_path)
    c.min_valid_holders = 3
    ht.process_token(_session(_batch()), c, "TST", "m", ht.CreditCounter(), datetime(2026, 1, 1, 10))
    second = _batch()
    second[0]["amount"] = 5000
    r2 = ht.process_token(_session(second), c, "TST", "m", ht.CreditCounter(), datetime(2026, 1, 1, 12))
    assert r2 is not None and r2["time_previous"]
    txt = ht.render_export([r2], "x")
    assert "Đối soát giữa" in txt
    names = sorted(p.name for p in c.export_dir.glob("*.txt"))
    assert len(names) == 1 and names[0].startswith("FIRST_SCAN_")
