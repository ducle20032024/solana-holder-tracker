"""Test v1.4.2: an toàn hợp đồng (RugCheck), vùng 0,3%-1%, top 20/50, insider, tài khoản do chương trình sở hữu.
Không dùng mạng, không dùng dữ liệu thật: mọi phản hồi HTTP là hàng giả, mọi địa chỉ là địa chỉ giả."""
import json
from datetime import datetime

import holder_groups as hg
import holder_insights as hi
import holder_tracker as ht
from test_holder_tracker import FakeResp, FakeSession, rpc_ok, wallet


import pytest


@pytest.fixture
def cfg(tmp_path):
    c = ht.Config()
    c.data_dir = tmp_path / "holder_data"
    c.export_dir = tmp_path / "wallet_exports"
    c.labels_dir = tmp_path / "labels"
    return c


def market(kind, quote, base, locked):
    return {"marketType": kind, "lp": {"quoteUSD": quote, "baseUSD": base, "lpLockedPct": locked}}


def report(**kw):
    r = {"mintAuthority": None, "freezeAuthority": None, "markets": [], "risks": [], "score_normalised": 1}
    r.update(kw)
    return r


# ---------------- 1. An toàn hợp đồng ----------------
def test_lp_largest_market_reliable_is_used():
    # giống Warren đã lưu: pool lớn nhất raydium_cpmm khóa 99,84%
    lp = hi.lp_check(report(markets=[market("raydium_cpmm", 33000, 33700, 99.84), market("meteoraDlmm", 4000, 4200, 0),
                                     market("raydium_cpmm", 3400, 3380, 0.13)]))
    assert lp["status"] == "ok" and lp["how"] == "largest" and lp["market_type"] == "raydium_cpmm"
    assert round(lp["locked_pct"], 1) == 99.8


def test_lp_fallback_to_reliable_pool_when_largest_is_dlmm():
    # giống PAID / FAMILY / www đã lưu: pool lớn nhất là Meteora DLMM (RugCheck ghi 0%), pool pump_fun_amm đứng sau
    for share_quote in (1240, 880):
        lp = hi.lp_check(report(markets=[market("meteoraDlmm", 2350, 2357, 0),
                                         market("pump_fun_amm", share_quote, share_quote, 100),
                                         market("meteoraDlmm", 600, 605, 0)]))
        assert lp["status"] == "ok" and lp["how"] == "fallback" and lp["market_type"] == "pump_fun_amm"
        assert lp["locked_pct"] == 100 and lp["largest_type"] == "meteoraDlmm"
    s = hi.contract_safety(report(markets=[market("meteoraDlmm", 2350, 2357, 0),
                                           market("pump_fun_amm", 1240, 1242, 99.87)]))
    assert s["yellow"] == [] and s["red"] == []
    assert any("pump_fun_amm" in ln and "99.9%" in ln for ln in s["lines"])


def test_lp_fallback_needs_10_percent_share():
    # giống DCRYPT / SPEC: pool đáng tin chỉ chiếm ~1% -> chưa xác định, không Vàng
    s = hi.contract_safety(report(markets=[market("meteora_damm_v2", 5000, 5000, 0),
                                           market("raydium_cpmm", 50, 55, 0)]))
    assert s["lp"]["status"] == "unknown"
    assert s["yellow"] == [] and s["red"] == []
    assert any("chưa xác định được LP khóa" in ln for ln in s["lines"])
    # đúng 10% thì được dùng
    lp = hi.lp_check(report(markets=[market("orca", 450, 450, 0), market("raydium_clmm", 50, 50, 90)]))
    assert lp["status"] == "ok" and lp["how"] == "fallback"


