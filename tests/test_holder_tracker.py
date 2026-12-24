"""Test không dùng mạng thật và không dùng khóa thật: mọi HTTP đều là hàng giả (mock)."""
import hashlib
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest
import requests

import holder_tracker as ht

REPO = Path(__file__).resolve().parent.parent
ONCURVE_PK = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")  # RFC 8032


# ---------- hàng giả ----------
class FakeResp:
    def __init__(self, status=200, payload=None, headers=None):
        self.status_code = status
        self._payload = payload
        self.headers = headers or {}

    def json(self):
        if self._payload is None:
            raise ValueError("no json")
        return self._payload


class FakeSession:
    """Trả lần lượt các phản hồi (hoặc ném lỗi) đã xếp sẵn; ghi lại các lần gọi."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, **kw):
        self.calls.append((method, url, kw))
        # v1.4.2: các lần gọi MỚI (đồ thị insider RugCheck, getMultipleAccounts) không lấy phản hồi từ hàng đã xếp
        # của test cũ, trừ khi test tự đặt sẵn (graph_response / multi_response). Mặc định: trả lỗi -> "chưa kiểm tra được".
        if "insiders/graph" in str(url) and not getattr(self, "graph_from_queue", False):
            r = getattr(self, "graph_response", None) or FakeResp(404)
            if isinstance(r, Exception):
                raise r
            return r
        body = kw.get("json")
        if isinstance(body, dict) and body.get("method") == "getMultipleAccounts" \
                and not getattr(self, "multi_from_queue", False):
            r = getattr(self, "multi_response", None) or FakeResp(404)
            if isinstance(r, Exception):
                raise r
            return r
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    def post(self, url, **kw):
        return self.request("POST", url, **kw)


_W = {}


def wallet(i):
    """Địa chỉ giả nhưng nằm TRÊN đường cong (giống ví thường, không bị coi là PDA)."""
    if i not in _W:
        salt = 0
        while True:
            addr = ht.b58encode(bytes([i % 256, (i // 256) % 256, salt]) + b"\x07" * 29)
            if ht.is_on_curve(addr):
                _W[i] = addr
                break
            salt += 1
    return _W[i]


def accounts(n, start=0, amount=100):
    return [{"address": f"ta{start + i}", "owner": wallet(start + i), "amount": amount} for i in range(n)]


def rpc_ok(batch):
    return FakeResp(200, {"result": {"token_accounts": batch}})


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    c = ht.Config()
    c.helius_api_key = "TESTKEY_NOT_REAL_123"
    c.data_dir = tmp_path / "holder_data"
    c.export_dir = tmp_path / "wallet_exports"
    c.exclude_file = tmp_path / "exclude_wallets.txt"
    c.tokens_file = tmp_path / "tokens.json"
    c.min_valid_holders = 3
    return c


def make_snap(holders, complete=True, supply=10_000_000, decimals=6, excluded=()):
    return {
        "version": ht.SNAPSHOT_VERSION, "mint": "m", "timestamp_utc": "2026-01-01T00:00:00+00:00",
        "complete": complete, "pages": 1, "fetched_accounts": len(holders), "holder_count": len(holders),
        "decimals": decimals, "supply_raw": str(supply), "excluded_owners": list(excluded),
        "holders": {k: str(v) for k, v in holders.items()},
    }


# ---------- địa chỉ ----------
def test_known_program_ids_are_valid_base58_32_bytes():
    for a in ht.KNOWN_PROGRAM_IDS:
        assert ht.is_valid_address(a), a


@pytest.mark.parametrize("bad", ["", "0OIl", "abc", "1" * 50, "A" * 20])
def test_malformed_addresses_rejected(bad):
    assert not ht.is_valid_address(bad)


def test_original_fake_cex_family_not_in_code():
    """Old placeholder CEX strings must not be in the code (checked via sha256, nothing spelled out)."""
    src = (REPO / "holder_tracker.py").read_text(encoding="utf-8")
    toks = {_sha(t) for t in re.findall(r"[A-Za-z0-9_]+", src)}
    assert not (toks & DENY_ADDRESS_SHA256)


def test_base58_roundtrip_and_pda_detection():
    assert ht.b58decode(ht.b58encode(ONCURVE_PK)) == ONCURVE_PK
    assert ht.is_on_curve(ht.b58encode(ONCURVE_PK)) is True
    # Raydium authority là PDA -> nằm ngoài đường cong
    assert ht.is_on_curve("5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1") is False


def test_load_tokens_skips_invalid_mint(tmp_path):
    p = tmp_path / "t.json"
    good = "Fake86Do5joirLC5vuDiSMFSRZLFbQr989y3qBs8Z4kr"  # synthetic mint
    p.write_text(json.dumps({"OK": good, "BAD": "not_a_mint"}))
    assert ht.load_tokens(p) == {"OK": good}


def test_example_tokens_are_valid():
    data = json.loads((REPO / "tokens.example.json").read_text(encoding="utf-8"))
    assert data and all(ht.is_valid_address(m) for m in data.values())
    toks = {_sha(t) for t in re.findall(r"[A-Za-z0-9_]+", json.dumps(data) + " ".join(data.keys()))}
    assert not (toks & DENY_ADDRESS_SHA256) and not (toks & DENY_NAME_SHA256)


# ---------------------------------------------------------------------------------------------------------
# Public-repo guard: sha256 denylist of lower-cased forbidden tickers and real/placeholder mints, so the test
# never spells out a real name. Tokens are maximal [A-Za-z0-9_] runs.

def _sha(x):
    return hashlib.sha256(x.lower().encode("utf-8")).hexdigest()


DENY_NAME_SHA256 = frozenset({
    "861a59ab8affe8ebbe02f15497cd094d202b0bbafb0bf6a5e14ec5fbbd898439",
    "f34bf4bf7a8cdae9270e5fd1042ea0be7b1c3a2090319aca6fc9f932a8b507d2",
})
DENY_ADDRESS_SHA256 = frozenset({
    "b0b818160a201a21366154f201dafd63f8f59482d825140dbe18a10a83d54a51",
    "0d2acda7513abb1f8222e208b534e5df3aefa7c7024720b99d4163724bdae8f3",
    "794fb77c2effe4ee7f36fccac1b3d3eff96acecd7e7207ba2f333e08a658f341",
    "31b6675cda37d8830d55eec1dec7f6b4c001c802ed4f310b53a5fa43b614385d",
})

# Measured Helius credit / holder-count figures copied from real runs (regex built from pieces).
DENY_FIGURES = re.compile("|".join([
    "8" + "11 credit", "3" + "21 credit", "80" + "k holder", "80" + r"\.000 holder", "31" + r"\.000 holder",
    "8" + "1 trang",
]))


def test_repo_has_no_denylisted_names_addresses_or_figures():
    hits = []
    for p in _repo_text_files():
        if ".git" in p.relative_to(REPO).parts:
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        rel = p.relative_to(REPO).as_posix()
        for tok in re.findall(r"[A-Za-z0-9_]+", txt):
            h = _sha(tok)
            if h in DENY_NAME_SHA256 or h in DENY_ADDRESS_SHA256:
                hits.append(f"{rel}:denylist")
        if DENY_FIGURES.search(txt):
            hits.append(f"{rel}:figure")
    assert hits == []


# ---------- phân trang ----------
def test_pagination_stops_when_short_page(cfg):
    cfg.page_limit = 1000
    s = FakeSession([rpc_ok(accounts(1000)), rpc_ok(accounts(1000, 1000)), rpc_ok(accounts(250, 2000))])
    c = ht.CreditCounter()
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint", c)
    assert len(accs) == 2250 and complete and pages == 3 and len(s.calls) == 3
    assert [k["json"]["params"]["page"] for _, _, k in s.calls] == [1, 2, 3]
    assert c.credits == 30


def test_pagination_exact_multiple_needs_empty_page(cfg):
    s = FakeSession([rpc_ok(accounts(1000)), rpc_ok([])])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint")
    assert len(accs) == 1000 and complete and pages == 2


def test_pagination_max_pages_marks_incomplete(cfg):
    cfg.max_pages = 2
    s = FakeSession([rpc_ok(accounts(1000)), rpc_ok(accounts(1000, 1000)), rpc_ok(accounts(1000, 2000))])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint")
    assert not complete and pages == 2 and len(accs) == 2000 and len(s.calls) == 2


def test_api_key_sent_as_param_not_in_error(cfg):
    s = FakeSession([requests.ConnectionError("failed https://x/?api-key=TESTKEY_NOT_REAL_123")] * 4)
    with pytest.raises(ht.ApiError) as e:
        ht.helius_rpc(s, cfg, "getTokenSupply", ["m"])
    assert "TESTKEY_NOT_REAL_123" not in str(e.value)
    assert "api-key" not in s.calls[0][1]  # không nằm trong URL ghi log
    assert s.calls[0][2]["params"] == {"api-key": "TESTKEY_NOT_REAL_123"}
    assert s.calls[0][2].get("allow_redirects") is False


# ---------- retry ----------
def test_retry_on_429_honors_retry_after(monkeypatch):
    sleeps = []
    monkeypatch.setattr(ht.time, "sleep", lambda s: sleeps.append(s))
    s = FakeSession([FakeResp(429, headers={"Retry-After": "7"}), FakeResp(500), FakeResp(200, {"ok": 1})])
    r = ht.request_with_retry(s, "GET", "http://x")
    assert r.status_code == 200 and len(s.calls) == 3
    assert sleeps[0] == 7 and sleeps[1] == 4  # Retry-After rồi backoff mũ


def test_retry_gives_up_after_4_tries(monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    s = FakeSession([FakeResp(429)] * 10)
    with pytest.raises(ht.ApiError):
        ht.request_with_retry(s, "GET", "http://x")
    assert len(s.calls) == 4


def test_no_retry_on_4xx(monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    s = FakeSession([FakeResp(401)])
    with pytest.raises(ht.ApiError):
        ht.request_with_retry(s, "GET", "http://x")
    assert len(s.calls) == 1


# ---------- % supply ----------
def test_pct_and_ui_amount_math():
    assert ht.pct_of_supply(250_000, 10_000_000) == pytest.approx(2.5)
    assert ht.pct_of_supply(1, 0) == 0.0
    assert ht.ui_amount(1_500_000, 6) == pytest.approx(1.5)


def test_get_token_supply_parses(cfg):
    s = FakeSession([FakeResp(200, {"result": {"value": {"amount": "1000000000000000", "decimals": 6}}})])
    c = ht.CreditCounter()
    assert ht.get_token_supply(s, cfg, "m", c) == (1000000000000000, 6)
    assert c.credits == 1


# ---------- loại trừ pool ----------
def test_dexscreener_pairs_extracted():
    pair = wallet(500)
    s = FakeSession([FakeResp(200, {"pairs": [{"pairAddress": pair, "dexId": "raydium"},
                                              {"pairAddress": "garbage", "dexId": "x"}]})])
    assert ht.fetch_dexscreener_pairs(s, "m") == {pair: "pool raydium"}


def test_rugcheck_known_accounts_and_creator():
    amm, lock, cre = wallet(601), wallet(602), wallet(603)
    s = FakeSession([FakeResp(200, {"knownAccounts": {
        amm: {"name": "Orca AMM", "type": "AMM"}, lock: {"name": "L", "type": "LOCKER"},
        cre: {"name": "Creator", "type": "CREATOR"}, "bad": {"type": "AMM"}}})])
    excl, creators = ht.fetch_rugcheck_known(s, "m")
    assert set(excl) == {amm, lock} and set(creators) == {cre}


def test_exclusion_matches_owner_and_token_account(cfg):
    pool_owner, pool_token_acct = wallet(700), wallet(701)
    excl = {pool_owner: "pool", pool_token_acct: "pool vault"}
    accs = [
        {"address": "x1", "owner": pool_owner, "amount": 900},          # khớp owner
        {"address": pool_token_acct, "owner": wallet(702), "amount": 500},  # khớp token account
        {"address": "x3", "owner": wallet(703), "amount": 100},
        {"address": "x4", "owner": wallet(704), "amount": 100},
        {"address": "x5", "owner": wallet(705), "amount": 100},
    ]
    snap = ht.build_snapshot("m", accs, True, 10_000, 6, excl, 1)
    assert set(snap["excluded_owners"]) == {pool_owner, wallet(702)}
    prev = make_snap({wallet(703): 50, wallet(704): 100, wallet(705): 100}, supply=10_000)
    res = ht.compare_snapshots(snap, prev, excl, cfg=cfg)
    wallets = {r["wallet"] for r in res["top_accumulating"] + res["top_distributing"]}
    assert wallets == {wallet(703)}  # pool không bao giờ lọt vào bảng


def test_build_exclusions_with_dex_rugcheck_and_user_file(cfg):
    user_w, pair, rc = wallet(800), wallet(801), wallet(802)
    cfg.exclude_file.write_text(f"{user_w}  # sàn\nnot_valid\n# ghi chú\n", encoding="utf-8")
    s = FakeSession([FakeResp(200, {"pairs": [{"pairAddress": pair, "dexId": "meteora"}]}),
                     FakeResp(200, {"knownAccounts": {rc: {"name": "LaunchLab", "type": "AMM"}}})])
    excl, creators = ht.build_exclusions(s, cfg, "m")
    assert {user_w, pair, rc} <= set(excl)
    assert "11111111111111111111111111111111" in excl


def test_dex_failure_does_not_crash(monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    s = FakeSession([FakeResp(503)] * 4)
    assert ht.fetch_dexscreener_pairs(s, "m") == {}


def test_suspect_label_for_big_holder_and_pda(cfg):
    big, small, pda = wallet(900), wallet(901), "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"
    prev = make_snap({big: 100, small: 100, pda: 100, wallet(902): 100})
    cur = make_snap({big: 900_000, small: 200, pda: 300, wallet(902): 100})
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    # ví nghi pool/CEX/PDA được tách riêng, không nằm trong bảng xếp hạng gom/xả
    by = {r["wallet"]: r for r in res["suspects"]}
    assert any("nghi pool/CEX" in n for n in by[big]["notes"])
    assert any("PDA" in n for n in by[pda]["notes"])
    assert [r["wallet"] for r in res["top_accumulating"]] == [small]
    assert res["top_accumulating"][0]["notes"] == []


# ---------- phân loại mới / rời top ----------
def test_new_only_when_previous_complete(cfg):
    a, b, new = wallet(1), wallet(2), wallet(3)
    prev = make_snap({a: 100, b: 100}, complete=True)
    cur = make_snap({a: 100, b: 100, new: 500}, complete=True)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert res["top_accumulating"][0]["status"] == "moi"


def test_unknown_when_previous_incomplete(cfg):
    a, new = wallet(1), wallet(3)
    prev = make_snap({a: 100}, complete=False)
    cur = make_snap({a: 100, new: 500}, complete=True)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert res["top_accumulating"] == [] and res["unknown_count"] == 1
    assert res["unknown"][0]["status"] == "khong_ro_moi"


def test_left_top_unknown_unless_current_complete(cfg):
    a, gone = wallet(1), wallet(2)
    prev = make_snap({a: 100, gone: 300}, complete=True)
    cur_inc = make_snap({a: 100}, complete=False)
    res = ht.compare_snapshots(cur_inc, prev, {}, cfg=cfg)
    assert res["top_distributing"] == [] and res["unknown"][0]["status"] == "roi_top_khong_ro"
    cur_ok = make_snap({a: 100}, complete=True)
    res2 = ht.compare_snapshots(cur_ok, prev, {}, cfg=cfg)
    assert res2["top_distributing"][0]["status"] == "thoat"
    assert res2["top_distributing"][0]["diff_raw"] == -300


def test_ranking_and_pct_in_diff(cfg):
    a, b, c = wallet(1), wallet(2), wallet(3)
    prev = make_snap({a: 100, b: 100, c: 1000}, supply=1_000_000)
    cur = make_snap({a: 600, b: 200, c: 400}, supply=1_000_000)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert [r["wallet"] for r in res["top_accumulating"]] == [a, b]
    assert res["top_distributing"][0]["wallet"] == c
    assert res["top_accumulating"][0]["pct_supply_diff"] == pytest.approx(0.05)


# ---------- snapshot ----------
def test_snapshot_valid_and_invalid():
    ok = make_snap({wallet(i): 10 for i in range(5)})
    assert ht.snapshot_is_valid(ok)
    assert not ht.snapshot_is_valid(make_snap({}))
    assert not ht.snapshot_is_valid({"holders": {}})
    assert not ht.snapshot_is_valid(None)
    assert not ht.snapshot_is_valid({**ok, "supply_raw": "0"})
    assert not ht.snapshot_is_valid({**ok, "version": 1})


def test_empty_and_short_results_not_saved(cfg):
    cfg.min_valid_holders = 10
    snap_empty = ht.build_snapshot("m", [], True, 1000, 6, {}, 1)
    assert ht.check_new_snapshot(snap_empty, None, cfg)[0] is False
    snap_short = ht.build_snapshot("m", accounts(3), True, 10**6, 6, {}, 1)
    ok, why = ht.check_new_snapshot(snap_short, None, cfg)
    assert not ok and "ngắn" in why


def test_big_drop_vs_complete_previous_not_saved(cfg):
    prev = make_snap({wallet(i): 10 for i in range(100)})
    cur = make_snap({wallet(i): 10 for i in range(30)})
    ok, why = ht.check_new_snapshot(cur, prev, cfg)
    assert not ok and "giảm bất thường" in why
    cur_inc = make_snap({wallet(i): 10 for i in range(30)}, complete=False)
    assert ht.check_new_snapshot(cur_inc, prev, cfg)[0] is True  # bị cắt thì lưu nhưng đánh dấu CHƯA ĐỦ


def test_total_over_supply_rejected(cfg):
    snap = make_snap({wallet(i): 10 for i in range(5)}, supply=20)
    assert ht.check_new_snapshot(snap, None, cfg)[0] is False


def test_filenames_use_seconds_and_sort_by_time(tmp_path):
    d = tmp_path / "T"
    snap = make_snap({wallet(i): 10 for i in range(5)})
    t0 = datetime(2026, 1, 1, 10, 0, 5)
    n1 = ht.save_snapshot(d, snap, t0)
    n2 = ht.save_snapshot(d, snap, t0 + timedelta(seconds=1))
    n3 = ht.save_snapshot(d, snap, t0)  # trùng giây -> dời 1 giây, không ghi đè
    assert n1 == ht.format_filename_stamp(t0)
    assert n2 == ht.format_filename_stamp(t0 + timedelta(seconds=1))
    assert n3 == ht.format_filename_stamp(t0 + timedelta(seconds=2))
    assert n1.startswith("2026-01-01_10-00-05")
    assert ht.TS_RE.match(n1 + ".json") and ("+" in n1 or "-" in n1[19:])
    assert [p.stem for p in ht.snapshot_files(d)] == [n1, n2, n3]
    assert not list(d.glob("*.tmp"))


def test_invalid_previous_snapshot_skipped(tmp_path):
    d = tmp_path / "T"
    good = make_snap({wallet(i): 10 for i in range(5)})
    good_name = ht.save_snapshot(d, good, datetime(2026, 1, 1, 10, 0, 0))
    bad = d / "2026-01-01_11-00-00.json"  # tên cũ, không offset, vẫn được quét
    bad.write_text("{ not json")
    (d / "2026-01-01_12-00-00.json").write_text(json.dumps({"holders": {}}))
    snap, name = ht.load_last_valid_snapshot(d)
    assert name == good_name and snap["complete"] is True


def test_prune_keeps_newest_48(tmp_path):
    d = tmp_path / "T"
    snap = make_snap({wallet(i): 10 for i in range(5)})
    base = datetime(2026, 1, 1)
    for i in range(55):
        ht.save_snapshot(d, snap, base + timedelta(minutes=i))
    ht.prune_snapshots(d, 48)
    files = ht.snapshot_files(d)
    assert len(files) == 48
    assert files[-1].stem == ht.format_filename_stamp(base + timedelta(minutes=54))


def test_snapshot_stores_metadata():
    snap = ht.build_snapshot("m", accounts(5), False, 123456, 9, {}, 7)
    for k in ("complete", "fetched_accounts", "timestamp_utc", "timestamp_local",
              "decimals", "supply_raw", "holders"):
        assert k in snap
    assert snap["complete"] is False and snap["fetched_accounts"] == 5 and snap["decimals"] == 9
    assert snap["pages"] == 7


# ---------- toàn quy trình (mock Helius + Dex + RugCheck) ----------
def test_process_token_end_to_end_two_runs(cfg):
    cfg.page_limit = 1000
    supply = {"result": {"value": {"amount": "100000000", "decimals": 6}}}

    def run(batch, t):
        s = FakeSession([FakeResp(200, supply), rpc_ok(batch),
                         FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
        c = ht.CreditCounter()
        return ht.process_token(s, cfg, "TST", "m", c, t), c

    base = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(5)]
    r1, c1 = run(base, datetime(2026, 1, 1, 10, 0, 0))
    assert r1 is None and c1.credits == 11  # mốc đầu: 1 trang x10 + supply x1
    second = [dict(a) for a in base]
    second[0]["amount"] = 5000
    second.append({"address": "tn", "owner": wallet(50), "amount": 700})
    r2, _ = run(second, datetime(2026, 1, 1, 12, 0, 0))
    assert r2["top_accumulating"][0]["wallet"] == wallet(0)
    assert any(w["status"] == "moi" for w in r2["top_accumulating"])
    t_exp = datetime(2026, 1, 1, 12, 0, 1)
    path = ht.export_wallets_to_file([r2], cfg, t_exp)
    txt = path.read_text(encoding="utf-8")
    assert path.name == f"WALLETS_{ht.format_filename_stamp(t_exp)}.txt"
    assert "https://solscan.io/account/" + wallet(0) in txt and "supply" in txt
    assert "UTC" in txt  # stamp có múi giờ


def test_helius_failure_saves_nothing(cfg, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    s = FakeSession([FakeResp(500)] * 4)
    assert ht.process_token(s, cfg, "TST", "m", ht.CreditCounter()) is None
    assert not (cfg.data_dir / "TST").exists()


# ---------- Gemini ----------
def test_gemini_off_by_default(monkeypatch):
    monkeypatch.delenv("USE_GEMINI", raising=False)
    assert ht.Config.from_env().use_gemini is False


def test_gemini_requires_model_and_guarded_import(cfg, capsys, monkeypatch):
    cfg.gemini_api_key = "k"
    assert ht.generate_report_with_gemini([], cfg) is None
    assert "GEMINI_MODEL" in capsys.readouterr().out
    cfg.gemini_model = "some-model"
    import builtins
    real = builtins.__import__

    def fake(name, *a, **k):
        if name.startswith("google"):
            raise ImportError("no genai")
        return real(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    assert ht.generate_report_with_gemini([], cfg) is None
    assert "google-genai" in capsys.readouterr().out


def test_gemini_prompt_says_not_a_signal():
    p = ht.build_gemini_prompt([])
    assert "KHÔNG phải tín hiệu mua" in p


def test_no_hardcoded_model_default():
    assert "gemini-3.6-flash" not in (REPO / "holder_tracker.py").read_text(encoding="utf-8")


# ---------- Telegram ----------
def test_telegram_plain_text_chunked_4000(cfg):
    cfg.telegram_bot_token, cfg.telegram_chat_id = "123456:ABCDEF_fake", "42"
    s = FakeSession([FakeResp(200, {}) for _ in range(3)])
    assert ht.send_telegram_message(s, cfg, "x" * 8500) == 3
    for _, _, kw in s.calls:
        assert "parse_mode" not in kw["json"] and len(kw["json"]["text"]) <= 4000


def test_telegram_off_when_empty_and_logs_errors(cfg, capsys):
    s = FakeSession([])
    assert ht.send_telegram_message(s, cfg, "hi") == 0 and not s.calls
    cfg.telegram_bot_token, cfg.telegram_chat_id = "123456:ABCDEF_fake", "42"
    s = FakeSession([FakeResp(400, {}), requests.ConnectionError("boom 123456:ABCDEF_fake")])
    assert ht.send_telegram_message(s, cfg, "a" * 4100) == 0
    out = capsys.readouterr().out
    assert "400" in out and "ABCDEF_fake" not in out


# ---------- cấu hình & main ----------
def test_main_fails_clearly_without_helius_key(monkeypatch, capsys, tmp_path):
    monkeypatch.delenv("HELIUS_API_KEY", raising=False)
    monkeypatch.setattr(ht, "load_dotenv", None)
    assert ht.main(["--once"]) == 2
    assert "HELIUS_API_KEY" in capsys.readouterr().out


def test_cli_options():
    assert ht.parse_args([]).loop is None
    assert ht.parse_args(["--once"]).once is True
    assert ht.parse_args(["--loop", "3600"]).loop == 3600
    with pytest.raises(SystemExit):
        ht.parse_args(["--once", "--loop", "60"])


def test_loop_rejects_tiny_interval(monkeypatch, capsys):
    monkeypatch.setenv("HELIUS_API_KEY", "x")
    monkeypatch.setattr(ht, "load_dotenv", None)
    assert ht.main(["--loop", "5"]) == 2


def test_safe_name_blocks_path_traversal():
    assert "/" not in ht.safe_name("../../etc") and ".." not in ht.safe_name("../../etc")


# ---------- không có bí mật trong repo ----------
def _repo_text_files():
    skip = {"venv", ".venv", "__pycache__", ".pytest_cache", "holder_data", "wallet_exports"}
    # File riêng của người dùng (đã nằm trong .gitignore, không bao giờ lên GitHub): .env chứa khóa thật
    # khi dùng thật, nên không được quét ở đây (test_env_example_has_placeholders_only_and_gitignore_rules
    # kiểm tra riêng rằng chúng bị .gitignore chặn).
    private = {".env", "tokens.json", "exclude_wallets.txt"}
    for p in REPO.rglob("*"):
        if p.name in private and p.parent == REPO:
            continue
        if p.is_file() and not (set(p.relative_to(REPO).parts) & skip) and p.suffix in (
                ".py", ".md", ".txt", ".json", ".example", "") or p.name in (".env.example", ".gitignore"):
            if p.is_file() and not (set(p.relative_to(REPO).parts) & skip):
                yield p


def test_no_secrets_in_repo():
    patterns = [
        re.compile(r"api-key=(?!\*\*\*)[A-Za-z0-9-]{16,}"),
        re.compile(r"AIza[0-9A-Za-z_-]{30,}"),
        re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"),  # dạng khóa Helius
        re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b"),  # token Telegram
    ]
    hits = []
    for p in _repo_text_files():
        if p.name == "test_holder_tracker.py":
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for pat in patterns:
            if pat.search(txt):
                hits.append((p.name, pat.pattern))
    assert not hits, hits


def test_env_example_has_placeholders_only_and_gitignore_rules():
    env = (REPO / ".env.example").read_text(encoding="utf-8")
    vals = dict(l.split("=", 1) for l in env.splitlines() if "=" in l and not l.startswith("#"))
    assert vals["HELIUS_API_KEY"] == "your_helius_api_key_here"
    for k in ("GEMINI_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "GEMINI_MODEL",
              "XAI_API_KEY", "XAI_MODEL", "AI_PROVIDER"):
        assert vals[k] == ""
    assert vals["USE_GEMINI"] == "0"
    gi = (REPO / ".gitignore").read_text(encoding="utf-8").split()
    for need in (".env", ".env.*", "!.env.example", "holder_data/", "wallet_exports/",
                 "__pycache__/", "venv/", "*.log", "*.tmp", "holder_tracker.lock",
                 "tokens.json", "exclude_wallets.txt"):
        assert need in gi
    # Ba file riêng không được tracked. Bỏ qua nếu máy không có git / thư mục không phải repo.
    import shutil
    import subprocess
    git = shutil.which("git")
    if git:
        try:
            listed = subprocess.check_output(
                [git, "-C", str(REPO), "ls-files"], text=True, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.CalledProcessError):
            listed = None
        if listed is not None:
            for name in (".env", "tokens.json", "exclude_wallets.txt"):
                assert name not in listed.splitlines()


# ---------- must-fix: không xếp hạng khi snapshot chưa đủ ----------
def test_incomplete_current_does_not_rank_balance_changes(cfg):
    a, b, c = wallet(1), wallet(2), wallet(3)
    prev = make_snap({a: 100, b: 200, c: 300}, complete=True)
    cur = make_snap({a: 500, b: 50, c: 300}, complete=False)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert res["top_accumulating"] == []
    assert res["top_distributing"] == []
    by = {r["wallet"]: r for r in res["unknown"]}
    assert by[a]["status"] == "khong_ro_tang" and by[a]["diff_raw"] == 400
    assert by[b]["status"] == "khong_ro_giam"
    assert c not in by


def test_incomplete_previous_does_not_rank_balance_changes(cfg):
    a, b, c = wallet(1), wallet(2), wallet(3)
    prev = make_snap({a: 100, b: 200, c: 300}, complete=False)
    cur = make_snap({a: 500, b: 50, c: 300}, complete=True)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert res["top_accumulating"] == [] and res["top_distributing"] == []
    assert {r["status"] for r in res["unknown"]} == {"khong_ro_tang", "khong_ro_giam"}


def test_both_complete_still_ranks(cfg):
    a, b = wallet(1), wallet(2)
    prev = make_snap({a: 100, b: 200}, complete=True)
    cur = make_snap({a: 500, b: 50}, complete=True)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert res["top_accumulating"][0]["wallet"] == a
    assert res["top_distributing"][0]["wallet"] == b
    assert res["unknown"] == []


def test_incomplete_warning_in_export(cfg):
    a, b = wallet(1), wallet(2)
    prev = make_snap({a: 100, b: 100}, complete=False)
    cur = make_snap({a: 200, b: 100}, complete=True)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    res.update({"symbol": "TST", "mint": "MintAddressExample", 
                "time_current": "now", "time_previous": "prev"})
    txt = ht.render_export([res], "2026-01-01 12:00:00 (UTC+07:00)")
    assert "CẢNH BÁO" in txt and "CHƯA ĐỦ" in txt
    assert "KHÔNG xếp hạng" in txt
    assert wallet(1) in txt
    assert "độ tin cậy thấp" in txt.lower() or "ĐỘ TIN CẬY THẤP" in txt
    # không được xuất như một dòng top ranked cho ví a
    # r15: hai snapshot cùng giờ (cách 0 giây) nên tiêu đề dùng chữ tăng/giảm số dư
    gom = txt.split("[VÍ TĂNG SỐ DƯ NHIỀU NHẤT")[1].split("[VÍ GIẢM SỐ DƯ NHIỀU NHẤT")[0]
    assert wallet(1) not in gom


def test_process_token_warns_and_does_not_rank_when_truncated(cfg, capsys):
    cfg.max_pages = 1
    cfg.page_limit = 4
    cfg.min_valid_holders = 3
    supply = {"result": {"value": {"amount": "100000000", "decimals": 6}}}
    batch = accounts(4)
    s = FakeSession([FakeResp(200, supply), rpc_ok(batch),
                     FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
    assert ht.process_token(s, cfg, "TST", "m", ht.CreditCounter(),
                            datetime(2026, 1, 1, 10, 0, 0)) is None
    batch2 = accounts(4)
    batch2[0]["amount"] = 9999
    s2 = FakeSession([FakeResp(200, supply), rpc_ok(batch2),
                      FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
    r = ht.process_token(s2, cfg, "TST", "m", ht.CreditCounter(),
                         datetime(2026, 1, 1, 11, 0, 0))
    out = capsys.readouterr().out
    assert "CẢNH BÁO" in out and "CHƯA ĐỦ" in out
    assert "KHÔNG xếp hạng" in out
    assert r["top_accumulating"] == [] and r["top_distributing"] == []
    assert r["unknown_count"] >= 1
    path = ht.export_wallets_to_file([r], cfg, datetime(2026, 1, 1, 11, 0, 1))
    assert "CẢNH BÁO" in path.read_text(encoding="utf-8")


# ---------- cộng dồn nhiều token account cùng owner, kể cả qua trang ----------
def test_same_owner_accounts_summed_across_pages(cfg):
    cfg.page_limit = 3
    owner = wallet(10)
    p1 = accounts(2, start=0, amount=1) + [{"address": "taA", "owner": owner, "amount": 10}]
    p2 = [
        {"address": "taB", "owner": owner, "amount": 20},
        {"address": "taC", "owner": owner, "amount": 30},
        {"address": "taD", "owner": wallet(20), "amount": 5},
    ]
    p3 = []  # trang ngắn -> đủ
    s = FakeSession([rpc_ok(p1), rpc_ok(p2), rpc_ok(p3)])
    accs, complete, pages = ht.fetch_token_accounts(s, cfg, "mint")
    assert complete and pages == 3 and len(accs) == 6
    snap = ht.build_snapshot("m", accs, complete, 10**6, 6, {}, pages)
    assert int(snap["holders"][owner]) == 60
    assert int(snap["holders"][wallet(20)]) == 5


# ---------- Helius: không redirect, đúng host ----------
def test_helius_refuses_redirects(cfg):
    s = FakeSession([FakeResp(302, headers={"Location": "https://evil.example/?api-key=TESTKEY_NOT_REAL_123"})])
    with pytest.raises(ht.ApiError) as e:
        ht.helius_rpc(s, cfg, "getTokenSupply", ["m"])
    assert "TESTKEY_NOT_REAL_123" not in str(e.value)
    assert len(s.calls) == 1
    assert s.calls[0][2].get("allow_redirects") is False


def test_helius_rejects_wrong_host(cfg, monkeypatch):
    monkeypatch.setattr(ht, "helius_url", lambda: "https://evil.example/")
    with pytest.raises(ht.ApiError) as e:
        ht.helius_rpc(FakeSession([]), cfg, "getTokenSupply", ["m"])
    assert "không hợp lệ" in str(e.value)


# ---------- khóa chạy ----------
def test_run_lock_blocks_second_and_releases(tmp_path):
    path = tmp_path / "holder_tracker.lock"
    a, b = ht.RunLock(path), ht.RunLock(path)
    assert a.acquire() is True
    assert b.acquire() is False
    a.release()
    assert b.acquire() is True
    b.release()
    assert not path.exists()


def test_run_lock_stale_dead_pid_is_cleared(tmp_path):
    path = tmp_path / "holder_tracker.lock"
    path.write_text("99999999 1\n", encoding="utf-8")
    lock = ht.RunLock(path, stale_seconds=60)
    assert lock.acquire() is True
    lock.release()
    assert not path.exists()


def test_main_lock_prevents_overlap(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("HELIUS_API_KEY", "x")
    monkeypatch.setattr(ht, "load_dotenv", None)
    cfg_lock = tmp_path / "holder_tracker.lock"
    # chiếm khóa như một lần chạy khác
    held = ht.RunLock(cfg_lock)
    assert held.acquire()
    # ép Config dùng chung file khóa
    real_from_env = ht.Config.from_env

    def fake_from_env():
        c = real_from_env()
        c.lock_file = cfg_lock
        c.tokens_file = tmp_path / "missing.json"
        return c

    monkeypatch.setattr(ht.Config, "from_env", fake_from_env)
    assert ht.main(["--once"]) == 3
    assert "lần chạy khác" in capsys.readouterr().out
    held.release()


# ---------- Grok (xAI) ----------
GROK_KEY = "xai-FAKEKEYFORTESTS000000"


def _grok_cfg(cfg):
    cfg.ai_provider = "grok"
    cfg.xai_api_key = GROK_KEY
    cfg.xai_model = ht.DEFAULT_XAI_MODEL
    return cfg


def _sample_results():
    row = {"wallet": wallet(1), "status": "accumulating", "notes": "", "diff": 1000.0,
           "pct_supply_diff": 0.5, "pct_supply_current": 1.5}
    return [{"symbol": "DEMO", "time_previous": "t0", "time_current": "t1",
             "prev_complete": True, "cur_complete": True,
             "top_accumulating": [row], "top_distributing": []}]


def _clear_ai_env(monkeypatch):
    for k in ("AI_PROVIDER", "XAI_API_KEY", "XAI_MODEL", "USE_GEMINI", "AI_LANG"):
        monkeypatch.delenv(k, raising=False)


def test_provider_default_none_without_keys(monkeypatch):
    _clear_ai_env(monkeypatch)
    c = ht.Config.from_env()
    assert c.ai_provider == "none" and c.use_gemini is False


def test_provider_defaults_to_grok_when_xai_key_set(monkeypatch):
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("XAI_API_KEY", GROK_KEY)
    c = ht.Config.from_env()
    assert c.ai_provider == "grok" and c.xai_model == ht.DEFAULT_XAI_MODEL == "grok-4.7"


def test_provider_explicit_choice_wins(monkeypatch):
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("XAI_API_KEY", GROK_KEY)
    monkeypatch.setenv("AI_PROVIDER", "none")
    assert ht.Config.from_env().ai_provider == "none"
    monkeypatch.setenv("AI_PROVIDER", "Gemini")
    c = ht.Config.from_env()
    assert c.ai_provider == "gemini" and c.use_gemini is True
    monkeypatch.setenv("AI_PROVIDER", "bogus")
    assert ht.Config.from_env().ai_provider == "none"


def test_provider_legacy_use_gemini_flag(monkeypatch):
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("USE_GEMINI", "1")
    assert ht.Config.from_env().ai_provider == "gemini"


def test_xai_model_env_override(monkeypatch):
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("XAI_MODEL", "grok-custom")
    assert ht.Config.from_env().xai_model == "grok-custom"


def test_grok_success_request_shape(cfg):
    _grok_cfg(cfg)
    ok = FakeResp(200, {"choices": [{"message": {"content": " Tóm tắt thử "}}]})
    s = FakeSession([ok])
    assert ht.generate_report_with_grok(_sample_results(), cfg, s) == "Tóm tắt thử"
    method, url, kw = s.calls[0]
    assert method == "POST" and url == "https://api.x.ai/v1/chat/completions"
    assert kw["allow_redirects"] is False
    assert kw["timeout"] > 0
    assert kw["headers"]["Authorization"] == f"Bearer {GROK_KEY}"
    assert kw["json"]["model"] == "grok-4.7"
    assert GROK_KEY not in json.dumps(kw["json"])  # khóa không nằm trong nội dung gửi đi
    assert wallet(1) in kw["json"]["messages"][1]["content"]  # chỉ địa chỉ công khai
    assert "KHÔNG phải tín hiệu mua" in kw["json"]["messages"][1]["content"]


def test_grok_payload_only_public_aggregates():
    blob = json.dumps(ht.compact_for_ai(_sample_results()))
    assert set(json.loads(blob)[0]) == {"symbol", "truoc", "nay", "du_lieu_lan_truoc_day_du",
                                         "du_lieu_lan_nay_day_du", "top_gom", "top_xa",
                                         "khoang_cach_giay", "tong_ket", "nghi_pool_cex_khong_xep_hang",
                                         "nhan_dinh_nhieu_lan_quet", "ket_luan_nhom_vi"}


def test_grok_missing_key_is_graceful(cfg, capsys):
    cfg.ai_provider = "grok"
    cfg.xai_api_key = ""
    s = FakeSession([])
    assert ht.generate_report_with_grok([], cfg, s) is None
    assert "XAI_API_KEY" in capsys.readouterr().out and s.calls == []


def test_grok_retries_on_429_then_succeeds(cfg):
    _grok_cfg(cfg)
    ok = FakeResp(200, {"choices": [{"message": {"content": "ok"}}]})
    s = FakeSession([FakeResp(429, headers={"Retry-After": "1"}), FakeResp(503), ok])
    assert ht.generate_report_with_grok([], cfg, s) == "ok"
    assert len(s.calls) == 3


def test_grok_auth_error_no_retry_and_no_key_in_output(cfg, capsys):
    _grok_cfg(cfg)
    s = FakeSession([FakeResp(401)])
    assert ht.generate_report_with_grok([], cfg, s) is None
    out = capsys.readouterr().out
    assert "Grok" in out and GROK_KEY not in out and len(s.calls) == 1


def test_grok_network_error_redacts_key(cfg, capsys):
    _grok_cfg(cfg)
    err = requests.ConnectionError(f"boom Authorization: Bearer {GROK_KEY} xai-ABCDEFGH12345")
    s = FakeSession([err] * 4)
    assert ht.generate_report_with_grok([], cfg, s) is None
    out = capsys.readouterr().out
    assert GROK_KEY not in out and "xai-ABCDEFGH12345" not in out


def test_grok_redirect_refused(cfg, capsys):
    _grok_cfg(cfg)
    s = FakeSession([FakeResp(302, headers={"Location": "https://evil.example/"})])
    assert ht.generate_report_with_grok([], cfg, s) is None
    assert len(s.calls) == 1 and s.calls[0][2]["allow_redirects"] is False


@pytest.mark.parametrize("payload", [{}, {"choices": []}, {"choices": [{"message": {}}]}, "oops", None])
def test_grok_bad_response_shapes_turn_ai_off(cfg, payload):
    _grok_cfg(cfg)
    s = FakeSession([FakeResp(200, payload)])
    assert ht.generate_report_with_grok([], cfg, s) is None


def test_grok_rejects_wrong_host(monkeypatch, cfg, capsys):
    _grok_cfg(cfg)
    monkeypatch.setattr(ht, "XAI_CHAT_URL", "https://api.x.ai.evil.example/v1/chat/completions")
    s = FakeSession([])
    assert ht.generate_report_with_grok([], cfg, s) is None
    assert s.calls == []
    monkeypatch.setattr(ht, "XAI_CHAT_URL", "http://api.x.ai/v1/chat/completions")
    assert ht.generate_report_with_grok([], cfg, s) is None and s.calls == []


def test_generate_ai_report_dispatch(cfg, monkeypatch):
    cfg.ai_provider = "none"
    assert ht.generate_ai_report([], cfg) == (None, None)
    monkeypatch.setattr(ht, "generate_report_with_gemini", lambda r, c: "g")
    cfg.ai_provider = "gemini"
    assert ht.generate_ai_report([], cfg) == ("GEMINI", "g")
    monkeypatch.setattr(ht, "generate_report_with_grok", lambda r, c, s=None: "x")
    cfg.ai_provider = "grok"
    assert ht.generate_ai_report([], cfg) == ("GROK", "x")


def test_run_once_grok_end_to_end_mocked(cfg, monkeypatch, capsys):
    _grok_cfg(cfg)
    monkeypatch.setattr(ht, "load_tokens", lambda p: {"DEMO": "m"})
    monkeypatch.setattr(ht, "process_token", lambda *a, **k: _sample_results()[0])
    monkeypatch.setattr(ht, "export_wallets_to_file", lambda *a, **k: None)
    s = FakeSession([FakeResp(200, {"choices": [{"message": {"content": "BÁO CÁO MẪU"}}]})])
    res = ht.run_once(cfg, session=s)
    assert res and len(s.calls) == 1
    assert "BÁO CÁO MẪU" in capsys.readouterr().out


def test_run_once_no_ai_when_none(cfg, monkeypatch):
    cfg.ai_provider = "none"
    monkeypatch.setattr(ht, "load_tokens", lambda p: {"DEMO": "m"})
    monkeypatch.setattr(ht, "process_token", lambda *a, **k: _sample_results()[0])
    monkeypatch.setattr(ht, "export_wallets_to_file", lambda *a, **k: None)
    s = FakeSession([])
    ht.run_once(cfg, session=s)
    assert s.calls == []


# ---------- v1.1: tổng kết, khoảng cách thời gian, tách pool, gần như bán sạch ----------
def snap_at(holders, iso, **kw):
    s = make_snap(holders, **kw)
    s["timestamp_utc"] = iso
    return s


def _result(cur, prev, cfg, excl=None, **extra):
    res = ht.compare_snapshots(cur, prev, excl or {}, cfg=cfg)
    res.update({"symbol": "TST", "mint": "MintAddressExample",
                "time_previous": "2026-01-01_09-00-00+0700", "time_current": "2026-01-01_15-30-00+0700"})
    res.update(extra)
    return res


def test_pretty_stamp_and_format_gap():
    assert ht.pretty_stamp("2026-01-01_09-00-00+0700") == "2026-01-01 09:00:00 (UTC+07:00)"
    assert ht.pretty_stamp("2026-01-01_09-00-00-0530") == "2026-01-01 09:00:00 (UTC-05:30)"
    assert ht.pretty_stamp("2026-01-01_09-00-00") == "2026-01-01 09:00:00"
    assert ht.pretty_stamp("now") == "now"
    assert ht.format_gap(None) == ""
    assert ht.format_gap(30) == "dưới 1 phút"
    assert ht.format_gap(25 * 60) == "25 phút"
    assert ht.format_gap(3 * 3600 + 5 * 60) == "3 giờ 5 phút"
    assert ht.format_gap(50 * 3600) == "2 ngày 2 giờ"


def test_gap_seconds_and_missing_timestamp(cfg):
    a = wallet(1)
    prev = snap_at({a: 100}, "2026-01-01T02:00:00+00:00")
    cur = snap_at({a: 200}, "2026-01-01T08:30:00+00:00")
    assert ht.compare_snapshots(cur, prev, {}, cfg=cfg)["gap_seconds"] == 6.5 * 3600
    del prev["timestamp_utc"]
    assert ht.compare_snapshots(cur, prev, {}, cfg=cfg)["gap_seconds"] is None


def test_export_shows_gap_readable_times_and_short_gap_warning(cfg):
    a, b = wallet(1), wallet(2)
    prev = snap_at({a: 100, b: 100}, "2026-01-01T02:00:00+00:00")
    long_cur = snap_at({a: 300, b: 100}, "2026-01-01T08:30:00+00:00")
    txt = ht.render_export([_result(long_cur, prev, cfg)], "stamp")
    assert "Khoảng cách giữa hai lần quét: 6 giờ 30 phút" in txt
    assert "2026-01-01 09:00:00 (UTC+07:00)" in txt and "09-00-00+0700" not in txt
    assert "rất ngắn" not in txt
    short_cur = snap_at({a: 300, b: 100}, "2026-01-01T02:00:20+00:00")
    assert "Hai lần quét chỉ cách" in ht.render_export([_result(short_cur, prev, cfg)], "stamp")


def test_summary_totals_cover_all_changes_not_just_top_n(cfg):
    cfg.top_n = 1
    w = [wallet(i) for i in range(1, 7)]
    prev = make_snap({w[0]: 100, w[1]: 100, w[2]: 400, w[3]: 400}, supply=10_000)
    cur = make_snap({w[0]: 200, w[1]: 150, w[2]: 100, w[4]: 250, w[5]: 50}, supply=10_000)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    sm = res["summary"]
    assert len(res["top_accumulating"]) == 1 and len(res["top_distributing"]) == 1
    assert sm["up_count"] == 4 and sm["new_count"] == 2
    assert sm["down_count"] == 2 and sm["exit_count"] == 1
    raw_up, raw_down = 100 + 50 + 250 + 50, -(300 + 400)
    assert sm["up_pct"] == pytest.approx(ht.pct_of_supply(raw_up, 10_000))
    assert sm["down_pct"] == pytest.approx(ht.pct_of_supply(raw_down, 10_000))
    assert sm["net_pct"] == pytest.approx(sm["up_pct"] + sm["down_pct"])


def test_summary_none_when_data_incomplete(cfg):
    a = wallet(1)
    res = ht.compare_snapshots(make_snap({a: 200}), make_snap({a: 100}, complete=False), {}, cfg=cfg)
    assert res["summary"] is None
    assert "TỔNG KẾT" not in ht.render_export([_result(make_snap({a: 200}), make_snap({a: 100}, complete=False), cfg)], "s")


def test_excluded_wallet_net_is_reported_in_summary(cfg):
    pool, a, b = wallet(10), wallet(11), wallet(12)
    prev = make_snap({pool: 1000, a: 500, b: 500}, supply=100_000)
    cur = make_snap({pool: 1300, a: 300, b: 400}, supply=100_000)
    res = ht.compare_snapshots(cur, prev, {pool: "pool test"}, cfg=cfg)
    assert res["summary"]["excluded_net_pct"] == pytest.approx(0.3)
    assert res["summary"]["excluded_changed"] == 1
    assert res["summary"]["net_pct"] == pytest.approx(-0.3)
    assert pool not in {r["wallet"] for r in res["top_accumulating"] + res["top_distributing"]}
    txt = ht.render_export([_result(cur, prev, cfg, excl={pool: "pool test"})], "s")
    assert "Ví pool/hạ tầng đã loại (1 ví đổi số dư): +0.3000% supply" in txt


def test_supply_change_is_reported(cfg):
    a = wallet(1)
    prev = make_snap({a: 5_000_000}, supply=10_000_000)
    cur = make_snap({a: 4_000_000}, supply=9_000_000)
    sm = ht.compare_snapshots(cur, prev, {}, cfg=cfg)["summary"]
    assert sm["supply_change_ui"] == pytest.approx(-1.0)
    txt = ht.render_export([_result(cur, prev, cfg)], "s")
    assert "Tổng cung đổi -1.00 TST" in txt


def test_suspect_pool_separated_from_rankings_and_rendered_in_own_section(cfg):
    pool, a, b = wallet(20), wallet(21), wallet(22)
    prev = make_snap({pool: 600_000, a: 100, b: 100}, supply=1_000_000)
    cur = make_snap({pool: 700_000, a: 200, b: 100}, supply=1_000_000)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)  # pool giữ 60% -> nghi pool/CEX
    assert [r["wallet"] for r in res["top_accumulating"]] == [a]
    assert [r["wallet"] for r in res["suspects"]] == [pool] and res["suspect_count"] == 1
    txt = ht.render_export([_result(cur, prev, cfg)], "s")
    # r15: hai snapshot cùng giờ (cách 0 giây) nên tiêu đề dùng chữ tăng/giảm số dư
    gom = txt.split("[VÍ TĂNG SỐ DƯ NHIỀU NHẤT")[1].split("[VÍ GIẢM SỐ DƯ NHIỀU NHẤT")[0]
    assert pool not in gom and a in gom
    assert "NGHI POOL/CEX/PDA" in txt and pool in txt.split("NGHI POOL/CEX/PDA")[1]


def test_exclude_suspects_option_still_drops_them_completely(cfg):
    cfg.exclude_suspects = True
    pool, a = wallet(30), wallet(31)
    prev = make_snap({pool: 600_000, a: 100}, supply=1_000_000)
    cur = make_snap({pool: 700_000, a: 200}, supply=1_000_000)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    assert res["suspects"] == [] and res["suspect_count"] == 0
    assert pool not in ht.render_export([_result(cur, prev, cfg)], "s")


def test_near_exit_dust_is_tagged_and_counted(cfg):
    dust, half, gone = wallet(40), wallet(41), wallet(42)
    prev = make_snap({dust: 100_000, half: 100_000, gone: 100_000}, supply=10_000_000)
    cur = make_snap({dust: 1, half: 50_000}, supply=10_000_000)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    by = {r["wallet"]: r for r in res["top_distributing"]}
    assert by[dust]["near_exit"] and not by[half]["near_exit"] and not by[gone]["near_exit"]
    assert res["summary"]["exit_count"] == 2
    txt = ht.render_export([_result(cur, prev, cfg)], "s")
    assert "GẦN NHƯ BÁN SẠCH" in txt and txt.count("ĐÃ BÁN SẠCH") == 1


def test_ties_are_ordered_by_wallet_for_stable_output(cfg):
    ws = [wallet(i) for i in range(50, 56)]
    prev = make_snap({w: 100 for w in ws}, supply=1_000_000)
    cur = make_snap({w: 200 for w in ws}, supply=1_000_000)
    res = ht.compare_snapshots(cur, prev, {}, cfg=cfg)
    got = [r["wallet"] for r in res["top_accumulating"]]
    assert got == sorted(ws)


def test_console_summary_is_short_and_has_no_secrets(cfg):
    a, b = wallet(1), wallet(2)
    prev = snap_at({a: 100, b: 300}, "2026-01-01T02:00:00+00:00", supply=10_000)
    cur = snap_at({a: 250, b: 150}, "2026-01-01T08:00:00+00:00", supply=10_000)
    out = ht.build_console_summary([_result(cur, prev, cfg)])
    assert "cách 6 giờ 0 phút" in out and "Gom:" in out and "Xả:" in out
    assert a[:6] in out and a not in out  # chỉ in địa chỉ rút gọn
    assert len(out.splitlines()) <= 14


def test_run_once_prints_console_summary(cfg, capsys):
    cfg.max_pages = 1
    cfg.page_limit = 5
    cfg.min_valid_holders = 3
    cfg.tokens_file.write_text(json.dumps({"TST": wallet(900)}), encoding="utf-8")
    supply = {"result": {"value": {"amount": "100000000", "decimals": 6}}}
    def responses(batch):
        return [FakeResp(200, supply), rpc_ok(batch), FakeResp(200, {"pairs": []}),
                FakeResp(200, {"knownAccounts": {}})]
    b1, b2 = accounts(3, amount=1000), accounts(3, amount=1000)
    b1.append({"address": "taX", "owner": wallet(77), "amount": 500})
    b2.append({"address": "taX", "owner": wallet(77), "amount": 900})
    s = FakeSession(responses(b1) + responses(b2))
    ht.run_once(cfg, s, datetime(2026, 1, 1, 9, 0, 0))
    capsys.readouterr()
    ht.run_once(cfg, s, datetime(2026, 1, 1, 15, 0, 0))
    out = capsys.readouterr().out
    assert "📊 TST" in out and "Gom:" in out and "TESTKEY" not in out


def test_version_flag_and_header(capsys):
    with pytest.raises(SystemExit):
        ht.parse_args(["--version"])
    assert ht.VERSION in capsys.readouterr().out
    assert f"v{ht.VERSION}" in ht.render_export([], "s")


def test_only_suspect_pool_change_is_still_reported(cfg, capsys):
    """Chỉ ví nghi pool đổi số dư vẫn phải ra báo cáo (NGHI POOL + TỔNG KẾT), không bị coi là 'không có biến động'."""
    cfg.min_valid_holders = 3
    supply = {"result": {"value": {"amount": "1000000", "decimals": 6}}}

    def run(amounts, t):
        batch = [{"address": f"t{i}", "owner": wallet(i), "amount": amounts[i]} for i in range(3)]
        sess = FakeSession([FakeResp(200, supply), rpc_ok(batch),
                            FakeResp(200, {"pairs": []}), FakeResp(200, {"knownAccounts": {}})])
        return ht.process_token(sess, cfg, "TST", "m", ht.CreditCounter(), t)

    assert run([600_000, 100, 100], datetime(2026, 1, 1, 10, 0, 0)) is None  # mốc đầu
    r = run([700_000, 100, 100], datetime(2026, 1, 1, 16, 0, 0))
    out = capsys.readouterr().out
    assert r is not None
    assert "Không có biến động" not in out
    assert r["changed_count"] == 1 and r["suspect_count"] == 1
    assert r["top_accumulating"] == [] and r["top_distributing"] == []
    assert r["suspects"][0]["wallet"] == wallet(0)
    assert r["summary"] is not None
    txt = ht.render_export([r], "s")
    assert "NGHI POOL/CEX/PDA" in txt and "TỔNG KẾT" in txt


def test_ai_prompt_explains_suspect_group_is_not_ranking():
    prompt = ht.build_ai_prompt(_sample_results())
    assert "đã lọc pool/CEX" not in prompt
    assert "nghi_pool_cex_khong_xep_hang" in prompt
    assert "tong_ket" in prompt and "khoang_cach_giay" in prompt
    assert "KHÔNG phải gom" in prompt


# ---------- ngôn ngữ tóm tắt AI (vi mặc định, en tuỳ chọn) ----------
def test_ai_lang_default_is_vi(monkeypatch):
    _clear_ai_env(monkeypatch)
    assert ht.Config().ai_lang == "vi" == ht.DEFAULT_AI_LANG
    assert ht.Config.from_env().ai_lang == "vi"


@pytest.mark.parametrize("raw,expected", [("en", "en"), (" EN ", "en"), ("vi", "vi"), ("", "vi")])
def test_ai_lang_env(monkeypatch, raw, expected):
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("AI_LANG", raw)
    assert ht.Config.from_env().ai_lang == expected


def test_ai_lang_invalid_env_falls_back_to_vi(monkeypatch, capsys):
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("AI_LANG", "fr")
    assert ht.Config.from_env().ai_lang == "vi"
    assert "AI_LANG" in capsys.readouterr().out


def test_prompt_language_switch_keeps_safety_rules():
    vi = ht.build_ai_prompt(_sample_results())
    assert vi == ht.build_ai_prompt(_sample_results(), "vi")
    assert "bằng tiếng Việt" in vi and "KHÔNG phải tín hiệu mua" in vi
    en = ht.build_ai_prompt(_sample_results(), "en")
    assert "in English" in en and "tiếng Việt" not in en
    assert "NOT a buy or sell signal" in en and "NOT predict prices" in en
    assert "no investment advice" in en.lower()
    for key in ("top_gom", "top_xa", "nghi_pool_cex_khong_xep_hang", "tong_ket", "khoang_cach_giay"):
        assert key in en and key in vi
    assert wallet(1) in en  # cùng dữ liệu công khai, chỉ khác ngôn ngữ chỉ dẫn


def test_grok_request_uses_english_when_configured(cfg):
    _grok_cfg(cfg)
    cfg.ai_lang = "en"
    s = FakeSession([FakeResp(200, {"choices": [{"message": {"content": "ok"}}]})])
    assert ht.generate_report_with_grok(_sample_results(), cfg, s) == "ok"
    msgs = s.calls[0][2]["json"]["messages"]
    assert "price predictions" in msgs[0]["content"]
    assert "in English" in msgs[1]["content"] and "tiếng Việt" not in msgs[1]["content"]


def test_grok_request_defaults_to_vietnamese(cfg):
    _grok_cfg(cfg)
    s = FakeSession([FakeResp(200, {"choices": [{"message": {"content": "ok"}}]})])
    ht.generate_report_with_grok(_sample_results(), cfg, s)
    assert "bằng tiếng Việt" in s.calls[0][2]["json"]["messages"][1]["content"]


def test_cli_ai_lang_flag_parsed_and_overrides_env(monkeypatch):
    assert ht.parse_args([]).ai_lang is None
    assert ht.parse_args(["--ai-lang", "en"]).ai_lang == "en"
    with pytest.raises(SystemExit):
        ht.parse_args(["--ai-lang", "fr"])

    class _Lock:
        def __init__(self, *a): pass
        def acquire(self): return True
        def release(self): pass

    seen = {}
    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("AI_LANG", "vi")
    monkeypatch.setenv("HELIUS_API_KEY", "TESTKEY_NOT_REAL_123")
    monkeypatch.setattr(ht, "load_dotenv", None)
    monkeypatch.setattr(ht, "RunLock", _Lock)
    monkeypatch.setattr(ht, "run_once", lambda c, *a, **k: seen.setdefault("lang", c.ai_lang))
    assert ht.main(["--once", "--ai-lang", "en"]) == 0
    assert seen["lang"] == "en"
    seen.clear()
    assert ht.main(["--once"]) == 0
    assert seen["lang"] == "vi"
