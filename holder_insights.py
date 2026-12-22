"""v1.4.2: thêm thông tin tham khảo vào báo cáo holder-tracker.

1. An toàn hợp đồng: đọc từ báo cáo RugCheck /v1/tokens/{mint}/report đã lấy sẵn (không gọi lại).
2. Vùng 0,3%-1% nguồn cung của ví thật + cụm ví có số dư gần bằng nhau (lệch tối đa 1%).
3. Top 20 / top 50 ví thật (chỉ để hiện).
4. Mạng insider của RugCheck: lấy đồ thị /v1/tokens/{mint}/insiders/graph rồi cộng số dư HIỆN TẠI trong snapshot.
5. (tuỳ chọn) getMultipleAccounts cho ~200 chủ sở hữu lớn nhất để tách tài khoản do chương trình sở hữu.

Mọi thứ ở đây chỉ để tham khảo, không phải tín hiệu mua/bán. Không hàm nào được làm hỏng lần quét.
"""
import holder_tracker as ht

SYSTEM_PROGRAM = "11111111111111111111111111111111"
RELIABLE_LP_TYPES = ("pump_fun_amm", "raydium_cpmm", "raydium_clmm")
LP_FALLBACK_MIN_SHARE = 0.10     # pool đáng tin đứng sau phải chiếm >= 10% tổng thanh khoản
LP_YELLOW_BELOW = 50.0           # pool được xét khóa < 50% -> Vàng (không bao giờ Đỏ vì LP)
BAND_LOW, BAND_HIGH = 0.003, 0.01
BAND_CLUSTER_TOL = 0.01         # ví trong cụm lệch tối đa 1% so với ví lớn nhất của cụm
BAND_CLUSTER_MIN = 3
PROGRAM_OWNER_LABEL = "do chương trình sở hữu"
LEVEL_ICON = {"xanh": "🟢 XANH", "vang": "🟡 VÀNG", "do": "🔴 ĐỎ"}


def _num(x):
    try:
        if x is None or isinstance(x, bool):
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


# ============================================================
# 1. An toàn hợp đồng (từ báo cáo RugCheck đã có)
# ============================================================
def _authority_value(v):
    """Chuỗi địa chỉ -> ('none'|'active', địa chỉ). Kiểu khác (object, số...) -> None (không dùng được)."""
    if v is None or v == "" or v == SYSTEM_PROGRAM:
        return "none", None
    if isinstance(v, str):
        return "active", v
    return None


def _authority(report, key):
    """Trả về (trạng thái, giá trị): trạng thái = 'missing' | 'none' | 'active'.
    Ưu tiên trường ở gốc báo cáo; nếu gốc không có thì xem trong report['token'].
    v1.4.2-r2: có báo cáo mà trường ở gốc là object thông tin tài khoản (lamports, owner, data...).
    Khi đó địa chỉ thật nằm ở token.<key>: null = đã bỏ; là địa chỉ = còn hiệu lực; không có = chưa kiểm tra được.
    Không bao giờ đổi object thành chuỗi để in."""
    if not isinstance(report, dict):
        return "missing", None
    tok = report.get("token") if isinstance(report.get("token"), dict) else {}
    if key in report:
        v = report.get(key)
        if isinstance(v, (dict, list)) or (v is not None and not isinstance(v, str)):
            if key not in tok:
                return "missing", None
            res = _authority_value(tok.get(key))
            return res if res is not None else ("missing", None)
    elif key in tok:
        v = tok.get(key)
    else:
        return "missing", None
    res = _authority_value(v)
    return res if res is not None else ("missing", None)