def test_lp_below_50_is_yellow_never_red_and_no_80_threshold():
    s = hi.contract_safety(report(markets=[market("raydium_cpmm", 100, 100, 30)]))
    assert s["red"] == [] and len(s["yellow"]) == 1 and "30.0%" in s["yellow"][0]
    s2 = hi.contract_safety(report(markets=[market("raydium_clmm", 100, 100, 63)]))
    assert s2["yellow"] == []  # 63% nằm giữa 50 và 80: không Vàng (không dùng ngưỡng 80%)


def test_lp_no_markets():
    assert hi.lp_check(report(markets=[]))["status"] == "no_markets"
    assert hi.lp_check(report(markets=None))["status"] == "no_markets"


def test_mint_or_freeze_active_is_red():
    s = hi.contract_safety(report(mintAuthority=wallet(5)))
    assert s["red"] and "mint" in s["red"][0]
    s = hi.contract_safety(report(freezeAuthority=wallet(6)))
    assert s["red"] and "freeze" in s["red"][0]
    s = hi.contract_safety(report())
    assert s["red"] == [] and s["mintAuthority"] == "none"


def test_missing_authority_field_is_unknown_not_guessed():
    r = report()
    del r["mintAuthority"]
    s = hi.contract_safety(r)
    assert s["mintAuthority"] == "missing" and s["red"] == []
    assert any("Quyền mint thêm token: chưa kiểm tra được" in ln for ln in s["lines"])
    # trường chỉ có trong khối "token" thì đọc ở đó
    r2 = report()
    del r2["freezeAuthority"]
    r2["token"] = {"freezeAuthority": wallet(7)}
    s2 = hi.contract_safety(r2)
    assert s2["freezeAuthority"] == "active" and s2["red"]


def test_rugcheck_failed_says_unchecked_and_no_flags():
    s = hi.contract_safety(None, ok=False)
    assert s["red"] == [] and s["yellow"] == []
    assert any("chưa kiểm tra được (RugCheck lỗi)" in ln for ln in s["lines"])


def test_transfer_fee_yellow_and_permanent_delegate_red():
    ext = {"transferFeeConfig": {"newerTransferFee": {"transferFeeBasisPoints": 100}}, "permanentDelegate": None}
    s = hi.contract_safety(report(token_extensions=ext, risks=[]))
    assert s["red"] == [] and s["yellow"] == ["token thu phí chuyển 1%"]
    assert any("Phí chuyển Token-2022: 1%" in ln for ln in s["lines"])
    ext3 = {"transferFeeConfig": {"newerTransferFee": {"transferFeeBasisPoints": 300}}}
    assert hi.contract_safety(report(token_extensions=ext3))["yellow"] == ["token thu phí chuyển 3%"]
    zero = {"transferFeeConfig": {"newerTransferFee": {"transferFeeBasisPoints": 0}}}
    assert hi.contract_safety(report(token_extensions=zero))["yellow"] == []
    s = hi.contract_safety(report(token_extensions={"permanentDelegate": wallet(8)}))
    assert s["red"] and "permanentDelegate" in s["red"][0]


def test_other_extensions_and_score_are_displayed():
    ext = {"transferHook": {"programId": wallet(9), "authority": None},
           "pausableConfig": {"paused": False, "authority": wallet(10)},
           "defaultAccountState": {"accountState": "frozen"}}
    s = hi.contract_safety(report(token_extensions=ext, score_normalised=42,
                                  risks=[{"name": "Copycat token"}]))
    txt = "\n".join(s["lines"])
    assert "transferHook" in txt and "pausableConfig" in txt and "defaultAccountState" in txt and "bị đóng băng" in txt  # accountState "frozen" -> nghĩa tiếng Việt
    assert "42" in txt and "Copycat token" in txt
    assert s["red"] == [] and s["yellow"] == []


def test_rugcheck_report_fetched_once_and_reused(cfg):
    s = FakeSession([FakeResp(200, {"knownAccounts": {}, "mintAuthority": None})])
    out = {}
    ht.fetch_rugcheck_known(s, "m", out)
    assert len(s.calls) == 1 and out["ok"] is True and out["report"]["mintAuthority"] is None


