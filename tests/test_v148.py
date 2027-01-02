"""Comprehensive tests for holder-tracker v1.4.8 (agreed design_note_v3.md).
Covers all 29 edge-case rows, boundary tests (b2/b3 thresholds, -0.15% noise, dust < 0.01%),
monotone lot cap, pool/service receiver filtering, pre-transfer yellow cap, suffix rendering,
and every code site for nghi_chuyen.
Synthetic data only, temp dirs only, no network."""

import json

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_groups import Getter, fw, gm_row, snap  # noqa: F401
from test_v143_r19 import _g


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c


CREATOR = fw(90)
CREATOR2 = fw(91)
SUPPLY = 1_000_000


def _filler(n=70, base=5_000, step=10, offset=100):
    return {fw(offset + i): base - step * i for i in range(n)}


def _filler_rows(n=70, offset=100, funder_offset=300):
    return [gm_row(fw(offset + i), funder=fw(funder_offset + i)) for i in range(n)]


def _base_green_item(g, trend=None):
    """Build a synthetic item that would normally produce a green (vao) action."""
    if trend is None:
        trend = {
            "chain_len": 3,
            "min_gap_hours": 2.0,
            "window": {"from": "2026-12-30_00-00-00+0700", "to": "2026-12-31_00-00-00+0700", "net_pct": 0.50, "price_pct": 2.0},
            "last": {"from": "2026-12-30_12-00-00+0700", "to": "2026-12-31_00-00-00+0700", "net_pct": 0.30, "price_pct": 1.0},
            "bands": [{"label": "hạng 1-50", "lo": 1, "hi": 50, "series_pct": [30.0, 31.0, 32.0]}],
            "last_big_sellers": [],
            "last_largest_seller": None,
            "possible_transfers": [],
        }
    if "verdict" not in g:
        g["verdict"] = {"level": "xanh", "reason": "chưa thấy cờ đỏ", "line": "🟢", "line_ref": "🟢", "red": [], "yellow": []}
    if "flow_analysis" not in g:
        g["flow_analysis"] = {
            "has_pair": True, "short_pair": False, "gmgn_list_ok": True,
            "entities": [],
            "accum": [{
                "kind": "group", "name": "Nhóm mạnh", "pct": 4.0, "agree": True,
                "move": {"status": "gom", "series_pct": [2.0, 3.0, 4.0], "net_pct": 2.0, "last_pct": 1.0},
                "potential": {"status": "tiem_nang", "label": "có lịch sử lời"},
                "behavior": {"holding_long": True},
            }, {
                "kind": "wallet", "name": "Ví mạnh", "pct": 2.0, "agree": True,
                "move": {"status": "gom", "series_pct": [1.0, 1.5, 2.0], "net_pct": 1.0, "last_pct": 0.5},
                "potential": {"status": "tiem_nang", "label": "có lịch sử lời"},
                "behavior": {"holding_long": True},
            }],
        }
    return {
        "symbol": "TEST", "mint": "FakeMint", "first_scan": False, "cur_complete": True,
        "prev_complete": True, "groups": g, "trend": trend,
    }


def _run(cfg, entries, rows, creators=None, exclusions=None, labels_map=None, program_owned=None):
    if labels_map:
        cfg.labels_dir.mkdir(parents=True, exist_ok=True)
        (cfg.labels_dir / "exchanges.json").write_text(json.dumps(labels_map), encoding="utf-8")
    return hg.analyze_groups(
        None, cfg, "FakeMint", "VIDU", entries, set(exclusions or ()),
        creators if creators is not None else {CREATOR: "creator"},
        getter=Getter(holders=rows),
        program_owned=set(program_owned or ()),
    )


# --- Row 1: 8 active creator-funded wallets + 9th exited creator-funded wallet ---
def test_row01_nine_creator_funded_formation_preserved(cfg):
    filler = _filler(70)
    active = {fw(1 + i): 3_000 for i in range(8)}  # 8 * 0.30% = 2.40%
    before = {**active, fw(9): 3_300, **filler}    # 9th holds 0.33% outside top 50
    after = {**active, **filler}
    rows = [gm_row(fw(1 + i), funder=CREATOR) for i in range(9)] + _filler_rows(70)
    cfg.group_top_k = 50
    g = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    dev_groups = [x for x in g["groups"] if x["kind"] == "dev"]
    # Formation unchanged from v1.4.7: fanout is 8 (<= 8), so dev group of 8 survives!
    assert len(dev_groups) == 1
    gr = dev_groups[0]
    assert len(gr["members"]) == 8 and fw(9) not in gr["members"]
    assert gr.get("exited_attached") == [fw(9)]
    assert gr["move"]["series_pct"] == pytest.approx([2.73, 2.40])
    assert gr["move"]["status"] == "xa"
    assert g["dev_move"]["status"] == "xa"
    assert g["dev_move"]["series_pct"] == pytest.approx([2.73, 2.40])