def lp_check(report):
    """Chọn pool để xét LP khóa theo quy tắc đã thống nhất.
    Trả về dict {status: 'ok'|'unknown'|'no_markets', ...}."""
    markets = report.get("markets") if isinstance(report, dict) else None
    rows = []
    for m in markets or []:
        if not isinstance(m, dict):
            continue
        lp = m.get("lp") if isinstance(m.get("lp"), dict) else {}
        liq = (_num(lp.get("quoteUSD")) or 0.0) + (_num(lp.get("baseUSD")) or 0.0)
        rows.append((liq, str(m.get("marketType") or "?"), _num(lp.get("lpLockedPct"))))
    total = sum(r[0] for r in rows)
    if not rows or total <= 0:
        return {"status": "no_markets"}
    rows.sort(key=lambda r: -r[0])
    top = rows[0]
    chosen, how = None, None
    if top[1] in RELIABLE_LP_TYPES:
        chosen, how = top, "largest"
    else:
        rel = [r for r in rows if r[1] in RELIABLE_LP_TYPES]
        if rel and rel[0][0] >= LP_FALLBACK_MIN_SHARE * total:
            chosen, how = rel[0], "fallback"
    if chosen is None or chosen[2] is None:
        return {"status": "unknown", "largest_type": top[1]}
    return {"status": "ok", "market_type": chosen[1], "locked_pct": chosen[2],
            "share": chosen[0] / total * 100.0, "how": how, "largest_type": top[1]}


def _ext_set(v):
    """Phần mở rộng Token-2022 được coi là 'có' khi khác None/False/{}/[]."""
    return v not in (None, False, {}, [], "")


