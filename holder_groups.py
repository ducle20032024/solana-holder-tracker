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
MOVE_TEXT = {"gom": "đang gom", "chuyen": "nghi nhận chuyển ví, không tính là gom",
             "nghi_chuyen": "nghi chuyển sang ví khác, không tính là xả", "xa": "đang xả", "yen": "gần như đứng yên",
             None: "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"}
EXIT_DUST_PCT = 0.01   # v1.4.8: bỏ qua ví thoát / chuyển bụi (< 0.01% supply) khi ghi hậu tố lưu ý
KIND_TEXT = {"dev": "nhóm dev/team", "bundle": "nhóm bundle/sniper (vào cùng lúc)", "funder": "nhóm cùng nguồn tiền"}
TRACK_TEXT = {"tiem_nang": "có lịch sử lời", "chuyen_xa": "có dấu hiệu chuyên xả", "lo": "lịch sử lỗ",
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
    """token_holders của GMGN -> {ví: info}. info: funder, funder_name, maker_tags, tags, start, pool,
    và (v1.4.3) buy/sell_amount_cur, buy/sell_tx_count_cur, sell_amount_percentage, history_transfer_in/out_amount,
    last_active_timestamp."""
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
        out[w].update(parse_flow(h))   # v1.4.3: số liệu mua/bán/chuyển để xét gom/xả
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
def _is_real_holder_addr(w, ex, labels, info, program_owned=None):
    """v1.4.8: kiểm tra một địa chỉ có qua đúng bộ lọc real_holder_view không (không cần quét toàn bộ holder)."""
    if ht._is_pda(w):
        return False
    if w in ex:
        return False
    if w in labels:
        return False
    if (info.get(w) or {}).get("pool"):
        return False
    if program_owned and w in program_owned:
        return False
    return True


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
        # v1.4.3: xét PDA trước danh sách loại trừ, để một ví PDA nằm trong danh sách loại trừ luôn được đếm là PDA
        # ở cả khối nhóm ví lẫn khối v1.4.2 (trước đây hai khối có thể nhận danh sách loại trừ khác nhau).
        if ht._is_pda(w):
            why = "pool/bonding curve (địa chỉ PDA)"
        elif w in ex:
            why = "pool/hạ tầng (DexScreener, RugCheck, file loại trừ)"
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


def _status_from_pct(pct, cfg):
    """Tính trạng thái gom/xa/yen từ chuỗi % (đã có >= 2 điểm). Dùng chung cho movement() và bản điều chỉnh chuyển ví."""
    net, last = pct[-1] - pct[0], pct[-1] - pct[-2]
    th = cfg.group_move_pct
    status = "gom" if net >= th else ("xa" if net <= -th else "yen")
    if status == "yen" and abs(last) >= th:  # cả chuỗi đứng yên nhưng khoảng mới nhất có biến động
        status = "gom" if last > 0 else "xa"
    # v1.4.5 (review 6b40cc8): ví/nhóm đã rơi >= 50% từ đỉnh cửa sổ thì không còn là "đang gom" dù tổng cả cửa sổ
    # còn dương: khoảng mới nhất giảm (last < 0) -> "xa" (vd PENGUIN BmDY 0.61 -> 5.11 -> 0.85 -> 0.75,
    # last -0.097%); đứng yên (last == 0) -> "yen"; khoảng mới nhất tăng (last > 0) -> giữ "gom" (đang mua lại).
    peak = max(pct)
    if status == "gom" and peak > 0 and pct[-1] <= 0.5 * peak:
        if last < 0:
            status = "xa"
        elif last == 0:
            status = "yen"
    return status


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
    return {"series_pct": pct, "net_pct": net, "last_pct": last, "status": _status_from_pct(pct, cfg)}


# ============================================================
# 3. Lịch sử nhóm (bản nhẹ)
# ============================================================
PROFIT_MIN_USD = 1.0   # v1.4.5: lời/lỗ đã chốt GMGN phải từ 1 USD trở lên mới gọi là lời/lỗ (chỉ nhãn hiển thị)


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
    if wr is not None and wr >= cfg.track_good_winrate and (prof or 0) >= PROFIT_MIN_USD:
        return "loi"
    if wr is not None and wr < cfg.track_bad_winrate and (prof or 0) <= -PROFIT_MIN_USD:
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
        pw = per_wallet_history(members, balances, wallet_stats, cfg)
        notes.append((pw["text"] or f"GMGN 30 ngày: {good}/{len(known)} ví lời, lời/lỗ đã chốt cộng lại {_usd(profit)}")
                     + (f", {five_x} ví từng có coin x5" if five_x else "")
                     + (f", {flips} ví mua bán rất nhanh" if flips else ""))
    if seen:
        notes.append(f"{seen} ví từng gặp ở coin khác bạn đã quét" + (f", đã bán sạch {exited} lần" if exited else ""))
    # v1.4.3: không ví nào lời và tổng lời/lỗ đã chốt âm rõ -> lịch sử đang lỗ (trước đây rơi vào "lịch sử lẫn lộn"
    # vì classify_wallet chỉ gọi một ví là "lỗ" khi tỷ lệ thắng < 30%).
    losing = bool(known) and good == 0 and profit < 0
    if is_dev or (flips >= 1 and bad * 2 >= len(known)) or exited >= cfg.track_dump_exits:
        status = "chuyen_xa"
    elif known and good * 2 > len(known) and profit > 0:
        status = "tiem_nang"
    elif losing:
        # v1.4.3: trạng thái riêng "lo" ("lịch sử lỗ"). KHÔNG dùng trong bất kỳ quy tắc kết luận nào,
        # nên mức Đỏ/Vàng/Xanh giữ đúng như 1.4.2.
        status = "lo"
    elif known:
        status = "trung_tinh"
    else:
        status = "chua_du"
        notes.append("chưa đủ dữ liệu")
    # r5: nhãn HIỂN THỊ dùng cùng căn cứ lời/lỗ từng ví ở mọi nơi. Khi GMGN không có tỷ lệ thắng và trạng thái
    # là "lẫn lộn", xét theo lời/lỗ đã chốt. "status" giữ nguyên làm đầu vào cho kết luận Đỏ/Vàng/Xanh.
    display = status
    if status == "trung_tinh" and known:
        pw = per_wallet_history(members, balances, wallet_stats, cfg)
        pr = pw.get("profits") or []
        if pw.get("missing_wr") and pr:
            if all(x > -PROFIT_MIN_USD for x in pr) and any(x >= PROFIT_MIN_USD for x in pr):
                display = "tiem_nang"
            elif all(x < PROFIT_MIN_USD for x in pr) and any(x <= -PROFIT_MIN_USD for x in pr):
                display = "lo"
    # r7: chữ hiển thị tính MỘT lần; nhóm/ví "lẫn lộn" nói bên nào lớn hơn nếu so được.
    # r11: status "chua_du" vì ví ít giao dịch trong 30 ngày và GMGN không có tỷ lệ thắng, nhưng GMGN vẫn có
    # lời/lỗ đã chốt khác 0 -> nhãn HIỂN THỊ theo lời/lỗ đã chốt (âm: "lịch sử lỗ"; dương: "có lịch sử lời";
    # lẫn lộn: "lịch sử nghiêng về ..."). "status" giữ "chua_du" nên kết luận Đỏ/Vàng/Xanh không đổi.
    # Lời/lỗ đã chốt bằng 0 hoặc không có: giữ "chưa đủ dữ liệu".
    few_trades_basis = False
    if status == "chua_du":
        pr = [st["realized_profit_30d"] for w in picked
              if (st := wallet_stats.get(w)) and st.get("winrate") is None
              and st.get("realized_profit_30d") is not None]
        # v1.4.5: lời/lỗ đã chốt dưới 1 USD (vd 2.8e-9) không được coi là "có lịch sử lời"/"lịch sử lỗ".
        sig = [x for x in pr if abs(x) >= PROFIT_MIN_USD]
        if sig:
            few_trades_basis = True
            if all(x > 0 for x in sig):
                display = "tiem_nang"
            elif all(x < 0 for x in sig):
                display = "lo"
            else:
                display = "trung_tinh"
            notes = [n for n in notes if n != "chưa đủ dữ liệu"]
    label = TRACK_TEXT[display]
    if display == "trung_tinh":
        label = lean_label(per_wallet_history(members, balances, wallet_stats, cfg).get("profits")) or label
    return {"status": status, "display_status": display, "display_label": label,
            "few_trades_basis": few_trades_basis,
            "checked": len(known), "notes": notes}


def lean_label(profits):
    """'lịch sử nghiêng về lời/lỗ' khi tổng lời và tổng lỗ (theo lời/lỗ đã chốt từng ví) khác nhau;
    None khi bằng nhau hoặc không so được."""
    pr = [x for x in (profits or []) if x is not None]
    win = sum(x for x in pr if x >= PROFIT_MIN_USD)
    loss = -sum(x for x in pr if x <= -PROFIT_MIN_USD)
    if not pr or not (win or loss) or win == loss:
        return None
    return "lịch sử nghiêng về lời" if win > loss else "lịch sử nghiêng về lỗ"


def track_label(tr):
    return tr.get("display_label") or TRACK_TEXT[tr.get("display_status", tr["status"])]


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
        # r13: khi có số cả cửa sổ, nói rõ "giảm ròng" là theo cả cửa sổ (khoảng mới nhất có thể tăng nhẹ).
        _tc = g.get("trend_ctx") or {}
        _win = bool(layers_text(g)) and ((_tc.get("window") or {}).get("net_pct") is not None)
        yellow.append("không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" if _win
                      else "không thấy cờ đỏ, nhưng số dư ví thường đang giảm ròng"
                      + ("" if layers_text(g) else f" ({net_pct:+.2f}% supply)"))
        # v1.4.3: khi có số theo cửa sổ, layers_text ghi số cả cửa sổ và khoảng mới nhất kèm ngày ngay sau.
    # r18: short_pair -> trạng thái biến động của dev / dev+bundle / nhóm chỉ tính từ hai lần quét sát nhau
    # (< CHAIN_MIN_GAP_HOURS). Trong lý do Đỏ/Vàng, thay cụm "đang gom"/"đang xả"/"gần như đứng yên" bằng
    # "chưa xét biến động số dư (...)" như các dòng nhóm trong báo cáo. Chỉ đổi chữ SAU khi đã xác định danh sách
    # lý do; mức Đỏ/Vàng/Xanh và thứ tự lý do không đổi. Không short_pair thì giữ nguyên.
    _fa_sp = g.get("flow_analysis") or {}
    if _fa_sp.get("short_pair"):
        _phrase = _short_pair_unassessed_phrase(_fa_sp)
        red = [_short_pair_reason_text(x, _phrase) for x in red]
        yellow = [_short_pair_reason_text(x, _phrase) for x in yellow]
    if red:
        level, reason = "do", red[0]
    elif yellow:
        level, reason = "vang", yellow[0]
    else:
        level = "xanh"
        indep = g.get("independent_move") or {}
        # r17: short_pair -> "gom" của ví độc lập chỉ tính từ khoảng ngắn (< CHAIN_MIN_GAP_HOURS), không gọi là "đang gom";
        # dùng cùng câu như nhánh else (như baton). Chỉ đổi chữ, mức Xanh giữ nguyên.
        _sp = bool((g.get("flow_analysis") or {}).get("short_pair"))
        if indep.get("status") == "gom" and not _sp:
            reason = f"ví độc lập đang gom; dev {dev:.1f}%, bundle {bun:.1f}%"
        else:
            reason = (f"không thấy nhóm cùng chủ cầm từ {cfg.verdict_yellow_group_pct:g}% tổng cung trở lên; "
                      f"top 10 ví thật cầm {t10:.1f}%, dev {dev:.1f}%, bundle {bun:.1f}%")
    if level != "xanh":
        reason = reason[0].upper() + reason[1:]
    # v1.4.7: lý do này dùng net_pct = min(cả cửa sổ, khoảng mới nhất). Nếu cả cửa sổ KHÔNG giảm mà chỉ khoảng mới nhất
    # giảm, hoặc mức giảm chưa quá vùng nhiễu 0.15% supply, thì không nói "giảm ròng theo cả cửa sổ" (baton 31/12:
    # cả cửa sổ +1.01%, khoảng mới nhất -0.07%, mà câu sau lại ghi "không giảm ròng"). Chỉ đổi chữ, mức không đổi.
    if "số dư ví thường giảm ròng theo cả cửa sổ" in reason:
        _fix = _window_phrase_fix(g)
        if _fix:
            _old = "số dư ví thường giảm ròng theo cả cửa sổ"
            reason = reason.replace(_old, _fix, 1)
            # Giữ danh sách lý do trả về nhất quán với câu kết luận; chỉ đổi chữ.
            red = [x.replace(_old, _fix, 1) for x in red]
            yellow = [x.replace(_old, _fix, 1) for x in yellow]
    # r19: lý do "Không thấy cờ đỏ, nhưng số dư ví thường giảm ròng theo cả cửa sổ" trong khi khoảng mới nhất tăng
    # -> mở đầu nói cả hai vế kèm ngày giờ. Chỉ đổi chữ; mức Đỏ/Vàng/Xanh không đổi.
    _two = _window_down_latest_up_text(g)
    if _two and "số dư ví thường giảm ròng theo cả cửa sổ" in reason:
        reason = reason.replace("số dư ví thường giảm ròng theo cả cửa sổ", _two, 1)
    layers = layers_text(g)
    if layers:
        reason = f"{reason}. {layers}"
    line = f"{LEVEL_TEXT[level]}: {reason}."
    return {"level": level, "reason": reason, "line": line, "line_ref": f"{line} {MSG_REF}",
            "red": red, "yellow": yellow}


def _wording_pct(x):
    """v1.4.7: phần trăm có dấu cho các câu mới; giá trị rất nhỏ khác 0 không hiện thành -0.00% / +0.00%."""
    x = float(x)
    if x == 0:
        x = 0.0
    return ht.fmt_signed_pct_change(x, nd=2)


def _window_phrase_fix(g):
    """v1.4.7: cụm thay cho "số dư ví thường giảm ròng theo cả cửa sổ" khi câu đó sai với số liệu; '' nếu giữ nguyên.
    - Cả hai mức giảm (nếu có) chưa quá vùng nhiễu ORD_NET_DEADZONE_PCT -> "giảm nhẹ trong vùng nhiễu (...)".
    - Cả cửa sổ không giảm, hoặc chỉ giảm trong vùng nhiễu, mà khoảng mới nhất giảm quá vùng nhiễu -> nói theo khoảng mới nhất."""
    if not g or (g.get("flow_analysis") or {}).get("short_pair"):
        return ""
    tc = g.get("trend_ctx") or {}
    w, last = tc.get("window") or {}, tc.get("last") or {}
    wn, ln = w.get("net_pct"), last.get("net_pct")
    if wn is None:
        return ""
    dz = ht.ORD_NET_DEADZONE_PCT
    same = last.get("from") == w.get("from") or ln is None
    negs = [x for x in ((wn,) if same else (wn, ln)) if x is not None and x < 0]
    if negs and all(x >= -dz for x in negs):
        if same or ln is None or ln >= 0:
            return f"số dư ví thường giảm nhẹ trong vùng nhiễu (cả cửa sổ {_wording_pct(wn)}%)"
        if wn >= 0:
            return (f"số dư ví thường giảm nhẹ trong vùng nhiễu (khoảng mới nhất {_wording_pct(ln)}%, "
                    f"cả cửa sổ {_wording_pct(wn)}%)")
        return (f"số dư ví thường giảm nhẹ trong vùng nhiễu (cả cửa sổ {_wording_pct(wn)}%, "
                f"khoảng mới nhất {_wording_pct(ln)}%)")
    if not same and wn >= -dz and ln is not None and ln < -dz:
        latest = (f"số dư ví thường giảm ròng ở khoảng mới nhất {_short_stamp(last['from'])} -> "
                  f"{_end_stamp(last['from'], last['to'])} ({_wording_pct(ln)}%)")
        if wn < 0:
            return f"{latest}; cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu ({_wording_pct(wn)}%)"
        return f"{latest}, cả cửa sổ không giảm ({_wording_pct(wn)}%)"
    return ""


def _end_stamp(start, end):
    """r19: mốc cuối; bỏ ngày nếu cùng ngày với mốc đầu ('23/12 08:02' -> '14:28')."""
    a, b = _short_stamp(start), _short_stamp(end)
    return b.split(" ", 1)[1] if a[:5] == b[:5] and " " in b else b


def _window_down_latest_up_text(g):
    """r19: 'cả cửa sổ A -> B giảm ròng X%, còn khoảng mới nhất C -> D tăng Y%' khi số dư ví thường cả cửa sổ
    giảm ròng (< 0) nhưng khoảng mới nhất tăng (> 0). Ngược lại trả về ''."""
    if not g or (g.get("flow_analysis") or {}).get("short_pair"):
        return ""
    tc = g.get("trend_ctx") or {}
    w, last = tc.get("window") or {}, tc.get("last") or {}
    if w.get("net_pct") is None or last.get("net_pct") is None or last.get("from") == w.get("from"):
        return ""
    if not (w["net_pct"] < 0 < last["net_pct"]):
        return ""
    return (f"cả cửa sổ {_short_stamp(w['from'])} -> {_short_stamp(w['to'])} giảm ròng {w['net_pct']:+.2f}%, "
            f"còn khoảng mới nhất {_short_stamp(last['from'])} -> {_end_stamp(last['from'], last['to'])} "
            f"tăng {last['net_pct']:+.2f}%")


def _short_pair_unassessed_phrase(fa):
    """r18: cụm thay cho trạng thái biến động khi short_pair (cùng cách nói với _move_str)."""
    secs = fa.get("short_pair_seconds")
    gap = fa.get("short_pair_gap_hours", 2.0)
    when = f"hai lần quét chỉ cách {ht.format_gap(secs)}" if secs is not None else "hai lần quét quá sát nhau"
    return f"chưa xét biến động số dư ({when}, chưa đủ {gap:g} giờ để kết luận gom hay xả)"


_SHORT_MOVE_WORDS = tuple(v for k, v in MOVE_TEXT.items() if k is not None)


def _short_pair_reason_text(reason, phrase):
    """r18: đổi chữ một lý do Đỏ/Vàng khi short_pair. Chỉ thay cụm trạng thái biến động ở cuối lý do
    (", đang gom" / ", đang xả" / ", gần như đứng yên", có thể kèm ghi chú nhãn GMGN). Lý do chỉ tồn tại vì trạng thái
    biến động ("giá tăng nhưng nhóm lớn đang xả") giữ nguyên chữ để câu không sai. Các lý do khác giữ nguyên."""
    for w in _SHORT_MOVE_WORDS:
        i = reason.find(", " + w)
        if i < 0:
            continue
        tail = reason[i + 2 + len(w):]
        if tail == "" or tail.startswith(" (dựa trên nhãn GMGN)") or tail.startswith(" - dựa trên nhãn GMGN"):
            return reason[:i] + ", " + phrase + tail
    return reason


def _short_stamp(stem):
    """'2026-12-07_16-34-54+0700' -> '07/12 16:34'."""
    s = str(stem)
    try:
        d, t = s.split("_", 1)
        y, m, dd = d.split("-")
        return f"{dd}/{m} {t[:2]}:{t[3:5]}"
    except ValueError:
        return s


def layers_text(g):
    """v1.4.3: nói riêng hai lớp - nhóm/ví lớn đang gom, và phần còn lại (số dư ví thường) - kèm số cả cửa sổ
    và khoảng mới nhất, mỗi số ghi ngày. Chỉ đổi câu chữ, không đổi mức Đỏ/Vàng/Xanh."""
    if not g or g.get("complete_scans", 0) < 2:
        return ""
    if (g.get("flow_analysis") or {}).get("short_pair"):
        return ""   # r12: hai lần quét sát nhau, chưa có cửa sổ hợp lệ -> không thêm câu gom/xả theo số dư
    parts = []
    gs = [x for x in g["groups"] if x["move"]["status"] == "gom"]
    if gs:
        parts.append(f"{len(gs)} nhóm cùng chủ đang gom (cầm " + ", ".join(
            f"{x.get('accum_pct_without_transfers', x['pct']):.2f}%" for x in gs[:4])
                     + (", …" if len(gs) > 4 else "") + ")")
    fa = g.get("flow_analysis") or {}
    solo = [e for e in fa.get("accum", []) if e["kind"] == "wallet"]
    if solo:
        parts.append(f"{len(solo)} ví đứng riêng trong top đang gom")
    tc = g.get("trend_ctx") or {}
    b = tc.get("top50")
    if b and len(b.get("series_pct") or []) >= 2 and b["series_pct"][-1] > b["series_pct"][0]:
        parts.append(f"các ví đang ở hạng 1–50 tăng {b['series_pct'][0]:.2f}% -> {b['series_pct'][-1]:.2f}% "
                     f"qua {len(b['series_pct'])} lần quét")
    if tc.get("accumulator_count"):
        parts.append(f"{tc['accumulator_count']} ví gom dần")
    nets = []
    w, last = tc.get("window"), tc.get("last")
    if w and w.get("net_pct") is not None:
        nets.append(f"cả cửa sổ {_short_stamp(w['from'])} -> {_short_stamp(w['to'])}: {_wording_pct(w['net_pct'])}%")
    if last and last.get("net_pct") is not None and (not w or last.get("from") != w.get("from")):
        nets.append(f"khoảng mới nhất {_short_stamp(last['from'])} -> {_short_stamp(last['to'])}: "
                    f"{_wording_pct(last['net_pct'])}%")
    if not parts and not nets:
        return ""
    a = "Nhóm/ví lớn đang gom: " + ("; ".join(parts) if parts else "không thấy")
    if nets:
        neg = any(ht.ord_net_down((x or {}).get("net_pct")) for x in (w, last))
        word = "giảm ròng" if neg else "không giảm ròng"
        # v1.4.8: "giảm ròng" khi chỉ khoảng mới nhất giảm quá vùng nhiễu mà cả cửa sổ không giảm -> nói rõ khoảng nào
        # (Punch 02/01: "Số dư ví thường giảm ròng (cả cửa sổ ...: +0.46%; khoảng mới nhất ...: -0.84%)").
        if (neg and w and last and last.get("from") != w.get("from") and w.get("net_pct") is not None
                and last.get("net_pct") is not None and w["net_pct"] >= -ht.ORD_NET_DEADZONE_PCT and ht.ord_net_down(last["net_pct"])):
            word = ("giảm ròng ở khoảng mới nhất, cả cửa sổ không giảm" if w["net_pct"] >= 0
                    else "giảm ròng ở khoảng mới nhất, cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu")
        a += ". Số dư ví thường " + word + " (" + "; ".join(nets) + " supply)"
    return a


# ============================================================
# Gộp lại cho một token
# ============================================================
def _short_pair_seconds(entries, cfg):
    """v1.4.3 r12: có >= 2 ảnh chụp ĐỦ nhưng KHÔNG có cặp cách nhau >= CHAIN_MIN_GAP_HOURS (tính từ ảnh hiện tại)
    -> _chain_snaps dùng 2 ảnh đủ gần nhất, tức hai lần quét quá sát nhau để so số dư.
    Trả về số giây giữa 2 ảnh đủ gần nhất (có thể None nếu thiếu giờ), hoặc None nếu không rơi vào trường hợp này."""
    if not entries or entries[-1][1].get("complete") is not True:
        return None, False
    comp = [(n, sn) for n, sn in entries if sn.get("complete") is True]
    if len(comp) < 2:
        return None, False
    chain = ht.select_chain(comp, cfg.chain_min_gap_hours * 3600.0, max(3, cfg.chain_max_snapshots))
    if len(chain) >= 2:
        return None, False
    t0, t1 = ht.snapshot_time(comp[-2][1]), ht.snapshot_time(comp[-1][1])
    return ((t1 - t0).total_seconds() if t0 and t1 else None), True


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


GMGN_SAVED_FILE = "gmgn_holders_latest.json"
GMGN_SAVED_WARN_AGE = 24 * 3600        # dùng lại danh sách đã lưu cũ hơn 24 giờ -> cảnh báo
GMGN_SAVED_MAX_AGE = 7 * 86400         # cũ hơn 7 ngày -> không dùng
GMGN_SAVED_BASE_KEYS = ("funder", "funder_name", "maker_tags", "tags", "start", "pool", "src")


def save_gmgn_holders(token_dir, gm, scan_name):
    """v1.4.3: lưu danh sách holder GMGN đã dùng để gắn nhãn (chỉ các trường cần thiết), để lần phát lại
    ngoại tuyến sau này vẫn có nhãn. Lỗi ghi file không được làm hỏng lần quét."""
    try:
        keys = GMGN_SAVED_BASE_KEYS + FLOW_KEYS + ("has_flow",)
        rows = {w: {k: i.get(k) for k in keys if k in i} for w, i in gm.items()}
        save_json(Path(token_dir) / GMGN_SAVED_FILE,
                  {"scan": scan_name, "saved_at": time.time(), "n_rows": len(rows), "holders": rows})
    except Exception:  # noqa: BLE001
        pass


def _stamp_local(ts):
    try:
        return datetime.fromtimestamp(float(ts)).astimezone().strftime("%d/%m/%Y %H:%M")
    except (TypeError, ValueError, OSError):
        return "?"


def _saved_age_text(fa):
    at = fa.get("gmgn_saved_at")
    if not isinstance(at, (int, float)):
        return " Ngày lưu: không rõ."
    age = time.time() - at
    t = f" Ngày lưu: {_stamp_local(at)} ({_dur(age)} trước)."
    if age > GMGN_SAVED_WARN_AGE:
        t += " ⚠️ Danh sách đã lưu cũ hơn 24 giờ: nhãn GMGN có thể không còn đúng với hiện tại."
    return t


def load_gmgn_holders(token_dir):
    d = load_json(Path(token_dir) / GMGN_SAVED_FILE, {})
    if not isinstance(d, dict) or not isinstance(d.get("holders"), dict) or not d["holders"]:
        return None, None, None
    return d["holders"], d.get("scan"), d.get("saved_at")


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
    gm_saved_from = None
    gm_saved_at = None
    gm_saved_too_old = None
    gm_live = gm is not None
    if gm:
        save_gmgn_holders(token_dir, gm, entries[-1][0])
    else:
        # v1.4.3: GMGN không trả danh sách lần này -> dùng danh sách đã lưu lần trước (nếu có), có ghi rõ.
        saved, saved_scan, saved_at = load_gmgn_holders(token_dir)
        age = (time.time() - float(saved_at)) if isinstance(saved_at, (int, float)) else None
        if saved and age is not None and age <= GMGN_SAVED_MAX_AGE:
            gm, gm_saved_from = saved, saved_scan
            gm_saved_at = saved_at
        elif saved:
            gm_saved_too_old = saved_at if age is not None else "unknown"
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
    # v1.4.8: ví dev/team NGOÀI top-K đã bán hết (về 0) không còn trong real_set lẫn top_prev, nên bị rơi khỏi nhóm
    # dev/team và phần giảm của nó bị mất (Punch 02/01: 8BoN…uCjY, hạng #67 lần trước, bán sạch -0.33% supply,
    # nhóm dev/team vẫn ghi "đang gom ... khoảng mới nhất +0.00%"). Các ví này được gom ở dưới (sau khi đã có nguồn
    # nạp) từ mọi ảnh chụp ĐỦ trong cửa sổ so sánh, và CHỈ gắn vào nhóm / tập dev để tính biến động; danh sách
    # `wallets` dùng để gom nhóm giữ nguyên như v1.4.7 (không đổi fanout, không nối nhóm).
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
    data_ok = gm_live or (bool(top_now) and known_funders * 2 >= len(top_now))
    gmgn_stop = getattr(getattr(getter, "breaker", None), "stop", None)

    snaps = _chain_snaps(entries, cfg)
    starts = [i["start"] for i in info.values() if isinstance(i, dict) and i.get("start")]
    t0 = min(starts) if starts else None
    groups = build_groups(wallets, info, creators, labels, dev_wallets, cfg, t0)
    bal_now = {w: int(cur["holders"].get(w, 0)) for w in wallets}
    dev, bundle = split_dev_bundle(wallets, info, creators, dev_wallets, groups, bal_now, supply, t0, cfg)
    grouped = set().union(*[set(x["members"]) for x in groups]) if groups else set()

    # v1.4.8: một cửa sổ S = _chain_snaps cho cả thoát ví dev/team, phát hiện chuyển ví, và tính biến động.
    window_transfers = _window_transfers(snaps, exclusions, supply, cfg)
    ex_snaps = set(ex)
    for sn in snaps:
        ex_snaps.update(sn.get("excluded_owners", []))
    real_filter = lambda w: _is_real_holder_addr(w, ex_snaps, labels, info, program_owned)  # noqa: E731
    valid_out_transfers = [t for t in window_transfers if real_filter(t["to"])]
    exited_dev = _exited_dev_wallets(snaps, cur, ex, labels, info, program_owned, creators, dev_wallets, real_set)
    # Ví đã nằm trong bất kỳ nhóm nào của v1.4.7 không gắn lại; ví dev ngoài nhóm vẫn có thể gắn vào nhóm dev khớp.
    attach, unattached_exited = _attach_exited_to_dev_groups(
        groups, [w for w in exited_dev if w not in grouped], info, creators, labels, snaps, valid_out_transfers)
    dev_all_set = dev | set(exited_dev)
    dev_mv_members = sorted(dev_all_set)
    db = dev | bundle
    db_mv_members = sorted(db | set(exited_dev))

    for gr in groups:
        gr["pct"] = ht.pct_of_supply(sum(bal_now.get(w, 0) for w in gr["members"]), supply)
        gr["holding"] = sum(1 for w in gr["members"] if bal_now.get(w, 0) > 0)
        att = attach.get(id(gr), [])
        if att:
            gr["exited_attached"] = list(att)
        mv_members = sorted(set(gr["members"]) | set(att))
        gr["move"] = movement_with_transfers(
            mv_members, snaps, supply, cfg, valid_out_transfers,
            real_filter=real_filter,
            set_kind=("dev_group" if gr["kind"] == "dev" else "group"),
            dev_set=(dev_all_set if gr["kind"] == "dev" else None),
        )
    groups.sort(key=lambda x: (-x["pct"], x["members"][0]))
    # v1.4.3: lịch sử GMGN được tra cho nhóm/ví ĐANG GOM trước, rồi mới tới các nhóm lớn nhất (thứ tự cũ).
    # Vẫn chung hạn mức TRACK_MAX_LOOKUPS.
    budget = [cfg.track_max_lookups]
    indep = [w for w in top_now if w not in grouped and w not in db]
    local = local_history(cfg, symbol, sorted(grouped | set(top_now)))
    flow = dict(gm or {})
    flow_saved_from = gm_saved_from
    lookup_order_log = []

    def _lookup(order):
        picks = []
        for e in order:
            ms = sorted(e["members"], key=lambda w: (-bal_now.get(w, 0), w))[:cfg.track_wallets_per_group]
            lookup_order_log.append(ms)
            picks += ms
        return fetch_wallet_stats(picks, cfg, getter, budget) if picks else {}

    # Ví thật trong top không thuộc nhóm nào (kể cả ví dev/bundle đứng riêng) đều được gắn nhãn.
    solo = [w for w in top_now if w not in grouped]
    solo_kind = {w: ("Ví bundle/sniper" if w in bundle else "Ví dev") for w in solo if w in db}
    # v1.4.6/v1.4.8: dùng lại window_transfers đã tính một lần ở trên; ví nhận nghi chuyển không tính là gom.
    fa = analyze_flow({"groups": groups}, cfg, cur, flow, len(flow), solo, snaps, _lookup, local, dev_wallets,
                      solo_kind, history=[sn for _, sn in entries], transfers=window_transfers,
                      out_transfers=valid_out_transfers, real_filter=real_filter, dev_all_set=dev_all_set)
    # v1.4.3 r12: hai lần quét ĐỦ sát nhau (< CHAIN_MIN_GAP_HOURS) và chưa có cặp cách đủ xa -> gom/xả và tiềm năng
    # theo nhãn GMGN như lần quét đầu, không kết luận theo so sánh số dư của khoảng ngắn.
    sp_secs, sp = _short_pair_seconds(entries, cfg)
    fa["short_pair"] = bool(sp and len(snaps) >= 2)
    fa["short_pair_seconds"] = sp_secs if fa["short_pair"] else None
    fa["short_pair_gap_hours"] = cfg.chain_min_gap_hours
    if fa["short_pair"]:
        _use_gmgn_basis_for_short_pair(fa, fa["stats"], local, dev_wallets, cfg, cur, history=[sn for _, sn in entries],
                                       flow=flow)
    for e in fa["entities"]:
        e.pop("_transfer_ctx", None)
    if not data_ok and not groups:
        # r21: thiếu dữ liệu nguồn tiền / bundle và không gộp được nhóm nào -> không gọi ví đứng riêng là
        # "độc lập" (chưa xét được nhóm). Nếu vẫn gộp được nhóm (ví dụ từ danh sách GMGN đã lưu) thì giữ chữ cũ.
        # Chỉ đổi tên hiển thị, sau khi đã sắp xếp/đánh giá; thứ tự và kết quả không đổi.
        for e in fa["entities"]:
            if e.get("kind") == "wallet" and str(e.get("name", "")).startswith(SOLO_NAME + " "):
                e["name"] = SOLO_NAME_UNKNOWN + e["name"][len(SOLO_NAME):]
        fa["solo_unknown"] = True
    stats = fa.pop("stats")
    fa["lookup_order"] = lookup_order_log
    fa["gmgn_saved_from"] = flow_saved_from
    fa["gmgn_saved_at"] = gm_saved_at
    fa["gmgn_saved_too_old"] = gm_saved_too_old
    for e in fa["entities"]:
        ms = sorted(e["members"], key=lambda w: (-bal_now.get(w, 0), w))[:cfg.track_wallets_per_group]
        if any(classify_wallet(stats.get(w), cfg) for w in ms):
            continue
        asked = [w for w in ms if w in stats]
        if any(stats.get(w) for w in asked):
            why = "GMGN có số liệu ví nhưng quá ít giao dịch trong 30 ngày để đánh giá"
        elif not asked:
            why = ("không tra được (hết hạn mức tra GMGN TRACK_MAX_LOOKUPS, hoặc GMGN đang tắt)" if budget[0] <= 0 or getter is None
                   else "không được tra")
        else:
            why = "GMGN không trả số liệu ví (lỗi, bị chặn hoặc ví không có dữ liệu)"
        e["no_history_reason"] = why
        if e["kind"] == "group":
            groups[e["idx"]]["no_history_reason"] = why
    looked_ids = {e["idx"] for e in fa["accum"] if e["kind"] == "group"}
    for e in fa["accum"]:   # lý do thiếu lịch sử chỉ biết sau khi tra xong
        pot = e.get("potential") or {}
        if pot.get("status") == "chua_du" and e.get("no_history_reason") and e["no_history_reason"] not in pot["notes"]:
            pot["notes"].append(e["no_history_reason"])
    for n, gr in enumerate(groups):
        ok = n < cfg.track_max_groups or n in looked_ids
        gr["track"] = track_record(gr, bal_now, stats, local, dev_wallets, cfg) if ok else \
            {"status": "chua_du", "display_status": "chua_du", "display_label": TRACK_TEXT["chua_du"], "checked": 0,
             "notes": ["không tra (vượt giới hạn số nhóm được tra)"]}
    all_sorted = sorted(((w, int(v)) for w, v in cur["holders"].items()), key=lambda kv: (-kv[1], kv[0]))
    pc = lambda ws: ht.pct_of_supply(sum(bal_now.get(w, 0) for w in ws), supply)  # noqa: E731
    return {
        "data_ok": data_ok, "gmgn_ok": gm_live, "gmgn_stop": gmgn_stop,
        "complete": cur.get("complete") is True,
        "incomplete_reason": cur.get("incomplete_reason"),   # v1.4.3 r9: chỉ để in dòng lưu ý
        "real_count": len(real), "removed": removed, "removed_total": sum(removed.values()),
        "top10_raw_pct": top_pct(all_sorted, 10, supply),
        "top10_real_pct": top_pct(real, 10, supply), "top_k": k,
        "topk_real_pct": top_pct(real, k, supply),
        "dev_count": sum(1 for w in dev if bal_now.get(w, 0) > 0), "dev_pct": pc(dev),
        "dev_move": movement_with_transfers(
            dev_mv_members, snaps, supply, cfg, valid_out_transfers,
            real_filter=real_filter, set_kind="dev", dev_set=dev_all_set,
            unattached_set=set(unattached_exited),
        ),
        "bundle_count": sum(1 for w in bundle if bal_now.get(w, 0) > 0), "bundle_pct": pc(bundle),
        "bundle_move": movement(sorted(bundle), snaps, supply, cfg),
        "bundle_first_seconds": cfg.bundle_first_seconds, "bundle_min_hold_pct": cfg.bundle_min_hold_pct,
        "devbundle_count": sum(1 for w in db if bal_now.get(w, 0) > 0), "devbundle_pct": pc(db),
        "devbundle_move": movement_with_transfers(
            db_mv_members, snaps, supply, cfg, valid_out_transfers,
            real_filter=real_filter, set_kind="devbundle", dev_set=dev_all_set,
        ),
        "independent_move": _independent_move(indep, snaps, supply, cfg, window_transfers),
        "creator_exited": len(creator_exited), "creator_count": len(creators),
        "groups": groups, "known_funders": known_funders, "helius_funder_lookups": helius_used,
        "helius_cached_skips": skipped_cached,
        "gmgn_wallet_lookups": cfg.track_max_lookups - budget[0],
        "complete_scans": len(snaps) if snaps else (1 if cur.get("complete") is True else 0),
        "flow_analysis": fa, "gmgn_saved_from": gm_saved_from,
    }



# ============================================================
# v1.4.3: gom / xả ngay ở lần quét đầu (số liệu GMGN token_holders đã tải sẵn, 0 credit Helius thêm)
# ============================================================
FLOW_KEYS = ("buy_amount_cur", "sell_amount_cur", "buy_tx_count_cur", "sell_tx_count_cur",
             "sell_amount_percentage", "history_transfer_in_amount", "history_transfer_out_amount",
             "last_active_timestamp")
FLOW_SOLD_MIN = 0.10        # sell_amount_percentage >= 0.10 (tức 10%, GMGN trả dạng phân số 0..1) -> "đã bán bớt"
FLOW_OUT_MIN = 0.30         # chuyển đi >= 30% lượng đã mua -> "đã mua rồi chuyển bớt đi"
FLOW_TEXT = {
    "nhan_chuyen": "nhận chuyển vào, không tự mua",
    "chu_yeu_chuyen_vao": "chủ yếu nhận chuyển vào",
    "ban_bot": "đã bán bớt",
    "chuyen_di": "đã mua rồi chuyển bớt đi",
    "mua_them": "mua thêm",
    "chua_ban": "đã mua và chưa bán",
    "chua_ro": "chưa rõ",
    "chua_du_nhom": "GMGN chỉ có một phần ví của nhóm: chưa đủ để gắn nhãn nhóm",
}
FLOW_ACCUM = ("mua_them", "chua_ban")


def _flow_num(x):
    """Số không âm từ GMGN; thiếu / sai / âm / NaN -> None (chưa rõ)."""
    if isinstance(x, bool) or x is None:
        return None
    v = _num(x)
    return v if v is not None and v >= 0 else None


def parse_flow(h):
    """Các trường mua/bán/chuyển của một dòng token_holders GMGN (đọc thận trọng)."""
    out = {k: _flow_num(h.get(k)) for k in FLOW_KEYS}
    out["has_flow"] = any(k in h for k in FLOW_KEYS[:7])
    return out


def flow_label(f):
    """Nhãn gom/xả theo GMGN cho một ví (hoặc tổng của một nhóm). f: dict số liệu, None = thiếu.
    Trả về {code, text, sold_pct, out_ratio, ...}. Thứ tự xét:
      1. buy = 0 và nhận chuyển vào > 0          -> nhận chuyển vào, không tự mua (không bao giờ là gom)
      2. đã bán >= 10%                          -> đã bán bớt
      3. đã mua, bán < 10%, chuyển đi >= 30% lượng đã mua -> đã mua rồi chuyển bớt đi
      4. đã mua, bán ít, chuyển đi ít, >= 2 lần mua -> mua thêm
      5. đã mua, bán ít, chuyển đi ít, 1 lần mua    -> đã mua và chưa bán
      6. còn lại / thiếu số liệu                 -> chưa rõ
    """
    f = f or {}
    buy, sell = f.get("buy_amount_cur"), f.get("sell_amount_cur")
    nbuy, tin, tout = f.get("buy_tx_count_cur"), f.get("history_transfer_in_amount"), f.get("history_transfer_out_amount")
    sp = f.get("sell_amount_percentage")
    sold = sp
    if sold is None and sell is not None and buy:
        sold = sell / buy
    out_ratio = (tout / buy) if (tout is not None and buy) else None
    res = {"sold_pct": sold * 100 if sold is not None else None,
           "out_ratio": out_ratio, "buy": buy, "sell": sell, "n_buy": nbuy, "tin": tin, "tout": tout}
    code = "chua_ro"
    if sold is not None and sold >= FLOW_SOLD_MIN and ((buy or 0) > 0 or (tin or 0) > 0):
        # v1.4.3 r6: đã bán >= 10% được xét TRƯỚC các quy tắc nhận chuyển vào, để không che việc đã bán
        code = "ban_bot"
    elif buy is not None and buy == 0 and tin is not None and tin > 0:
        code = "nhan_chuyen"
    elif buy is not None and buy > 0 and tin is not None and tin > 0 and tin >= buy:
        # v1.4.3 r4: tự mua ít hơn hoặc bằng lượng nhận chuyển vào -> không coi là tự mua / gom
        code = "chu_yeu_chuyen_vao"
    elif buy is not None and buy > 0 and sold is not None:
        if sold >= FLOW_SOLD_MIN:
            code = "ban_bot"
        elif tout is not None:
            if out_ratio is not None and out_ratio >= FLOW_OUT_MIN:
                code = "chuyen_di"
            elif nbuy is not None and nbuy >= 2:
                code = "mua_them"
            elif nbuy is not None and nbuy >= 1:
                code = "chua_ban"
    res["code"] = code
    res["text"] = FLOW_TEXT[code]
    return res


def sum_flow(members, flow):
    """Cộng số liệu GMGN của các thành viên CÓ trong danh sách GMGN. Trường nào thiếu ở một thành viên thì tổng
    trường đó là None (chưa rõ). sell_amount_percentage của nhóm = tổng đã bán / (tổng đã mua + tổng nhận chuyển vào) (không cộng % lại).
    Trả về (dict tổng | None, số thành viên có trong danh sách)."""
    cov = [flow[w] for w in members if w in flow and flow[w].get("has_flow")]
    if not cov:
        return None, 0
    tot = {}
    for k in ("buy_amount_cur", "sell_amount_cur", "buy_tx_count_cur", "sell_tx_count_cur",
              "history_transfer_in_amount", "history_transfer_out_amount"):
        vals = [c.get(k) for c in cov]
        tot[k] = sum(vals) if all(v is not None for v in vals) else None
    if len(cov) == 1:
        tot["sell_amount_percentage"] = cov[0].get("sell_amount_percentage")
    elif tot["sell_amount_cur"] is not None and tot["buy_amount_cur"] and tot["history_transfer_in_amount"] is not None \
            and tot["buy_amount_cur"] + tot["history_transfer_in_amount"] > 0:
        # mẫu số = đã mua + nhận chuyển vào (khớp cách GMGN tính cho phần lớn ví có nhận chuyển vào)
        tot["sell_amount_percentage"] = tot["sell_amount_cur"] / (tot["buy_amount_cur"]
                                                                  + tot["history_transfer_in_amount"])
    else:
        tot["sell_amount_percentage"] = None
    starts = [c.get("start") for c in cov if c.get("start")]
    tot["start"] = min(starts) if starts else None
    tot["has_flow"] = True
    return tot, len(cov)


def _fmt_amt(x):
    if x is None:
        return "?"
    for div, suf in ((1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(x) >= div:
            return f"{x / div:.2f}{suf}"
    return f"{x:.0f}"


def _dur(seconds):
    if seconds is None or seconds < 0:
        return "?"
    d = seconds / 86400
    if d >= 1:
        return f"{d:.1f} ngày"
    h = seconds / 3600
    return f"{h:.1f} giờ" if h >= 1 else f"{seconds / 60:.0f} phút"


def out_ratio_text(lab):
    """r11: phần trăm 'đã chuyển đi' đi kèm nhãn GMGN. Khi chuyển đi > 100% lượng đã mua (ví chủ yếu nhận token
    chuyển vào, tự mua rất ít), so với lượng đã mua CỘNG nhận chuyển vào nếu tỷ lệ đó <= 100%; nếu không thì bỏ
    phần trăm. Chỉ đổi chữ, không đổi nhãn gom/xả. Trả về '' khi không ghi phần trăm."""
    r = lab.get("out_ratio")
    if r is None:
        return ""
    if r <= 1:
        return f"{r * 100:.0f}% lượng đã mua"
    tout, buy, tin = lab.get("tout"), lab.get("buy"), lab.get("tin")
    if tout is not None and (tin or 0) > 0 and (buy or 0) + (tin or 0) > 0:
        rr = tout / ((buy or 0) + tin)
        if rr <= 1:
            return f"{rr * 100:.0f}% lượng đã mua cộng nhận chuyển vào"
    return ""


def flow_detail(lab):
    """Lý do bằng số đi kèm nhãn GMGN."""
    if not lab or lab.get("code") is None:
        return ""
    parts = []
    code = lab["code"]
    if code == "nhan_chuyen":
        parts.append(f"mua 0, nhận chuyển vào {_fmt_amt(lab.get('tin'))}")
    elif code == "chu_yeu_chuyen_vao":
        nb = f" ({lab['n_buy']:.0f} lần)" if lab.get("n_buy") is not None else ""
        parts.append(f"tự mua {_fmt_amt(lab.get('buy'))}{nb}, nhận chuyển vào {_fmt_amt(lab.get('tin'))}")
        if lab.get("sold_pct") is not None:
            parts.append(f"đã bán {lab['sold_pct']:.1f}%")
    else:
        if lab.get("buy") is not None:
            nb = f" ({lab['n_buy']:.0f} lần)" if lab.get("n_buy") is not None else ""
            parts.append(f"đã mua {_fmt_amt(lab['buy'])}{nb}")
        if lab.get("sold_pct") is not None:
            parts.append(f"đã bán {lab['sold_pct']:.1f}%")
        if code == "ban_bot" and lab.get("tin"):
            parts.append(f"nhận chuyển vào {_fmt_amt(lab['tin'])}")
        if lab.get("tout"):
            rt = out_ratio_text(lab)
            parts.append(f"đã chuyển đi {_fmt_amt(lab['tout'])}" + (f" ({rt})" if rt else ""))
    if code == "chuyen_di" and lab.get("out_ratio") is not None and not lab.get("tout"):
        rt = out_ratio_text(lab)
        parts.append(f"đã chuyển đi {rt}" if rt else "đã chuyển đi nhiều hơn lượng đã mua")
    return ", ".join(parts)


def flow_text(lab, outside_n=None):
    """Chữ nhãn; với 'đã mua rồi chuyển bớt đi' luôn kèm 'đã chuyển đi X% lượng đã mua'. Giữ chữ 'chuyển',
    không gọi là 'xả' (token có thể đã sang ví khác của cùng chủ)."""
    if not lab or lab.get("code") is None:
        return f"chưa rõ (ngoài danh sách GMGN ({outside_n} ví đầu))" if outside_n else "chưa rõ"
    t = lab["text"]
    if lab["code"] == "chuyen_di" and lab.get("out_ratio") is not None:
        rt = out_ratio_text(lab)
        t += f" (đã chuyển đi {rt})" if rt else " (đã chuyển đi nhiều hơn lượng đã mua)"
    return t


def _agree(scan_status, code):
    """So nhãn GMGN với kết quả so sánh số dư: True khớp, False lệch, None không so được."""
    if scan_status is None or code in (None, "chua_ro", "chua_du_nhom"):
        return None
    if scan_status == "gom":
        return code in FLOW_ACCUM
    if scan_status == "xa":
        return code == "ban_bot"
    return None


def _scan_time(snap):
    try:
        return datetime.fromisoformat(str(snap.get("timestamp_utc"))).timestamp()
    except (TypeError, ValueError):
        return None


HOLD_LONG_SECONDS = 7 * 86400   # giữ từ 7 ngày trở lên -> "giữ lâu"
SOLD_FROM_PEAK_MIN = 10.0       # giảm >= 10% so với đỉnh trong các lần quét đã lưu -> "đã bán bớt X% từ đỉnh"


def coin_behavior(members, history, cur, flow):
    """Hành vi trên CHÍNH coin này, chỉ từ dữ liệu đã lưu (không cần số liệu ví 30 ngày của GMGN):
    - thời gian giữ: từ start_holding_at của GMGN nếu có, không thì từ lần quét ĐỦ dữ liệu đầu tiên mà ví/nhóm còn giữ
      (khi đó chỉ biết là "ít nhất" bấy lâu);
    - % đã bán từ đỉnh: đỉnh = số dư lớn nhất của ví/nhóm trong các lần quét ĐỦ dữ liệu đã lưu (kể cả lần này),
      so với số dư hiện tại.
    history: list ảnh chụp cũ -> mới (gồm ảnh hiện tại)."""
    members = list(members)
    comp = [sn for sn in history if sn.get("complete") is True]
    if not comp or comp[-1] is not cur:
        comp = [sn for sn in comp if sn is not cur] + [cur]
    series = [sum(int(sn["holders"].get(w, 0) or 0) for w in members) for sn in comp]
    now_bal = series[-1]
    peak = max(series) if series else now_bal
    sold_peak = (peak - now_bal) / peak * 100 if peak > 0 else None
    now_ts = _scan_time(cur)
    starts = [(flow.get(w) or {}).get("start") for w in members]
    starts = [x for x in starts if x]
    held, atleast = None, False
    if starts and now_ts:
        held = now_ts - min(starts)
    else:
        first = next((sn for sn, v in zip(comp, series) if v > 0), None)
        t = _scan_time(first) if first else None
        if t and now_ts:
            held, atleast = now_ts - t, True
    return {"held_s": held if held is None or held >= 0 else None, "held_atleast": atleast,
            "sold_from_peak_pct": sold_peak, "scans": len(comp)}


def behavior_notes(b, gmgn_sold_pct=None):
    notes = []
    if not b:
        return notes
    gmgn_sold = gmgn_sold_pct is not None and gmgn_sold_pct >= FLOW_SOLD_MIN * 100
    if b.get("held_s") is not None:
        if b["held_atleast"] and b["held_s"] < 3600:
            notes.append("mới thấy giữ từ lần quét này")
        elif b["held_atleast"]:
            notes.append(f"giữ ít nhất {_dur(b['held_s'])} (từ lần quét đã lưu đầu tiên)")
        else:
            notes.append(f"giữ {_dur(b['held_s'])} (theo GMGN)")
    sp = b.get("sold_from_peak_pct")
    if sp is not None and b.get("scans", 0) >= 2:
        notes.append(f"đã giảm {sp:.1f}% so với đỉnh trong {b['scans']} ảnh chụp ĐỦ dữ liệu đã lưu "
                     f"(kể cả các lần quét sát nhau)")
    # nhận xét hành vi chỉ khi rõ ràng; không suy ra lịch sử lời/lỗ
    if sp is not None and b.get("scans", 0) >= 2 and sp >= SOLD_FROM_PEAK_MIN:
        notes.append(f"hành vi: đã bán bớt {sp:.1f}% từ đỉnh")
    elif (sp is not None and sp < SOLD_FROM_PEAK_MIN and b.get("held_s") is not None
          and b["held_s"] >= HOLD_LONG_SECONDS):
        if gmgn_sold:
            # GMGN ghi đã bán >= 10% trên coin này: không được nói "chưa bán"
            notes.append(f"hành vi: giữ lâu, nhưng GMGN ghi đã bán {gmgn_sold_pct:.1f}% trên coin này")
        else:
            notes.append("hành vi: giữ lâu, chưa bán" if sp < 0.5
                         else f"hành vi: giữ lâu, chỉ giảm {sp:.1f}% từ đỉnh")
    return notes


def _usd_signed(x):
    # r12: số khác 0 nhưng làm tròn thành 0 -> ghi thêm số lẻ, để không thành "-$0 (lỗ)".
    if x and round(abs(x)) == 0:
        txt = f"{abs(x):,.2f}"
        if float(txt.replace(",", "")) == 0:
            txt = f"{abs(x):,.4f}".rstrip("0")
        txt = txt.rstrip(".")
        if float(txt.replace(",", "") or 0) == 0:
            return ("+" if x > 0 else "-") + "<$0.01"
        return ("+" if x > 0 else "-") + "$" + txt
    return ("+" if x > 0 else "-" if x < 0 else "") + "$" + f"{abs(x):,.0f}"


def per_wallet_history(members, bal, stats, cfg):
    """Lời/lỗ đã chốt 30 ngày của từng ví (chỉ để hiển thị ở phần tiềm năng, KHÔNG dùng cho kết luận).
    Khi GMGN không có tỷ lệ thắng thì xét lời/lỗ theo lời/lỗ đã chốt và nói rõ căn cứ đó."""
    picked = sorted(members, key=lambda w: (-bal.get(w, 0), w))[:cfg.track_wallets_per_group]
    items, missing_wr, judged = [], False, []
    for w in picked:
        st = stats.get(w)
        if not st:
            continue
        prof, wr = st.get("realized_profit_30d"), st.get("winrate")
        if prof is None and wr is None:
            continue
        txt = f"{short(w)} {_usd_signed(prof)}" if prof is not None else f"{short(w)} lời/lỗ đã chốt chưa rõ"
        if wr is None:
            missing_wr = True
            if prof is not None:
                judged.append(prof)
                txt += " (lời)" if prof >= PROFIT_MIN_USD else " (lỗ)" if prof <= -PROFIT_MIN_USD else ""
        elif prof is not None:
            judged.append(prof if classify_wallet(st, cfg) == "loi" else (prof if prof < 0 else 0))
        items.append(txt)
    if not items:
        return {"text": "", "basis": None, "missing_wr": False, "profits": []}
    text = "GMGN 30 ngày, lời/lỗ đã chốt từng ví: " + ", ".join(items)
    if missing_wr:
        text += "; GMGN không có tỷ lệ thắng"
        if judged:
            text += ", nên xét lời/lỗ theo lời/lỗ đã chốt"
    profits = [st.get("realized_profit_30d") for w in picked if (st := stats.get(w))
               and st.get("realized_profit_30d") is not None]
    return {"text": text, "basis": "realized" if missing_wr else "winrate", "missing_wr": missing_wr,
            "profits": profits}


def _potential(ent, stats, local, dev_wallets, cfg, now_ts):
    """Tiềm năng của một nhóm/ví đang gom: lịch sử GMGN 30 ngày (track_record sẵn có) + hành vi trên coin này."""
    members = ent["members"]
    bal = ent.get("_bal") or {}
    tr = track_record({"members": members}, bal, stats, local, dev_wallets, cfg)
    notes = [n for n in tr["notes"] if n != "chưa đủ dữ liệu"]
    pw = per_wallet_history(members, bal, stats, cfg)
    ent["per_wallet"] = pw
    notes = [n for n in notes if not n.startswith("GMGN 30 ngày")]
    if pw["text"]:
        notes.insert(0, pw["text"])
    lab = ent.get("flow") or {}
    if lab.get("sold_pct") is not None:
        notes.append(f"GMGN: đã bán {lab['sold_pct']:.1f}% trên coin này")
    notes += behavior_notes(ent.get("behavior"), lab.get("sold_pct"))
    # r5: dùng nhãn hiển thị chung với phần nhóm cũ (track_record.display_status)
    status = tr.get("display_status", tr["status"])
    if status == "chua_du":
        notes.insert(0, "lịch sử lời/lỗ: chưa đủ dữ liệu")
        if ent.get("no_history_reason"):
            notes.append(ent["no_history_reason"])
    elif tr.get("few_trades_basis") and ent.get("no_history_reason"):
        # r11: nhãn đã xét theo lời/lỗ đã chốt, vẫn ghi rõ ví ít giao dịch trong 30 ngày
        notes.append(ent["no_history_reason"])
    if status in ("tiem_nang", "trung_tinh") and lab.get("code") == "ban_bot":
        notes.append("lưu ý: GMGN ghi đã bán bớt trên coin này")
    label = TRACK_TEXT[status]
    if status == "trung_tinh":
        label = lean_label(pw.get("profits")) or label
    return {"status": status, "label": label, "notes": notes, "checked": tr["checked"]}


# r21: tên ví đứng riêng trong top; khi data_ok=False (thiếu nguồn tiền / bundle) dùng tên thứ hai.
SOLO_NAME = "Ví độc lập"
SOLO_NAME_UNKNOWN = "Ví chưa rõ nhóm"
MSG_DATA_MISSING = "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu)"
# r22: phần biến động số dư khi chưa có cặp lần quét ĐỦ; gộp vào một ngoặc với MSG_DATA_MISSING.
MSG_MOVE_NO_PAIR = "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"
MSG_DATA_MISSING_NO_PAIR = "chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu; chưa có cặp lần quét ĐỦ dữ liệu để so)"


def _missing_with_move(missing_txt, move_txt):
    """r22: dòng Dev / Bundle / Dev + bundle. Khi phần số là 'chưa rõ (nguồn tiền / bundle chưa đủ dữ liệu)'
    và phần biến động là 'chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)' thì gộp thành một ngoặc.
    Biến động khác (đang gom/xả, chưa xét biến động số dư...) thì giữ nguyên như cũ. Chỉ đổi chữ."""
    if missing_txt == MSG_DATA_MISSING and move_txt == MSG_MOVE_NO_PAIR:
        return MSG_DATA_MISSING_NO_PAIR
    return f"{missing_txt}, {move_txt}"



def _window_transfers(snaps, exclusions, supply, cfg):
    """Nghi chuyển ví (v1.4.6) trong cửa sổ so sánh; cùng cách tính như analyze_trend."""
    if len(snaps) < 2:
        return []
    tex = set(exclusions or ())
    for sn in snaps:
        tex.update(sn.get("excluded_owners", []))
    return ht.transfers_across_window(ht.ordinary_view(snaps, tex, supply, cfg.suspect_pct), supply)


def _exited_dev_wallets(snaps, cur, ex, labels, info, program_owned, creators, dev_wallets, real_set):
    """v1.4.8: ví dev/team (ví tạo token, ví được ví tạo token nạp SOL, ví dev-tracer — đúng định nghĩa split_dev_bundle)
    còn giữ > 0 ở ít nhất một ảnh chụp ĐỦ trong cửa sổ được chọn S = _chain_snaps[:-1], nhưng ở ảnh hiện tại đã về 0
    (hoặc vắng). Chỉ đọc tập ứng viên từ creators / dev_wallets / info đã gộp (không quét lại toàn bộ 30k holder).
    Áp dụng cùng bộ lọc real_holder_view và loại trừ mọi excluded_owners trong S. Trả về list đã sắp xếp."""
    snaps_c = [x for x in snaps if x.get("complete") is True]
    if len(snaps_c) < 2 or cur.get("complete") is not True:
        return []
    ex_all = set(ex)
    for sn in snaps_c:
        ex_all.update(sn.get("excluded_owners", []))
    cands = set(creators) | set(dev_wallets) | {
        w for w, d in (info or {}).items()
        if isinstance(d, dict) and d.get("funder") in creators
    }
    out = []
    for w in cands:
        if w in real_set:
            continue
        if int(cur["holders"].get(w, 0) or 0) > 0:
            continue
        if not _is_real_holder_addr(w, ex_all, labels, info, program_owned):
            continue
        if any(int(sn["holders"].get(w, 0) or 0) > 0 for sn in snaps_c[:-1]):
            out.append(w)
    return sorted(out)


def _attach_exited_to_dev_groups(groups, exited, info, creators, labels, snaps, valid_transfers):
    """v1.4.8: gắn mỗi ví dev/team đã thoát vào tối đa MỘT nhóm dev hiện có (kind=='dev'), chỉ để tính biến động.
    Không dựng lại nhóm lịch sử, không gộp nhóm. Trả về (attach_map {id(gr): [w,...]}, unattached [w,...])."""
    out = {}
    unattached = []
    dev_groups = [g for g in groups if g.get("kind") == "dev"]
    if not exited:
        return out, unattached
    if not dev_groups:
        return out, sorted(exited)

    snaps_c = [x for x in snaps if x.get("complete") is True]
    xfer_pairs = set()
    for t in valid_transfers or ():
        xfer_pairs.add((t["from"], t["to"]))
        xfer_pairs.add((t["to"], t["from"]))

    def _funder(x):
        return (info.get(x) or {}).get("funder") or ""

    def _funder_name(x):
        return (info.get(x) or {}).get("funder_name") or ""

    def _shared_funder_ok(a, b):
        fa, fb = _funder(a), _funder(b)
        if not fa or fa != fb:
            return False
        if _funder_name(a) or _funder_name(b):
            return False
        if fa in labels or fa in ht.KNOWN_PROGRAM_IDS:
            return False
        return True

    for w in sorted(exited):
        fw = _funder(w)
        cw = set()
        if w in creators:
            cw.add(w)
        if fw and fw in creators:
            cw.add(fw)

        cands = []
        for gr in dev_groups:
            matched = []
            for m in gr["members"]:
                if m == w:
                    continue
                if cw:
                    fm = _funder(m)
                    if m in cw or (fm and fm in cw):
                        matched.append(m)
                else:
                    # Ví chỉ thuộc dev-tracer: cần liên kết rõ ràng trong dữ liệu hiện tại
                    fm = _funder(m)
                    if fm == w or fw == m or _shared_funder_ok(w, m) or (w, m) in xfer_pairs:
                        matched.append(m)
            if not matched:
                continue
            # Tie-breaker (2): ảnh chụp được chọn gần nhất mà cả w và ít nhất 1 ví matched cùng còn giữ > 0
            recent_idx = -1
            for idx in range(len(snaps_c) - 1, -1, -1):
                hs = snaps_c[idx]["holders"]
                if int(hs.get(w, 0) or 0) > 0 and any(int(hs.get(m, 0) or 0) > 0 for m in matched):
                    recent_idx = idx
                    break
            cands.append((len(matched), recent_idx, min(gr["members"]), gr))

        if not cands:
            unattached.append(w)
            continue
        cands.sort(key=lambda x: (-x[0], -x[1], x[2]))
        best = cands[0][3]
        out.setdefault(id(best), []).append(w)
    return out, unattached


def movement_with_transfers(members, snaps, supply, cfg, transfers, real_filter=None, blocked_receivers=None,
                            set_kind="group", dev_set=None, unattached_set=None):
    """v1.4.8: hàm dùng chung tính biến động cho mọi nhóm và dev_move / devbundle_move.
    - Theo dõi lô (lot) nghi chuyển ra ngoài M theo thứ tự thời gian với cap đơn điệu giảm (monotone cap):
      tại mỗi ảnh chụp cap = min(cap, bal_receiver), không bao giờ tăng lại nếu ví nhận bán rồi mua lại.
      Quy ước: khi ví nhận mua thêm rồi bán một phần, coi như phần mua thêm của ví nhận được bán trước.
    - Chỉ đổi trạng thái từ 'xa' sang 'nghi_chuyen' khi chuỗi điều chỉnh không còn 'xa'.
    - Chuỗi hiển thị (series_pct, net_pct, last_pct) luôn là số dư thật của M."""
    mv = movement(members, snaps, supply, cfg)
    snaps_c = [x for x in snaps if x.get("complete") is True]
    mset = set(members)
    if len(snaps_c) < 2 or mv["status"] is None:
        return dict(mv, mv_members=sorted(mset))

    # Khử trùng lặp theo (index, from, to) và sắp thứ tự xác định
    seen = set()
    clean_ts = []
    for t in transfers or ():
        idx = int(t.get("index", -1))
        if idx < 1 or idx >= len(snaps_c):
            continue
        key = (idx, t["from"], t["to"])
        if key in seen:
            continue
        seen.add(key)
        clean_ts.append(t)
    clean_ts.sort(key=lambda t: (int(t["index"]), t["from"], t["to"]))
    by_idx = {}
    for t in clean_ts:
        by_idx.setdefault(int(t["index"]), []).append(t)

    real_series_raw = [sum(int(sn["holders"].get(w, 0) or 0) for w in mset) for sn in snaps_c]
    adj_series_raw = [real_series_raw[0]]
    lots = []
    internal_transfers = []
    blocked = set(blocked_receivers or ())

    for i in range(1, len(snaps_c)):
        for t in by_idx.get(i, ()):
            frm, to, raw = t["from"], t["to"], int(t["raw"])
            # Tìm lô đang mở có cur_wallet == frm (chuỗi chuyển A -> B -> C hoặc quay về M)
            moved = None
            for lot in lots:
                if not lot["closed"] and lot["cur_wallet"] == frm:
                    moved = lot
                    break
            if moved is not None:
                if to in mset:
                    moved["hops"].append(to)
                    moved["returned"] = True
                    moved["closed"] = True
                    moved["cap_raw"] = 0
                elif to in blocked:
                    moved["closed"] = True
                    moved["cap_raw"] = 0
                else:
                    moved["hops"].append(to)
                    moved["cur_wallet"] = to
                    moved["cap_raw"] = min(moved["cap_raw"], raw)
            elif frm in mset and to not in mset:
                if to not in blocked:
                    lots.append({
                        "orig_from": frm,
                        "orig_to": to,
                        "hops": [frm, to],
                        "cur_wallet": to,
                        "orig_raw": raw,
                        "orig_pct": float(t.get("pct") or ht.pct_of_supply(raw, supply)),
                        "cap_raw": raw,
                        "start_index": i,
                        "pre_hold_pct": mv["series_pct"][i - 1],
                        "returned": False,
                        "closed": False,
                    })
            elif frm in mset and to in mset:
                internal_transfers.append({
                    "from": frm, "to": to, "raw": raw,
                    "pct": float(t.get("pct") or ht.pct_of_supply(raw, supply)),
                    "index": i,
                })

        add_raw = 0
        hs_i = snaps_c[i]["holders"]
        for lot in lots:
            if lot["closed"]:
                continue
            w = lot["cur_wallet"]
            if real_filter is not None and not real_filter(w):
                bal = 0
            else:
                bal = max(0, int(hs_i.get(w, 0) or 0))
            lot["cap_raw"] = min(lot["cap_raw"], bal)
            add_raw += lot["cap_raw"]
            if lot["cap_raw"] <= 0:
                lot["closed"] = True
        adj_series_raw.append(real_series_raw[i] + add_raw)

    final_status = mv["status"]
    if mv["status"] == "xa" and lots:
        adj_pct = [ht.pct_of_supply(x, supply) for x in adj_series_raw]
        if _status_from_pct(adj_pct, cfg) != "xa":
            final_status = "nghi_chuyen"

    suspected_transfers = [{
        "from": lot["orig_from"],
        "to": lot["cur_wallet"],
        "orig_to": lot["orig_to"],
        "hops": list(lot["hops"]),
        "pct": lot["orig_pct"],
        "orig_pct": lot["orig_pct"],
        "rem_pct": 0.0 if lot["returned"] else ht.pct_of_supply(lot["cap_raw"], supply),
        "returned": lot["returned"],
        "index": lot["start_index"],
        "pre_hold_pct": lot["pre_hold_pct"],
    } for lot in lots]

    # Sự kiện ở khoảng mới nhất (S[-2] -> S[-1]) và các chuyển ví sớm hơn trong cửa sổ cho hậu tố (§d)
    last_idx = len(snaps_c) - 1
    latest_ext_by_from = {st["from"]: st for st in suspected_transfers if st["index"] == last_idx}
    latest_int_by_from = {it["from"]: it for it in internal_transfers if it["index"] == last_idx}
    latest_events = []
    listed_ext_from = set()

    if dev_set:
        prev_h = snaps_c[-2]["holders"]
        cur_h = snaps_c[-1]["holders"]
        for w in sorted(mset & set(dev_set)):
            pv = int(prev_h.get(w, 0) or 0)
            cv = int(cur_h.get(w, 0) or 0)
            if pv <= 0 or cv > 0:
                continue
            pp = ht.pct_of_supply(pv, supply)
            if pp < EXIT_DUST_PCT:
                continue
            if w in latest_ext_by_from:
                st = latest_ext_by_from[w]
                listed_ext_from.add(w)
                latest_events.append({
                    "kind": "ext_transfer", "wallet": w, "hops": st["hops"],
                    "pct": st["orig_pct"], "rem_pct": st["rem_pct"], "returned": st["returned"],
                })
            elif w in latest_int_by_from:
                it = latest_int_by_from[w]
                latest_events.append({
                    "kind": "int_transfer", "wallet": w, "to": it["to"], "pct": it["pct"],
                })
            else:
                latest_events.append({
                    "kind": "sale", "wallet": w, "pct": pp,
                    "unattached": bool(unattached_set and w in unattached_set and set_kind == "dev"),
                })

    # Với các nhóm khác (bundle/funder) hoặc ví không phải dev có nghi chuyển ra ngoài ở khoảng mới nhất
    for st in suspected_transfers:
        if st["index"] == last_idx and st["from"] not in listed_ext_from and st["orig_pct"] >= EXIT_DUST_PCT:
            latest_events.append({
                "kind": "ext_transfer", "wallet": st["from"], "hops": st["hops"],
                "pct": st["orig_pct"], "rem_pct": st["rem_pct"], "returned": st["returned"],
            })
    latest_events.sort(key=lambda e: (-e["pct"], e["wallet"]))

    earlier_transfers = [
        st for st in suspected_transfers
        if st["index"] < last_idx and st["orig_pct"] >= EXIT_DUST_PCT
    ]
    earlier_transfers.sort(key=lambda e: (-e["orig_pct"], e["from"]))

    res = dict(mv, status=final_status, mv_members=sorted(mset), set_kind=set_kind)
    if suspected_transfers:
        res["suspected_transfers"] = suspected_transfers
    if internal_transfers:
        res["internal_transfers"] = internal_transfers
    if latest_events:
        res["latest_events"] = latest_events
    if earlier_transfers:
        res["earlier_transfers"] = earlier_transfers
    return res


def _independent_move(indep, snaps, supply, cfg, transfers):
    """Biến động ví độc lập; phần tăng do nghi nhận chuyển không được coi là gom. Không đổi nhánh đang xả."""
    mv = movement(indep, snaps, supply, cfg)
    ts = [t for t in transfers if t["to"] in set(indep)]
    if mv["status"] != "gom" or not ts:
        return mv
    adjusted = []
    for i, sn in enumerate(snaps):
        hs = dict(sn["holders"])
        for t in ts:
            if i < t["index"]:
                hs[t["to"]] = int(hs.get(t["to"], 0) or 0) + t["raw"]
        adjusted.append(dict(sn, holders=hs))
    amv = movement(indep, adjusted, supply, cfg)
    if amv["status"] == "gom":
        return mv
    return dict(mv, status="chuyen")


def _trimmed_transfer_entity(e, remaining, cfg, snaps, supply, flow, bal_now, excluded=None,
                             out_transfers=None, real_filter=None, dev_all_set=None):
    """Nhóm chỉ còn các ví không nghi nhận chuyển, dùng để tính bên gom.
    v1.4.8: vẫn giữ các ví dev đã thoát gắn vào nhóm và dùng hàm movement_with_transfers (không cộng lại số dư
    của ví nhận vừa bị cắt ra khỏi nhóm mẹ)."""
    tot, cov = sum_flow(remaining, flow)
    lab = flow_label(tot) if tot else None
    if lab is not None:
        lab["start"] = tot.get("start")
    if tot and cov < len(remaining):
        lab = dict(lab or {}, code="chua_du_nhom", text=f"GMGN chỉ có {cov}/{len(remaining)} ví: chưa đủ dữ liệu",
                   partial_code=(lab or {}).get("code"), start=(tot or {}).get("start"), sold_pct=None)
    att = e.get("exited_attached") or []
    mv_members = sorted(set(remaining) | set(att))
    is_dev_grp = e.get("group_kind") == "dev"
    mv = movement_with_transfers(
        mv_members, snaps, supply, cfg, out_transfers or (),
        real_filter=real_filter, blocked_receivers=set(excluded or ()),
        set_kind=("dev_group" if is_dev_grp else "group"),
        dev_set=(dev_all_set if is_dev_grp else None),
    )
    return dict(e, members=list(remaining), pct=ht.pct_of_supply(sum(bal_now.get(w, 0) for w in remaining), supply),
                move=mv, flow=lab, cov=cov, size=len(remaining),
                name=e["name"] + " [bỏ ví nghi nhận chuyển]")


def analyze_flow(g, cfg, cur, flow, n_rows, indep, snaps, stats_lookup, local, dev_wallets, solo_kind=None,
                 history=None, transfers=None, out_transfers=None, real_filter=None, dev_all_set=None):
    """Gắn nhãn GMGN cho nhóm và ví độc lập, chọn nhóm đang gom, đánh giá tiềm năng, tạo 3 dòng tóm tắt.
    Chỉ để tham khảo: KHÔNG đổi kết luận Đỏ/Vàng/Xanh."""
    bal_now = {w: int(v) for w, v in cur["holders"].items()}
    supply = int(cur["supply_raw"])
    has_pair = len(snaps) >= 2
    ents = []
    for i, gr in enumerate(g["groups"]):
        tot, cov = sum_flow(gr["members"], flow)
        lab = flow_label(tot) if tot else None
        if lab is not None:
            lab["start"] = tot.get("start")
        partial = bool(tot) and cov < len(gr["members"])
        if partial:
            # v1.4.3 r4: GMGN không có đủ ví của nhóm -> không gắn nhãn nhóm từ một phần ví
            lab = dict(lab or {}, code="chua_du_nhom", text=f"GMGN chỉ có {cov}/{len(gr['members'])} ví: "
                       "chưa đủ để gắn nhãn nhóm", partial_code=(lab or {}).get("code"),
                       start=(tot or {}).get("start"), sold_pct=None)
        gr["flow"], gr["flow_cov"] = lab, cov
        ents.append({"kind": "group", "idx": i, "group_kind": gr["kind"],
                     "exited_attached": list(gr.get("exited_attached") or ()),
                     "members": gr["members"], "pct": gr["pct"],
                     "move": gr["move"], "flow": lab, "cov": cov, "size": len(gr["members"]),
                     "name": f"{KIND_TEXT[gr['kind']].capitalize()} {len(gr['members'])} ví"
                             f" ({', '.join(short(w) for w in gr['members'][:3])}"
                             f"{', …' if len(gr['members']) > 3 else ''})", "_bal": bal_now})
    for w in indep:
        tot, cov = sum_flow([w], flow)
        lab = flow_label(tot) if tot else None
        if lab is not None:
            lab["start"] = tot.get("start")
        mv = movement([w], snaps, supply, cfg)
        ents.append({"kind": "wallet", "members": [w], "pct": ht.pct_of_supply(bal_now.get(w, 0), supply),
                     "move": mv, "flow": lab, "cov": cov, "size": 1,
                     "name": f"{(solo_kind or {}).get(w, 'Ví độc lập')} {short(w)}", "_bal": bal_now})
    for e in ents:
        code = (e["flow"] or {}).get("code")
        if has_pair:
            e["accum"] = e["move"]["status"] == "gom"
            e["basis"] = "so sánh số dư"
        else:
            e["accum"] = code in FLOW_ACCUM
            e["basis"] = "nhãn GMGN"
        e["agree"] = _agree(e["move"]["status"], code) if has_pair else None
    destinations = {t["to"] for t in (transfers or [])}
    if destinations and has_pair:
        for i, e in enumerate(ents):
            excluded = [w for w in e["members"] if w in destinations]
            if not excluded:
                continue
            remaining = [w for w in e["members"] if w not in destinations] if e["kind"] == "group" else []
            trimmed = (_trimmed_transfer_entity(e, remaining, cfg, snaps, supply, flow, bal_now,
                                                excluded=excluded, out_transfers=out_transfers,
                                                real_filter=real_filter, dev_all_set=dev_all_set)
                       if remaining else None)
            original = dict(e, transfer_excluded=excluded)
            if trimmed is not None:
                trimmed["transfer_excluded"] = excluded
                code = (trimmed["flow"] or {}).get("code")
                trimmed["accum"] = bool(e["accum"] and trimmed["move"]["status"] == "gom")
                trimmed["agree"] = _agree(trimmed["move"]["status"], code)
            if e["accum"]:
                if trimmed is not None and trimmed["accum"]:
                    ents[i] = trimmed
                else:
                    ents[i] = dict(original, accum=False, move=dict(e["move"], status="chuyen"))
                    ents[i]["agree"] = _agree("chuyen", (e["flow"] or {}).get("code"))
            else:
                ents[i] = original
            # Giữ dữ liệu gốc chỉ đến khi xử lý xong cặp ngắn (nếu có).
            ents[i]["_transfer_ctx"] = (original, trimmed)
            if e["kind"] == "group":
                gr = g["groups"][e["idx"]]
                if gr["move"]["status"] == "gom":
                    if ents[i]["accum"]:
                        gr["accum_pct_without_transfers"] = ents[i]["pct"]
                    else:
                        gr["move"] = dict(gr["move"], status="chuyen")

    accum = sorted([e for e in ents if e["accum"]], key=lambda e: (-e["pct"], e["name"]))
    # Tra lịch sử GMGN (v1.4.3 r3): nhóm đang gom -> các nhóm khác -> ví đứng riêng đang gom (theo % cầm)
    # -> phần còn lại. Chung một hạn mức TRACK_MAX_LOOKUPS.
    by_pct = lambda e: (-e["pct"], e["name"])  # noqa: E731
    order = (sorted([e for e in accum if e["kind"] == "group"], key=by_pct)
             + [e for e in ents if e["kind"] == "group" and not e["accum"]]
             + sorted([e for e in accum if e["kind"] == "wallet"], key=by_pct)
             + sorted([e for e in ents if e["kind"] == "wallet" and not e["accum"]], key=by_pct))
    stats = stats_lookup(order)
    now_ts = _scan_time(cur)
    for e in accum:
        e["behavior"] = coin_behavior(e["members"], history or [cur], cur, flow)
        e["potential"] = _potential(e, stats, local, dev_wallets, cfg, now_ts)
    return {"n_rows": n_rows, "gmgn_list_ok": bool(flow), "has_pair": has_pair,
            "entities": ents, "accum": accum, "stats": stats}


def _flow_line(e, fa):
    n = fa["n_rows"]
    lab = e["flow"]
    cov = ""
    if e["kind"] == "group" and e["cov"] and e["cov"] < e["size"] and (lab or {}).get("code") != "chua_du_nhom":
        cov = f" [GMGN có {e['cov']}/{e['size']} ví của nhóm]"
    elif e["kind"] == "group" and not e["cov"]:
        cov = ""
    gtxt = flow_text(lab, n if fa["gmgn_list_ok"] else None)
    det = flow_detail(lab)
    if fa["has_pair"]:
        s = f"  - {e['name']}, cầm {ht.fmt_pct(e['pct'])}: {_move_str(e['move'])} (theo so sánh số dư)"
        pre = "" if (lab or {}).get("code") == "chua_du_nhom" else "GMGN: "
        s += f" | {pre}{gtxt}" + (f" ({det})" if det and lab and lab['code'] not in ('chuyen_di', 'chua_du_nhom') else "") + cov
        if e["agree"] is False:
            s += " -> hai nguồn lệch nhau; lấy theo so sánh số dư"
    else:
        pre = "" if (lab or {}).get("code") == "chua_du_nhom" else "GMGN: "
        s = f"  - {e['name']}, cầm {ht.fmt_pct(e['pct'])}: {pre}{gtxt}"
        s += (f" ({det})" if det and lab and lab['code'] not in ('chuyen_di', 'chua_du_nhom') else "") + cov
    if lab and lab.get("code") == "chuyen_di" and fa["has_pair"] and e["move"]["status"] == "xa":
        s += " | số dư giảm giữa các lần quét: đang xả"
    return s


def _use_gmgn_basis_for_short_pair(fa, stats, local, dev_wallets, cfg, cur, history, flow):
    """v1.4.3 r12: đặt lại căn cứ gom/xả về nhãn GMGN (như lần quét đầu) khi hai lần quét ĐỦ quá sát nhau.
    Chỉ đổi phần gom/xả + tiềm năng; số dư, biến động nhóm và kết luận Đỏ/Vàng/Xanh giữ nguyên."""
    for i, e in enumerate(fa["entities"]):
        ctx = e.get("_transfer_ctx")
        if ctx:
            original, trimmed = ctx
            orig_code = (original["flow"] or {}).get("code")
            if (trimmed is not None and orig_code in FLOW_ACCUM
                    and (trimmed["flow"] or {}).get("code") in FLOW_ACCUM):
                e = dict(trimmed, accum=True)
            else:
                e = dict(original, accum=False)
                if original["move"]["status"] == "gom":
                    e["move"] = dict(original["move"], status="chuyen")
            e["_transfer_ctx"] = ctx
            fa["entities"][i] = e
        else:
            code = (e["flow"] or {}).get("code")
            e["accum"] = code in FLOW_ACCUM
        e["basis"] = "nhãn GMGN"
        e["agree"] = None
    fa["has_pair"] = False
    accum = sorted([e for e in fa["entities"] if e["accum"]], key=lambda e: (-e["pct"], e["name"]))
    now_ts = _scan_time(cur)
    for e in accum:
        if "potential" not in e:
            e["behavior"] = coin_behavior(e["members"], history or [cur], cur, flow)
            e["potential"] = _potential(e, stats, local, dev_wallets, cfg, now_ts)
    fa["accum"] = accum


def short_pair_note(fa):
    """Dòng giải thích khi gom/xả dùng nhãn GMGN vì lần quét trước quá sát."""
    secs = fa.get("short_pair_seconds")
    gap = fa.get("short_pair_gap_hours", 2.0)
    when = f"chỉ cách {ht.format_gap(secs)}" if secs is not None else "quá sát lần này"
    return (f"Lần quét trước {when}, chưa đủ {gap:g} giờ để so sánh số dư; "
            "gom/xả dưới đây theo số liệu GMGN (như lần quét đầu).")


def incomplete_note_lines(g):
    """v1.4.3 r9: ảnh chụp hiện tại CHƯA ĐỦ -> một dòng lưu ý ngay trước [GOM HAY XẢ]. Chỉ hiển thị."""
    if not g or g.get("complete") is not False or not g.get("flow_analysis"):
        return []
    why = ht.describe_incomplete(g.get("incomplete_reason")) or "lý do không rõ"
    return [f"  - Lưu ý: dữ liệu holder CHƯA ĐỦ ({why}); % và nhãn dưới đây tính trên phần đã quét.", ""]


def flow_lines(g):
    fa = g.get("flow_analysis")
    if not fa:
        return []
    n = fa["n_rows"]
    lines = ["  [GOM HAY XẢ - phân tích holder theo GMGN, chỉ để tham khảo]:"]
    if fa.get("short_pair"):
        lines.append("  - " + short_pair_note(fa))
    elif fa["has_pair"]:
        lines.append("  - Có từ 2 lần quét ĐỦ dữ liệu: so sánh số dư giữa các lần quét là căn cứ chính; nhãn GMGN để đối chiếu.")
    else:
        lines.append("  - Chưa có cặp lần quét ĐỦ dữ liệu: dùng số liệu mua/bán/chuyển mà GMGN ghi cho từng ví.")
    if fa.get("gmgn_saved_from"):
        lines.append(f"  - GMGN không trả danh sách holder lần này: dùng danh sách GMGN đã lưu từ lần quét "
                     f"{fa['gmgn_saved_from']} ({n} ví). Nhãn GMGN là theo danh sách đã lưu đó."
                     + _saved_age_text(fa))
    elif not fa["gmgn_list_ok"] and fa.get("gmgn_saved_too_old") == "unknown":
        lines.append("  - GMGN không trả danh sách holder lần này; danh sách đã lưu không có ngày lưu "
                     "nên không rõ tuổi, không dùng: nhãn GMGN đều là chưa rõ.")
    elif not fa["gmgn_list_ok"] and fa.get("gmgn_saved_too_old"):
        lines.append("  - GMGN không trả danh sách holder lần này; danh sách đã lưu ("
                     f"{_stamp_local(fa['gmgn_saved_too_old'])}) cũ hơn 7 ngày nên không dùng: nhãn GMGN đều là chưa rõ.")
    elif not fa["gmgn_list_ok"]:
        lines.append("  - GMGN không trả danh sách holder lần này: nhãn GMGN đều là chưa rõ.")
    else:
        lines.append(f"  - Danh sách GMGN lần này có {n} ví (kể cả pool). Ví ngoài danh sách GMGN ({n} ví đầu): chưa rõ.")
    ents = fa["entities"]
    groups = [e for e in ents if e["kind"] == "group"]
    wallets = sorted([e for e in ents if e["kind"] == "wallet"], key=lambda e: -e["pct"])
    for e in groups:
        lines.append(_flow_line(e, fa))
    shown = wallets[:10]
    for e in shown:
        lines.append(_flow_line(e, fa))
    if len(wallets) > len(shown):
        rest = wallets[len(shown):]
        cnt = {}
        for e in rest:
            c = (e["flow"] or {}).get("code") or "chua_ro"
            cnt[c] = cnt.get(c, 0) + 1
        lines.append(f"  - (+{len(rest)} ví đứng riêng nhỏ hơn: "
                     + ", ".join(f"{v} {FLOW_TEXT[k]}" for k, v in cnt.items()) + ")")
    if not ents:
        _solo = "ví chưa rõ nhóm" if fa.get("solo_unknown") else "ví độc lập"   # r21
        lines.append(f"  - Không có nhóm hay {_solo} nào trong top để xét.")
    lines.append("  - \"Đã mua rồi chuyển bớt đi\" nghĩa là token được CHUYỂN đi, có thể sang ví khác của cùng chủ;"
                 " không phải bằng chứng xả, trừ khi số dư giảm giữa các lần quét.")
    lines.append("")
    lines.append("  [TIỀM NĂNG NHÓM ĐANG GOM - chỉ để tham khảo]:")
    if not fa["accum"]:
        if _flow_labels_missing(fa):
            lines.append("  - " + MSG_NO_GMGN_LIST_ACCUM)
        else:
            src = "so sánh số dư" if fa["has_pair"] else "nhãn GMGN"
            _solo = "ví chưa rõ nhóm" if fa.get("solo_unknown") else "ví độc lập"   # r21
            lines.append(f"  - Không thấy nhóm hay {_solo} nào đang gom (theo {src}).")
    def pline(e):
        p = e["potential"]
        lab = p.get("label") or TRACK_TEXT[p["status"]]
        return (f"  - {e['name']}, cầm {ht.fmt_pct(e['pct'])} (đang gom theo {e['basis']}): "
                f"{lab}" + (f" ({'; '.join(p['notes'])})" if p["notes"] else ""))
    acc_groups = [e for e in fa["accum"] if e["kind"] == "group"]
    acc_solo = [e for e in fa["accum"] if e["kind"] == "wallet"]
    for e in acc_groups:          # luôn liệt kê MỌI nhóm đang gom, trước các ví đứng riêng
        lines.append(pline(e))
    for e in acc_solo[:10]:
        lines.append(pline(e))
    if len(acc_solo) > 10:
        pc = {}
        for e in acc_solo[10:]:
            t = e["potential"].get("label") or TRACK_TEXT[e["potential"]["status"]]
            pc[t] = pc.get(t, 0) + 1
        lines.append(f"  - (+{len(acc_solo) - 10} ví đứng riêng đang gom nhỏ hơn: "
                     + ", ".join(f"{v} {k}" for k, v in pc.items()) + ")")
    lines.append("")
    return lines


# v1.4.3 r8: chưa có cặp lần quét để so VÀ không có danh sách GMGN (lần này hay đã lưu) -> nhãn đều "chưa rõ",
# nên không được viết như thể đã xét và không thấy ai đang gom.
MSG_NO_GMGN_LIST_ACCUM = ("Chưa xác định được nhóm hay ví nào đang gom: GMGN không trả danh sách holder "
                         "nên nhãn gom/xả đều là chưa rõ.")


def _flow_labels_missing(fa):
    return not fa.get("has_pair") and not fa.get("gmgn_list_ok")


def group_potential_sentence(e):
    """Một câu cho mỗi nhóm đang gom: trạng thái lịch sử, lời/lỗ từng ví, thời gian giữ, tỷ lệ đã bán."""
    p = e["potential"]
    st = p["status"]
    bits = [TRACK_TEXT[st]]
    pw = (e.get("per_wallet") or {}).get("text")
    if pw:
        bits.append(pw.replace("GMGN 30 ngày, ", ""))
    b = e.get("behavior") or {}
    if b.get("held_s") is not None:
        if b.get("held_atleast"):
            bits.append("mới thấy giữ từ lần quét này" if b["held_s"] < 3600
                        else f"giữ ít nhất {_dur(b['held_s'])} (từ lần quét đã lưu đầu tiên)")
        else:
            bits.append(f"giữ {_dur(b['held_s'])} (theo GMGN)")
    lab = e.get("flow") or {}
    if lab.get("sold_pct") is not None:
        bits.append(f"GMGN ghi đã bán {lab['sold_pct']:.1f}% trên coin này")
    elif b.get("sold_from_peak_pct") is not None and b.get("scans", 0) >= 2:
        bits.append(f"giảm {b['sold_from_peak_pct']:.1f}% so với đỉnh trong các lần quét đã lưu")
    head = f"    · {e['name']}, cầm {ht.fmt_pct(e['pct'])}: "
    if st == "chua_du":
        return head + "chưa đánh giá được tiềm năng (" + "; ".join(bits) + ")."
    if st == "trung_tinh":
        pr = [x for x in ((e.get("per_wallet") or {}).get("profits") or []) if x is not None]
        win = sum(x for x in pr if x >= PROFIT_MIN_USD)
        loss = -sum(x for x in pr if x <= -PROFIT_MIN_USD)
        if pr and (win or loss):
            base = p.get("label") or TRACK_TEXT[st]
            if base.startswith("lịch sử nghiêng"):
                verdict = base + (f": +${win:,.0f} so với -${loss:,.0f}" if win > loss
                                  else f": -${loss:,.0f} so với +${win:,.0f}")
                return head + verdict + (" (" + "; ".join(bits[1:]) + ")." if len(bits) > 1 else ".")
            if win == loss:
                verdict = f"lịch sử lẫn lộn, lời và lỗ bằng nhau: +${win:,.0f} so với -${loss:,.0f}"
                return head + verdict + (" (" + "; ".join(bits[1:]) + ")." if len(bits) > 1 else ".")
    verdict = {"tiem_nang": "có tiềm năng theo lịch sử lời",
               "lo": "không thấy tiềm năng: lịch sử đang lỗ",
               "chuyen_xa": "không thấy tiềm năng: có dấu hiệu chuyên xả",
               "trung_tinh": "chưa rõ tiềm năng: lịch sử lẫn lộn"}[st]
    return head + verdict + " (" + "; ".join(bits[1:]) + ")." if len(bits) > 1 else head + verdict + "."


def _join_vi(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " và " + items[-1]


def _gmgn_label_note(e):
    lab = e.get("flow") or {}
    code = lab.get("code")
    t = FLOW_TEXT.get(code, "chưa rõ")
    if code == "ban_bot" and lab.get("sold_pct") is not None:
        t += f" {lab['sold_pct']:.1f}%"
    return t


def _gmgn_disagree_trend(trend, fa):
    """r19: khi gom/xả lấy theo so sánh số dư, ghi ngay cạnh 'N nhóm cùng chủ đang gom' các nhóm GMGN nói khác
    (kèm nhãn GMGN), và cạnh 'M ví đứng riêng trong top đang gom' số ví đứng riêng GMGN nói khác (không liệt kê).
    Lệch = agree is False (cùng quy tắc với 'hai nguồn lệch nhau' ở mục GOM HAY XẢ). Chỉ đổi chữ."""
    if not fa.get("has_pair"):
        return trend
    acc = fa.get("accum", [])
    gs = [e for e in acc if e["kind"] == "group"]
    key_g = f"{len(gs)} nhóm cùng chủ đang gom"
    bad_g = [e for e in gs if e.get("agree") is False]
    if gs and bad_g and key_g in trend:
        notes = [_gmgn_label_note(e) for e in bad_g]
        if len(notes) > 1 and all(x.startswith("đã bán bớt ") for x in notes):
            # cả ba nhóm đều "đã bán bớt": ghi một lần rồi liệt kê % ("đã bán bớt 72.9%, 32.0% và 41.9%")
            note = "đã bán bớt " + _join_vi(x[len("đã bán bớt "):] for x in notes)
        else:
            note = _join_vi(notes)
        if len(bad_g) < len(gs):
            txt = f" ({len(bad_g)}/{len(gs)} nhóm GMGN ghi khác: {note})"
        else:
            txt = f" (GMGN ghi khác: {note})"
        trend = trend.replace(key_g, key_g + txt, 1)
    solo = [e for e in acc if e["kind"] == "wallet"]
    key_s = f"{len(solo)} ví đứng riêng trong top đang gom"
    bad_s = [e for e in solo if e.get("agree") is False]
    if solo and bad_s and key_s in trend:
        trend = trend.replace(key_s, key_s + f" ({len(bad_s)} ví GMGN ghi khác)", 1)
    return trend


def overall_trend_sentence(g):
    """Một câu xu hướng chung cho dòng tóm tắt gom/xả, chỉ dùng lại các dữ kiện của câu kết luận hai lớp
    (layers_text): nhóm/ví lớn đang gom và số dư ví thường cả cửa sổ / khoảng mới nhất. Không thêm nhận định mới."""
    if not g or g.get("complete_scans", 0) < 2:
        return ""
    big = []
    gs = [x for x in g["groups"] if x["move"]["status"] == "gom"]
    if gs:
        big.append(f"{len(gs)} nhóm cùng chủ đang gom")
    solo = [e for e in (g.get("flow_analysis") or {}).get("accum", []) if e["kind"] == "wallet"]
    if solo:
        big.append(f"{len(solo)} ví đứng riêng trong top đang gom")
    tc = g.get("trend_ctx") or {}
    w, last = tc.get("window"), tc.get("last")
    nets = []
    if w and w.get("net_pct") is not None:
        nets.append(f"cả cửa sổ {_short_stamp(w['from'])} -> {_short_stamp(w['to'])}: {w['net_pct']:+.2f}%")
    if last and last.get("net_pct") is not None and (not w or last.get("from") != w.get("from")):
        nets.append(f"khoảng mới nhất {_short_stamp(last['from'])} -> {_short_stamp(last['to'])}: {last['net_pct']:+.2f}%")
    if not big and not nets:
        return ""
    t = "Xu hướng chung (theo kết luận): "
    t += ("nhóm/ví lớn đang gom (" + ", ".join(big) + ")") if big else "không thấy nhóm/ví lớn đang gom"
    if nets:
        neg = any(ht.ord_net_down((x or {}).get("net_pct")) for x in (w, last))
        t += "; số dư ví thường " + ("giảm ròng" if neg else "không giảm ròng") + " (" + "; ".join(nets) + " supply)"
        if big and neg:
            t += "; hai lớp đi ngược nhau"
    return t + "."


def summary3_lines(g):
    """3 dòng cuối: ai đang cầm / gom hay xả / nhóm đang gom có tiềm năng không."""
    fa = g.get("flow_analysis")
    if not fa:
        return []
    ents = fa["entities"]
    top = sorted(ents, key=lambda e: -e["pct"])[:3]
    who = "; ".join(f"{e['name']} {ht.fmt_pct(e['pct'])}" for e in top) or "không rõ"
    l1 = (f"  - Ai đang cầm: top 10 ví thật cầm {ht.fmt_pct(g['top10_real_pct'])}; lớn nhất: {who}.")
    basis = "so sánh số dư giữa các lần quét" if fa["has_pair"] else "số liệu GMGN, chưa có cặp lần quét để so"
    if fa.get("short_pair"):
        basis = (f"số liệu GMGN, lần quét trước chỉ cách {ht.format_gap(fa['short_pair_seconds'])}"
                 if fa.get("short_pair_seconds") is not None else "số liệu GMGN, lần quét trước quá sát")
    parts = []
    for kind, word in (("group", "nhóm"), ("wallet", "ví đứng riêng")):
        cnt = {}
        for e in ents:
            if e["kind"] != kind:
                continue
            if fa["has_pair"]:
                k = {"gom": "đang gom", "xa": "đang xả", "yen": "đứng yên",
                     "chuyen": "nghi nhận chuyển ví",
                     "nghi_chuyen": "nghi chuyển sang ví khác"}.get(e["move"]["status"], "chưa rõ")
            else:
                k = FLOW_TEXT[(e["flow"] or {}).get("code") or "chua_ro"]
            cnt[k] = cnt.get(k, 0) + 1
        if cnt:
            parts.append(f"{sum(cnt.values())} {word}: " + ", ".join(f"{v} {k}" for k, v in cnt.items()))
    l2 = f"  - Gom hay xả ({basis}): " + ("; ".join(parts) or "chưa rõ") + "."
    trend = overall_trend_sentence(g) if fa["has_pair"] else ""
    if trend:
        l2 += " " + _gmgn_disagree_trend(trend, fa)
    if fa["accum"]:
        pc = {}
        for e in fa["accum"]:
            t = e["potential"].get("label") or TRACK_TEXT[e["potential"]["status"]]
            pc[t] = pc.get(t, 0) + 1
        ng = sum(1 for e in fa["accum"] if e["kind"] == "group")
        _gm = " theo nhãn GMGN" if not fa["has_pair"] else ""   # r19: gom/xả theo nhãn GMGN (lần quét đầu / sát nhau)
        l3 = (f"  - Nhóm đang gom có tiềm năng không: {ng} nhóm và {len(fa['accum']) - ng} ví đứng riêng đang gom{_gm}: "
              + ", ".join(f"{v} {k}" for k, v in pc.items()) + ".")
        for e in [x for x in fa["accum"] if x["kind"] == "group"]:
            l3 += "\n" + group_potential_sentence(e)
    else:
        if _flow_labels_missing(fa):
            l3 = "  - Nhóm đang gom có tiềm năng không: chưa xác định được ai đang gom (không có nhãn GMGN) nên chưa đánh giá."
        else:
            l3 = "  - Nhóm đang gom có tiềm năng không: không thấy nhóm đang gom nên chưa đánh giá."
    extra = "\n" in l3
    rows = ["  [TÓM TẮT]:", l1, l2] + (l3 + ("" if extra else " " + MSG_REF)).split("\n")
    if extra:   # câu cho từng nhóm: ghi chú tham khảo ở dòng cuối
        rows[-1] += " " + MSG_REF
    return rows + [""]

# ============================================================
# Xuất báo cáo
# ============================================================
def _hops_str(hops):
    return " → ".join(short(w) for w in hops)


def _move_suffix(m):
    """v1.4.8: hậu tố ngắn gọn cho ví dev/team thoát ở khoảng mới nhất (bán / nghi chuyển ngoài / chuyển nội bộ)
    và các giao dịch nghi chuyển sớm hơn trong cửa sổ. Mỗi dòng xét theo tập biến động M của riêng dòng đó."""
    if not isinstance(m, dict):
        return ""
    parts = []
    latest = m.get("latest_events") or []
    scope = {"dev": "dev", "devbundle": "dev+bundle"}.get(m.get("set_kind"), "nhóm")
    if len(latest) == 1:
        ev = latest[0]
        if ev["kind"] == "sale":
            unatt = ", chưa gắn nhóm" if ev.get("unattached") else ""
            parts.append(f"lưu ý mới nhất: ví dev {short(ev['wallet'])} bán hết (-{ev['pct']:.2f}%{unatt})")
        elif ev["kind"] == "ext_transfer":
            parts.append(f"lưu ý mới nhất: nghi chuyển {_hops_str(ev['hops'])} ({ev['pct']:.2f}%)")
        elif ev["kind"] == "int_transfer":
            parts.append(f"lưu ý mới nhất: chuyển nội bộ {scope} {short(ev['wallet'])} → {short(ev['to'])} ({ev['pct']:.2f}%)")
    elif len(latest) > 1:
        items = []
        for ev in latest[:3]:
            if ev["kind"] == "sale":
                unatt = ", chưa gắn nhóm" if ev.get("unattached") else ""
                items.append(f"bán hết {short(ev['wallet'])} (-{ev['pct']:.2f}%{unatt})")
            elif ev["kind"] == "ext_transfer":
                items.append(f"nghi chuyển {_hops_str(ev['hops'])} ({ev['pct']:.2f}%)")
            elif ev["kind"] == "int_transfer":
                items.append(f"chuyển nội bộ {scope} {short(ev['wallet'])} → {short(ev['to'])} ({ev['pct']:.2f}%)")
        more = f" (+{len(latest) - 3} ví khác)" if len(latest) > 3 else ""
        parts.append("lưu ý mới nhất: " + ", ".join(items) + more)

    earlier = m.get("earlier_transfers") or []
    if earlier:
        e_items = []
        for st in earlier[:3]:
            state = ""
            if st.get("returned"):
                state = ", đã quay về"
            elif st.get("rem_pct", st["orig_pct"]) <= 0.0001:
                state = ", ví nhận đã bán hết"
            elif st.get("rem_pct", st["orig_pct"]) < st["orig_pct"] - 0.005:
                state = f", ví nhận còn {st['rem_pct']:.2f}%"
            e_items.append(f"{_hops_str(st['hops'])} ({st['orig_pct']:.2f}%{state})")
        more = f" (+{len(earlier) - 3} lượt khác)" if len(earlier) > 3 else ""
        parts.append("trong cửa sổ nghi chuyển: " + ", ".join(e_items) + more)
    return ("; " + "; ".join(parts)) if parts else ""


def _move_str(m, short_pair=False, short_secs=None, short_gap=2.0):
    if not m or m.get("status") is None:
        return "chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"
    n = len(m["series_pct"])
    # r12: "đang gom"/"đang xả" tính theo cả chuỗi; nếu khoảng mới nhất đi ngược chiều thì nói rõ.
    whole = f"{_wording_pct(m['net_pct'])}% qua {n} lần quét"
    if n >= 3 and ((m["status"] == "gom" and m["last_pct"] < 0) or (m["status"] == "xa" and m["last_pct"] > 0)):
        whole = "tính qua cả chuỗi: " + whole
    sfx = _move_suffix(m)
    if short_pair:
        # r13: hai lần quét sát nhau -> không ghi "gần như đứng yên"/"đang gom"/"đang xả" như kết luận theo số dư.
        when = f"hai lần quét chỉ cách {ht.format_gap(short_secs)}" if short_secs is not None else "hai lần quét quá sát nhau"
        base = (f"chưa xét biến động số dư ({when}, chưa đủ {short_gap:g} giờ để kết luận gom hay xả; "
                f"số dư đổi {ht.fmt_signed_pct_change(m['net_pct'], 2)}% qua {n} lần quét)")
        return f"{base}{sfx} (chỉ ghi nhận số liệu, chưa kết luận gom/xả)" if sfx else base
    s = f"{MOVE_TEXT[m['status']]} ({whole}, khoảng mới nhất {_wording_pct(m['last_pct'])}%){sfx}"
    return s


def group_lines(g, symbol="", max_groups=6):
    """Khối [AI THẬT SỰ ĐANG CẦM COIN] trong file xuất."""
    if not g:
        return []
    v = g.get("verdict") or {}
    _fa = g.get("flow_analysis") or {}
    sp = bool(_fa.get("short_pair"))   # r12
    _sp_secs, _sp_gap = _fa.get("short_pair_seconds"), _fa.get("short_pair_gap_hours", 2.0)

    def ms(m):
        return _move_str(m, sp, _sp_secs, _sp_gap)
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
    # r21: data_ok=False -> dev/bundle không có số liệu, không ghi "0 ví, cầm 0.00%" như đã xét.
    # Chỉ thay khi số đó bằng 0 (không có gì được tìm thấy); số khác 0 là đã tìm thấy nên giữ nguyên.
    _miss = not g["data_ok"]
    _dev = MSG_DATA_MISSING if _miss and not g["dev_count"] and not g["dev_pct"] else f"{g['dev_count']} ví, cầm {ht.fmt_pct(g['dev_pct'])}"
    _bun = MSG_DATA_MISSING if _miss and not g["bundle_count"] and not g["bundle_pct"] else f"{g['bundle_count']} ví, cầm {ht.fmt_pct(g['bundle_pct'])}"
    _db = MSG_DATA_MISSING if _miss and not g["devbundle_count"] and not g["devbundle_pct"] else f"{g['devbundle_count']} ví, cầm {ht.fmt_pct(g['devbundle_pct'])}"
    lines.append(f"  - Dev (ví tạo token, ví được dev nạp SOL, ví dev-tracer): "
                 f"{_missing_with_move(_dev, ms(g['dev_move']))}{exited}")
    lines.append(f"  - Bundle/sniper (vào trong {g['bundle_first_seconds']:g} giây đầu VÀ còn cầm "
                 f">= {g['bundle_min_hold_pct']:g}% supply): {_missing_with_move(_bun, ms(g['bundle_move']))}")
    lines.append(f"  - Dev + bundle cộng lại: {_missing_with_move(_db, ms(g['devbundle_move']))}")
    if g.get("gmgn_stop"):
        lines.append(f"  - GMGN dừng sớm: {g['gmgn_stop']}. Phần nguồn tiền / lịch sử có thể thiếu.")
    if not g["data_ok"]:
        lines.append("  - Nguồn tiền / bundle: chưa đủ dữ liệu (GMGN không trả dữ liệu, Helius dự phòng chưa đủ).")
    elif not g["gmgn_ok"]:
        lines.append(f"  - GMGN không trả dữ liệu; nguồn nạp lấy từ Helius/bộ đệm cho {g['known_funders']} ví top.")
    if not g["groups"]:
        if not g["data_ok"]:   # r21: nhóm rỗng vì thiếu nguồn tiền, không phải đã xét và không thấy
            lines.append("  - Chưa xét được nhóm ví cùng chủ trong top ví thật (nguồn tiền / bundle chưa đủ dữ liệu).")
        else:
            lines.append("  - Không thấy nhóm ví cùng chủ trong top ví thật.")
    for gr in g["groups"][:max_groups]:
        tr = gr["track"]
        ind = " [nhóm gộp gián tiếp: các ví nối nhau qua nhiều liên kết, độ tin cậy thấp hơn]" if gr.get("indirect") else ""
        lines.append(f"  - {KIND_TEXT[gr['kind']].capitalize()}: {len(gr['members'])} ví "
                     f"({gr['holding']} ví còn giữ), cầm {ht.fmt_pct(gr['pct'])}, {ms(gr['move'])}{ind}")
        if gr["reasons"]:
            lines.append(f"    Vì sao gộp: {'; '.join(gr['reasons'][:3])}")
        ds = tr.get("display_status", tr["status"])
        why = f" ({gr['no_history_reason']})" if ds == "chua_du" and gr.get("no_history_reason") else ""
        lines.append(f"    Lịch sử: {track_label(tr)}" + why
                     + (f" ({'; '.join(tr['notes'])})" if tr["notes"] and ds != "chua_du" else ""))
        lines.append("    Ví: " + ", ".join(short(w) for w in gr["members"][:6])
                     + (f" (+{len(gr['members']) - 6} ví)" if len(gr["members"]) > 6 else ""))
        lines.append(f"    Soi ví: https://solscan.io/account/{gr['members'][0]}")
    if len(g["groups"]) > max_groups:
        lines.append(f"  - (+{len(g['groups']) - max_groups} nhóm nhỏ hơn)")
    lines.append(f"  - {MSG_GROUP_LIMITS}")
    lines.append("")
    lines += incomplete_note_lines(g)   # v1.4.3 r9
    lines += flow_lines(g)          # v1.4.3
    lines += summary3_lines(g)      # v1.4.3
    return lines


def console_lines(g):
    if not g:
        return []
    v = g.get("verdict") or {}
    out = [f"Kết luận: {v['line_ref']}"] if v else []
    _fa = g.get("flow_analysis") or {}
    if _fa.get("short_pair"):
        # r14: quét lại sát nhau -> cùng cách diễn đạt như khối AI THẬT SỰ ĐANG CẦM COIN trong báo cáo
        mv = _move_str(g["devbundle_move"], True, _fa.get("short_pair_seconds"), _fa.get("short_pair_gap_hours", 2.0))
    else:
        mv = MOVE_TEXT[g["devbundle_move"]["status"]]
    _miss = not g["data_ok"]   # r21
    _bmiss = _miss and not g["bundle_count"] and not g["bundle_pct"]   # r21: bundle khác 0 thì giữ số
    if _bmiss:
        if _fa.get("short_pair"):
            if mv == MSG_MOVE_NO_PAIR:
                # r22 bổ sung: bỏ "chưa rõ" lặp, vẫn giữ dấu ":" của short_pair
                bundle = "bundle chưa rõ: chưa có cặp lần quét ĐỦ dữ liệu để so"
            else:
                bundle = f"bundle chưa rõ: {mv}"   # r15: mv đã có ngoặc -> dấu ":"
        elif mv == MSG_MOVE_NO_PAIR:
            # r22: bỏ "chưa rõ" lặp, không lồng ngoặc
            bundle = "bundle chưa rõ (chưa có cặp lần quét ĐỦ dữ liệu để so)"
        else:
            bundle = f"bundle chưa rõ ({mv})"
    elif _fa.get("short_pair"):
        # r15: mv đã có ngoặc -> dùng dấu ":" để không bị ngoặc lồng
        bundle = f"bundle {g['bundle_pct']:.1f}%: {mv}"
    else:
        bundle = f"bundle {g['bundle_pct']:.1f}% ({mv})"
    dev = "dev chưa rõ" if _miss and not g["dev_count"] and not g["dev_pct"] else f"dev {g['dev_pct']:.1f}%"
    ngrp = "nhóm cùng chủ chưa rõ" if _miss and not g["groups"] else f"{len(g['groups'])} nhóm cùng chủ"
    out.append(f"Top 10 ví thật {g['top10_real_pct']:.1f}% (đã loại {g['removed_total']} ví) | {dev} | "
               f"{bundle} | "
               f"{ngrp}")
    dev_sfx = _move_suffix(g.get("dev_move")) or _move_suffix(g.get("devbundle_move"))
    if dev_sfx:
        out.append("Lưu ý dev/chuyển ví: " + dev_sfx.lstrip("; "))
    return out
