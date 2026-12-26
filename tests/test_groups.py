"""Test v1.4.0: ví thật, nhóm cùng chủ, lịch sử nhóm, kết luận Đỏ/Vàng/Xanh.
Chỉ dùng dữ liệu GIẢ (địa chỉ bắt đầu bằng "Fake"), thư mục tạm, không gọi mạng."""
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest

import holder_groups as hg
import holder_tracker as ht
from test_holder_tracker import FakeResp, FakeSession

T0 = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
SUPPLY = 1_000_000
MINT = "Fake9okPPqisPjoXnUKsb8uRLDwrXDxfEXMnRXr9SegB"
_FW = {}


def fw(i):
    """Địa chỉ giả: bắt đầu bằng "Fake", base58 hợp lệ, nằm trên đường cong (giống ví thường)."""
    if i not in _FW:
        salt = 0
        while True:
            digest = hashlib.sha256(f"holder-groups-test:{i}:{salt}".encode()).digest()
            n = int.from_bytes(digest + digest, "big") % (58 ** 40)
            tail = ""
            for _ in range(40):
                n, r = divmod(n, 58)
                tail = ht.B58_ALPHABET[r] + tail
            addr = "Fake" + tail
            if ht.is_valid_address(addr) and ht.is_on_curve(addr):
                _FW[i] = addr
                break
            salt += 1
    return _FW[i]


def snap(holders, hours=0, complete=True, excluded=()):
    t = T0 + timedelta(hours=hours)
    return (t.strftime("%Y-%m-%d_%H-%M-%S+0000"), {
        "version": ht.SNAPSHOT_VERSION, "mint": MINT, "timestamp_utc": t.isoformat(), "complete": complete,
        "pages": 1, "fetched_accounts": len(holders), "holder_count": len(holders), "decimals": 0,
        "supply_raw": str(SUPPLY), "excluded_owners": list(excluded),
        "holders": {k: str(v) for k, v in holders.items()}})


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.labels_dir = tmp_path / "labels"
    return c


def gm_row(addr, funder="", name=None, maker=(), start=0, addr_type=0, exchange=""):
    return {"address": addr, "addr_type": addr_type, "exchange": exchange, "start_holding_at": start,
            "native_transfer": {"from_address": funder, "name": name}, "maker_token_tags": list(maker), "tags": []}


def gm_body(rows):
    return {"code": 0, "data": {"list": rows, "next": ""}}


class Getter:
    """GMGN giả: trả token_holders và walletNew theo bảng; đếm số lần gọi."""

    def __init__(self, holders=None, wallets=None, fail=False):
        self.holders, self.wallets, self.fail = holders or [], wallets or {}, fail
        self.calls = []

    def __call__(self, url):
        hg.assert_gmgn_url(url)
        self.calls.append(url)
        if self.fail:
            return 403, None
        if "/token_holders/" in url:
            return 200, gm_body(self.holders)
        for w, st in self.wallets.items():
            if w in url:
                return 200, {"code": 0, "data": st}
        return 200, {"code": 0, "data": {}}


# ---------- nhãn ----------
def test_label_file_formats_and_skips(tmp_path):
    p1 = tmp_path / "a.json"
    p1.write_text(json.dumps({"_ghi_chu": "x", "wallets": {fw(1): {"exchange": "SanGia"}, "bad": {}}}))
    p2 = tmp_path / "b.json"
    p2.write_text(json.dumps({"labels": {fw(2): {"label": "phí bot", "type": "ignore"},
                                         fw(3): {"label": "chỉ đặt tên", "type": "wallet"},
                                         "_VD_x": {"type": "cex"}}}))
    p3 = tmp_path / "c.json"
    p3.write_text(json.dumps([fw(4), "khong_hop_le"]))
    assert hg.load_label_file(p1) == {fw(1): "SanGia"}
    assert hg.load_label_file(p2) == {fw(2): "phí bot"}
    assert hg.load_label_file(p3) == {fw(4): "nhãn của bạn"}
    assert hg.load_label_file(tmp_path / "khong_co.json") == {}


def test_labels_from_dir_env_and_dev_tracer(cfg, tmp_path):
    cfg.labels_dir.mkdir(parents=True)
    (cfg.labels_dir / "x.json").write_text(json.dumps({fw(1): "A"}))
    extra = tmp_path / "extra.json"
    extra.write_text(json.dumps({fw(2): "B"}))
    dt = tmp_path / "devtracer"
    (dt / "data").mkdir(parents=True)
    (dt / "labels").mkdir()
    (dt / "data" / "cex_wallets.json").write_text(json.dumps({"wallets": {fw(3): {"exchange": "C"}}}))
    (dt / "labels" / "services.json").write_text(json.dumps({"wallets": {fw(4): {"label": "D"}}}))
    (dt / "dev_wallets.json").write_text(json.dumps({fw(5): {"label": "dev giả", "depth": 0}}))
    cfg.label_files = str(extra)
    cfg.dev_tracer_dir = str(dt)
    assert set(hg.load_labels(cfg)) == {fw(1), fw(2), fw(3), fw(4)}
    assert hg.load_dev_wallets(cfg) == {fw(5)}


