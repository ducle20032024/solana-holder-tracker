# -*- coding: utf-8 -*-
"""holder_groups.py - "Ai thật sự đang cầm coin" (holder-tracker v1.4.0). CHỈ ĐỂ THAM KHẢO.

Bốn việc, dùng lại ảnh chụp holder mà holder_tracker.py đã tải (không tải lại danh sách holder):
  1. Ví thật: bỏ ví pool/bonding curve (PDA), ví hạ tầng, ví sàn/dịch vụ (file nhãn của bạn, nhãn GMGN),
     rồi tính lại % mà top ví thật đang cầm.
  2. Nhóm cùng chủ: gom các ví top theo nguồn nạp SOL đầu tiên (bỏ nguồn là sàn/dịch vụ và nguồn nạp
     cho quá nhiều ví), theo việc vào cùng một giây (bundle/sniper), và theo liên hệ với ví tạo token.
     Mỗi nhóm có % đang cầm và đang gom / đang xả (dựa trên các ảnh chụp đã lưu).
  3. Lịch sử nhóm (bản nhẹ): vài ví đại diện mỗi nhóm được tra trên GMGN (lời/lỗ 30 ngày, tỷ lệ thắng,
     thời gian giữ), cộng dữ liệu holder-tracker đã lưu ở các coin khác và danh sách ví dev của dev-tracer
     (nếu bạn trỏ DEV_TRACER_DIR). Có giới hạn số lần tra và có bộ nhớ đệm. Thiếu dữ liệu thì ghi
     "chưa đủ dữ liệu", không đoán.
  4. Kết luận một dòng: Đỏ / Vàng / Xanh kèm lý do chính. Ngưỡng nằm trong .env (xem README).

Nguồn dữ liệu: GMGN (công khai, 0 credit Helius) là nguồn chính cho nguồn nạp SOL và nhãn bundle/sniper.
Helius chỉ dùng dự phòng để dò nguồn nạp của tối đa FUNDER_HELIUS_MAX ví mỗi lần (2 credit/ví, lưu đệm mãi).
Không có danh sách ví sàn viết cứng trong code: nhãn sàn/dịch vụ chỉ đọc từ file của bạn.
"""
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import holder_tracker as ht

GMGN_HOST = "gmgn.ai"
GMGN_HOLDERS_URL = "https://gmgn.ai/vas/api/v1/token_holders/sol/{mint}?limit={limit}"
GMGN_WALLET_URL = "https://gmgn.ai/defi/quotation/v1/smartmoney/sol/walletNew/{wallet}?period=30d"
GMGN_MIN_SPACING_S = 1.2

# Nhãn GMGN (maker_token_tags) cho biết ví làm gì VỚI COIN NÀY.
DEV_TAGS = frozenset({"dev_team", "creator", "insider", "rat_trader"})
BUNDLE_TAGS = frozenset({"bundler", "sniper"})

LEVEL_TEXT = {"do": "🔴 Đỏ", "vang": "🟡 Vàng", "xanh": "🟢 Chưa thấy cờ đỏ"}
MSG_REF = "(tham khảo, không phải tín hiệu mua)"
MOVE_TEXT = {"gom": "đang gom", "xa": "đang xả", "yen": "gần như đứng yên", None: "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"}
KIND_TEXT = {"dev": "nhóm dev/team", "bundle": "nhóm bundle/sniper (vào cùng lúc)", "funder": "nhóm cùng nguồn tiền"}
TRACK_TEXT = {"tiem_nang": "có lịch sử lời", "chuyen_xa": "có dấu hiệu chuyên xả",
              "trung_tinh": "lịch sử lẫn lộn", "chua_du": "chưa đủ dữ liệu"}
MSG_GROUP_LIMITS = ("Nhóm là suy đoán từ nguồn nạp SOL và thời điểm vào, có thể sót hoặc gộp nhầm. "
                    "Một người vẫn có thể dùng nhiều nguồn tiền khác nhau.")


def _usd(x):
    return f"-${abs(x):,.0f}" if x < 0 else f"${x:,.0f}"


def short(addr):
    addr = str(addr or "")
    return f"{addr[:4]}…{addr[-4:]}" if len(addr) > 10 else addr


# ============================================================
# File nhãn (ví sàn / dịch vụ) và danh sách ví dev của dev-tracer - chỉ đọc
# ============================================================
def _label_text(v):
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return str(v.get("exchange") or v.get("label") or v.get("name") or v.get("type") or "nhãn của bạn")
    return "nhãn của bạn"


def load_label_file(path):
    """Đọc một file nhãn JSON. Nhận các dạng: {"wallets": {...}}, {"labels": {...}}, {địa_chỉ: nhãn}
    hoặc [địa_chỉ, ...]. Bỏ khóa bắt đầu bằng "_" và địa chỉ sai. Nhãn type 'wallet' (chỉ đặt tên) bị bỏ."""
    path = Path(path)
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    if isinstance(raw, dict):
        body = raw.get("wallets") if isinstance(raw.get("wallets"), dict) else (
            raw.get("labels") if isinstance(raw.get("labels"), dict) else raw)
    elif isinstance(raw, list):
        body = {a: "nhãn của bạn" for a in raw if isinstance(a, str)}
    else:
        return {}
    out = {}
    for addr, v in body.items():
        if not isinstance(addr, str) or addr.startswith("_") or not ht.is_valid_address(addr):
            continue
        if isinstance(v, dict) and str(v.get("type", "")).lower() == "wallet":
            continue
        out[addr] = _label_text(v)
    return out


def label_paths(cfg):
    """Các file nhãn sẽ đọc: thư mục labels/ cạnh script (đã git ignore), LABEL_FILES, và dev-tracer
    (DEV_TRACER_DIR/data/cex_wallets.json, data/custom_labels.json, labels/services.json) nếu có."""
    paths = []
    ldir = Path(getattr(cfg, "labels_dir", ht.BASE_DIR / "labels"))
    if ldir.is_dir():
        paths += sorted(ldir.glob("*.json"))
    for part in str(getattr(cfg, "label_files", "") or "").replace(";", ",").split(","):
        if part.strip():
            paths.append(Path(part.strip()))
    dt = str(getattr(cfg, "dev_tracer_dir", "") or "").strip()
    if dt:
        d = Path(dt)
        paths += [d / "data" / "cex_wallets.json", d / "data" / "custom_labels.json", d / "labels" / "services.json"]
    return [p for p in paths if p.is_file()]