def contract_safety(report, ok=True):
    """report: phản hồi RugCheck đã lấy (dict) hoặc None. ok=False khi RugCheck lỗi.
    Trả về dict có 'red', 'yellow' (danh sách lý do) và 'lines' (các dòng báo cáo)."""
    out = {"ok": bool(ok and isinstance(report, dict)), "red": [], "yellow": [], "lines": []}
    lines = out["lines"]
    if not out["ok"]:
        out["lp"] = {"status": "unchecked"}
        lines.append("  - Quyền mint / quyền đóng băng (freeze) / LP khóa / phí chuyển: chưa kiểm tra được (RugCheck lỗi).")
        return out

    for key, vi in (("mintAuthority", "Quyền mint thêm token"),
                    ("freezeAuthority", "Quyền đóng băng ví (freeze)")):
        st, val = _authority(report, key)
        out[key] = st
        if st == "missing":
            lines.append(f"  - {vi}: chưa kiểm tra được (RugCheck không có trường này).")
        elif st == "none":
            lines.append(f"  - {vi}: đã bỏ.")
        else:
            lines.append(f"  - {vi}: CÒN HIỆU LỰC ({val[:6]}...{val[-4:]}) -> Đỏ.")
            out["red"].append(f"{vi.lower()} còn hiệu lực")

    lp = lp_check(report)
    out["lp"] = lp
    if lp["status"] == "no_markets":
        lines.append("  - LP khóa: chưa xác định được LP khóa (RugCheck không có dữ liệu pool).")
    elif lp["status"] == "unknown":
        lines.append(f"  - LP khóa: chưa xác định được LP khóa (pool lớn nhất là {lp.get('largest_type')}; "
                     "không có pool pump_fun_amm / raydium_cpmm / raydium_clmm đủ lớn để đọc số LP khóa).")
    else:
        if lp["how"] == "largest":
            src = f"pool {lp['market_type']} (pool lớn nhất)"
        else:
            src = (f"pool {lp['market_type']} (chiếm {lp['share']:.1f}% thanh khoản; pool lớn nhất là "
                   f"{lp['largest_type']}, loại pool này RugCheck không đọc đúng số LP khóa)")
        flag = ""
        if lp["locked_pct"] < LP_YELLOW_BELOW:
            flag = " -> Vàng"
            out["yellow"].append(f"LP của pool {lp['market_type']} chỉ khóa/đốt {lp['locked_pct']:.1f}%")
        lines.append(f"  - LP khóa/đốt: {lp['locked_pct']:.1f}% ở {src}{flag}.")

    ext = report.get("token_extensions") if isinstance(report.get("token_extensions"), dict) else {}
    fee_bps = None
    tfc = ext.get("transferFeeConfig")
    if isinstance(tfc, dict):
        newer = tfc.get("newerTransferFee") if isinstance(tfc.get("newerTransferFee"), dict) else {}
        older = tfc.get("olderTransferFee") if isinstance(tfc.get("olderTransferFee"), dict) else {}
        fee_bps = _num(newer.get("transferFeeBasisPoints"))
        if fee_bps is None:
            fee_bps = _num(older.get("transferFeeBasisPoints"))
        if fee_bps:
            lines.append(f"  - Phí chuyển Token-2022: {fee_bps / 100:g}% mỗi lần chuyển -> Vàng.")
            out["yellow"].append(f"token thu phí chuyển {fee_bps / 100:g}%")
        else:
            lines.append("  - Phí chuyển Token-2022: có cấu hình phí nhưng mức phí 0%.")
    out["fee_bps"] = fee_bps
    if _ext_set(ext.get("permanentDelegate")):
        lines.append("  - permanentDelegate: CÓ (một địa chỉ được quyền chuyển/đốt token của bất kỳ ai) -> Đỏ.")
        out["red"].append("có permanentDelegate (được chuyển/đốt token của người khác)")
    hook = ext.get("transferHook")
    if isinstance(hook, dict) and hook.get("programId") and hook.get("programId") != SYSTEM_PROGRAM:
        lines.append(f"  - transferHook (chương trình chạy mỗi lần chuyển): có ({str(hook.get('programId'))[:6]}...).")
    elif _ext_set(hook) and not isinstance(hook, dict):
        lines.append("  - transferHook (chương trình chạy mỗi lần chuyển): có.")
    if _ext_set(ext.get("pausableConfig")):
        pc = ext.get("pausableConfig")
        paused = " - ĐANG TẠM DỪNG" if isinstance(pc, dict) and pc.get("paused") else ""
        lines.append(f"  - pausableConfig (có thể tạm dừng chuyển token): có{paused}.")
    das = ext.get("defaultAccountState")
    if _ext_set(das):
        st = None
        if isinstance(das, dict):
            st = das.get("state", das.get("accountState"))  # RugCheck lưu {"state": 1}
        else:
            st = das
        names = {0: "0 = chưa khởi tạo", 1: "1 = bình thường (đã khởi tạo)",
                 2: "2 = bị đóng băng (ví token mới bị đóng băng sẵn)"}
        if isinstance(st, str) and st.isdigit():
            st = int(st)
        if isinstance(st, int) and not isinstance(st, bool):
            shown = names.get(st, str(st))
        elif isinstance(st, str) and st.strip():
            shown = {"uninitialized": names[0], "initialized": names[1], "frozen": names[2]}.get(st.lower(), st)
        else:
            shown = "có (không đọc được giá trị)"
        lines.append(f"  - defaultAccountState (trạng thái mặc định của ví token mới): {shown}.")

    score = report.get("score_normalised")
    risks = [str(r.get("name")) for r in (report.get("risks") or []) if isinstance(r, dict) and r.get("name")]
    lines.append(f"  - Điểm rủi ro RugCheck (score_normalised): {score if score is not None else 'không có'}; "
                 f"cảnh báo: {', '.join(risks) if risks else 'không có'} (chỉ để tham khảo).")
    return out