# ---------- GMGN ----------
def test_gmgn_url_guard():
    hg.assert_gmgn_url(hg.GMGN_HOLDERS_URL.format(mint=MINT, limit=100))
    for bad in ("http://gmgn.ai/x", "https://gmgn.ai.evil.example/x", "https://evil.example/gmgn.ai"):
        with pytest.raises(ht.ApiError):
            hg.assert_gmgn_url(bad)


def test_parse_gmgn_holders():
    rows = [gm_row(fw(1), funder=fw(9), maker=["bundler", "top_holder"], start=100),
            gm_row(fw(2), funder=fw(8), name="SanGia"),
            gm_row(fw(3), addr_type=2, exchange="pump_amm"),
            gm_row("khong_hop_le")]
    info = hg.parse_gmgn_holders(gm_body(rows))
    assert set(info) == {fw(1), fw(2), fw(3)}
    assert info[fw(1)]["funder"] == fw(9) and info[fw(1)]["start"] == 100
    assert "bundler" in info[fw(1)]["maker_tags"]
    assert info[fw(2)]["funder_name"] == "SanGia"
    assert info[fw(3)]["pool"] is True and info[fw(1)]["pool"] is False
    assert hg.parse_gmgn_holders({"code": 1, "data": None}) == {}


# ---------- 1. ví thật ----------
def test_real_holders_drop_pool_pda_labels(cfg):
    pda = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"  # địa chỉ PDA công khai (không phải ví)
    holders = {pda: 300_000, fw(1): 200_000, fw(2): 100_000, fw(3): 50_000, fw(4): 10_000}
    _, s = snap(holders, excluded=[fw(1)])
    info = {fw(3): {"pool": True}}
    real, removed = hg.real_holder_view(s, set(s["excluded_owners"]), {fw(2): "SanGia"}, info)
    assert real == [(fw(4), 10_000)]
    assert sum(removed.values()) == 4
    assert hg.top_pct(real, 10, SUPPLY) == pytest.approx(1.0)


# ---------- 2. nhóm cùng chủ ----------
def test_groups_by_funder_skip_cex_labels_and_fanout(cfg):
    cfg.funder_max_wallets = 3
    info = {
        fw(1): {"funder": fw(90)}, fw(2): {"funder": fw(90)},          # cùng nguồn -> 1 nhóm
        fw(3): {"funder": fw(91), "funder_name": "SanGia"},            # nguồn có tên (sàn) -> bỏ
        fw(4): {"funder": fw(91), "funder_name": "SanGia"},
        fw(5): {"funder": fw(92)}, fw(6): {"funder": fw(92)},          # nguồn trong file nhãn -> bỏ
        **{fw(10 + i): {"funder": fw(93)} for i in range(4)},           # nạp cho 4 ví > 3 -> bỏ
    }
    groups = hg.build_groups(list(info), info, {}, {fw(92): "dịch vụ"}, set(), cfg)
    assert len(groups) == 1
    assert groups[0]["members"] == sorted([fw(1), fw(2)]) and groups[0]["kind"] == "funder"
    assert any("cùng nguồn nạp SOL" in r for r in groups[0]["reasons"])


def test_funder_in_top_links_funded_wallet(cfg):
    info = {fw(1): {"funder": fw(2)}, fw(2): {}}
    groups = hg.build_groups([fw(1), fw(2)], info, {}, {}, set(), cfg)
    assert len(groups) == 1 and set(groups[0]["members"]) == {fw(1), fw(2)}


def test_groups_same_second_bundle_and_creator_dev(cfg):
    info = {fw(1): {"start": 1000}, fw(2): {"start": 1000}, fw(3): {"start": 1001},
            fw(4): {"start": 1000 + 500},
            fw(5): {"funder": fw(77)}, fw(6): {"funder": fw(77)}}
    creators = {fw(77): "ví tạo token (creator)"}
    groups = hg.build_groups(list(info), info, creators, {}, set(), cfg)
    kinds = {g["kind"]: g for g in groups}
    assert set(kinds["bundle"]["members"]) == {fw(1), fw(2), fw(3)}
    assert set(kinds["dev"]["members"]) == {fw(5), fw(6)}
    assert "được ví tạo token nạp SOL" in kinds["dev"]["reasons"]
    # chỉ 2 ví cùng giây (< BUNDLE_MIN_WALLETS=3) thì không gộp
    info2 = {fw(1): {"start": 1000}, fw(2): {"start": 1000}}
    assert hg.build_groups(list(info2), info2, {}, {}, set(), cfg) == []


def _split(cfg, wallets, info, bal, creators=None, dev_wallets=None, groups=None, t0=1000):
    return hg.split_dev_bundle(wallets, info, creators or {}, dev_wallets or set(), groups or [], bal, SUPPLY, t0, cfg)


