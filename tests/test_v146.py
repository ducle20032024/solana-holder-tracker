"""Tests for v1.4.6: top 1-50 must rise >= group_move_pct to say ĐANG ĐƯỢC GOM, suspected wallet
transfers (same raw balance moves to a new wallet) are not counted as sells, dead-zone wording in the
action blocker. Synthetic data only, no network, no real data folders."""
import copy
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, gm_row
from test_v143 import flow_row
from test_v144 import _accum_ent, _base_item, _snap, _w


def test_version_is_146():
    assert ht.VERSION == "1.4.8"


# ---------- gom threshold ----------
def test_tiny_top50_rise_is_not_gom():
    # AgenC 29/12: hạng 1-50 21.59% -> 21.61% (+0.03%)
    item = _base_item(chain_len=2, top50_series=(21.5881, 21.6147), ord_win=-0.10, ord_last=-0.10,
                      price_last=-7.72, accum=[_accum_ent(0.42)], risk_level="xanh")
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "khong_ro_xu_huong"
    assert act["action_color"] == "vang"


def test_top50_rise_at_threshold_is_gom():
    item = _base_item(chain_len=2, top50_series=(49.40, 49.50), ord_win=0.2, ord_last=0.2,
                      accum=[_accum_ent(3.0)], risk_level="xanh")
    assert ht.compute_action_conclusion(item)["trend_code"] == "gom"


def test_pino_like_rise_still_gom():
    # pino 29/12: +0.46% stays ĐANG ĐƯỢC GOM; action stays CHƯA NÊN VÀO because ordinary fell
    item = _base_item(chain_len=2, top50_series=(49.4698, 49.9334), ord_win=-0.76, ord_last=-0.76,
                      price_last=-18.59, accum=[_accum_ent(2.78)], risk_level="vang")
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "gom"
    assert "ví thường giảm: cả cửa sổ -0.76%" in act["action_text"]


# ---------- dead-zone wording ----------
def test_deadzone_drop_wording_in_action():
    item = _base_item(chain_len=2, top50_series=(40.0, 41.0), ord_win=-0.10, ord_last=-0.10,
                      accum=[_accum_ent(3.0)], risk_level="xanh")
    act = ht.compute_action_conclusion(item)
    assert act["trend_code"] == "gom"
    assert "ví thường giảm nhẹ trong vùng nhiễu" in act["action_text"]
    assert "ví thường giảm:" not in act["action_text"]
    assert act["action_color"] == "vang"   # điều kiện không đổi


# ---------- suspected transfers ----------
def _pair(prev, cur, supply=1_000_000):
    s1 = _snap(prev, "2026-12-28T03:00:00+00:00", supply=supply)
    s2 = _snap(cur, "2026-12-29T01:00:00+00:00", supply=supply)
    return ht.analyze_trend([("2026-12-28_10-00-00+0700", s1), ("2026-12-29_08-00-00+0700", s2)], set())


def test_exact_balance_move_to_new_wallet_is_transfer_not_big_seller():
    a, b, c, d = _w(1), _w(2), _w(3), _w(4)
    prev = {a: 15000, b: 20000, c: 5000, d: 4000}      # a = 1.5% supply
    cur = {b: 20000, c: 5000, d: 4000, _w(9): 15000}   # a -> 0, new wallet holds exactly 15000
    tr = _pair(prev, cur)
    assert [(t["from"], t["to"]) for t in tr["possible_transfers"]] == [(a, _w(9))]
    assert tr["last_big_sellers"] == []
    assert tr["last_largest_seller"] is None or tr["last_largest_seller"]["wallet"] != a


def test_real_sell_out_without_match_stays_big_seller():
    a, b, c = _w(1), _w(2), _w(3)
    tr = _pair({a: 15000, b: 20000, c: 5000}, {b: 20000, c: 5000, _w(9): 14000})
    assert tr["possible_transfers"] == []
    assert [s["wallet"] for s in tr["last_big_sellers"]] == [a]


def test_ambiguous_match_is_not_transfer():
    a, b, c = _w(1), _w(2), _w(3)
    # two new wallets hold the same amount -> not unique -> no transfer
    tr = _pair({a: 15000, b: 20000, c: 5000}, {b: 20000, c: 5000, _w(10): 15000, _w(9): 15000})
    assert tr["possible_transfers"] == []
    assert [s["wallet"] for s in tr["last_big_sellers"]] == [a]


def test_small_exact_match_below_min_is_ignored():
    a, b, c = _w(1), _w(2), _w(3)
    tr = _pair({a: 400, b: 20000, c: 5000}, {b: 20000, c: 5000, _w(9): 400})   # 0.04% < 0.05%
    assert tr["possible_transfers"] == []


def test_transfer_labels_in_rows():
    a, n = _w(1), _w(9)
    tags = ht._transfer_tags({"possible_transfers": [{"from": a, "to": n, "raw": 1, "pct": 1.0}]})
    out = ht._fmt_row_lines({"wallet": a, "status": "thoat", "notes": [], "diff": -1.0, "diff_raw": -1,
                             "pct_supply_diff": -1.5, "prev": 1.0, "current": 0.0,
                             "pct_supply_current": 0.0, "rank_current": None, "rank_previous": 3},
                            "TST", "Xả bớt", 0, tags)
    assert "NGHI CHUYỂN SANG VÍ MỚI" in out[0]
    assert "ĐÃ BÁN SẠCH" not in out[0]