# ---------------- 2 + 3. Vùng 0,3%-1% và top ----------------
SUPPLY = 1_000_000_000


def real_list(pcts):
    return [(wallet(100 + i), int(p / 100 * SUPPLY)) for i, p in enumerate(pcts)]


def test_band_counts_and_clusters_within_1_percent():
    # 5 ví ~0,5% gần bằng nhau (lệch < 1%), 3 ví ~0,8% cách xa nhau hơn 1%
    pcts = [5.0, 2.0, 0.80, 0.78, 0.76, 0.500, 0.499, 0.498, 0.497, 0.496, 0.1, 0.05]
    d = hi.holder_distribution(real_list(pcts), SUPPLY)
    assert d["band_count"] == 8
    assert abs(d["band_pct"] - (0.80 + 0.78 + 0.76 + 0.500 + 0.499 + 0.498 + 0.497 + 0.496)) < 1e-6
    assert len(d["clusters"]) == 1 and d["clusters"][0][0] == 5
    assert abs(d["cluster_pct"] - (0.500 + 0.499 + 0.498 + 0.497 + 0.496)) < 1e-6


def test_band_cluster_boundary_exactly_1_percent_and_new_cluster_rule():
    # sắp giảm dần; cụm mới khi số dư < lớn nhất cụm * 0,99
    vals = [1000, 990, 980, 970]  # 980 < 1000*0.99=990 -> cụm mới; 990 == 990 nên vẫn cùng cụm đầu
    cl = hi.band_clusters(vals)
    assert cl == []  # mỗi cụm chỉ 2 ví
    assert hi.band_clusters([1000, 995, 991]) == [[1000, 995, 991]]
    assert hi.band_clusters([1000, 995, 989]) == []


def test_band_cluster_total_8_percent_makes_yellow_but_big_band_alone_does_not():
    # 20 ví ~0,5% rải đều, không cụm -> vùng lớn nhưng không Vàng
    spread = [0.95 - i * 0.03 for i in range(20)]
    d = hi.holder_distribution(real_list(spread), SUPPLY)
    assert d["band_pct"] > 8 and d["cluster_pct"] == 0
    # 17 ví gần bằng nhau ~0,5% -> cụm ~8,5% -> Vàng
    d2 = hi.holder_distribution(real_list([0.5 - i * 0.0001 for i in range(17)]), SUPPLY)
    assert d2["cluster_pct"] >= 8.0


def test_top20_top50_use_existing_real_wallet_exclusions():
    """Loại trừ áp dụng (như v1.4.0/v1.4.1): pool/hạ tầng (DexScreener, RugCheck knownAccounts, exclude_wallets.txt,
    excluded_owners của snapshot), địa chỉ PDA, ví sàn/dịch vụ trong file nhãn, ví GMGN đánh dấu pool;
    v1.4.2 thêm: tài khoản do chương trình sở hữu."""
    holders = {wallet(i): (60 - i) * 1000 for i in range(60)}
    pool = wallet(0)
    snap = {"holders": holders, "supply_raw": str(sum(holders.values())), "excluded_owners": []}
    real, removed = hg.real_holder_view(snap, {pool}, {}, {})
    d = hi.holder_distribution(real, int(snap["supply_raw"]))
    vals = sorted(v for w, v in holders.items() if w != pool)
    sup = sum(holders.values())
    assert abs(d["top20"] - sum(sorted(vals, reverse=True)[:20]) / sup * 100) < 1e-9
    assert abs(d["top50"] - sum(sorted(vals, reverse=True)[:50]) / sup * 100) < 1e-9
    assert d["top10"] <= d["top20"] <= d["top50"]
    assert removed


# ---------------- 4. Insider ----------------
def graph_two_networks(a, b, c):
    return [{"net_id": "n1", "nodes": [{"id": a, "holdings": 999}, {"id": b, "holdings": 999}]},
            {"net_id": "n2", "nodes": [{"id": b, "holdings": 999}, {"id": c, "holdings": 999}]}]