def test_bundle_needs_first_seconds_and_min_hold(cfg):
    cfg.bundle_first_seconds, cfg.bundle_min_hold_pct = 30, 0.2
    ws = [fw(1), fw(2), fw(3), fw(4), fw(5)]
    info = {fw(1): {"maker_tags": ["sniper"], "start": 1010},      # trong 30 s, cầm đủ -> tính
            fw(2): {"maker_tags": ["bundler"], "start": 1500},     # vào muộn -> không
            fw(3): {"maker_tags": ["bundler"], "start": 1005},     # cầm quá ít -> không
            fw(4): {"maker_tags": ["bundler"]},                    # không biết giờ vào -> không
            fw(5): {}}
    bal = {fw(1): 10_000, fw(2): 10_000, fw(3): 1_000, fw(4): 10_000, fw(5): 10_000}   # 1% / 1% / 0.1% ...
    dev, bundle = _split(cfg, ws, info, bal)
    assert dev == set() and bundle == {fw(1)}
    cfg.bundle_first_seconds = 600
    assert _split(cfg, ws, info, bal)[1] == {fw(1), fw(2)}
    cfg.bundle_min_hold_pct = 0.05
    assert fw(3) in _split(cfg, ws, info, bal)[1]


def test_dev_and_bundle_are_separate(cfg):
    creators = {fw(70): "ví tạo token (creator)"}
    ws = [fw(70), fw(1), fw(2), fw(3)]
    info = {fw(1): {"funder": fw(70)}, fw(2): {"maker_tags": ["sniper"], "start": 1001}, fw(3): {}}
    bal = {w: 20_000 for w in ws}
    dev, bundle = _split(cfg, ws, info, bal, creators=creators, dev_wallets={fw(3)})
    assert dev == {fw(70), fw(1), fw(3)} and bundle == {fw(2)}


def test_one_sniper_does_not_color_its_funder_cluster(cfg):
    """1 ví sniper trong cụm 5 ví cùng nguồn tiền: chỉ ví đó tính vào bundle, cụm vẫn là nhóm 'funder'."""
    ws = [fw(i) for i in range(1, 6)]
    info = {w: {"funder": fw(90), "start": 5000 + i * 100} for i, w in enumerate(ws)}
    info[fw(1)]["maker_tags"] = ["sniper"]
    groups = hg.build_groups(ws, info, {}, {}, set(), cfg, t0=5000)
    assert len(groups) == 1 and groups[0]["kind"] == "funder" and not groups[0]["indirect"]
    dev, bundle = _split(cfg, ws, info, {w: 20_000 for w in ws}, groups=groups, t0=5000)
    assert bundle == {fw(1)} and dev == set()


def test_same_second_bundle_only_within_first_seconds(cfg):
    info = {fw(i): {"start": 1000} for i in (1, 2, 3)}
    info.update({fw(i): {"start": 9000} for i in (4, 5, 6)})   # cũng cùng giây với nhau nhưng vào rất muộn
    groups = hg.build_groups(list(info), info, {}, {}, set(), cfg, t0=1000)
    assert [set(g["members"]) for g in groups] == [{fw(1), fw(2), fw(3)}]


def test_indirect_group_is_marked(cfg):
    info = {fw(1): {"funder": fw(90)}, fw(2): {"funder": fw(90)},
            fw(3): {"funder": fw(91)}, fw(4): {"funder": fw(91)}}
    info[fw(2)]["start"] = info[fw(3)]["start"] = 100   # 2 ví chưa đủ BUNDLE_MIN_WALLETS
    assert len(hg.build_groups(list(info), info, {}, {}, set(), cfg, t0=100)) == 2
    info[fw(5)] = {"start": 100}
    info[fw(2)]["start"] = info[fw(3)]["start"] = 100
    groups = hg.build_groups(list(info), info, {}, {}, set(), cfg, t0=100)
    big = max(groups, key=lambda g: len(g["members"]))
    assert {fw(1), fw(2), fw(3), fw(4), fw(5)} == set(big["members"]) and big["indirect"] is True


def test_default_funder_max_wallets_is_low():
    assert ht.Config().funder_max_wallets == 8


def test_movement_status(cfg):
    a = [snap({fw(1): 100_000}, 0)[1], snap({fw(1): 90_000}, 3)[1], snap({fw(1): 50_000}, 6)[1]]
    m = hg.movement([fw(1)], a, SUPPLY, cfg)
    assert m["status"] == "xa" and m["net_pct"] == pytest.approx(-5.0)
    b = [snap({fw(1): 100_000}, 0)[1], snap({fw(1): 100_500}, 3)[1]]
    assert hg.movement([fw(1)], b, SUPPLY, cfg)["status"] == "yen"
    assert hg.movement([fw(1)], b[:1], SUPPLY, cfg)["status"] is None


def test_movement_ignores_incomplete_snapshots(cfg):
    """Ví vắng trong ảnh chụp CHƯA ĐỦ không được coi là 0 (không có 'đang xả' giả)."""
    full = snap({fw(1): 100_000}, 0)[1]
    cut = snap({fw(2): 5_000}, 6, complete=False)[1]    # ví 1 vắng vì bị cắt
    assert hg.movement([fw(1)], [full, cut], SUPPLY, cfg)["status"] is None
    assert hg.movement([fw(1)], [cut, full], SUPPLY, cfg)["status"] is None
    full2 = snap({fw(1): 100_000}, 12)[1]
    assert hg.movement([fw(1)], [full, cut, full2], SUPPLY, cfg)["status"] == "yen"
    assert "chưa rõ" in hg._move_str({"status": None})