# ---------- review fixes A and B ----------
SRC, DST, BUYER, PEER, STABLE = (_w(n) for n in (1, 9, 2, 4, 10))
SUPPLY = 1_000_000


def _entries(states, gap_hours=6):
    entries = []
    for i, holders in enumerate(states):
        t = datetime(2026, 12, 28, tzinfo=timezone.utc) + timedelta(hours=i * gap_hours)
        entries.append((t.strftime("%Y-%m-%d_%H-%M-%S+0000"),
                        _snap(holders, t.isoformat(), supply=SUPPLY)))
    return entries


def _pipeline(tmp_path, states, rows=None, gap_hours=6, name="run"):
    cfg = ht.Config()
    cfg.data_dir = tmp_path / name / "data"
    cfg.labels_dir = tmp_path / name / "labels"
    cfg.export_dir = tmp_path / name / "exports"
    for n in (1, 9, 2, 4, 10):
        assert not ht._is_pda(_w(n))
    entries = _entries(states, gap_hours)
    trend = ht.analyze_trend(entries, set(), cfg)
    getter = Getter(holders=rows) if rows is not None else Getter(fail=True)
    groups = ht.run_groups(None, cfg, "TST", _w(999), entries, set(), {}, getter=getter,
                           dist_warning=trend["dist_warning"], net_pct=ht.ordinary_net_pct({}, trend))
    assert groups is not None
    ht.add_trend_context(groups, trend, cfg, trend["dist_warning"], ht.ordinary_net_pct({}, trend))
    item = ht.compare_snapshots(entries[-1][1], entries[-2][1], set(), {}, cfg)
    item.update({"symbol": "TST", "mint": _w(999), "trend": trend, "groups": groups})
    item["action"] = ht.compute_action_conclusion(item, cfg)
    return item


def _baton_states(received=4619, with_destination=True):
    # baton 29/12: EJW95C -> 0, E6n4E1 mới nhận đúng cùng số dư (0.4619% supply)
    amount = 4619
    states = []
    for i in range(3):
        h = {SRC: amount, BUYER: 12000 + i * 1500, STABLE: 30000}
        states.append(h)
    last = {BUYER: 16500, STABLE: 30000}
    if with_destination:
        last[DST] = received
    states.append(last)
    return states


def test_baton_transfer_destination_is_not_accumulating_team(tmp_path):
    tr_item = _pipeline(tmp_path, _baton_states(), name="transfer")
    absent = _pipeline(tmp_path, _baton_states(with_destination=False), name="absent")
    buyer = _pipeline(tmp_path, _baton_states(received=4620), name="buyer")

    assert [(t["from"], t["to"]) for t in tr_item["trend"]["possible_transfers"]] == [(SRC, DST)]
    _, _, meta = ht._eval_team_strength(tr_item["groups"], tr_item["trend"])
    _, _, absent_meta = ht._eval_team_strength(absent["groups"], absent["trend"])
    _, _, buyer_meta = ht._eval_team_strength(buyer["groups"], buyer["trend"])

    fa = tr_item["groups"]["flow_analysis"]
    assert DST not in {w for e in fa["accum"] for w in e["members"]}
    assert DST not in {a["wallet"] for a in tr_item["trend"]["accumulators"]}
    assert meta["n_sides"] == absent_meta["n_sides"] == 1
    assert meta["team_pct"] == pytest.approx(absent_meta["team_pct"])
    assert meta["team_pct"] == pytest.approx(1.65)
    assert "1 bên gom" in tr_item["action"]["team_text"]
    assert tr_item["trend"]["last_big_sellers"] == []

    # Control: a new wallet with a different balance is still a real new accumulator.
    assert DST in {w for e in buyer["groups"]["flow_analysis"]["accum"] for w in e["members"]}
    assert buyer_meta["n_sides"] == 2
    assert buyer_meta["team_pct"] == pytest.approx(1.65 + 0.462)


def test_transfer_destination_not_in_trend_accumulators():
    # The destination previously appeared and left, so its raw series would otherwise look like gradual accumulation.
    states = [
        {SRC: 12000, BUYER: 10000, STABLE: 30000},
        {SRC: 12000, DST: 100, BUYER: 11000, STABLE: 30000},
        {SRC: 12000, BUYER: 12000, STABLE: 30000},
        {DST: 12000, BUYER: 13000, STABLE: 30000},
    ]
    tr = ht.analyze_trend(_entries(states), set())
    assert [(t["from"], t["to"]) for t in tr["possible_transfers"]] == [(SRC, DST)]
    assert [a["wallet"] for a in tr["accumulators"]] == [BUYER]
    assert tr["accumulator_count"] == 1
    assert tr["groups"] == []