def test_insider_sums_current_snapshot_balances_deduplicated():
    a, b, c = wallet(21), wallet(22), wallet(23)
    snap = {"holders": {a: 10_000, b: 20_000}, "supply_raw": "1000000"}  # c đã bán hết
    rep = {"insiderNetworks": [{"id": "x", "currentHolding": 500_000}, {"id": "y", "currentHolding": 400_000}]}
    s = hi.insider_summary(rep, graph_two_networks(a, b, c), snap)
    assert s["networks"] == 2 and s["members"] == 3 and s["holding"] == 2
    assert abs(s["pct"] - 3.0) < 1e-9  # 30.000 / 1.000.000, ví b chỉ tính một lần; bỏ qua currentHolding/holdings cũ


def test_insider_graph_unavailable_shows_only_network_count():
    rep = {"insiderNetworks": [{"id": "x", "currentHolding": 500_000}]}
    s = hi.insider_summary(rep, None, {"holders": {}, "supply_raw": "1"})
    assert s["graph_ok"] is False and s["networks"] == 1
    lines = hi.insight_lines({"insiders": s, "safety": {}})
    txt = "\n".join(lines)
    assert "1 mạng" in txt and "có thể đã cũ" in txt and "500" not in txt


def test_fetch_insider_graph_errors_return_none(monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    assert hi.fetch_insider_graph(FakeSession([FakeResp(404)]), "m") is None
    assert hi.fetch_insider_graph(FakeSession([FakeResp(200, {"oops": 1})]), "m") is None
    g = [{"net_id": "n", "nodes": []}]
    s = FakeSession([FakeResp(200, g)])
    s.graph_from_queue = True
    assert hi.fetch_insider_graph(s, "m") == g
    assert "/insiders/graph" in s.calls[0][1]


# ---------------- 5. Tài khoản do chương trình sở hữu ----------------
def multi_resp(owners):
    return rpc_ok_value([None if o is None else {"owner": o, "lamports": 1} for o in owners])


def rpc_ok_value(value):
    return FakeResp(200, {"result": {"value": value}})


def snap_n(n):
    holders = {wallet(200 + i): (n - i) * 1000 for i in range(n)}
    return {"holders": holders, "supply_raw": str(sum(holders.values()) * 2), "excluded_owners": []}


def test_program_owner_check_on_labels_program_owned_and_null_is_not_vault(cfg):
    snap = snap_n(5)
    order = [w for w, _ in sorted(snap["holders"].items(), key=lambda kv: -kv[1])]
    prog = "Prog111111111111111111111111111111111111111"
    s = FakeSession([])
    s.multi_response = multi_resp([prog, hi.SYSTEM_PROGRAM, None, hi.SYSTEM_PROGRAM, hi.SYSTEM_PROGRAM])
    c = ht.CreditCounter()
    r = hi.check_program_owners(s, cfg, snap, c)
    assert r["status"] == "ok" and r["program_owned"] == {order[0]: prog}
    assert r["calls"] == 1 and c.credits == 1 and c.other_rpc_calls == 1
    body = s.calls[0][2]["json"]
    assert body["method"] == "getMultipleAccounts" and body["params"][0] == order


def test_program_owner_check_batches_100(cfg):
    snap = snap_n(250)
    s = FakeSession([])
    s.multi_response = None
    calls = []

    def resp_for(method, url, **kw):
        chunk = kw["json"]["params"][0]
        calls.append(len(chunk))
        return rpc_ok_value([{"owner": hi.SYSTEM_PROGRAM}] * len(chunk))
    s.request = resp_for
    c = ht.CreditCounter()
    r = hi.check_program_owners(s, cfg, snap, c)
    assert calls == [100, 100] and r["checked"] == 200 and c.credits == 2  # mặc định 200 chủ sở hữu -> 2 credit


def test_program_owner_check_off(cfg):
    cfg.check_program_owners = False
    s = FakeSession([])
    c = ht.CreditCounter()
    r = hi.check_program_owners(s, cfg, snap_n(3), c)
    assert r["status"] == "off" and s.calls == [] and c.credits == 0


def test_program_owner_check_failure_continues(cfg, monkeypatch):
    monkeypatch.setattr(ht.time, "sleep", lambda s: None)
    s = FakeSession([])
    s.multi_response = FakeResp(400)
    r = hi.check_program_owners(s, cfg, snap_n(3), ht.CreditCounter())
    assert r["status"] == "failed" and r["program_owned"] == {}
    s2 = FakeSession([])
    s2.multi_response = rpc_ok_value([{"owner": hi.SYSTEM_PROGRAM}])  # thiếu phần tử
    assert hi.check_program_owners(s2, cfg, snap_n(3))["status"] == "failed"


def test_program_owned_removed_from_real_wallets():
    snap = snap_n(4)
    top = max(snap["holders"], key=lambda w: snap["holders"][w])
    real, removed = hg.real_holder_view(snap, set(), {}, {}, {top: "Prog"})
    assert top not in {w for w, _ in real} and removed.get("do chương trình sở hữu") == 1
    real2, _ = hg.real_holder_view(snap, set(), {}, {})
    assert top in {w for w, _ in real2}


# ---------------- Gộp kết luận ----------------
def test_merge_verdict_never_lowers_and_adds_reasons():
    green = {"level": "xanh", "reason": "ok", "red": [], "yellow": []}
    assert hi.merge_verdict(green, [], [])["level"] == "xanh"
    assert hi.merge_verdict(green, [], ["lp thấp"])["level"] == "vang"
    assert hi.merge_verdict(green, ["quyền mint thêm token còn hiệu lực"], [])["level"] == "do"
    red = {"level": "do", "reason": "Dev cầm 12%", "red": ["x"], "yellow": []}
    m = hi.merge_verdict(red, [], ["phí"])
    assert m["level"] == "do" and m["reason"] == "Dev cầm 12%"
    assert hi.merge_verdict(None, ["a"], [])["level"] == "do"


# ---------------- Toàn quy trình ----------------
def _run(cfg, batch, t, rc, multi=None, graph=None):
    supply = {"result": {"value": {"amount": "100000000", "decimals": 6}}}
    s = FakeSession([FakeResp(200, supply), rpc_ok(batch), FakeResp(200, {"pairs": []}), FakeResp(200, rc)])
    if multi is not None:
        if callable(multi):
            orig = s.request

            def req(method, url, _o=orig, **kw):
                b = kw.get("json")
                if isinstance(b, dict) and b.get("method") == "getMultipleAccounts":
                    s.calls.append((method, url, kw))
                    return multi(method, url, **kw)
                return _o(method, url, **kw)
            s.request = req
        else:
            s.multi_response = multi
    if graph is not None:
        s.graph_response = graph
    c = ht.CreditCounter()
    return ht.process_token(s, cfg, "TST", "m", c, t), c, s


def test_process_token_insights_end_to_end(cfg, capsys):
    batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(12)]
    rc = report(markets=[market("meteoraDlmm", 5000, 5000, 0), market("pump_fun_amm", 2000, 2000, 100)],
                insiderNetworks=[{"id": "n", "currentHolding": 90_000_000}],
                token_extensions={"transferFeeConfig": {"newerTransferFee": {"transferFeeBasisPoints": 300}}})
    target = wallet(5)  # ví bị gắn "do chương trình sở hữu" trong cả hai lần quét
    prog = "Prog111111111111111111111111111111111111111"

    def multi(method, url, **kw):
        chunk = kw["json"]["params"][0]
        return rpc_ok_value([{"owner": prog if a == target else hi.SYSTEM_PROGRAM} for a in chunk])
    graph = FakeResp(200, [{"net_id": "n", "nodes": [{"id": wallet(3), "holdings": 5}, {"id": wallet(4)}]}])
    r1, c1, _ = _run(cfg, batch, datetime(2026, 1, 1, 10), rc, multi, graph)
    assert r1 is None and c1.credits == 12 and c1.program_owner_calls == 1  # 11 + 1 lần getMultipleAccounts
    out1 = capsys.readouterr().out
    assert "AN TOÀN HỢP ĐỒNG" in out1  # lần quét đầu cũng in khối mới
    b2 = [dict(a) for a in batch]
    b2[1]["amount"] = 1500
    r2, c2, s2 = _run(cfg, b2, datetime(2026, 1, 1, 12), rc, multi, graph)
    ins = r2["insights"]
    assert ins["program_owners"]["status"] == "ok"
    assert ins["program_owned_list"] and ins["program_owned_list"][0][0] == target
    assert ins["dist"]["real_count"] == 11  # tài khoản do chương trình sở hữu đã tách khỏi ví thật
    assert ins["final_verdict"]["level"] == "vang"
    assert any("phí chuyển 3%" in x for x in ins["final_verdict"]["added_yellow"])
    assert sum(1 for _, url, _ in s2.calls if "/report" in url) == 1
    txt = ht.export_wallets_to_file([r2], cfg, datetime(2026, 1, 1, 12, 0, 1)).read_text(encoding="utf-8")
    assert "AN TOÀN HỢP ĐỒNG VÀ PHÂN BỔ VÍ THẬT" in txt
    assert "top 20 cầm" in txt and "top 50 cầm" in txt
    assert "do chương trình sở hữu" in txt and target in txt
    assert "Mạng insider theo RugCheck: 1 mạng" in txt and "còn giữ" in txt
    assert "không phải tín hiệu mua" in txt
    assert c2.program_owner_calls == 1