def test_chain_snaps_needs_complete_current_and_pair(cfg):
    e_full = snap({fw(1): 100_000}, 0)
    e_cut = snap({fw(2): 5_000}, 6, complete=False)
    assert hg._chain_snaps([e_full, e_cut], cfg) == []                 # ảnh hiện tại chưa đủ
    assert hg._chain_snaps([e_full], cfg) == []                        # chỉ 1 ảnh đủ
    e_full2 = snap({fw(1): 90_000}, 12)
    assert len(hg._chain_snaps([e_full, e_cut, e_full2], cfg)) == 2    # bỏ ảnh thiếu ở giữa


# ---------- 3. lịch sử nhóm ----------
def test_classify_wallet(cfg):
    assert hg.classify_wallet(None, cfg) is None
    assert hg.classify_wallet({"buy_30d": 0, "sell_30d": 0, "winrate": None}, cfg) is None
    assert hg.classify_wallet({"buy_30d": 20, "sell_30d": 20, "winrate": 0.6, "realized_profit_30d": 500,
                               "avg_holding_peroid": 86400}, cfg) == "loi"
    assert hg.classify_wallet({"buy_30d": 50, "sell_30d": 60, "winrate": 0.4, "realized_profit_30d": 10,
                               "avg_holding_peroid": 120}, cfg) == "xa_nhanh"
    assert hg.classify_wallet({"buy_30d": 10, "sell_30d": 5, "winrate": 0.1, "realized_profit_30d": -50,
                               "avg_holding_peroid": 86400}, cfg) == "lo"


def test_track_record_statuses(cfg):
    g = {"members": [fw(1), fw(2), fw(3)]}
    bal = {fw(1): 3, fw(2): 2, fw(3): 1}
    good = {"buy_30d": 20, "sell_30d": 20, "winrate": 0.7, "realized_profit_30d": 900, "pnl_gt_5x_num": 1,
            "avg_holding_peroid": 90000}
    flip = {"buy_30d": 50, "sell_30d": 60, "winrate": 0.2, "realized_profit_30d": -100, "avg_holding_peroid": 60}
    r = hg.track_record(g, bal, {fw(1): good, fw(2): good}, {}, set(), cfg)
    assert r["status"] == "tiem_nang" and "x5" in r["notes"][0]
    r = hg.track_record(g, bal, {fw(1): flip, fw(2): flip}, {}, set(), cfg)
    assert r["status"] == "chuyen_xa"
    r = hg.track_record(g, bal, {}, {}, set(), cfg)
    assert r["status"] == "chua_du" and "chưa đủ dữ liệu" in r["notes"]
    r = hg.track_record(g, bal, {}, {fw(1): {"seen": 2, "exited": 2}}, set(), cfg)
    assert r["status"] == "chuyen_xa"
    assert hg.track_record(g, bal, {}, {}, {fw(3)}, cfg)["status"] == "chuyen_xa"


def test_local_history_reads_other_tokens_only(cfg):
    other = cfg.data_dir / "KHAC"
    other.mkdir(parents=True)
    n1, s1 = snap({fw(1): 10, fw(2): 10}, 0)
    n2, s2 = snap({fw(2): 10, fw(9): 5}, 5)
    (other / f"{n1}.json").write_text(json.dumps(s1))
    (other / f"{n2}.json").write_text(json.dumps(s2))
    me = cfg.data_dir / "TOI"
    me.mkdir()
    (me / f"{n1}.json").write_text(json.dumps(s1))
    h = hg.local_history(cfg, "TOI", [fw(1), fw(2), fw(3)])
    assert h[fw(1)] == {"seen": 1, "exited": 1}
    assert h[fw(2)] == {"seen": 1, "exited": 0}
    assert h[fw(3)] == {"seen": 0, "exited": 0}


def test_wallet_lookups_capped_and_cached(cfg):
    cfg.track_cache_hours = 24
    getter = Getter(wallets={fw(i): {"winrate": 0.5, "buy_30d": 5, "sell_30d": 5} for i in range(5)})
    budget = [2]
    out = hg.fetch_wallet_stats([fw(i) for i in range(5)], cfg, getter, budget)
    assert len(getter.calls) == 2 and budget == [0] and len(out) == 2
    out2 = hg.fetch_wallet_stats([fw(0), fw(1)], cfg, Getter(fail=True), [0])
    assert set(out2) == {fw(0), fw(1)}  # lấy từ bộ đệm, không gọi mạng
    assert (cfg.data_dir / "_cache" / "gmgn_wallets.json").exists()