def test_transfer_destination_remains_excluded_on_later_scan(tmp_path):
    states = [
        {SRC: 30711, BUYER: 12000, STABLE: 40000},
        {DST: 30711, BUYER: 13000, STABLE: 40000},
        {DST: 30711, BUYER: 14000, STABLE: 40000},
    ]
    item = _pipeline(tmp_path, states)
    assert item["trend"]["possible_transfers"] == []
    assert [e["members"] for e in item["groups"]["flow_analysis"]["accum"]] == [[BUYER]]


@pytest.mark.parametrize("peer_buys", [False, True])
def test_group_accumulating_excludes_transfer_destination(tmp_path, peer_buys):
    funder = _w(13)
    peer_last = 12000 if peer_buys else 10000
    states = [
        {SRC: 4619, PEER: 10000, STABLE: 30000},
        {SRC: 4619, PEER: 10000, STABLE: 30000},
        {DST: 4619, PEER: peer_last, STABLE: 30000},
    ]
    rows = [gm_row(DST, funder=funder), gm_row(PEER, funder=funder)]
    item = _pipeline(tmp_path, states, rows=rows)
    g = item["groups"]
    assert any(set(gr["members"]) == {DST, PEER} for gr in g["groups"])
    accum = g["flow_analysis"]["accum"]
    if peer_buys:
        assert [e["members"] for e in accum] == [[PEER]]
        assert accum[0]["pct"] == pytest.approx(1.2)
        _, _, meta = ht._eval_team_strength(g, item["trend"])
        assert meta["team_pct"] == pytest.approx(1.2)
        assert "1 nhóm cùng chủ đang gom (cầm 1.20%)" in hg.layers_text(g)
    else:
        assert accum == []
        assert "nhóm cùng chủ đang gom" not in hg.layers_text(g)
    assert "_transfer_ctx" not in repr(g)


def test_short_pair_gmgn_basis_excludes_transfer_destination(tmp_path):
    states = [
        {SRC: 4619, BUYER: 12000, STABLE: 30000},
        {DST: 4619, BUYER: 13000, STABLE: 30000},
    ]
    rows = [flow_row(DST, buy=1000, nbuy=2), flow_row(BUYER, buy=1000, nbuy=2)]
    item = _pipeline(tmp_path, states, rows=rows, gap_hours=0.25)
    fa = item["groups"]["flow_analysis"]
    assert fa["short_pair"]
    assert [e["members"] for e in fa["accum"]] == [[BUYER]]


def test_transfer_alone_does_not_make_top50_accumulation(tmp_path):
    states = [
        {SRC: 30711, BUYER: 12000, STABLE: 40000},
        {SRC: 30711, BUYER: 13500, STABLE: 40000},
        {DST: 30711, BUYER: 13500, STABLE: 40000},
    ]
    item = _pipeline(tmp_path, states)
    assert item["groups"]["flow_analysis"]["accum"]
    assert item["action"]["trend_code"] == "khong_ro_xu_huong"
    assert "bỏ phần nghi chuyển ví" in item["action"]["trend_text"]


@pytest.mark.parametrize("amount,shown", [(10000, True), (30711, True), (9999, False), (4619, False)])
def test_big_transfer_note_threshold_and_unchanged_colour(amount, shown):
    prev = {SRC: amount, BUYER: 20000, STABLE: 30000}
    cur = {DST: amount, BUYER: 20000, STABLE: 30000}
    tr = ht.analyze_trend(_entries([prev, cur]), set())
    assert [(t["from"], t["to"]) for t in tr["possible_transfers"]] == [(SRC, DST)]
    assert tr["last_big_sellers"] == []

    for risk in ("xanh", "vang", "do"):
        for mode in ("gom", "none", "xa"):
            kwargs = {}
            if mode == "gom":
                kwargs = {"chain_len": 2, "top50_series": (40.0, 42.0), "accum": [_accum_ent(4.0)]}
            elif mode == "xa":
                kwargs = {"chain_len": 2, "top50_series": (40.0, 42.0), "dist_warning": True}
            else:
                kwargs = {"chain_len": 2, "top50_series": (40.0, 40.0)}
            item = _base_item(risk_level=risk, **kwargs)
            base = ht.compute_action_conclusion(copy.deepcopy(item))
            item["trend"]["possible_transfers"] = copy.deepcopy(tr["possible_transfers"])
            item["trend"]["last_big_sellers"] = tr["last_big_sellers"]
            act = ht.compute_action_conclusion(item)
            for key in ("action_color", "action_code", "action_emoji", "trend_code", "risk_level", "team_text"):
                assert act[key] == base[key]
            note = (f"1 ví lớn về 0 ({-amount / SUPPLY * 100:+.2f}%) nhưng nghi chuyển sang ví mới "
                    f"{ht._short_w(DST)}, theo dõi ví mới ở lượt sau")
            item["action"] = act
            for style in ("export", "console", "telegram"):
                lines = ht.action_conclusion_lines(item, style=style)
                trend_line = next(line for line in lines if "Xu hướng:" in line)
                action_line = next(line for line in lines if "Hành động:" in line)
                assert (note in trend_line) is shown
                assert (note in action_line) is shown
            if not shown:
                assert act == base