# --- Row 2: Exited dev wallet funded a separate accumulating funder group (no bridging) ---
def test_row02_exited_dev_does_not_bridge_funder_group(cfg):
    filler = _filler(70)
    # Dev group: fw(1), fw(2) creator-funded; exited fw(3) creator-funded AND funded fw(10), fw(11)
    before = {fw(1): 10_000, fw(2): 10_000, fw(3): 3_300, fw(10): 6_000, fw(11): 6_000, **filler}
    after = {fw(1): 10_000, fw(2): 10_000, fw(10): 8_000, fw(11): 8_000, **filler}
    rows = [
        gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR),
        gm_row(fw(10), funder=fw(3)), gm_row(fw(11), funder=fw(3)),
    ] + _filler_rows(70)
    g = _run(cfg, [snap(before, 0), snap(after, 6)], rows)
    dev_groups = [x for x in g["groups"] if x["kind"] == "dev"]
    funder_groups = [x for x in g["groups"] if x["kind"] == "funder"]
    assert len(dev_groups) == 1 and len(funder_groups) == 1
    assert set(dev_groups[0]["members"]) == {fw(1), fw(2)}
    assert dev_groups[0]["move"]["status"] == "xa"
    assert set(funder_groups[0]["members"]) == {fw(10), fw(11)}
    assert funder_groups[0]["move"]["status"] == "gom"


# --- Row 3: Incomplete scan between last holding snapshot and now ---
def test_row03_incomplete_scan_between_ignored(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 3, complete=False)
    s2 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 6)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1, s2], rows)
    assert g["dev_move"]["status"] == "xa"
    assert g["dev_move"]["last_pct"] == pytest.approx(-0.33)


# --- Row 4: Complete scan < 2h earlier already shows zero (skipped by _chain_snaps) ---
def test_row04_close_complete_scan_skipped(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 5.5)  # 0.5h before s2 -> skipped
    s2 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 6.0)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1, s2], rows)
    assert g["dev_move"]["series_pct"] == pytest.approx([2.73, 2.40])
    assert g["dev_move"]["status"] == "xa"


# --- Row 5: Held -> zero -> zero, holding snapshot still selected ---
def test_row05_held_zero_zero_suffix_only_on_latest_interval(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 4)
    s2 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 8)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1, s2], rows)
    assert g["dev_move"]["series_pct"] == pytest.approx([2.73, 2.40, 2.40])
    assert g["dev_move"]["status"] == "xa"
    # Latest interval was 2.40 -> 2.40, so no latest_events suffix for fw(3)
    assert not g["dev_move"].get("latest_events")


# --- Row 6: Selected window no longer contains any snapshot where wallet held ---
def test_row06_exit_leaves_window(cfg):
    filler = _filler(70)
    # 5 snapshots 4h apart -> _chain_snaps picks last 4 (s1..s4), s0 drops out
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 4)
    s2 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 8)
    s3 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 12)
    s4 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 16)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1, s2, s3, s4], rows)
    assert g["dev_move"]["status"] == "yen"
    assert g["dev_move"]["series_pct"] == pytest.approx([2.40, 2.40, 2.40, 2.40])


# --- Row 7: Dev+bundle >= 5%, red b3 persists only while status == xa and size >= 5% ---
def test_row07_b3_conditional_on_status_and_size(cfg):
    filler = _filler(70)
    # Scan 1->2: fw(3) sells 0.33%, dev+bundle = 6.09% -> red b3
    s0 = snap({fw(1): 32_000, fw(2): 28_900, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 32_000, fw(2): 28_900, **filler}, 4)
    # Scan 2->3: other dev fw(1) buys +0.60%, offsetting -0.33% -> window +0.27% -> gom -> b3 ends
    s2 = snap({fw(1): 38_000, fw(2): 28_900, **filler}, 8)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g1 = _run(cfg, [s0, s1], rows)
    act1 = ht.compute_action_conclusion(_base_green_item(g1), cfg)
    assert "b3_devbundle_dump" in act1["red_branches"] and act1["action_color"] == "do"

    g2 = _run(cfg, [s0, s1, s2], rows)
    act2 = ht.compute_action_conclusion(_base_green_item(g2), cfg)
    assert "b3_devbundle_dump" not in act2["red_branches"]
    assert g2["devbundle_move"]["status"] == "gom"


# --- Row 8: 6.42% dev group transfers 0.33% to new outside wallet vs real sale ---
def test_row08_suspected_transfer_vs_real_sale(cfg):
    filler = _filler(70)
    # Transfer case: fw(3) 3_300 -> fw(80) 3_300 (new wallet)
    s0 = snap({fw(1): 32_000, fw(2): 28_900, fw(3): 3_300, **filler}, 0)
    s1_xfer = snap({fw(1): 32_000, fw(2): 28_900, fw(80): 3_300, **filler}, 4)
    s1_sale = snap({fw(1): 32_000, fw(2): 28_900, **filler}, 4)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)

    g_x = _run(cfg, [s0, s1_xfer], rows)
    dev_grp = [x for x in g_x["groups"] if x["kind"] == "dev"][0]
    assert dev_grp["move"]["status"] == "nghi_chuyen"
    assert g_x["dev_move"]["status"] == "nghi_chuyen"
    assert g_x["devbundle_move"]["status"] == "nghi_chuyen"
    act_x = ht.compute_action_conclusion(_base_green_item(g_x), cfg)
    assert "b3_devbundle_dump" not in act_x["red_branches"]
    assert act_x["action_color"] == "vang" and act_x["action_code"] == "chua_vao"
    assert "CHƯA NÊN VÀO" in act_x["action_text"]
    assert ht._short_w(fw(3)) in act_x["action_text"] and ht._short_w(fw(80)) in act_x["action_text"]
    assert "0.33%" in act_x["action_text"]

    g_s = _run(cfg, [s0, s1_sale], rows)
    assert g_s["devbundle_move"]["status"] == "xa"
    act_s = ht.compute_action_conclusion(_base_green_item(g_s), cfg)
    assert "b3_devbundle_dump" in act_s["red_branches"] and act_s["action_color"] == "do"