# ---------- 4. kết luận ----------
def _g(**kw):
    base = {"dev_pct": 0.0, "bundle_pct": 2.0, "dev_move": {"status": "yen"}, "bundle_move": {"status": "yen"},
            "devbundle_move": {"status": "yen"}, "top10_real_pct": 15.0, "groups": [],
            "data_ok": True, "complete": True, "independent_move": {"status": "gom"}, "complete_scans": 2}
    base.update(kw)
    return base


def test_verdict_red_devbundle_dumping(cfg):
    v = hg.verdict(_g(bundle_pct=38.0, devbundle_move={"status": "xa"}), cfg)
    assert v["level"] == "do"
    assert v["line"].startswith("🔴 Đỏ: Nhóm dev+bundle cầm 38.0% (dev 0.0%, bundle 38.0%), đang xả")
    assert v["line_ref"].endswith("(tham khảo, không phải tín hiệu mua)")


def test_verdict_tags_only_single_scan_capped_at_yellow(cfg):
    """db >= 20% chỉ nhờ nhãn GMGN và mới 1 lần quét đủ dữ liệu -> tối đa Vàng, ghi 'dựa trên nhãn GMGN'."""
    v = hg.verdict(_g(bundle_pct=38.0, complete_scans=1), cfg)
    assert v["level"] == "vang" and "dựa trên nhãn GMGN" in v["line"]
    v0 = hg.verdict(_g(bundle_pct=38.0, complete_scans=0), cfg)
    assert v0["level"] == "vang"


def test_verdict_red_when_dev_pct_alone_is_over_threshold(cfg):
    v = hg.verdict(_g(dev_pct=12.0, bundle_pct=0.0, complete_scans=1), cfg)
    assert v["level"] == "do" and "Ví dev" in v["line"]
    assert "dựa trên nhãn GMGN" not in v["line"]


def test_verdict_two_scans_tags_only_can_be_red_with_note(cfg):
    v = hg.verdict(_g(bundle_pct=25.0, complete_scans=2), cfg)
    assert v["level"] == "do" and "dựa trên nhãn GMGN" in v["line"]


def test_verdict_red_top10_and_funder_group_any_group(cfg):
    assert hg.verdict(_g(top10_real_pct=55.0), cfg)["level"] == "do"
    small = {"kind": "funder", "pct": 3.0, "move": {"status": "gom"}, "track": {"status": "chua_du"}}
    other = {"kind": "funder", "pct": 16.0, "move": {"status": "gom"}, "track": {"status": "chua_du"}, "indirect": True}
    dev = {"kind": "dev", "pct": 30.0, "move": {"status": "gom"}, "track": {"status": "chua_du"}}
    # nhóm lớn nhất là nhóm dev (30%), nhưng nhóm funder 16% vẫn phải bật Đỏ
    v = hg.verdict(_g(groups=[dev, other, small]), cfg)
    assert v["level"] == "do" and "cùng nguồn tiền cầm 16.0%" in v["line"] and "gián tiếp" in v["line"]


def test_verdict_yellow_cases(cfg):
    assert hg.verdict(_g(bundle_pct=12.0), cfg)["level"] == "vang"
    assert hg.verdict(_g(dev_pct=6.0, bundle_pct=0.0), cfg)["level"] == "vang"
    assert hg.verdict(_g(top10_real_pct=35.0), cfg)["level"] == "vang"
    v = hg.verdict(_g(data_ok=False), cfg)
    assert v["level"] == "vang" and "chưa đủ dữ liệu" in v["line"].lower()
    assert hg.verdict(_g(), cfg, dist_warning=True)["level"] == "vang"


def test_verdict_green_wording(cfg):
    v = hg.verdict(_g(), cfg)
    assert v["level"] == "xanh" and v["line"].startswith("🟢 Chưa thấy cờ đỏ:")
    assert "Xanh" not in v["line"] and "ví độc lập đang gom" in v["line"].lower()
    grp = {"kind": "funder", "pct": 4.0, "move": {"status": "gom"}, "track": {"status": "tiem_nang"}}
    v = hg.verdict(_g(groups=[grp], independent_move={"status": "yen"}), cfg)
    # v1.4.3: kết luận được nói nhóm đang gom (yêu cầu 23/12), nhưng vẫn không nhắc "lịch sử lời"
    assert "lịch sử lời" not in v["line"] and "1 nhóm cùng chủ đang gom" in v["line"]
    assert v["line_ref"].endswith("(tham khảo, không phải tín hiệu mua)")


def test_verdict_thresholds_from_env(monkeypatch):
    monkeypatch.setenv("VERDICT_RED_DEVBUNDLE_PCT", "30")
    monkeypatch.setenv("VERDICT_RED_DEV_PCT", "40")
    monkeypatch.setenv("BUNDLE_FIRST_SECONDS", "12")
    monkeypatch.setenv("BUNDLE_MIN_HOLD_PCT", "0.5")
    monkeypatch.setenv("GMGN_MAX_SECONDS", "30")
    monkeypatch.setenv("FUNDER_FAIL_TTL_HOURS", "2")
    monkeypatch.setenv("GROUP_TOP_K", "40")
    monkeypatch.setenv("GMGN_ENABLED", "0")
    monkeypatch.setenv("FUNDER_HELIUS_MAX", "0")
    c = ht.Config.from_env()
    assert c.verdict_red_devbundle_pct == 30.0 and c.group_top_k == 40 and c.verdict_red_dev_pct == 40.0
    assert (c.bundle_first_seconds, c.bundle_min_hold_pct, c.gmgn_max_seconds, c.funder_fail_ttl_hours) == (12, 0.5, 30, 2)
    assert c.gmgn_enabled is False and c.funder_helius_max == 0
    assert hg.verdict(_g(bundle_pct=25.0), c)["level"] == "vang"