def load_labels(cfg):
    out = {}
    for p in label_paths(cfg):
        out.update(load_label_file(p))
    return out


def load_dev_wallets(cfg):
    """Ví dev đã biết từ dev-tracer (DEV_TRACER_DIR/dev_wallets.json). Chỉ đọc, không sửa."""
    dt = str(getattr(cfg, "dev_tracer_dir", "") or "").strip()
    if not dt:
        return set()
    p = Path(dt) / "dev_wallets.json"
    try:
        raw = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return set()
    keys = raw.keys() if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
    return {a for a in keys if isinstance(a, str) and ht.is_valid_address(a)}


# ============================================================
# Bộ nhớ đệm JSON (ghi atomic)
# ============================================================
def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def save_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)


def cache_dir(cfg):
    return Path(cfg.data_dir) / "_cache"


# ============================================================
# GMGN (công khai, không cần khóa, 0 credit Helius)
# ============================================================
def assert_gmgn_url(url):
    p = urlparse(url)
    if p.scheme != "https" or (p.hostname or "").lower() != GMGN_HOST:
        raise ht.ApiError("URL GMGN không hợp lệ (chỉ được gọi https://gmgn.ai).")


def default_gmgn_fetch(url, timeout=20):
    """MỘT lần GET JSON từ GMGN qua curl_cffi (GMGN chặn requests thường). Không đi theo chuyển hướng, kiểm host.
    Trả về (mã HTTP, dữ liệu|None). -3 = chưa cài curl_cffi; -1 = lỗi mạng/dữ liệu lạ. Không ném lỗi ra ngoài."""
    assert_gmgn_url(url)
    try:
        from curl_cffi import requests as creq
    except ImportError:
        return -3, None
    headers = {"referer": "https://gmgn.ai/", "origin": "https://gmgn.ai", "accept": "application/json"}
    try:
        r = creq.get(url, impersonate="chrome", headers=headers, timeout=timeout, allow_redirects=False)
        code = r.status_code
        assert_gmgn_url(str(getattr(r, "url", None) or url))
        text = r.text or ""
        if code == 200 and text.lstrip()[:1] in "{[":
            return 200, r.json()
        return (code if code != 200 else -1), None
    except Exception:  # noqa: BLE001 - nguồn phụ, lỗi gì cũng chỉ báo mã lỗi
        return -1, None


class GmgnBreaker:
    """Ngắt mạch GMGN cho MỘT coin: dừng hẳn sau HTTP 403/429, sau max_errors lỗi liên tiếp,
    hoặc khi hết max_seconds. Sau khi dừng, mọi lần gọi trả (-2, None) ngay (không chờ)."""

    def __init__(self, max_seconds=60.0, max_errors=2, clock=time.monotonic):
        self.clock, self.max_seconds, self.max_errors = clock, float(max_seconds), int(max_errors)
        self.start = clock()
        self.errors = 0
        self.calls = 0
        self.stop = None

    def remaining(self):
        return self.max_seconds - (self.clock() - self.start)

    def allow(self):
        if self.stop:
            return False
        if self.remaining() <= 0:
            self.stop = f"hết {self.max_seconds:g} giây cho mỗi coin"
            return False
        return True

    def record(self, code):
        self.calls += 1
        if code == 200:
            self.errors = 0
        elif code in (403, 429):
            self.stop = f"GMGN chặn (HTTP {code})"
        elif code == -3:
            self.stop = "chưa cài curl_cffi"
        else:
            self.errors += 1
            if self.errors >= self.max_errors:
                self.stop = f"{self.errors} lỗi liên tiếp"


def make_gmgn_getter(cfg, fetch=None, clock=time.monotonic, sleep=time.sleep):
    """Trả về hàm getter(url) -> (mã, dữ liệu) có ngắt mạch (getter.breaker) và giãn cách GMGN_MIN_SPACING_S.
    Gọi một lần cho mỗi coin để mỗi coin có đồng hồ 60 giây riêng."""
    fetch = fetch or default_gmgn_fetch
    br = GmgnBreaker(getattr(cfg, "gmgn_max_seconds", 60.0), 2, clock)
    last = [None]

    def getter(url):
        assert_gmgn_url(url)
        if not br.allow():
            return -2, None
        if last[0] is not None:
            wait = last[0] + GMGN_MIN_SPACING_S - clock()
            if wait > 0:
                sleep(min(wait, GMGN_MIN_SPACING_S))
        timeout = max(1.0, min(20.0, br.remaining()))
        code, body = fetch(url, timeout)
        last[0] = clock()
        br.record(code)
        return code, body

    getter.breaker = br
    return getter


def _gmgn_data(body):
    if isinstance(body, dict) and body.get("code", 0) == 0:
        return body.get("data")
    return None


def _addr(x):
    x = str(x or "").strip()
    return x if x and ht.is_valid_address(x) else None


def parse_gmgn_holders(body):
    """token_holders của GMGN -> {ví: info}. info: funder, funder_name, maker_tags, tags, start, pool."""
    data = _gmgn_data(body)
    rows = data.get("list") if isinstance(data, dict) else data
    out = {}
    for h in rows or []:
        if not isinstance(h, dict):
            continue
        w = _addr(h.get("address"))
        if not w:
            continue
        nt = h.get("native_transfer") if isinstance(h.get("native_transfer"), dict) else {}
        try:
            start = int(h.get("start_holding_at") or 0) or None
        except (TypeError, ValueError):
            start = None
        name = str(nt.get("name") or "").strip() or None
        out[w] = {
            "funder": _addr(nt.get("from_address")),
            "funder_name": name,
            "maker_tags": sorted(str(t) for t in (h.get("maker_token_tags") or []) if isinstance(t, str)),
            "tags": sorted(str(t) for t in (h.get("tags") or []) if isinstance(t, str)),
            "start": start,
            "pool": bool(h.get("addr_type") == 2 or (h.get("exchange") or "")),
            "src": "gmgn",
        }
    return out


def fetch_gmgn_holders(mint, getter, limit=100):
    code, body = getter(GMGN_HOLDERS_URL.format(mint=mint, limit=limit))
    if code != 200:
        return None
    parsed = parse_gmgn_holders(body)
    return parsed or None