def test_process_token_insights_failures_keep_old_behaviour(cfg, capsys):
    batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(12)]
    _run(cfg, batch, datetime(2026, 1, 1, 10), {"knownAccounts": {}})
    r2, c2, _ = _run(cfg, batch, datetime(2026, 1, 1, 12), {"knownAccounts": {}})  # multi + graph -> 404
    ins = r2["insights"]
    assert ins["program_owners"]["status"] == "failed"
    assert c2.credits == 11 and c2.program_owner_calls == 0
    assert ins["safety"]["ok"] is True  # báo cáo có nhưng thiếu trường -> "chưa kiểm tra được"
    assert any("chưa kiểm tra được" in ln for ln in ins["safety"]["lines"])
    txt = ht.export_wallets_to_file([r2], cfg, datetime(2026, 1, 1, 12, 0, 1)).read_text(encoding="utf-8")
    assert "chưa kiểm tra được (lỗi khi gọi Helius)" in txt


def test_insights_disabled_makes_no_extra_calls(cfg):
    cfg.insights_enabled = False
    batch = [{"address": f"t{i}", "owner": wallet(i), "amount": 1000} for i in range(12)]
    _run(cfg, batch, datetime(2026, 1, 1, 10), {"knownAccounts": {}})
    r2, c2, s2 = _run(cfg, batch, datetime(2026, 1, 1, 12), {"knownAccounts": {}})
    assert r2["insights"] is None and c2.credits == 11
    assert not any("insiders" in url for _, url, _ in s2.calls)