# ---------- ngắt mạch GMGN ----------
class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def _getter(cfg, codes, clock=None):
    clock = clock or FakeClock()
    calls = []

    def fetch(url, timeout):
        calls.append(url)
        clock.t += 1.0
        code = codes[min(len(calls) - 1, len(codes) - 1)]
        return code, ({"code": 0, "data": {}} if code == 200 else None)

    g = hg.make_gmgn_getter(cfg, fetch=fetch, clock=clock, sleep=clock.sleep)
    return g, calls


@pytest.mark.parametrize("code", [403, 429])
def test_gmgn_breaker_stops_after_block(cfg, code):
    g, calls = _getter(cfg, [code])
    url = hg.GMGN_HOLDERS_URL.format(mint=MINT, limit=100)
    assert g(url)[0] == code
    assert g(url) == (-2, None) and g(url) == (-2, None)
    assert len(calls) == 1 and "HTTP" in g.breaker.stop


def test_gmgn_breaker_two_consecutive_errors_and_reset_on_success(cfg):
    url = hg.GMGN_HOLDERS_URL.format(mint=MINT, limit=100)
    g, calls = _getter(cfg, [-1, 200, -1, -1, 200])
    for _ in range(4):
        g(url)
    assert len(calls) == 4 and g.breaker.stop and "2 lỗi liên tiếp" in g.breaker.stop
    assert g(url) == (-2, None) and len(calls) == 4


def test_gmgn_breaker_time_cap_per_token(cfg):
    cfg.gmgn_max_seconds = 5
    url = hg.GMGN_HOLDERS_URL.format(mint=MINT, limit=100)
    g, calls = _getter(cfg, [200])
    for _ in range(50):
        g(url)
    assert 3 <= len(calls) <= 6 and "giây" in g.breaker.stop


def test_gmgn_missing_curl_cffi_stops(cfg):
    g, calls = _getter(cfg, [-3])
    g(hg.GMGN_HOLDERS_URL.format(mint=MINT, limit=100))
    assert g.breaker.stop == "chưa cài curl_cffi"


def test_gmgn_getter_rejects_other_hosts(cfg):
    g, _ = _getter(cfg, [200])
    with pytest.raises(ht.ApiError):
        g("https://evil.example/x")


# ---------- gộp lại ----------
def _scenario():
    """10 ví thật: 3 ví bundle (cùng giây, nhãn bundler) đang xả mạnh, 2 ví cùng nguồn tiền, còn lại độc lập."""
    pool = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"
    before = {pool: 300_000, fw(1): 80_000, fw(2): 80_000, fw(3): 80_000, fw(4): 40_000, fw(5): 40_000,
              **{fw(10 + i): 10_000 for i in range(5)}}
    after = dict(before, **{fw(1): 70_000, fw(2): 60_000, fw(3): 60_000})
    rows = [gm_row(fw(1), funder=fw(50), maker=["bundler"], start=5000),
            gm_row(fw(2), funder=fw(51), maker=["bundler"], start=5000),
            gm_row(fw(3), funder=fw(52), start=5001),
            gm_row(fw(4), funder=fw(60)), gm_row(fw(5), funder=fw(60)),
            *[gm_row(fw(10 + i), funder=fw(70 + i)) for i in range(5)]]
    return [snap(before, 0), snap(after, 6)], rows


def test_analyze_groups_end_to_end(cfg):
    entries, rows = _scenario()
    getter = Getter(holders=rows, wallets={fw(4): {"winrate": 0.8, "buy_30d": 10, "sell_30d": 8,
                                                   "realized_profit_30d": 300, "avg_holding_peroid": 50000}})
    cfg.track_max_lookups = 3
    g = ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {}, getter=getter)
    assert g["gmgn_ok"] and g["data_ok"] and g["real_count"] == 10
    assert g["bundle_pct"] == pytest.approx(19.0) and g["dev_pct"] == 0.0
    assert g["devbundle_pct"] == pytest.approx(19.0) and g["complete_scans"] == 2
    assert g["devbundle_move"]["status"] == "xa" and g["removed_total"] == 1
    kinds = sorted(x["kind"] for x in g["groups"])
    assert kinds == ["bundle", "funder"]
    assert g["gmgn_wallet_lookups"] <= 3
    # 19% < ngưỡng Đỏ 20% nhưng >= 10% và đang xả -> Đỏ
    assert g["verdict"]["line"].startswith("🔴 Đỏ: Nhóm dev+bundle cầm 19.0% (dev 0.0%, bundle 19.0%), đang xả")
    assert (cfg.data_dir / "VIDU" / "groups_cache.json").exists()
    text = "\n".join(hg.group_lines(g, "VIDU"))
    assert "KẾT LUẬN" in text and "Nhóm bundle/sniper" in text and "cùng nguồn nạp SOL" in text
    assert "Đã loại 1 ví" in text and "Dev (ví tạo token" in text and "Bundle/sniper (vào trong 30 giây đầu" in text
    cfg.verdict_yellow_devbundle_pct = 25  # nâng ngưỡng: 19% không còn bị tính
    assert "dev+bundle" not in hg.verdict(g, cfg)["line"]


