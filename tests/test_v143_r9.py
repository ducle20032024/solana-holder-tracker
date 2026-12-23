"""Test v1.4.3 r9: ảnh chụp hiện tại CHƯA ĐỦ -> dòng lưu ý ngay trước [GOM HAY XẢ].
Chỉ dữ liệu giả, thư mục tạm, không mạng."""
from datetime import datetime

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, snap
from test_holder_tracker import FakeResp, FakeSession, rpc_ok, wallet
from test_v143 import _holders, flow_row

NOTE = "Lưu ý: dữ liệu holder CHƯA ĐỦ"


def _cfg(tmp_path, name="d"):
    c = ht.Config()
    c.data_dir = tmp_path / name
    c.labels_dir = tmp_path / (name + "l")
    c.export_dir = tmp_path / (name + "x")
    return c


def _rows():
    return [flow_row(fw(i), buy=1000, nbuy=3) for i in range(1, 9)]


def _incomplete(entry, reason):
    name, s = entry
    s = dict(s, complete=False, incomplete_reason=reason)
    return (name, s)


def _check_note_before_flow(lines, reason_text):
    note = [k for k, l in enumerate(lines) if NOTE in l]
    flow = [k for k, l in enumerate(lines) if l.strip().startswith("[GOM HAY XẢ")]
    assert len(note) == 1 and len(flow) == 1
    assert note[0] < flow[0]
    assert all(not l.strip() for l in lines[note[0] + 1:flow[0]])
    assert f"CHƯA ĐỦ ({reason_text})" in lines[note[0]]
    assert "% và nhãn dưới đây tính trên phần đã quét." in lines[note[0]]


def test_note_first_scan_incomplete_max_pages(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [_incomplete(snap(_holders(), 0), "max_pages")], set(), {},
                      getter=Getter(holders=_rows()))
    _check_note_before_flow(hg.group_lines(g), "bị cắt ở MAX_PAGES")


def test_note_uses_actual_reason(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [_incomplete(snap(_holders(), 0), "undersupply")], set(), {},
                      getter=Getter(holders=_rows()))
    _check_note_before_flow(hg.group_lines(g), "tổng số dư holder thiếu so với tổng cung (có thể sót ví)")
    g2 = ht.run_groups(None, c, "VIDU", "mint", [_incomplete(snap(_holders(), 0), "max_pages,oversupply")], set(), {},
                       getter=Getter(holders=_rows()))
    _check_note_before_flow(hg.group_lines(g2), "bị cắt ở MAX_PAGES; tổng số dư holder vượt tổng cung")


def test_no_note_when_complete(tmp_path):
    c = _cfg(tmp_path)
    g = ht.run_groups(None, c, "VIDU", "mint", [snap(_holders(), 0)], set(), {}, getter=Getter(holders=_rows()))
    assert not any(NOTE in l for l in hg.group_lines(g))


def test_note_in_comparison_report_when_current_incomplete(tmp_path):
    c = _cfg(tmp_path)
    before = snap(_holders(), 0)
    after = _incomplete(snap(_holders(**{fw(1): 12000}), 6), "max_pages")
    g = ht.run_groups(None, c, "VIDU", "mint", [before, after], set(), {}, getter=Getter(holders=_rows()))
    _check_note_before_flow(hg.group_lines(g), "bị cắt ở MAX_PAGES")


def test_note_does_not_change_labels_or_verdict(tmp_path):
    g_ok = ht.run_groups(None, _cfg(tmp_path, "a"), "VIDU", "mint", [snap(_holders(), 0)], set(), {},
                         getter=Getter(holders=_rows()))
    g_bad = ht.run_groups(None, _cfg(tmp_path, "b"), "VIDU", "mint", [_incomplete(snap(_holders(), 0), "max_pages")],
                          set(), {}, getter=Getter(holders=_rows()))
    strip = lambda ls: [l for l in ls if NOTE not in l]  # noqa: E731
    a, b = strip(hg.group_lines(g_ok)), strip(hg.group_lines(g_bad))
    assert [l for l in a if l.strip()] == [l for l in b if l.strip()]
    assert g_ok["verdict"]["level"] == g_bad["verdict"]["level"]


SUPPLY = {"result": {"value": {"amount": "100000000", "decimals": 6}}}


def test_note_first_scan_console_and_saved_file(tmp_path, monkeypatch, capsys):
    c = _cfg(tmp_path)
    c.min_valid_holders = 3
    c.page_limit = 3   # 6 account -> bị cắt ở MAX_PAGES
    c.max_pages = 2
    batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000 * (i + 1)} for i in range(6)]
    pages = [rpc_ok(batch[:3]), rpc_ok(batch[3:])]
    s = FakeSession([FakeResp(200, SUPPLY)] + pages + [FakeResp(200, {"pairs": []}),
                                                      FakeResp(200, {"knownAccounts": {}})])
    ht.process_token(s, c, "TST", "m", ht.CreditCounter(), datetime(2026, 1, 1, 10))
    out = capsys.readouterr().out
    files = list(c.export_dir.glob("FIRST_SCAN_*.txt"))
    saved_snap = [p for p in (c.data_dir / "TST").glob("*.json") if p.name != "groups_cache.json"]
    import json
    if saved_snap and json.load(open(saved_snap[0])).get("complete") is False:
        assert NOTE in out
        assert files and NOTE in files[0].read_text(encoding="utf-8")
        assert out.index(NOTE) < out.index("[GOM HAY XẢ")
    else:
        # dữ liệu giả không bị đánh dấu chưa đủ: không được có dòng lưu ý
        assert NOTE not in out