# --- Row 9: Transfer into a wallet that already held tokens ---
def test_row09_transfer_into_existing_holder(cfg):
    filler = _filler(70)
    # fw(80) already holds 1_000 -> receives 3_300 -> 4_300 (not detected)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, fw(80): 1_000, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, fw(80): 4_300, **filler}, 4)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1], rows)
    assert g["dev_move"]["status"] == "xa"
    # If receiver is inside M (fw(2) increases by 3_300), total is unchanged -> yen
    s1_in = snap({fw(1): 12_000, fw(2): 15_300, **filler}, 4)
    g_in = _run(cfg, [s0, s1_in], rows)
    assert g_in["dev_move"]["status"] == "yen"


# --- Row 10: Punch 8BoN scenario (window +0.193%, latest -0.328%, stays gom with suffix) ---
def test_row10_punch_8bon_stays_gom_with_suffix(cfg):
    filler = _filler(70)
    # 6 active dev wallets + 7th wallet fw(7) (like 8BoN) buys 0.328% at s2 then sells out at s3
    base6 = {fw(1 + i): 4_368 for i in range(6)}  # 2.6208%
    inc6 = {**base6, fw(1): 6_310}                 # +0.1942% -> 2.815%
    s0 = snap({**base6, **filler}, 0)
    s1 = snap({**base6, **filler}, 4)
    s2 = snap({**inc6, fw(7): 3_280, **filler}, 8)  # 3.143%
    s3 = snap({**inc6, **filler}, 12)               # 2.815%
    rows = [gm_row(fw(1 + i), funder=CREATOR) for i in range(7)] + _filler_rows(70)
    g = _run(cfg, [s0, s1, s2, s3], rows)
    dev_grp = [x for x in g["groups"] if x["kind"] == "dev"][0]
    assert len(dev_grp["members"]) == 6 and dev_grp["holding"] == 6
    assert dev_grp["move"]["status"] == "gom"
    assert g["dev_move"]["status"] == "gom"
    assert g["dev_move"]["last_pct"] == pytest.approx(-0.328)
    assert g["dev_move"]["net_pct"] == pytest.approx(0.1942, abs=0.01)
    lines = "\n".join(hg.group_lines(g))
    assert hg.short(fw(7)) in lines and "0.33%" in lines and "bán hết" in lines


# --- Row 11: Exited wallet in top_prev already in v1.4.7 group ---
def test_row11_exited_top_prev_not_double_attached(cfg):
    filler = _filler(70)
    # fw(3) holds 20_000 (well inside top 50 in prev), then transfers to fw(80)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 20_000, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, fw(80): 20_000, **filler}, 4)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1], rows)
    dev_grp = [x for x in g["groups"] if x["kind"] == "dev"][0]
    assert fw(3) in dev_grp["members"]
    assert fw(3) not in (dev_grp.get("exited_attached") or [])
    assert dev_grp["move"]["status"] == "nghi_chuyen"
    assert dev_grp["move"]["series_pct"] == pytest.approx([4.40, 2.40])


# --- Row 12: Multiple matching dev groups (deterministic tie-breaking) and zero matching groups ---
def test_row12_tie_breaking_and_unattached(cfg):
    filler = _filler(70)
    # Zero matching dev groups: only 1 active dev wallet (no dev group formed), exited fw(3)
    s0 = snap({fw(1): 12_000, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 12_000, **filler}, 4)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g0 = _run(cfg, [s0, s1], rows)
    assert not [x for x in g0["groups"] if x["kind"] == "dev"]
    assert g0["dev_move"]["status"] == "xa"
    assert "chưa gắn nhóm" in hg._move_str(g0["dev_move"])

    # Tie-breaking unit test on _attach_exited_to_dev_groups:
    # (1) more matching wallets wins; (2) recent co-holding wins; (3) smallest member wins
    g_a = {"kind": "dev", "members": sorted([fw(10), fw(11)])}
    g_b = {"kind": "dev", "members": sorted([fw(1), fw(2)])}
    info = {fw(w): {"funder": CREATOR} for w in (1, 2, 10, 11, 20)}
    sn0 = snap({fw(20): 1000, fw(1): 1000, fw(10): 1000}, 0)[1]
    sn1 = snap({fw(20): 1000, fw(10): 1000}, 4)[1]  # g_a co-holds more recently with fw(20)
    sn2 = snap({fw(1): 1000, fw(10): 1000}, 8)[1]
    att, unatt = hg._attach_exited_to_dev_groups([g_a, g_b], [fw(20)], info, {CREATOR}, set(), [sn0, sn1, sn2], [])
    assert att == {id(g_a): [fw(20)]} and unatt == []