def test_analyze_groups_without_gmgn_says_not_enough_data(cfg):
    entries, _ = _scenario()
    g = ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {}, getter=Getter(fail=True))
    assert not g["data_ok"] and g["groups"] == []
    assert g["verdict"]["level"] in ("vang", "do")
    assert "chưa đủ dữ liệu" in "\n".join(hg.group_lines(g, "VIDU"))


def test_helius_funder_fallback_capped_counted_cached(cfg):
    cfg.helius_api_key = "TESTKEY_NOT_REAL_123"
    cfg.funder_helius_max = 2
    entries, _ = _scenario()

    def tx_from(funder):  # giao dịch đầu: funder nạp SOL cho cả 3 ví bundle (ví nào được dò cũng thấy funder)
        return FakeResp(200, {"result": {
            "transaction": {"message": {"accountKeys": [{"pubkey": funder}] + [{"pubkey": fw(i)} for i in (1, 2, 3)]}},
            "meta": {"preBalances": [9_000_000, 0, 0, 0], "postBalances": [3_000_000, 1_990_000, 1_990_000, 1_990_000]}}})

    sigs = FakeResp(200, {"result": [{"signature": "sigB"}, {"signature": "sigA"}]})
    s = FakeSession([sigs, tx_from(fw(99)), sigs, tx_from(fw(99))])
    counter = ht.CreditCounter()
    g = ht.run_groups(s, cfg, "VIDU", MINT, entries, set(), {}, counter, getter=Getter(fail=True))
    assert counter.other_rpc_calls == 4 and counter.credits == 4
    assert g["helius_funder_lookups"] == 2
    assert [x["kind"] for x in g["groups"]] == ["funder"]
    assert len(g["groups"][0]["members"]) == 2 and fw(1) in g["groups"][0]["members"]
    # lần sau: lấy từ bộ đệm, không tốn thêm credit cho 2 ví đó
    s2 = FakeSession([])
    cfg.funder_helius_max = 0
    g2 = ht.run_groups(s2, cfg, "VIDU", MINT, entries, set(), {}, ht.CreditCounter(), getter=Getter(fail=True))
    assert s2.calls == [] and [x["kind"] for x in g2["groups"]] == ["funder"]


def test_funder_from_tx_edge_cases():
    w, f = fw(1), fw(2)
    ok = {"transaction": {"message": {"accountKeys": [f, w]}},
          "meta": {"preBalances": [10, 0], "postBalances": [4, 5]}}
    assert hg.funder_from_tx(ok, w) == (f, "helius")
    assert hg.funder_from_tx({}, w)[0] is None
    not_funding = {"transaction": {"message": {"accountKeys": [w, f]}},
                   "meta": {"preBalances": [10, 0], "postBalances": [4, 5]}}
    assert hg.funder_from_tx(not_funding, w)[0] is None


def test_busy_wallet_not_traced(cfg):
    cfg.helius_api_key = "TESTKEY_NOT_REAL_123"
    s = FakeSession([FakeResp(200, {"result": [{"signature": f"s{i}"} for i in range(1000)]})])
    c = ht.CreditCounter()
    assert hg.helius_first_funder(s, cfg, fw(1), c) == (None, "ví nhiều giao dịch, không dò")
    assert c.credits == 1


def test_groups_failure_never_breaks_scan(cfg, capsys, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("lỗi giả")
    monkeypatch.setattr(hg, "analyze_groups", boom)
    entries, _ = _scenario()
    assert ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {}) is None
    assert "Không phân tích được nhóm ví" in capsys.readouterr().out


def test_groups_disabled(cfg):
    cfg.groups_enabled = False
    entries, _ = _scenario()
    assert ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {}) is None


def test_export_has_verdict_line(cfg):
    entries, rows = _scenario()
    g = ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {}, getter=Getter(holders=rows))
    (n0, s0), (n1, s1) = entries
    res = ht.compare_snapshots(s1, s0, set(), {}, cfg)
    res.update({"symbol": "VIDU", "mint": MINT, "time_current": n1, "time_previous": n0, "groups": g})
    out = ht.render_export([res], "2026-01-01 06:00:00")
    assert "KẾT LUẬN NHANH:" in out and "AI THẬT SỰ ĐANG CẦM COIN" in out
    assert "Kết luận:" in ht.build_console_summary([res]) and "Kết luận:" in ht.build_telegram_text([res])
    ref = g["verdict"]["line_ref"]
    assert ref.endswith("(tham khảo, không phải tín hiệu mua)")
    assert ht.compact_for_ai([res])[0]["ket_luan_nhom_vi"] == ref
    assert ref in ht.build_telegram_text([res]) and ref in "\n".join(hg.console_lines(g)) and ref in out