def test_config_new_settings_from_env(monkeypatch):
    monkeypatch.setenv("CHECK_PROGRAM_OWNERS", "0")
    monkeypatch.setenv("PROGRAM_OWNER_TOP", "150")
    monkeypatch.setenv("INSIDER_GRAPH", "0")
    monkeypatch.setenv("BAND_YELLOW_PCT", "9")
    c = ht.Config.from_env()
    assert c.check_program_owners is False and c.program_owner_top == 150
    assert c.insider_graph is False and c.band_yellow_pct == 9 and c.insights_enabled is True


def test_version_is_142():
    assert ht.VERSION == "1.4.3"
    assert json.dumps(hi.RELIABLE_LP_TYPES)


# ---------------- v1.4.2-r2 (sau review Grok) ----------------
ACCT_OBJ = {"lamports": 1, "owner": "Prog", "data": ["", "base64"], "executable": False, "rentEpoch": 0, "space": 82}


def _auth_lines(s):
    return "\n".join(s["lines"])


def test_r2_authority_object_with_token_address_is_active():
    rep_ = report(mintAuthority=ACCT_OBJ, token={"mintAuthority": wallet(11), "freezeAuthority": None})
    s = hi.contract_safety(rep_)
    assert s["mintAuthority"] == "active" and s["red"]
    txt = _auth_lines(s)
    assert wallet(11)[:6] in txt and "lamports" not in txt and "{" not in txt