# --- Row 13: Dev-tracer exited wallet requires explicit non-empty link ---
def test_row13_dev_tracer_explicit_nonempty_link(cfg):
    g_empty = {"kind": "dev", "members": sorted([fw(1), fw(2)])}
    g_linked = {"kind": "dev", "members": sorted([fw(3), fw(4)])}
    # fw(1), fw(2), fw(5) all have empty funder -> must NOT match!
    # fw(5) and fw(3) share non-empty funder fw(88) -> must match g_linked
    info = {
        fw(1): {"funder": ""}, fw(2): {"funder": None},
        fw(3): {"funder": fw(88)}, fw(4): {"funder": ""},
        fw(5): {"funder": fw(88)},
        fw(6): {"funder": ""},  # no link to either
    }
    sn0 = snap({fw(5): 1000, fw(6): 1000, fw(1): 1000, fw(3): 1000}, 0)[1]
    sn1 = snap({fw(1): 1000, fw(3): 1000}, 4)[1]
    att, unatt = hg._attach_exited_to_dev_groups([g_empty, g_linked], [fw(5), fw(6)], info, set(), set(), [sn0, sn1], [])
    assert att == {id(g_linked): [fw(5)]}
    assert unatt == [fw(6)]


# --- Row 14: Exited wallet with no cached funder, not creator or dev-tracer -> not added ---
def test_row14_unknown_funder_not_added(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 4)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1], rows)
    assert g["dev_move"]["status"] == "yen"


# --- Row 15: Wallet held only in skipped close scan, zero in all selected snapshots ---
def test_row15_held_only_in_skipped_scan(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 5.5)  # < 2h before s2 -> skipped
    s2 = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 6.0)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g = _run(cfg, [s0, s1, s2], rows)
    assert g["dev_move"]["status"] == "yen"
    assert g["dev_move"]["series_pct"] == pytest.approx([2.40, 2.40])


# --- Row 16: Monotone lot cap (receiver sells then repurchases; buys then sells own tokens first) ---
def test_row16_monotone_lot_cap_repurchase_and_own_tokens(cfg):
    # Case A: A(fw1) sends 0.33% to B(fw80) at s1; B sells to 0.10% at s2; B buys 0.23% (back to 0.33%) at s3
    # Monotone cap MUST stay 0.10% at s3 -> adjusted drop = -0.23% -> xa!
    s0 = snap({fw(1): 3_300, fw(2): 60_000}, 0)[1]
    s1 = snap({fw(2): 60_000, fw(80): 3_300}, 4)[1]
    s2 = snap({fw(2): 60_000, fw(80): 1_000}, 8)[1]
    s3 = snap({fw(2): 60_000, fw(80): 3_300}, 12)[1]
    snaps = [s0, s1, s2, s3]
    xfers = [{"from": fw(1), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1}]
    mv = hg.movement_with_transfers([fw(1), fw(2)], snaps, SUPPLY, cfg, xfers)
    assert mv["status"] == "xa"
    assert mv["suspected_transfers"][0]["rem_pct"] == pytest.approx(0.10)

    # Case B: A sends 0.33% to B at s1; B buys +0.20% (holds 0.53%) at s2; B sells 0.15% (holds 0.38%) at s3
    # Convention: B's own tokens sold first -> cap stays 0.33% -> nghi_chuyen!
    s2_b = snap({fw(2): 60_000, fw(80): 5_300}, 8)[1]
    s3_b = snap({fw(2): 60_000, fw(80): 3_800}, 12)[1]
    mv_b = hg.movement_with_transfers([fw(1), fw(2)], [s0, s1, s2_b, s3_b], SUPPLY, cfg, xfers)
    assert mv_b["status"] == "nghi_chuyen"
    assert mv_b["suspected_transfers"][0]["rem_pct"] == pytest.approx(0.33)


# --- Row 17: Chain A -> B -> C outside M ---
def test_row17_chain_a_b_c(cfg):
    s0 = snap({fw(1): 3_300, fw(2): 60_000}, 0)[1]
    s1 = snap({fw(2): 60_000, fw(80): 3_300}, 4)[1]
    s2 = snap({fw(2): 60_000, fw(81): 3_300}, 8)[1]
    xfers = [
        {"from": fw(1), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1},
        {"from": fw(80), "to": fw(81), "raw": 3_300, "pct": 0.33, "index": 2},
    ]
    mv = hg.movement_with_transfers([fw(1), fw(2)], [s0, s1, s2], SUPPLY, cfg, xfers)
    assert mv["status"] == "nghi_chuyen"
    assert len(mv["suspected_transfers"]) == 1
    assert mv["suspected_transfers"][0]["hops"] == [fw(1), fw(80), fw(81)]
    assert mv["suspected_transfers"][0]["rem_pct"] == pytest.approx(0.33)