# ============================================================
# 5. Tài khoản do chương trình sở hữu
# ============================================================
def check_program_owners(session, cfg, snap, counter=None):
    """getMultipleAccounts cho các chủ sở hữu lớn nhất (100 địa chỉ/lần gọi, 1 credit/lần).
    Trả về {status: 'off'|'ok'|'failed', checked, program_owned: {địa chỉ: chương trình}, calls}."""
    if not getattr(cfg, "check_program_owners", True):
        return {"status": "off", "program_owned": {}, "checked": 0, "calls": 0}
    top = getattr(cfg, "program_owner_top", 200)
    owners = sorted(((w, int(v)) for w, v in snap["holders"].items() if int(v) > 0), key=lambda kv: (-kv[1], kv[0]))
    addrs = [w for w, _ in owners[:top] if ht.is_valid_address(w)]
    found, calls = {}, 0
    try:
        for i in range(0, len(addrs), 100):
            chunk = addrs[i:i + 100]
            res = ht.helius_rpc(session, cfg, "getMultipleAccounts",
                                [chunk, {"encoding": "base64", "dataSlice": {"offset": 0, "length": 0}}], counter)
            calls += 1
            vals = res.get("value") if isinstance(res, dict) else None
            if not isinstance(vals, list) or len(vals) != len(chunk):
                raise ht.ApiError("getMultipleAccounts trả về dữ liệu không khớp")
            for a, acc in zip(chunk, vals):
                if acc is None:          # tài khoản không tồn tại: KHÔNG coi là vault
                    continue
                prog = acc.get("owner") if isinstance(acc, dict) else None
                if prog and prog != SYSTEM_PROGRAM:
                    found[a] = prog
    except Exception as e:  # noqa: BLE001 - phần phụ
        return {"status": "failed", "program_owned": {}, "checked": 0, "calls": calls,
                "error": ht.redact(str(e), getattr(cfg, "helius_api_key", ""))}
    return {"status": "ok", "program_owned": found, "checked": len(addrs), "calls": calls}


# ============================================================
# 2 + 3. Vùng 0,3%-1% và top 20 / top 50 ví thật
# ============================================================
def band_clusters(values_desc, tol=BAND_CLUSTER_TOL, min_size=BAND_CLUSTER_MIN):
    """values_desc: số dư đã sắp giảm dần. Cụm mới bắt đầu khi số dư < số dư lớn nhất của cụm * (1 - tol)."""
    clusters, cur = [], []
    for v in values_desc:
        if cur and v < cur[0] * (1 - tol):
            clusters.append(cur)
            cur = []
        cur.append(v)
    if cur:
        clusters.append(cur)
    return [c for c in clusters if len(c) >= min_size]


def holder_distribution(real, supply):
    supply = int(supply) or 1
    band = sorted((v for _, v in real if BAND_LOW * supply <= v <= BAND_HIGH * supply), reverse=True)
    cl = band_clusters(band)
    return {
        "real_count": len(real),
        "top10": ht.pct_of_supply(sum(v for _, v in real[:10]), supply),
        "top20": ht.pct_of_supply(sum(v for _, v in real[:20]), supply),
        "top50": ht.pct_of_supply(sum(v for _, v in real[:50]), supply),
        "band_count": len(band),
        "band_pct": sum(band) / supply * 100.0,
        "clusters": [(len(c), sum(c) / supply * 100.0) for c in cl],
        "cluster_pct": sum(sum(c) for c in cl) / supply * 100.0,
    }


# ============================================================
# 4. Mạng insider của RugCheck
# ============================================================
def fetch_insider_graph(session, mint):
    """Đồ thị insider công khai của RugCheck (không tốn credit Helius). Trả về list hoặc None nếu lỗi."""
    try:
        resp = ht.request_with_retry(session, "GET", f"https://api.rugcheck.xyz/v1/tokens/{mint}/insiders/graph",
                                     timeout=30, max_tries=2)
        data = resp.json()
    except Exception:  # noqa: BLE001
        return None
    if data is None:
        return []
    return data if isinstance(data, list) else None


def insider_summary(report, graph, snap):
    nets = report.get("insiderNetworks") if isinstance(report, dict) else None
    n_report = len(nets) if isinstance(nets, list) else None
    out = {"networks": n_report, "graph_ok": isinstance(graph, list)}
    if not isinstance(graph, list):
        return out
    members = set()
    for net in graph:
        if not isinstance(net, dict):
            continue
        for node in net.get("nodes") or []:
            if isinstance(node, dict) and node.get("id"):
                members.add(str(node["id"]))
    holders = snap.get("holders") or {}
    supply = int(snap.get("supply_raw") or 0) or 1
    held = {w: int(holders.get(w, 0) or 0) for w in members}
    out.update(graph_networks=len(graph), members=len(members),
               holding=sum(1 for v in held.values() if v > 0),
               pct=sum(held.values()) / supply * 100.0)
    if n_report is None:
        out["networks"] = len(graph)
    return out