def test_r2_authority_object_with_token_null_is_revoked():
    rep_ = report(mintAuthority=ACCT_OBJ, freezeAuthority=dict(ACCT_OBJ),
                  token={"mintAuthority": None, "freezeAuthority": None})
    s = hi.contract_safety(rep_)
    assert s["mintAuthority"] == "none" and s["freezeAuthority"] == "none" and s["red"] == []
    assert "lamports" not in _auth_lines(s)


def test_r2_authority_object_without_token_address_is_unknown():
    for tok in ({}, {"freezeAuthority": None}, None):
        rep_ = report(mintAuthority=ACCT_OBJ)
        if tok is None:
            rep_.pop("token", None)
        else:
            rep_["token"] = tok
        s = hi.contract_safety(rep_)
        assert s["mintAuthority"] == "missing" and s["red"] == []
        txt = _auth_lines(s)
        assert "Quyền mint thêm token: chưa kiểm tra được" in txt and "lamports" not in txt
    # token.<key> cũng là object -> không dùng được
    s = hi.contract_safety(report(freezeAuthority=ACCT_OBJ, token={"freezeAuthority": ACCT_OBJ}))
    assert s["freezeAuthority"] == "missing" and s["red"] == [] and "lamports" not in _auth_lines(s)


def test_r2_authority_top_missing_uses_token_block():
    rep_ = report(token={"mintAuthority": wallet(12), "freezeAuthority": None})
    del rep_["mintAuthority"]
    del rep_["freezeAuthority"]
    s = hi.contract_safety(rep_)
    assert s["mintAuthority"] == "active" and s["freezeAuthority"] == "none" and s["red"]
    rep2 = report()
    del rep2["mintAuthority"]
    assert hi.contract_safety(rep2)["mintAuthority"] == "missing"


def test_r2_default_account_state_reads_state_field():
    def line(das):
        s = hi.contract_safety(report(token_extensions={"defaultAccountState": das}))
        return next(ln for ln in s["lines"] if "defaultAccountState" in ln)
    assert "1 = bình thường" in line({"state": 1})
    assert "bị đóng băng" in line({"state": 2})
    assert "chưa khởi tạo" in line({"state": 0})
    assert "bị đóng băng" in line({"accountState": "frozen"})
    assert "None" not in line({"other": 5}) and "không đọc được" in line({"other": 5})


def test_r2_worst_case_credit_uses_ceil_program_owner_top(cfg, capsys):
    cfg.tokens_file.parent.mkdir(parents=True, exist_ok=True)
    cfg.tokens_file.write_text(json.dumps({}), encoding="utf-8")
    assert ht.program_owner_max_calls(cfg) == 2
    cfg.program_owner_top = 1000
    assert ht.program_owner_max_calls(cfg) == 10
    cfg.program_owner_top = 250
    assert ht.program_owner_max_calls(cfg) == 3
    cfg.program_owner_top = 100
    assert ht.program_owner_max_calls(cfg) == 1