# --- Row 18: Return A -> B -> A (lot closes, still caps action for rest of window) ---
def test_row18_return_closes_lot_and_still_caps_action(cfg):
    s0 = snap({fw(1): 3_300, fw(2): 60_000}, 0)[1]
    s1 = snap({fw(2): 60_000, fw(80): 3_300}, 4)[1]
    s2 = snap({fw(1): 3_300, fw(2): 60_000}, 8)[1]
    s3 = snap({fw(1): 3_300, fw(2): 60_000}, 12)[1]
    xfers = [
        {"from": fw(1), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1},
        {"from": fw(80), "to": fw(1), "raw": 3_300, "pct": 0.33, "index": 2},
    ]
    mv = hg.movement_with_transfers([fw(1), fw(2)], [s0, s1, s2, s3], SUPPLY, cfg, xfers)
    assert mv["status"] == "yen"
    assert mv["series_pct"] == pytest.approx([6.33, 6.00, 6.33, 6.33])
    assert mv["suspected_transfers"][0]["returned"] is True
    g = {"groups": [], "devbundle_pct": 6.33, "devbundle_move": mv, "data_ok": True}
    act = ht.compute_action_conclusion(_base_green_item(g), cfg)
    assert act["action_color"] == "vang" and act["action_code"] == "chua_vao"
    assert "đã quay về nhóm" in act["action_text"]


# --- Row 19: A -> B, then A buys new tokens while B still holds ---
def test_row19_sender_rebuys_while_receiver_holds(cfg):
    s0 = snap({fw(1): 3_300, fw(2): 60_000}, 0)[1]
    s1 = snap({fw(2): 60_000, fw(80): 3_300}, 4)[1]
    s2 = snap({fw(1): 1_000, fw(2): 60_000, fw(80): 3_300}, 8)[1]
    xfers = [{"from": fw(1), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1}]
    mv = hg.movement_with_transfers([fw(1), fw(2)], [s0, s1, s2], SUPPLY, cfg, xfers)
    # Real series: 6.33 -> 6.00 -> 6.10 (raw status xa: -0.23% window); adjusted: 6.33 -> 6.33 -> 6.43 (gom) -> nghi_chuyen
    assert mv["status"] == "nghi_chuyen"
    assert mv["series_pct"] == pytest.approx([6.33, 6.00, 6.10])


# --- Row 20: Duplicate transfer records deduplicated; multiple distinct transfers create separate lots ---
def test_row20_dedup_and_multiple_transfers(cfg):
    s0 = snap({fw(1): 2_000, fw(2): 2_000, fw(3): 60_000}, 0)[1]
    s1 = snap({fw(3): 60_000, fw(80): 2_000, fw(81): 2_000}, 4)[1]
    xfers = [
        {"from": fw(1), "to": fw(80), "raw": 2_000, "pct": 0.20, "index": 1},
        {"from": fw(1), "to": fw(80), "raw": 2_000, "pct": 0.20, "index": 1},  # duplicate
        {"from": fw(2), "to": fw(81), "raw": 2_000, "pct": 0.20, "index": 1},
    ]
    mv = hg.movement_with_transfers([fw(1), fw(2), fw(3)], [s0, s1], SUPPLY, cfg, xfers)
    assert mv["status"] == "nghi_chuyen"
    assert len(mv["suspected_transfers"]) == 2


# --- Row 21: Partial sell + transfer -> no exact match -> whole drop is sale ---
def test_row21_partial_sell_plus_transfer_is_sale(cfg):
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 5_000}, 0)[1]
    s1 = snap({fw(1): 12_000, fw(2): 12_000, fw(80): 3_000}, 4)[1]  # 5_000 != 3_000
    ts = hg._window_transfers([s0, s1], set(), SUPPLY, cfg)
    assert ts == []
    mv = hg.movement_with_transfers([fw(1), fw(2), fw(3)], [s0, s1], SUPPLY, cfg, ts)
    assert mv["status"] == "xa"


# --- Row 22: Dev group 1 transfers to dev group 2 (external for group 1, internal for dev_move/devbundle_move) ---
def test_row22_dev_group1_to_dev_group2_suffix_distinct(cfg):
    filler = _filler(70)
    # Dev group 1 (CREATOR): fw(1), fw(2), fw(3)
    # Dev group 2 (CREATOR2): fw(4), fw(5) + fw(6) receives 3_300 from fw(3)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, fw(4): 12_000, fw(5): 12_000, **filler}, 0)
    s1 = snap({fw(1): 12_000, fw(2): 12_000, fw(4): 12_000, fw(5): 12_000, fw(6): 3_300, **filler}, 4)
    rows = [
        gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR),
        gm_row(fw(4), funder=CREATOR2), gm_row(fw(5), funder=CREATOR2), gm_row(fw(6), funder=CREATOR2),
    ] + _filler_rows(70)
    g = _run(cfg, [s0, s1], rows, creators={CREATOR: "c1", CREATOR2: "c2"})
    gr1 = [x for x in g["groups"] if fw(1) in x["members"]][0]
    assert gr1["move"]["status"] == "nghi_chuyen"
    assert "nghi chuyển" in hg._move_str(gr1["move"])
    assert "chuyển nội bộ" not in hg._move_str(gr1["move"])
    # On dev_move and devbundle_move, both fw(3) and fw(6) are in M -> internal!
    assert g["dev_move"]["status"] == "yen"
    assert "chuyển nội bộ dev" in hg._move_str(g["dev_move"])
    assert "chuyển nội bộ dev+bundle" in hg._move_str(g["devbundle_move"])