# ============================================================
# Gộp kết luận
# ============================================================
def merge_verdict(base, red, yellow):
    """base: verdict của holder_groups (hoặc None). Thêm lý do Đỏ/Vàng mới; không bao giờ hạ mức cũ."""
    red, yellow = list(red), list(yellow)
    if not red and not yellow:
        return dict(base) if base else None
    b_level = (base or {}).get("level", "xanh")
    if red or b_level == "do":
        level = "do"
    else:
        level = "vang"
    if b_level == "do":
        reason = base.get("reason", "")
    elif red:
        reason = red[0]
    elif b_level == "vang":
        reason = base.get("reason", "")
    else:
        reason = yellow[0]
    reason = reason[:1].upper() + reason[1:] if reason else reason
    line = f"{LEVEL_ICON[level]}: {reason}."
    return {"level": level, "reason": reason, "line": line,
            "line_ref": f"{line} Kết quả chỉ để tham khảo, không phải tín hiệu mua/bán.",
            "red": list((base or {}).get("red") or []) + red,
            "yellow": list((base or {}).get("yellow") or []) + yellow,
            "base_level": b_level, "added_red": red, "added_yellow": yellow}


# ============================================================
# Báo cáo
# ============================================================
def insight_lines(ins):
    if not ins:
        return []
    lines = ["  [AN TOÀN HỢP ĐỒNG VÀ PHÂN BỔ VÍ THẬT (v1.4.2) - chỉ để tham khảo, không phải tín hiệu mua]:"]
    fv = ins.get("final_verdict")
    if fv and (fv.get("added_red") or fv.get("added_yellow")):
        lines.append(f"  - KẾT LUẬN SAU KHI XÉT AN TOÀN HỢP ĐỒNG: {fv['line_ref']}")
        extra = [f"Đỏ: {x}" for x in fv.get("added_red") or []] + [f"Vàng: {x}" for x in fv.get("added_yellow") or []]
        if len(extra) > 1 or fv.get("base_level") != "xanh":
            lines.append(f"    Thêm lý do: {'; '.join(extra)}")
    elif not ins.get("groups_on"):
        lines.append("  - Khối nhóm ví đang tắt (GROUPS_ENABLED=0) nên không có kết luận chung; các cờ dưới đây chỉ để xem.")
    lines += (ins.get("safety") or {}).get("lines") or []
    po = ins.get("program_owners") or {}
    d = ins.get("dist")
    if d:
        rm = ", ".join(f"{n} {k}" for k, n in sorted((ins.get("removed") or {}).items()))
        lines.append(f"  - Ví thật: {d['real_count']} ví (đã loại: {rm or 'không có'}). "
                     f"Top 10 ví thật cầm {ht.fmt_pct(d['top10'])}, top 20 cầm {ht.fmt_pct(d['top20'])}, "
                     f"top 50 cầm {ht.fmt_pct(d['top50'])} tổng cung.")
        cl = "; ".join(f"{n} ví giữ ~{p:.2f}%" for n, p in d["clusters"]) or "không có"
        flag = " -> Vàng" if d["cluster_pct"] >= ins.get("band_yellow_pct", 8.0) else ""
        lines.append(f"  - Vùng 0,3%-1% nguồn cung: {d['band_count']} ví thật, đang giữ {d['band_pct']:.2f}%. "
                     f"Cụm từ {BAND_CLUSTER_MIN} ví có số dư gần bằng nhau (lệch tối đa 1%): {cl}; "
                     f"các cụm cộng lại {d['cluster_pct']:.2f}%{flag}. Vùng lớn không tự bị coi là xấu.")
    plist = ins.get("program_owned_list") or []
    if po.get("status") == "off":
        lines.append("  - Tài khoản do chương trình sở hữu: không kiểm tra (CHECK_PROGRAM_OWNERS=0).")
    elif po.get("status") == "failed":
        lines.append("  - Tài khoản do chương trình sở hữu: chưa kiểm tra được (lỗi khi gọi Helius); "
                     "các ví vẫn được tính như trước.")
    elif po.get("status") == "ok":
        lines.append(f"  - Tài khoản do chương trình sở hữu (vault/escrow...) trong {po.get('checked', 0)} chủ sở hữu "
                     f"lớn nhất: {len(plist)}, đang giữ {ins.get('program_owned_pct', 0):.2f}% tổng cung. "
                     "Đã tách khỏi ví thật, vẫn liệt kê ở đây:")
        for w, pct, prog in plist[:10]:
            lines.append(f"    · {w} giữ {ht.fmt_pct(pct)} - {PROGRAM_OWNER_LABEL} (chương trình {prog[:6]}...)")
        if len(plist) > 10:
            lines.append(f"    · (+{len(plist) - 10} tài khoản khác)")
    i = ins.get("insiders") or {}
    n = i.get("networks")
    if i.get("graph_ok") and (n or i.get("graph_networks")):
        lines.append(f"  - Mạng insider theo RugCheck: {n if n is not None else i.get('graph_networks')} mạng, "
                     f"{i.get('members', 0)} ví trong đồ thị; hiện các ví này còn giữ {ht.fmt_pct(i.get('pct', 0))} "
                     f"tổng cung ({i.get('holding', 0)} ví còn giữ; tính từ lần quét này, mỗi ví tính một lần). "
                     "Chỉ để tham khảo, không cộng vào dev/bundle.")
    elif i.get("graph_ok"):
        lines.append("  - Mạng insider theo RugCheck: 0 mạng.")
    elif n:
        lines.append(f"  - Mạng insider theo RugCheck: {n} mạng. Không lấy được đồ thị insider nên không tính được "
                     "số dư hiện tại; số liệu insider của RugCheck có thể đã cũ.")
    elif n == 0:
        lines.append("  - Mạng insider theo RugCheck: 0 mạng.")
    lines.append("")
    return lines