def _num(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v else None


def parse_gmgn_wallet(body):
    """walletNew của GMGN -> dict gọn (chỉ số liệu công khai) hoặc None."""
    d = _gmgn_data(body)
    if not isinstance(d, dict):
        return None
    keys = ("winrate", "realized_profit_30d", "pnl_30d", "token_num", "profit_num", "pnl_gt_5x_num",
            "pnl_2x_5x_num", "pnl_lt_minus_dot5_num", "buy_30d", "sell_30d", "avg_holding_peroid")
    out = {k: _num(d.get(k)) for k in keys}
    out["tags"] = sorted(str(t) for t in (d.get("tags") or []) if isinstance(t, str))
    return out


# ============================================================
# Helius dự phòng: nguồn nạp SOL đầu tiên (2 credit / ví, lưu đệm mãi)
# ============================================================
def helius_first_funder(session, cfg, wallet, counter=None):
    """Nguồn nạp SOL đầu tiên của ví qua Helius: getSignaturesForAddress (1 credit, tối đa 1000 chữ ký)
    rồi getTransaction của chữ ký CŨ NHẤT (1 credit). Ví có >= 1000 giao dịch -> không dò (trả None).
    Trả về (funder|None, ghi_chú)."""
    sigs = ht.helius_rpc(session, cfg, "getSignaturesForAddress", [wallet, {"limit": 1000}], counter)
    if not isinstance(sigs, list) or not sigs:
        return None, "không có giao dịch"
    if len(sigs) >= 1000:
        return None, "ví nhiều giao dịch, không dò"
    oldest = sigs[-1].get("signature") if isinstance(sigs[-1], dict) else None
    if not oldest:
        return None, "thiếu chữ ký"
    tx = ht.helius_rpc(session, cfg, "getTransaction",
                       [oldest, {"encoding": "jsonParsed", "maxSupportedTransactionVersion": 0}], counter)
    return funder_from_tx(tx, wallet)


def funder_from_tx(tx, wallet):
    """Trong giao dịch đầu tiên: ví nhận SOL (số dư tăng) -> nguồn = tài khoản mất nhiều SOL nhất (thường là
    người trả phí). Trả về (funder|None, ghi_chú)."""
    try:
        keys = tx["transaction"]["message"]["accountKeys"]
        pre, post = tx["meta"]["preBalances"], tx["meta"]["postBalances"]
    except (KeyError, TypeError):
        return None, "giao dịch không đọc được"
    keys = [k.get("pubkey") if isinstance(k, dict) else k for k in keys]
    if wallet not in keys:
        return None, "ví không có trong giao dịch đầu"
    i = keys.index(wallet)
    if not (i < len(pre) and i < len(post)) or post[i] <= pre[i]:
        return None, "giao dịch đầu không phải nạp SOL"
    best, drop = None, 0
    for j, k in enumerate(keys):
        if k == wallet or j >= len(pre) or j >= len(post):
            continue
        d = pre[j] - post[j]
        if d > drop and _addr(k):
            best, drop = k, d
    return (best, "helius") if best else (None, "không thấy nguồn nạp")


# ============================================================
# 1. Ví thật
# ============================================================
def real_holder_view(snap, ex, labels, info, program_owned=None):
    """Trả về (danh sách ví thật [(ví, số dư thô)] lớn -> nhỏ, {lý do loại: số ví}).
    program_owned (v1.4.2, tuỳ chọn): địa chỉ mà tài khoản chủ sở hữu thuộc một chương trình (vault/escrow)."""
    removed = {}
    real = []
    for w, v in snap["holders"].items():
        v = int(v)
        if v <= 0:
            continue
        why = None
        if w in ex:
            why = "pool/hạ tầng (DexScreener, RugCheck, file loại trừ)"
        elif ht._is_pda(w):
            why = "pool/bonding curve (địa chỉ PDA)"
        elif w in labels:
            why = "ví sàn/dịch vụ (file nhãn)"
        elif (info.get(w) or {}).get("pool"):
            why = "pool (GMGN)"
        elif program_owned and w in program_owned:
            why = "do chương trình sở hữu"
        if why:
            removed[why] = removed.get(why, 0) + 1
        else:
            real.append((w, v))
    real.sort(key=lambda kv: (-kv[1], kv[0]))
    return real, removed


def top_pct(pairs, n, supply):
    return ht.pct_of_supply(sum(v for _, v in pairs[:n]), supply)


# ============================================================
# 2. Nhóm cùng chủ
# ============================================================
class _DSU:
    def __init__(self, items):
        self.p = {x: x for x in items}

    def find(self, x):
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[max(ra, rb)] = min(ra, rb)


def usable_funder(f, name, labels, fanout, cfg):
    """Nguồn nạp có dùng để gom nhóm được không (bỏ sàn/dịch vụ/router và nguồn nạp quá nhiều ví)."""
    if not f or name:  # GMGN đặt tên cho nguồn (vd. sàn) -> bỏ
        return False
    if f in labels or f in ht.KNOWN_PROGRAM_IDS:
        return False
    return fanout.get(f, 0) <= cfg.funder_max_wallets


def build_groups(wallets, info, creators, labels, dev_wallets, cfg, t0=None):
    """wallets: các ví thật đang xét. Trả về list nhóm {members, reasons, kind, timed, indirect}.
    Chỉ giữ nhóm >= 2 ví, hoặc nhóm 1 ví nếu đó là ví tạo token.
    kind chỉ do liên hệ dev THẬT (ví tạo token, ví được ví tạo token nạp SOL, ví dev-tracer) hoặc việc vào cùng lúc
    quyết định; nhãn GMGN của một ví lẻ KHÔNG đổi loại của cả nhóm. indirect = các ví nối nhau qua >= 2 liên kết khác nhau."""
    wallets = list(dict.fromkeys(wallets))
    wset = set(wallets)
    dsu = _DSU(wallets)
    reasons, keys = {}, {}

    def link(a, b, text, key):
        dsu.union(a, b)
        for x in (a, b):
            reasons.setdefault(x, set()).add(text)
            keys.setdefault(x, set()).add(key)

    fanout = {}
    for w in wallets:
        f = (info.get(w) or {}).get("funder")
        if f:
            fanout[f] = fanout.get(f, 0) + 1
    by_funder = {}
    for w in wallets:
        i = info.get(w) or {}
        f = i.get("funder")
        if not usable_funder(f, i.get("funder_name"), labels, fanout, cfg):
            continue
        by_funder.setdefault(f, []).append(w)
        if f in wset and f != w:
            link(f, w, f"ví {short(f)} nạp SOL cho ví khác trong nhóm", ("f", f))
    for f, ws in by_funder.items():
        if len(ws) >= 2:
            for w in ws[1:]:
                link(ws[0], w, f"cùng nguồn nạp SOL {short(f)}", ("f", f))
    # Vào cùng lúc: chỉ xét ví bắt đầu giữ trong BUNDLE_FIRST_SECONDS giây đầu (tính từ ví giữ sớm nhất),
    # cách nhau <= BUNDLE_WINDOW_SECONDS, ít nhất BUNDLE_MIN_WALLETS ví.
    starts = [(info[w]["start"], w) for w in wallets if (info.get(w) or {}).get("start")]
    if t0 is None and starts:
        t0 = min(st for st, _ in starts)
    timed = sorted(x for x in starts if t0 is not None and x[0] - t0 <= cfg.bundle_first_seconds)
    timed_members = set()
    i, bucket = 0, 0
    while i < len(timed):
        j = i
        while j + 1 < len(timed) and timed[j + 1][0] - timed[i][0] <= cfg.bundle_window_seconds:
            j += 1
        if j - i + 1 >= cfg.bundle_min_wallets:
            stamp = datetime.fromtimestamp(timed[i][0], timezone.utc).astimezone(ht.as_local().tzinfo)
            for k in range(i, j + 1):
                timed_members.add(timed[k][1])
                if k > i:
                    link(timed[i][1], timed[k][1], f"vào cùng lúc ({stamp:%d/%m %H:%M:%S})", ("t", bucket))
            bucket += 1
            i = j + 1
        else:
            i += 1
    comps = {}
    for w in wallets:
        comps.setdefault(dsu.find(w), []).append(w)
    groups = []
    for members in comps.values():
        has_creator = any(w in creators for w in members)
        if len(members) < 2 and not has_creator:
            continue
        dev = has_creator or any(w in dev_wallets or (info.get(w) or {}).get("funder") in creators for w in members)
        why = set()
        gkeys = set()
        for w in members:
            why |= reasons.get(w, set())
            gkeys |= keys.get(w, set())
        if has_creator:
            why.add("có ví tạo token")
        if any((info.get(w) or {}).get("funder") in creators for w in members):
            why.add("được ví tạo token nạp SOL")
        if any(w in dev_wallets for w in members):
            why.add("có ví nằm trong danh sách ví dev (dev-tracer)")
        tm = sorted(set(members) & timed_members)
        kind = "dev" if dev else ("bundle" if tm else "funder")
        groups.append({"members": sorted(members), "reasons": sorted(why), "kind": kind, "timed": tm,
                       "indirect": len(gkeys) > 1})
    return groups


def split_dev_bundle(wallets, info, creators, dev_wallets, groups, bal, supply, t0, cfg):
    """Tách dev% và bundle% (không nhuộm cả cụm):
    - dev: ví tạo token, ví được ví tạo token nạp SOL, ví nằm trong dev_wallets.json của dev-tracer.
    - bundle: từng ví RIÊNG LẺ có nhãn GMGN bundler/sniper hoặc nằm trong nhóm 'vào cùng lúc', và chỉ tính khi
      (a) bắt đầu giữ trong BUNDLE_FIRST_SECONDS giây đầu và (b) còn cầm >= BUNDLE_MIN_HOLD_PCT% supply.
      Ví nhãn GMGN dev/insider (không phải dev thật) tính vào bundle với điều kiện (b).
    Trả về (dev:set, bundle:set)."""
    dev = {w for w in wallets
           if w in creators or w in dev_wallets or (info.get(w) or {}).get("funder") in creators}
    timed = set()
    for g in groups:
        timed.update(g.get("timed", ()))
    bundle = set()
    for w in wallets:
        if w in dev:
            continue
        i = info.get(w) or {}
        tags = set(i.get("maker_tags", []))
        need_time = True
        if tags & DEV_TAGS:
            need_time = False
        elif not (tags & BUNDLE_TAGS or w in timed):
            continue
        if ht.pct_of_supply(bal.get(w, 0), supply) < cfg.bundle_min_hold_pct:
            continue
        if need_time:
            st = i.get("start")
            if not st or t0 is None or st - t0 > cfg.bundle_first_seconds:
                continue
        bundle.add(w)
    return dev, bundle


def movement(members, snaps, supply, cfg):
    """Đang gom / đang xả của một tập ví qua các ảnh chụp (cũ -> mới). CHỈ dùng ảnh chụp complete=True:
    ví vắng trong ảnh chụp chưa đủ dữ liệu không được coi là 0. Không có cặp ảnh đủ -> status None ("chưa rõ").
    Trả về {series_pct, net_pct (cả chuỗi), last_pct (khoảng mới nhất), status}."""
    snaps = [x for x in snaps if x.get("complete") is True]
    if len(snaps) < 2:
        return {"series_pct": [], "net_pct": None, "last_pct": None, "status": None}
    series = [sum(int(sn["holders"].get(w, 0)) for w in members) for sn in snaps]
    pct = [ht.pct_of_supply(x, supply) for x in series]
    net, last = pct[-1] - pct[0], pct[-1] - pct[-2]
    th = cfg.group_move_pct
    status = "gom" if net >= th else ("xa" if net <= -th else "yen")
    if status == "yen" and abs(last) >= th:  # cả chuỗi đứng yên nhưng khoảng mới nhất có biến động
        status = "gom" if last > 0 else "xa"
    return {"series_pct": pct, "net_pct": net, "last_pct": last, "status": status}


# ============================================================
# 3. Lịch sử nhóm (bản nhẹ)
# ============================================================
def classify_wallet(st, cfg):
    """Một ví theo số liệu GMGN 30 ngày -> 'loi' | 'xa_nhanh' | 'lo' | 'trung_tinh' | None (chưa đủ dữ liệu)."""
    if not st:
        return None
    buys, sells = st.get("buy_30d") or 0, st.get("sell_30d") or 0
    wr, prof = st.get("winrate"), st.get("realized_profit_30d")
    if buys + sells < cfg.track_min_trades and wr is None:
        return None
    hold = st.get("avg_holding_peroid")
    if (hold is not None and hold < cfg.track_fast_flip_seconds and sells >= buys
            and buys + sells >= cfg.track_min_trades):
        return "xa_nhanh"
    if wr is not None and wr >= cfg.track_good_winrate and (prof or 0) > 0:
        return "loi"
    if wr is not None and wr < cfg.track_bad_winrate and (prof or 0) < 0:
        return "lo"
    return "trung_tinh"


def local_history(cfg, symbol, wallets):
    """Các coin KHÁC đã quét bằng holder-tracker: ví có mặt không, đã bán sạch chưa (ảnh chụp đầu có, ảnh chụp
    cuối ĐỦ dữ liệu không còn). Chỉ đọc ảnh chụp đầu và cuối của mỗi coin. Trả về {ví: {"seen", "exited"}}."""
    out = {w: {"seen": 0, "exited": 0} for w in wallets}
    root = Path(cfg.data_dir)
    if not wallets or not root.is_dir():
        return out
    me = ht.safe_name(symbol)
    for d in sorted(p for p in root.iterdir() if p.is_dir() and p.name != me and not p.name.startswith("_")):
        files = ht.snapshot_files(d)
        if not files:
            continue
        first = ht.load_snapshot(files[0]) or {}
        last = (ht.load_snapshot(files[-1]) or {}) if len(files) > 1 else first
        fh, lh = first.get("holders") or {}, last.get("holders") or {}
        for w in wallets:
            if w in fh or w in lh:
                out[w]["seen"] += 1
                if len(files) > 1 and w in fh and last.get("complete") is True and int(lh.get(w, 0) or 0) == 0:
                    out[w]["exited"] += 1
    return out


def track_record(group, balances, wallet_stats, local, dev_wallets, cfg):
    """Đánh giá lịch sử của nhóm từ số liệu đã có (không gọi mạng)."""
    members = sorted(group["members"], key=lambda w: (-balances.get(w, 0), w))
    picked = members[:cfg.track_wallets_per_group]
    known = {w: c for w in picked if (c := classify_wallet(wallet_stats.get(w), cfg))}
    seen = sum(1 for w in members if (local.get(w) or {}).get("seen"))
    exited = sum((local.get(w) or {}).get("exited", 0) for w in members)
    is_dev = any(w in dev_wallets for w in members)
    notes = []
    if is_dev:
        notes.append("có ví nằm trong danh sách ví dev của dev-tracer")
    good = sum(1 for c in known.values() if c == "loi")
    bad = sum(1 for c in known.values() if c in ("xa_nhanh", "lo"))
    flips = sum(1 for c in known.values() if c == "xa_nhanh")
    five_x = sum(1 for w in known if (wallet_stats[w].get("pnl_gt_5x_num") or 0) > 0)
    profit = sum((wallet_stats[w].get("realized_profit_30d") or 0) for w in known)
    if known:
        notes.append(f"GMGN 30 ngày: {good}/{len(known)} ví lời, lời/lỗ đã chốt cộng lại {_usd(profit)}"
                     + (f", {five_x} ví từng có coin x5" if five_x else "")
                     + (f", {flips} ví mua bán rất nhanh" if flips else ""))
    if seen:
        notes.append(f"{seen} ví từng gặp ở coin khác bạn đã quét" + (f", đã bán sạch {exited} lần" if exited else ""))
    if is_dev or (flips >= 1 and bad * 2 >= len(known)) or exited >= cfg.track_dump_exits:
        status = "chuyen_xa"
    elif known and good * 2 > len(known) and profit > 0:
        status = "tiem_nang"
    elif known:
        status = "trung_tinh"
    else:
        status = "chua_du"
        notes.append("chưa đủ dữ liệu")
    return {"status": status, "checked": len(known), "notes": notes}


def fetch_wallet_stats(wallets, cfg, getter, budget):
    """Tra GMGN walletNew cho các ví (bộ đệm TRACK_CACHE_HOURS). budget: [số lần tra còn lại].
    Trả về {ví: stats|None}."""
    path = cache_dir(cfg) / "gmgn_wallets.json"
    cache = load_json(path, {})
    now = time.time()
    out, dirty = {}, False
    for w in dict.fromkeys(wallets):
        c = cache.get(w)
        if isinstance(c, dict) and now - float(c.get("t", 0)) < cfg.track_cache_hours * 3600:
            out[w] = c.get("stats")
            continue
        if budget[0] <= 0 or getter is None:
            continue
        budget[0] -= 1
        code, body = getter(GMGN_WALLET_URL.format(wallet=w))
        st = parse_gmgn_wallet(body) if code == 200 else None
        if code == 200:
            cache[w] = {"t": now, "stats": st}
            dirty = True
        out[w] = st
    if dirty:
        save_json(path, cache)
    return out


# ============================================================
# 4. Kết luận Đỏ / Vàng / Xanh
# ============================================================
def verdict(g, cfg, dist_warning=False, net_pct=None):
    """g: dict từ analyze_groups. net_pct: chênh lệch ròng số dư ví thường (% supply) hoặc None. Trả về {level, reason, line, line_ref, red, yellow}. Ngưỡng ở Config (README).
    Đỏ chỉ dựa trên dev+bundle cần >= 2 lần quét ĐỦ dữ liệu hoặc dev% riêng vượt ngưỡng; nếu bằng chứng chỉ là
    nhãn GMGN thì tối đa Vàng và ghi "dựa trên nhãn GMGN"."""
    red, yellow = [], []
    dev, bun = g["dev_pct"], g["bundle_pct"]
    db = dev + bun
    dbm = MOVE_TEXT[g["devbundle_move"]["status"]]
    devm = MOVE_TEXT[g["dev_move"]["status"]]
    multi = g.get("complete_scans", 0) >= 2
    tag = " (dựa trên nhãn GMGN)" if dev < cfg.verdict_yellow_dev_pct else ""
    t10 = g["top10_real_pct"]
    groups = g["groups"]
    big = max(groups, key=lambda x: x["pct"]) if groups else None
    dumpers = [x for x in groups if x["track"]["status"] == "chuyen_xa"]
    dp = sum(x["pct"] for x in dumpers)
    funder_hits = sorted((x for x in groups if x["kind"] == "funder" and x["pct"] >= cfg.verdict_red_group_pct),
                         key=lambda x: -x["pct"])
    if dev >= cfg.verdict_red_dev_pct:
        red.append(f"ví dev (tạo token / được dev nạp / dev-tracer) cầm {dev:.1f}%, {devm}")
    if db >= cfg.verdict_red_devbundle_pct:
        if multi or dev >= cfg.verdict_red_dev_pct:
            red.append(f"nhóm dev+bundle cầm {db:.1f}% (dev {dev:.1f}%, bundle {bun:.1f}%), {dbm}{tag}")
        else:
            yellow.append(f"nhóm dev+bundle cầm {db:.1f}% (dev {dev:.1f}%, bundle {bun:.1f}%), {dbm}"
                          f" - dựa trên nhãn GMGN, mới có {g.get('complete_scans', 0)} lần quét đủ dữ liệu")
    elif db >= cfg.verdict_yellow_devbundle_pct and g["devbundle_move"]["status"] == "xa" and multi:
        red.append(f"nhóm dev+bundle cầm {db:.1f}% (dev {dev:.1f}%, bundle {bun:.1f}%), {dbm}{tag}")  # mức Vàng mà đang xả -> Đỏ
    for x in funder_hits:  # mọi nhóm cùng nguồn tiền, không chỉ nhóm lớn nhất
        ind = " (gộp gián tiếp)" if x.get("indirect") else ""
        red.append(f"một nhóm cùng nguồn tiền cầm {x['pct']:.1f}%{ind}, {MOVE_TEXT[x['move']['status']]}")
    if t10 >= cfg.verdict_red_top10_pct:
        red.append(f"top 10 ví thật cầm {t10:.1f}% tổng cung")
    if dumpers and dp >= cfg.verdict_yellow_group_pct:
        red.append(f"nhóm có dấu hiệu chuyên xả cầm {dp:.1f}%")
    if dist_warning and (g["devbundle_move"]["status"] == "xa" or any(x["move"]["status"] == "xa" for x in groups)):
        red.append("giá tăng nhưng nhóm lớn đang xả")
    if dev >= cfg.verdict_yellow_dev_pct:
        yellow.append(f"ví dev (tạo token / được dev nạp / dev-tracer) cầm {dev:.1f}%, {devm}")
    if db >= cfg.verdict_yellow_devbundle_pct:
        yellow.append(f"nhóm dev+bundle cầm {db:.1f}% (dev {dev:.1f}%, bundle {bun:.1f}%), {dbm}{tag}")
    if big and big["pct"] >= cfg.verdict_yellow_group_pct:
        yellow.append(f"{KIND_TEXT[big['kind']]} cầm {big['pct']:.1f}%, {MOVE_TEXT[big['move']['status']]}")
    if t10 >= cfg.verdict_yellow_top10_pct:
        yellow.append(f"top 10 ví thật cầm {t10:.1f}% tổng cung")
    if dumpers:
        yellow.append(f"có nhóm có dấu hiệu chuyên xả (cầm {dp:.1f}%)")
    if dist_warning:
        yellow.append("giá đang tăng nhưng số dư ví thường đang giảm")
    if not g["data_ok"]:
        yellow.append("chưa đủ dữ liệu nguồn tiền / bundle (GMGN không trả dữ liệu)")
    if not g["complete"]:
        yellow.append("lần quét này chưa đủ dữ liệu holder")
    # v1.4.1: ví độc lập tăng nhưng số dư ví thường giảm ròng (cùng quy tắc với nhận định xu hướng) -> không nói "đang gom".
    if (not red and not yellow and net_pct is not None and net_pct < -abs(getattr(cfg, "verdict_net_tol", 0.0) or 0.0)
            and (g.get("independent_move") or {}).get("status") == "gom"):
        yellow.append(f"không thấy cờ đỏ, nhưng số dư ví thường đang giảm ròng ({net_pct:+.2f}% supply)")
    if red:
        level, reason = "do", red[0]
    elif yellow:
        level, reason = "vang", yellow[0]
    else:
        level = "xanh"
        indep = g.get("independent_move") or {}
        if indep.get("status") == "gom":
            reason = f"ví độc lập đang gom; dev {dev:.1f}%, bundle {bun:.1f}%"
        else:
            reason = f"không thấy nhóm lớn cùng chủ; top 10 ví thật cầm {t10:.1f}%, dev {dev:.1f}%, bundle {bun:.1f}%"
    if level != "xanh":
        reason = reason[0].upper() + reason[1:]
    line = f"{LEVEL_TEXT[level]}: {reason}."
    return {"level": level, "reason": reason, "line": line, "line_ref": f"{line} {MSG_REF}",
            "red": red, "yellow": yellow}


# ============================================================
# Gộp lại cho một token
# ============================================================
def _chain_snaps(entries, cfg):
    """Ảnh chụp để xét gom/xả: CHỈ ảnh chụp ĐỦ dữ liệu (complete=True), và ảnh hiện tại phải đủ.
    Chuỗi cách nhau >= CHAIN_MIN_GAP_HOURS; chưa có thì 2 ảnh đủ gần nhất. Không có cặp đủ -> []."""
    if not entries or entries[-1][1].get("complete") is not True:
        return []
    comp = [(n, sn) for n, sn in entries if sn.get("complete") is True]
    chain = ht.select_chain(comp, cfg.chain_min_gap_hours * 3600.0, max(3, cfg.chain_max_snapshots))
    if len(chain) >= 2:
        return [sn for _, sn in chain]
    return [sn for _, sn in comp[-2:]] if len(comp) >= 2 else []


def analyze_groups(session, cfg, mint, symbol, entries, exclusions, creators, counter=None, getter=None,
                   program_owned=None):
    """entries: (tên, snap) cũ -> mới, phần tử cuối là ảnh chụp hiện tại. Trả về dict kết quả.
    getter: hàm GET GMGN (để test); None = mặc định (curl_cffi, có ngắt mạch) nếu GMGN_ENABLED, ngược lại tắt GMGN."""
    if getter is None and cfg.gmgn_enabled:
        getter = make_gmgn_getter(cfg)
    cur = entries[-1][1]
    supply = int(cur["supply_raw"])
    ex = set(exclusions or ())
    for _, sn in entries[-2:]:
        ex.update(sn.get("excluded_owners", []))
    creators = dict(creators or {})
    labels = load_labels(cfg)
    dev_wallets = load_dev_wallets(cfg)
    token_dir = Path(cfg.data_dir) / ht.safe_name(symbol)

    # Thông tin từng ví: GMGN lần này + bộ đệm theo token (giữ cả ví đã rời top).
    tcache_path = token_dir / "groups_cache.json"
    info = load_json(tcache_path, {})
    gm = fetch_gmgn_holders(mint, getter) if getter else None
    if gm:
        for w, i in gm.items():
            old = info.get(w) or {}
            if not i.get("funder") and old.get("funder"):  # GMGN có lúc trả trống: giữ nguồn đã biết
                i = dict(i, funder=old["funder"], funder_name=old.get("funder_name"), src=old.get("src"))
            info[w] = i

    real, removed = real_holder_view(cur, ex, labels, info, program_owned)
    real_set = {w for w, _ in real}
    prev_snap = entries[-2][1] if len(entries) >= 2 and entries[-2][1].get("complete") is True else None
    k = cfg.group_top_k
    top_now = [w for w, _ in real[:k]]
    top_prev = []
    if prev_snap:
        prev_real, _ = real_holder_view(prev_snap, ex, labels, info, program_owned)
        top_prev = [w for w, _ in prev_real[:k]]
    # Ví dev nằm NGOÀI top-K vẫn phải được xét: ví tạo token, ví được ví tạo token nạp SOL, ví dev-tracer (còn giữ coin).
    extra = [c for c in creators if c in real_set] + sorted(
        w for w in real_set if w in dev_wallets or (info.get(w) or {}).get("funder") in creators)
    wallets = list(dict.fromkeys(top_now + top_prev + extra))
    creator_exited = [c for c in creators if cur.get("complete") is True and int(cur["holders"].get(c, 0) or 0) == 0]

    # Helius dự phòng: nguồn nạp cho ví tạo token và ví top chưa có nguồn. Thành công lưu vĩnh viễn; thất bại / không
    # tìm thấy cũng được nhớ FUNDER_FAIL_TTL_HOURS giờ để không tốn lại credit mỗi lần quét.
    fpath = cache_dir(cfg) / "funders.json"
    fcache = load_json(fpath, {})
    helius_used, dirty, skipped_cached = 0, False, 0
    now = time.time()
    ttl = cfg.funder_fail_ttl_hours * 3600.0
    err = fcache.get("_loi_helius") if isinstance(fcache.get("_loi_helius"), dict) else None
    helius_down = bool(err) and now - float(err.get("t") or 0) < ttl   # Helius vừa lỗi: tạm nghỉ, không đốt credit
    need = [c for c in creators if not (info.get(c) or {}).get("funder")] +            [w for w in top_now if not (info.get(w) or {}).get("funder")]
    for w in dict.fromkeys(need):
        c = fcache.get(w) if isinstance(fcache.get(w), dict) else None
        f = None
        if c and c.get("funder"):
            f = c["funder"]
        elif c and now - float(c.get("t") or 0) < ttl:
            skipped_cached += 1
            continue
        elif (not helius_down and helius_used < cfg.funder_helius_max and session is not None
              and cfg.helius_api_key):
            helius_used += 1
            try:
                f, note = helius_first_funder(session, cfg, w, counter)
            except ht.ApiError as e:
                print(f"   ⚠️ Không dò được nguồn nạp {short(w)} qua Helius ({e}).")
                fcache[w] = {"funder": None, "note": "lỗi Helius", "t": now}
                fcache["_loi_helius"] = {"t": now}
                dirty = helius_down = True
                continue
            fcache[w] = {"funder": f, "note": note, "t": now}
            dirty = True
        else:
            continue
        if f:
            i = dict(info.get(w) or {})
            i.setdefault("maker_tags", [])
            i.setdefault("tags", [])
            i.update(funder=f, funder_name=None, src=i.get("src") or "helius")
            info[w] = i
    if dirty:
        save_json(fpath, fcache)
    if info:
        save_json(tcache_path, info)
    known_funders = sum(1 for w in top_now if (info.get(w) or {}).get("funder"))
    data_ok = gm is not None or (bool(top_now) and known_funders * 2 >= len(top_now))
    gmgn_stop = getattr(getattr(getter, "breaker", None), "stop", None)

    snaps = _chain_snaps(entries, cfg)
    starts = [i["start"] for i in info.values() if isinstance(i, dict) and i.get("start")]
    t0 = min(starts) if starts else None
    groups = build_groups(wallets, info, creators, labels, dev_wallets, cfg, t0)
    bal_now = {w: int(cur["holders"].get(w, 0)) for w in wallets}
    dev, bundle = split_dev_bundle(wallets, info, creators, dev_wallets, groups, bal_now, supply, t0, cfg)
    db = dev | bundle
    grouped = set().union(*[set(x["members"]) for x in groups]) if groups else set()

    for gr in groups:
        gr["pct"] = ht.pct_of_supply(sum(bal_now.get(w, 0) for w in gr["members"]), supply)
        gr["holding"] = sum(1 for w in gr["members"] if bal_now.get(w, 0) > 0)
        gr["move"] = movement(gr["members"], snaps, supply, cfg)
    groups.sort(key=lambda x: (-x["pct"], x["members"][0]))
    # Lịch sử nhóm: nhóm lớn trước, giới hạn số lần tra GMGN.
    budget = [cfg.track_max_lookups]
    track_groups = groups[:cfg.track_max_groups]
    picks = []
    for gr in track_groups:
        picks += sorted(gr["members"], key=lambda w: (-bal_now.get(w, 0), w))[:cfg.track_wallets_per_group]
    stats = fetch_wallet_stats(picks, cfg, getter, budget) if picks else {}
    local = local_history(cfg, symbol, sorted(grouped))
    for n, gr in enumerate(groups):
        gr["track"] = track_record(gr, bal_now, stats, local, dev_wallets, cfg) if n < cfg.track_max_groups else \
            {"status": "chua_du", "checked": 0, "notes": ["không tra (vượt giới hạn số nhóm được tra)"]}

    indep = [w for w in top_now if w not in grouped and w not in db]
    all_sorted = sorted(((w, int(v)) for w, v in cur["holders"].items()), key=lambda kv: (-kv[1], kv[0]))
    pc = lambda ws: ht.pct_of_supply(sum(bal_now.get(w, 0) for w in ws), supply)  # noqa: E731
    return {
        "data_ok": data_ok, "gmgn_ok": gm is not None, "gmgn_stop": gmgn_stop,
        "complete": cur.get("complete") is True,
        "real_count": len(real), "removed": removed, "removed_total": sum(removed.values()),
        "top10_raw_pct": top_pct(all_sorted, 10, supply),
        "top10_real_pct": top_pct(real, 10, supply), "top_k": k,
        "topk_real_pct": top_pct(real, k, supply),
        "dev_count": sum(1 for w in dev if bal_now.get(w, 0) > 0), "dev_pct": pc(dev),
        "dev_move": movement(sorted(dev), snaps, supply, cfg),
        "bundle_count": sum(1 for w in bundle if bal_now.get(w, 0) > 0), "bundle_pct": pc(bundle),
        "bundle_move": movement(sorted(bundle), snaps, supply, cfg),
        "bundle_first_seconds": cfg.bundle_first_seconds, "bundle_min_hold_pct": cfg.bundle_min_hold_pct,
        "devbundle_count": sum(1 for w in db if bal_now.get(w, 0) > 0), "devbundle_pct": pc(db),
        "devbundle_move": movement(sorted(db), snaps, supply, cfg),
        "independent_move": movement(indep, snaps, supply, cfg),
        "creator_exited": len(creator_exited), "creator_count": len(creators),
        "groups": groups, "known_funders": known_funders, "helius_funder_lookups": helius_used,
        "helius_cached_skips": skipped_cached,
        "gmgn_wallet_lookups": cfg.track_max_lookups - budget[0],
        "complete_scans": len(snaps) if snaps else (1 if cur.get("complete") is True else 0),
    }


# ============================================================
# Xuất báo cáo
# ============================================================
def _move_str(m):
    if not m or m.get("status") is None:
        return "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"
    return (f"{MOVE_TEXT[m['status']]} ({m['net_pct']:+.2f}% qua {len(m['series_pct'])} lần quét, "
            f"khoảng mới nhất {m['last_pct']:+.2f}%)")


def group_lines(g, symbol="", max_groups=6):
    """Khối [AI THẬT SỰ ĐANG CẦM COIN] trong file xuất."""
    if not g:
        return []
    v = g.get("verdict") or {}
    lines = ["  [AI THẬT SỰ ĐANG CẦM COIN - chỉ để tham khảo, không phải tín hiệu mua]:"]
    if v:
        lines.append(f"  - KẾT LUẬN: {v['line_ref']}")
    rm = ", ".join(f"{n} {k}" for k, n in sorted(g["removed"].items()))
    lines.append(f"  - Ví thật: {g['real_count']} ví. Đã loại {g['removed_total']} ví không phải người cầm thật "
                 f"({rm or 'không có'})")
    lines.append(f"  - Top 10 ví thật cầm {ht.fmt_pct(g['top10_real_pct'])} tổng cung "
                 f"(nếu tính cả pool/sàn: {ht.fmt_pct(g['top10_raw_pct'])}); "
                 f"top {g['top_k']} ví thật cầm {ht.fmt_pct(g['topk_real_pct'])}")
    exited = f"; {g['creator_exited']}/{g['creator_count']} ví tạo token không còn giữ" if g.get("creator_exited") else ""
    lines.append(f"  - Dev (ví tạo token, ví được dev nạp SOL, ví dev-tracer): {g['dev_count']} ví, "
                 f"cầm {ht.fmt_pct(g['dev_pct'])}, {_move_str(g['dev_move'])}{exited}")
    lines.append(f"  - Bundle/sniper (vào trong {g['bundle_first_seconds']:g} giây đầu VÀ còn cầm "
                 f">= {g['bundle_min_hold_pct']:g}% supply): {g['bundle_count']} ví, cầm {ht.fmt_pct(g['bundle_pct'])}, "
                 f"{_move_str(g['bundle_move'])}")
    lines.append(f"  - Dev + bundle cộng lại: {g['devbundle_count']} ví, cầm {ht.fmt_pct(g['devbundle_pct'])}, "
                 f"{_move_str(g['devbundle_move'])}")
    if g.get("gmgn_stop"):
        lines.append(f"  - GMGN dừng sớm: {g['gmgn_stop']}. Phần nguồn tiền / lịch sử có thể thiếu.")
    if not g["data_ok"]:
        lines.append("  - Nguồn tiền / bundle: chưa đủ dữ liệu (GMGN không trả dữ liệu, Helius dự phòng chưa đủ).")
    elif not g["gmgn_ok"]:
        lines.append(f"  - GMGN không trả dữ liệu; nguồn nạp lấy từ Helius/bộ đệm cho {g['known_funders']} ví top.")
    if not g["groups"]:
        lines.append("  - Không thấy nhóm ví cùng chủ trong top ví thật.")
    for gr in g["groups"][:max_groups]:
        tr = gr["track"]
        ind = " [nhóm gộp gián tiếp: các ví nối nhau qua nhiều liên kết, độ tin cậy thấp hơn]" if gr.get("indirect") else ""
        lines.append(f"  - {KIND_TEXT[gr['kind']].capitalize()}: {len(gr['members'])} ví "
                     f"({gr['holding']} ví còn giữ), cầm {ht.fmt_pct(gr['pct'])}, {_move_str(gr['move'])}{ind}")
        if gr["reasons"]:
            lines.append(f"    Vì sao gộp: {'; '.join(gr['reasons'][:3])}")
        lines.append(f"    Lịch sử: {TRACK_TEXT[tr['status']]}"
                     + (f" ({'; '.join(tr['notes'])})" if tr["notes"] and tr["status"] != "chua_du" else ""))
        lines.append("    Ví: " + ", ".join(short(w) for w in gr["members"][:6])
                     + (f" (+{len(gr['members']) - 6} ví)" if len(gr["members"]) > 6 else ""))
        lines.append(f"    Soi ví: https://solscan.io/account/{gr['members'][0]}")
    if len(g["groups"]) > max_groups:
        lines.append(f"  - (+{len(g['groups']) - max_groups} nhóm nhỏ hơn)")
    lines.append(f"  - {MSG_GROUP_LIMITS}")
    lines.append("")
    return lines


def console_lines(g):
    if not g:
        return []
    v = g.get("verdict") or {}
    out = [f"Kết luận: {v['line_ref']}"] if v else []
    out.append(f"Top 10 ví thật {g['top10_real_pct']:.1f}% (đã loại {g['removed_total']} ví) | dev {g['dev_pct']:.1f}% | "
               f"bundle {g['bundle_pct']:.1f}% ({MOVE_TEXT[g['devbundle_move']['status']]}) | "
               f"{len(g['groups'])} nhóm cùng chủ")
    return out