# --- Row 23: Suspected transfer + real sale large enough to keep adjusted status xa ---
def test_row23_transfer_plus_real_sale_stays_xa(cfg):
    s0 = snap({fw(1): 3_300, fw(2): 5_000, fw(3): 60_000}, 0)[1]
    s1 = snap({fw(3): 60_000, fw(80): 3_300}, 4)[1]  # fw(1) transferred 0.33%, fw(2) sold 0.50%
    xfers = [{"from": fw(1), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1}]
    mv = hg.movement_with_transfers([fw(1), fw(2), fw(3)], [s0, s1], SUPPLY, cfg, xfers,
                                    set_kind="dev", dev_set={fw(1), fw(2), fw(3)})
    assert mv["status"] == "xa"
    txt = hg._move_str(mv)
    assert "bán hết" in txt and "nghi chuyển" in txt


# --- Row 24: Significant transfer caps green->yellow (replacing green text), preserves red, pre-transfer size check ---
def test_row24_yellow_cap_green_red_and_pre_transfer_size(cfg):
    # Pre-transfer holding 5.20% >= 5.0% (b3), drops to 4.87% at s1 and stays 4.87% at s2
    s0 = snap({fw(1): 3_300, fw(2): 48_700}, 0)[1]
    s1 = snap({fw(2): 48_700, fw(80): 3_300}, 4)[1]
    s2 = snap({fw(2): 48_700, fw(80): 1_000}, 8)[1]  # receiver sold down to 0.10%
    xfers = [{"from": fw(1), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1}]
    mv = hg.movement_with_transfers([fw(1), fw(2)], [s0, s1, s2], SUPPLY, cfg, xfers)
    assert mv["suspected_transfers"][0]["pre_hold_pct"] == pytest.approx(5.20)
    # Override status to nghi_chuyen to test green->yellow cap specifically when cur & prev are both 4.87% < 5%
    mv_cap = dict(mv, status="nghi_chuyen")
    g = {"groups": [], "devbundle_pct": 4.87, "devbundle_move": mv_cap, "data_ok": True}
    act_green_capped = ht.compute_action_conclusion(_base_green_item(g), cfg)
    assert act_green_capped["action_color"] == "vang"
    assert act_green_capped["action_emoji"] == "🟡"
    assert act_green_capped["action_code"] == "chua_vao"
    assert "CHƯA NÊN VÀO" in act_green_capped["action_text"]
    assert "CÓ THỂ CÂN NHẮC VÀO" not in act_green_capped["action_text"]
    assert "ví nhận còn 0.10%" in act_green_capped["action_text"]
    assert "không đủ căn cứ" not in act_green_capped["action_text"]

    # Existing red action stays red with transfer details
    g_red = dict(g, verdict={"level": "do", "reason": "top 10 quá cao", "line": "🔴", "line_ref": "🔴", "red": ["x"], "yellow": []})
    act_red = ht.compute_action_conclusion(_base_green_item(g_red), cfg)
    assert act_red["action_color"] == "do" and act_red["action_emoji"] == "🔴"
    assert "nghi chuyển ví:" in act_red["action_text"]


# --- Row 25: Trimmed group, short pair restoration, summary3_lines ---
def test_row25_trimmed_short_pair_and_summary3(cfg):
    s0 = snap({fw(1): 12_000, fw(2): 3_300, fw(3): 10_000}, 0)[1]
    s1 = snap({fw(1): 12_000, fw(3): 10_000, fw(80): 3_300}, 4)[1]
    xfers = [{"from": fw(2), "to": fw(80), "raw": 3_300, "pct": 0.33, "index": 1}]
    mv = hg.movement_with_transfers([fw(1), fw(2), fw(3)], [s0, s1], SUPPLY, cfg, xfers)
    assert mv["status"] == "nghi_chuyen"
    assert hg._agree("nghi_chuyen", "mua_them") is None

    # summary3_lines maps nghi_chuyen on balance-comparison path (has_pair=True)
    g_sum = {
        "top10_real_pct": 25.0, "groups": [], "complete_scans": 2,
        "flow_analysis": {
            "has_pair": True, "short_pair": False, "gmgn_list_ok": False, "n_rows": 0, "accum": [],
            "entities": [{"kind": "group", "name": "Nhóm dev", "pct": 2.2, "move": mv, "flow": None}],
        },
    }
    s3_txt = "\n".join(hg.summary3_lines(g_sum))
    assert "nghi chuyển sang ví khác" in s3_txt and "1 chưa rõ" not in s3_txt

    # Short pair rendering keeps "chưa xét biến động số dư" and _short_pair_reason_text replaces nghi_chuyen
    sp_str = hg._move_str(mv, short_pair=True, short_secs=600, short_gap=2.0)
    assert "chưa xét biến động số dư" in sp_str
    rep = hg._short_pair_reason_text("nhóm dev cầm 10.0%, " + hg.MOVE_TEXT["nghi_chuyen"], "chưa xét biến động số dư (x)")
    assert "chưa xét biến động số dư (x)" in rep

    # _trimmed_transfer_entity preserves exited_attached and blocks removed receiver add-back
    e = {"kind": "group", "group_kind": "dev", "name": "Nhóm dev", "members": [fw(1), fw(3)],
         "exited_attached": [fw(2)], "move": mv}
    trimmed = hg._trimmed_transfer_entity(
        e, [fw(1)], cfg, [s0, s1], SUPPLY, {}, {fw(1): 12_000, fw(3): 10_000},
        excluded=[fw(3)], out_transfers=xfers, dev_all_set={fw(1), fw(2), fw(3)},
    )
    assert trimmed["move"]["status"] == "nghi_chuyen"