def console_lines(ins):
    if not ins:
        return []
    out = []
    fv = ins.get("final_verdict")
    if fv and (fv.get("added_red") or fv.get("added_yellow")):
        out.append(f"Kết luận sau khi xét an toàn hợp đồng: {fv['line_ref']}")
    for ln in (ins.get("safety") or {}).get("lines") or []:
        out.append(ln.strip().lstrip("- ").strip())
    d = ins.get("dist")
    if d:
        out.append(f"Top ví thật: top 10 {d['top10']:.2f}% | top 20 {d['top20']:.2f}% | top 50 {d['top50']:.2f}% | "
                   f"vùng 0,3%-1%: {d['band_count']} ví giữ {d['band_pct']:.2f}%, "
                   f"cụm gần bằng nhau {d['cluster_pct']:.2f}%")
    i = ins.get("insiders") or {}
    if i.get("graph_ok") and i.get("members"):
        out.append(f"Insider RugCheck: {i.get('networks')} mạng, hiện còn giữ {ht.fmt_pct(i.get('pct', 0))} (tham khảo)")
    po = ins.get("program_owners") or {}
    if po.get("status") == "ok" and ins.get("program_owned_list"):
        out.append(f"Tài khoản do chương trình sở hữu: {len(ins['program_owned_list'])} "
                   f"(giữ {ins.get('program_owned_pct', 0):.2f}%), đã tách khỏi ví thật")
    elif po.get("status") == "failed":
        out.append("Tài khoản do chương trình sở hữu: chưa kiểm tra được")
    return out