def test_default_config_never_points_at_real_data_in_tests():
    c = ht.Config()
    assert ht.BASE_DIR / "holder_data" != c.data_dir and c.gmgn_enabled is False


def test_version():
    assert ht.VERSION == "1.4.5"


# ---------- ví dev ngoài top-K, gom/xả giả, Helius thất bại ----------
def test_creator_outside_topk_is_included(cfg):
    cfg.group_top_k = 5
    creator = fw(200)
    n = 12
    holders0 = {fw(i): 50_000 - i * 1000 for i in range(n)}
    holders0[creator] = 3_000          # rất nhỏ -> nằm ngoài top 5
    holders1 = dict(holders0)
    holders1[creator] = 1_000
    holders0[fw(100)] = holders1[fw(100)] = 2_000   # ví được dev nạp, cũng ngoài top 5
    entries = [snap(holders0, 0), snap(holders1, 6)]
    rows = [gm_row(fw(100), funder=creator)]
    getter = Getter(holders=rows)
    g = ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {creator: "ví tạo token (creator)"}, getter=getter)
    assert g["dev_count"] == 2 and g["dev_pct"] == pytest.approx(0.1 + 0.2)
    assert g["dev_move"]["status"] == "yen" or g["dev_move"]["status"] == "xa"
    assert any(creator in gr["members"] for gr in g["groups"])


def test_no_false_dump_when_previous_snapshot_incomplete(cfg):
    holders0 = {fw(1): 100_000, fw(2): 90_000, fw(3): 80_000}
    cut = {fw(2): 90_000, fw(3): 80_000}                       # ví 1 vắng vì bị cắt
    entries = [snap(holders0, 0), snap(cut, 6, complete=False), snap(holders0, 12, complete=True)]
    rows = [gm_row(fw(1), maker=["bundler"], start=10), gm_row(fw(2), maker=["bundler"], start=10),
            gm_row(fw(3), maker=["bundler"], start=11)]
    g = ht.run_groups(None, cfg, "VIDU", MINT, entries, set(), {}, getter=Getter(holders=rows))
    assert g["devbundle_move"]["status"] == "yen"
    # nếu ảnh hiện tại chưa đủ -> chưa rõ, không kết luận gom/xả
    entries2 = [snap(holders0, 0), snap(cut, 6, complete=False)]
    g2 = ht.run_groups(None, cfg, "VIDU2", MINT, entries2, set(), {}, getter=Getter(holders=rows))
    assert g2["devbundle_move"]["status"] is None and g2["complete_scans"] == 0
    assert g2["verdict"]["level"] == "vang" and "chưa rõ" in "\n".join(hg.group_lines(g2, "VIDU2"))


def test_helius_failure_cached_with_ttl(cfg, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    cfg.helius_api_key = "TESTKEY_NOT_REAL_123"
    cfg.funder_helius_max = 2
    cfg.funder_fail_ttl_hours = 24
    entries, _ = _scenario()
    s = FakeSession([FakeResp(500)] * 8)
    counter = ht.CreditCounter()
    ht.run_groups(s, cfg, "VIDU", MINT, entries, set(), {}, counter, getter=Getter(fail=True))
    first_calls = len(s.calls)
    assert first_calls > 0
    # lần quét sau: lỗi được nhớ, không gọi Helius lại
    s2 = FakeSession([])
    g = ht.run_groups(s2, cfg, "VIDU", MINT, entries, set(), {}, ht.CreditCounter(), getter=Getter(fail=True))
    assert s2.calls == [] and g["helius_cached_skips"] >= 1
    # hết hạn TTL -> dò lại
    import json as _json
    p = cfg.data_dir / "_cache" / "funders.json"
    cache = _json.loads(p.read_text(encoding="utf-8"))
    for v in cache.values():
        v["t"] = 0
    p.write_text(_json.dumps(cache), encoding="utf-8")
    s3 = FakeSession([FakeResp(500)] * 8)
    ht.run_groups(s3, cfg, "VIDU", MINT, entries, set(), {}, ht.CreditCounter(), getter=Getter(fail=True))
    assert len(s3.calls) > 0


def test_readme_mentions_new_rules():
    vi = (ht.BASE_DIR / "README.vi.md").read_text(encoding="utf-8")
    en = (ht.BASE_DIR / "README.md").read_text(encoding="utf-8")
    for needle in ("Chưa thấy cờ đỏ", "chỉ gửi sang Grok khi", "curl_cffi", "chưa kiểm trên Python 3.14",
                   "addr_type", "BUNDLE_FIRST_SECONDS", "BUNDLE_MIN_HOLD_PCT"):
        assert needle in vi, needle
    assert "only sent to Grok when" in en