# --- Row 26: b2 and b3 overlap (same movement set -> merged reason; different sets -> separate) ---
def test_row26_b2_b3_overlap(cfg):
    mv_same = {"status": "xa", "series_pct": [9.5, 8.5], "net_pct": -1.0, "last_pct": -1.0,
               "mv_members": [fw(1), fw(2)]}
    g_same = {
        "groups": [{"kind": "dev", "members": [fw(1), fw(2)], "pct": 8.5, "move": mv_same}],
        "devbundle_pct": 8.5, "devbundle_move": mv_same, "data_ok": True,
    }
    act_same = ht.compute_action_conclusion(_base_green_item(g_same), cfg)
    assert "b2_big_group_dump" in act_same["red_branches"] and "b3_devbundle_dump" in act_same["red_branches"]
    assert "trùng tập dev+bundle" in act_same["trend_text"]
    assert "dev+bundle đang xả" not in act_same["trend_text"]

    mv_db_diff = dict(mv_same, mv_members=[fw(1), fw(2), fw(3)])
    g_diff = {
        "groups": [{"kind": "dev", "members": [fw(1), fw(2)], "pct": 8.5, "move": mv_same}],
        "devbundle_pct": 9.0, "devbundle_move": mv_db_diff, "data_ok": True,
    }
    act_diff = ht.compute_action_conclusion(_base_green_item(g_diff), cfg)
    assert "b2_big_group_dump" in act_diff["red_branches"] and "b3_devbundle_dump" in act_diff["red_branches"]
    assert "nhóm cùng chủ (2 ví) đang xả" in act_diff["trend_text"]
    assert "dev+bundle đang xả" in act_diff["trend_text"]


# --- Row 27: Current snapshot incomplete or first scan ---
def test_row27_incomplete_or_first_scan(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 12_000, fw(2): 12_000, fw(3): 3_300, **filler}, 0)
    s1_inc = snap({fw(1): 12_000, fw(2): 12_000, **filler}, 4, complete=False)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)
    g_first = _run(cfg, [s0], rows)
    assert g_first["dev_move"]["status"] is None
    g_inc = _run(cfg, [s0, s1_inc], rows)
    assert g_inc["dev_move"]["status"] is None


# --- Row 28: Detected receiver fails real_holder_view (exchange/pool/program) -> sale, not nghi_chuyen ---
def test_row28_pool_or_exchange_receiver_treated_as_sale(cfg):
    filler = _filler(70)
    s0 = snap({fw(1): 32_000, fw(2): 28_900, fw(3): 3_300, **filler}, 0)
    s1 = snap({fw(1): 32_000, fw(2): 28_900, fw(80): 3_300, **filler}, 4)
    rows = [gm_row(fw(1), funder=CREATOR), gm_row(fw(2), funder=CREATOR), gm_row(fw(3), funder=CREATOR)] + _filler_rows(70)

    # Case 1: label-file exchange
    g_lbl = _run(cfg, [s0, s1], rows, labels_map={fw(80): "Binance"})
    assert g_lbl["dev_move"]["status"] == "xa" and g_lbl["devbundle_move"]["status"] == "xa"
    (cfg.labels_dir / "exchanges.json").unlink()

    # Case 2: GMGN pool flag (addr_type=2)
    rows_pool = rows + [dict(gm_row(fw(80)), addr_type=2)]
    g_pool = _run(cfg, [s0, s1], rows_pool)
    assert g_pool["dev_move"]["status"] == "xa"

    # Case 3: program-owned
    g_prog = _run(cfg, [s0, s1], rows, program_owned={fw(80)})
    assert g_prog["dev_move"]["status"] == "xa"


# --- Row 29: Receiver now in M makes transfer internal for the whole window ---
def test_row29_receiver_in_m_internal_whole_window(cfg):
    s0 = snap({fw(1): 3_300, fw(2): 60_000}, 0)[1]
    s1 = snap({fw(2): 60_000, fw(3): 3_300}, 4)[1]  # fw(3) is in M
    s2 = snap({fw(2): 60_000, fw(3): 3_300}, 8)[1]
    xfers = [{"from": fw(1), "to": fw(3), "raw": 3_300, "pct": 0.33, "index": 1}]
    mv = hg.movement_with_transfers([fw(1), fw(2), fw(3)], [s0, s1, s2], SUPPLY, cfg, xfers)
    assert mv["status"] == "yen"
    assert not mv.get("suspected_transfers")
    assert len(mv.get("internal_transfers") or []) == 1


# --- Boundary tests: b2 (8%), b3 (5%), -0.15% noise, dust (< 0.01%), wording & version ---
def test_boundaries_b2_b3_dust_and_noise(cfg):
    # b3 boundary: 4.99% does NOT cap green; 5.00% DOES cap green
    st_below = {"from": fw(1), "to": fw(80), "hops": [fw(1), fw(80)], "orig_pct": 0.20, "rem_pct": 0.20,
                "returned": False, "index": 1, "pre_hold_pct": 4.99}
    mv_below = {"status": "nghi_chuyen", "series_pct": [4.99, 4.79], "net_pct": -0.20, "last_pct": -0.20,
                "suspected_transfers": [st_below]}
    g_below = {"groups": [], "devbundle_pct": 4.79, "devbundle_move": mv_below, "data_ok": True}
    assert ht.compute_action_conclusion(_base_green_item(g_below), cfg)["action_color"] == "xanh"

    st_at = dict(st_below, pre_hold_pct=5.00)
    mv_at = dict(mv_below, series_pct=[5.00, 4.80], suspected_transfers=[st_at])
    g_at = {"groups": [], "devbundle_pct": 4.80, "devbundle_move": mv_at, "data_ok": True}
    assert ht.compute_action_conclusion(_base_green_item(g_at), cfg)["action_color"] == "vang"

    # b2 boundary: 7.99% does NOT cap green; 8.00% DOES cap green
    st_g799 = dict(st_below, pre_hold_pct=7.99)
    mv_g799 = dict(mv_below, series_pct=[7.99, 7.79], suspected_transfers=[st_g799])
    g_799 = {"groups": [{"kind": "funder", "members": [fw(1), fw(2)], "pct": 7.79, "move": mv_g799}],
             "devbundle_pct": 0.0, "devbundle_move": {"status": "yen", "series_pct": [0.0, 0.0]}, "data_ok": True}
    assert ht.compute_action_conclusion(_base_green_item(g_799), cfg)["action_color"] == "xanh"

    st_g800 = dict(st_below, pre_hold_pct=8.00)
    mv_g800 = dict(mv_below, series_pct=[8.00, 7.80], suspected_transfers=[st_g800])
    g_800 = {"groups": [{"kind": "funder", "members": [fw(1), fw(2)], "pct": 7.80, "move": mv_g800}],
             "devbundle_pct": 0.0, "devbundle_move": {"status": "yen", "series_pct": [0.0, 0.0]}, "data_ok": True}
    assert ht.compute_action_conclusion(_base_green_item(g_800), cfg)["action_color"] == "vang"

    # Dust < 0.01% omitted from suffix
    s0 = snap({fw(1): 50, fw(2): 20_000}, 0)[1]   # 50 / 1_000_000 = 0.005% < 0.01%
    s1 = snap({fw(2): 20_000}, 4)[1]
    mv_dust = hg.movement_with_transfers([fw(1), fw(2)], [s0, s1], SUPPLY, cfg, [], set_kind="dev", dev_set={fw(1), fw(2)})
    assert not mv_dust.get("latest_events")

    # Noise boundary -0.15% in layers_text
    def _layers(wn, ln):
        g, tr = _g(window_net=wn, last_net=ln)
        ht.add_trend_context(g, tr, cfg, False, min(wn, ln))
        return hg.layers_text(g)

    assert "cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu" in _layers(-0.15, -0.50)
    assert "cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu" not in _layers(-0.1501, -0.50)
    assert "cả cửa sổ không giảm" in _layers(0.0, -0.50)


def test_wording_disp_pct_and_version(cfg):
    assert ht.VERSION == "1.4.8"
    assert ht._disp_pct(0.0) == "+0.00"
    assert ht._disp_pct(-0.0) == "+0.00"
    assert ht._disp_pct(-0.001) != "-0.00"
    # verdict() handles nghi_chuyen without KeyError and does not turn dev+bundle red
    g = {
        "dev_pct": 6.0, "bundle_pct": 0.0, "top10_real_pct": 20.0, "data_ok": True, "complete": True,
        "complete_scans": 2,
        "dev_move": {"status": "nghi_chuyen", "series_pct": [6.3, 6.0], "net_pct": -0.3, "last_pct": -0.3},
        "devbundle_move": {"status": "nghi_chuyen", "series_pct": [6.3, 6.0], "net_pct": -0.3, "last_pct": -0.3},
        "groups": [],
    }
    v = hg.verdict(g, cfg, dist_warning=True)
    assert v["level"] == "vang"
    assert hg.MOVE_TEXT["nghi_chuyen"] in v["reason"]
    # console_lines surfaces dev exit/transfer notice
    g_con = {
        "verdict": v, "flow_analysis": {}, "data_ok": True, "top10_real_pct": 20.0, "removed_total": 5,
        "dev_count": 2, "dev_pct": 6.0, "bundle_count": 0, "bundle_pct": 0.0, "groups": [],
        "dev_move": {"status": "nghi_chuyen", "series_pct": [6.3, 6.0], "net_pct": -0.3, "last_pct": -0.3,
                     "latest_events": [{"kind": "sale", "wallet": fw(3), "pct": 0.33, "unattached": False}]},
        "devbundle_move": {"status": "nghi_chuyen", "series_pct": [6.3, 6.0], "net_pct": -0.3, "last_pct": -0.3},
    }
    cl = "\n".join(hg.console_lines(g_con))
    assert "Lưu ý dev/chuyển ví:" in cl and hg.short(fw(3)) in cl
