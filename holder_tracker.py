#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
holder_tracker.py - Theo dõi biến động ví holder của token Solana (chỉ để THAM KHẢO).

Cách hoạt động (giống bản gốc):
  1. Đọc danh sách token từ tokens.json  ({"KÝ_HIỆU": "địa chỉ mint"}).
  2. Lấy toàn bộ holder qua Helius getTokenAccounts (có phân trang).
  3. Lưu "ảnh chụp" (snapshot) mỗi lần chạy vào holder_data/<KÝ_HIỆU>/.
  4. So với snapshot hợp lệ trước đó -> ví gom mạnh / xả mạnh.
  5. Xuất file wallet_exports/WALLETS_<thời gian>.txt kèm link Solscan.
  6. (Tuỳ chọn) AI tóm tắt - Grok (xAI) hoặc Gemini, (tuỳ chọn) gửi Telegram.

KHÔNG PHẢI TÍN HIỆU MUA/BÁN. Xem README.md.
Khóa API đọc từ biến môi trường hoặc file .env - KHÔNG viết khóa vào code.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests

try:  # python-dotenv là tuỳ chọn
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover
    load_dotenv = None

BASE_DIR = Path(__file__).resolve().parent
VERSION = "1.2.0"

# ============================================================
# Cấu hình (đọc từ môi trường / .env)
# ============================================================
HELIUS_CREDITS_PER_GETTOKENACCOUNTS = 10  # DAS API = 10 credit/lần gọi (docs Helius)
HELIUS_CREDITS_PER_GETTOKENSUPPLY = 1     # RPC chuẩn = 1 credit/lần gọi

# Grok (xAI): API tương thích OpenAI. Tên model mặc định lấy từ https://docs.x.ai/docs/models
# ("For everything else, including code, use Grok 4.7"). Có thể đổi bằng biến XAI_MODEL.
XAI_CHAT_URL = "https://api.x.ai/v1/chat/completions"
XAI_HOST = "api.x.ai"
DEFAULT_XAI_MODEL = "grok-4.7"
AI_LANGS = ("vi", "en")
DEFAULT_AI_LANG = "vi"   # ngôn ngữ phần tóm tắt AI: vi (mặc định) hoặc en
AI_PROVIDERS = ("grok", "gemini", "none")


def _env_int(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        print(f"⚠️ {name}='{raw}' không phải số nguyên, dùng mặc định {default}.")
        return default


def _env_float(name, default):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        print(f"⚠️ {name}='{raw}' không phải số, dùng mặc định {default}.")
        return default


def resolve_ai_provider(raw, xai_api_key, use_gemini_flag=False):
    """Chọn nhà cung cấp AI.
    AI_PROVIDER=grok|gemini|none được ưu tiên. Nếu để trống: có XAI_API_KEY -> grok;
    không có nhưng USE_GEMINI=1 (cách cũ) -> gemini; còn lại -> none (tắt)."""
    raw = (raw or "").strip().lower()
    if raw:
        if raw in AI_PROVIDERS:
            return raw
        print(f"⚠️ AI_PROVIDER='{raw}' không hợp lệ (chỉ grok|gemini|none) - tắt AI.")
        return "none"
    if xai_api_key:
        return "grok"
    if use_gemini_flag:
        return "gemini"
    return "none"


def resolve_ai_lang(raw):
    """Ngôn ngữ tóm tắt AI: 'vi' (mặc định) hoặc 'en'. Giá trị lạ -> báo và dùng mặc định."""
    raw = (raw or "").strip().lower()
    if not raw:
        return DEFAULT_AI_LANG
    if raw in AI_LANGS:
        return raw
    print(f"⚠️ AI_LANG='{raw}' không hợp lệ (chỉ vi|en) - dùng '{DEFAULT_AI_LANG}'.")
    return DEFAULT_AI_LANG


class Config:
    """Gom toàn bộ cấu hình. Gọi Config.from_env() SAU khi đã nạp .env."""

    def __init__(self):
        self.helius_api_key = ""
        self.ai_provider = "none"      # "grok" | "gemini" | "none"
        self.xai_api_key = ""
        self.xai_model = DEFAULT_XAI_MODEL
        self.ai_lang = DEFAULT_AI_LANG  # "vi" | "en"
        self.gemini_api_key = ""
        self.gemini_model = ""
        self.use_gemini = False        # True khi ai_provider == "gemini" (giữ để tương thích)
        self.telegram_bot_token = ""
        self.telegram_chat_id = ""
        self.max_pages = 20
        self.page_limit = 1000
        self.top_n = 10
        self.keep_snapshots = 48
        self.min_valid_holders = 10
        self.min_ratio = 0.5          # snapshot "đủ" mới mà ít hơn 50% so với trước -> nghi lỗi
        self.suspect_pct = 5.0        # ví giữ > 5% supply bị đánh dấu "nghi pool/CEX"
        self.exclude_suspects = False  # True: loại hẳn ví nghi pool/CEX khỏi bảng xếp hạng
        self.tokens_file = BASE_DIR / "tokens.json"
        self.exclude_file = BASE_DIR / "exclude_wallets.txt"
        self.data_dir = BASE_DIR / "holder_data"
        self.export_dir = BASE_DIR / "wallet_exports"
        self.lock_file = BASE_DIR / "holder_tracker.lock"

    @classmethod
    def from_env(cls):
        c = cls()
        c.helius_api_key = os.environ.get("HELIUS_API_KEY", "").strip()
        c.gemini_api_key = os.environ.get("GEMINI_API_KEY", "").strip()
        c.gemini_model = os.environ.get("GEMINI_MODEL", "").strip()
        c.xai_api_key = os.environ.get("XAI_API_KEY", "").strip()
        c.xai_model = os.environ.get("XAI_MODEL", "").strip() or DEFAULT_XAI_MODEL
        c.ai_provider = resolve_ai_provider(
            os.environ.get("AI_PROVIDER", ""), c.xai_api_key,
            os.environ.get("USE_GEMINI", "0").strip() == "1")
        c.use_gemini = c.ai_provider == "gemini"
        c.ai_lang = resolve_ai_lang(os.environ.get("AI_LANG", ""))
        c.telegram_bot_token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
        c.telegram_chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
        c.max_pages = max(1, _env_int("MAX_PAGES", 20))
        c.page_limit = min(1000, max(1, _env_int("PAGE_LIMIT", 1000)))
        c.top_n = max(1, _env_int("TOP_N", 10))
        c.keep_snapshots = max(2, _env_int("KEEP_SNAPSHOTS", 48))
        c.min_valid_holders = max(1, _env_int("MIN_VALID_HOLDERS", 10))
        c.suspect_pct = _env_float("SUSPECT_PCT", 5.0)
        c.exclude_suspects = os.environ.get("EXCLUDE_SUSPECTS", "0").strip() == "1"
        return c


# ============================================================
# Tiện ích: base58, địa chỉ Solana, PDA
# ============================================================
B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
B58_INDEX = {ch: i for i, ch in enumerate(B58_ALPHABET)}

# Chỉ giữ các địa chỉ chương trình / hạ tầng mà chắc chắn đúng.
# KHÔNG thêm địa chỉ ví sàn (CEX) hay pool vào đây: chúng đổi theo thời gian,
# và địa chỉ pool được lấy tự động theo từng token (DexScreener + RugCheck).
KNOWN_PROGRAM_IDS = {
    "11111111111111111111111111111111": "System Program",
    "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA": "SPL Token Program",
    "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb": "Token-2022 Program",
    "ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL": "Associated Token Program",
    "1nc1nerator11111111111111111111111111111111": "Incinerator (ví đốt token)",
    "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1": "Raydium AMM Authority",
    "675kPX9MHTjS2zt1qfr1NYHuzeLXfQM9H24wFSUt1Mp8": "Raydium AMM Program",
}


def b58decode(s):
    """Giải mã base58 -> bytes. Ném ValueError nếu có ký tự sai."""
    if not isinstance(s, str) or not s:
        raise ValueError("chuỗi base58 rỗng")
    num = 0
    for ch in s:
        if ch not in B58_INDEX:
            raise ValueError(f"ký tự không hợp lệ trong base58: {ch!r}")
        num = num * 58 + B58_INDEX[ch]
    body = num.to_bytes((num.bit_length() + 7) // 8, "big") if num else b""
    pad = len(s) - len(s.lstrip("1"))
    return b"\x00" * pad + body


def b58encode(b):
    num = int.from_bytes(b, "big")
    out = ""
    while num > 0:
        num, rem = divmod(num, 58)
        out = B58_ALPHABET[rem] + out
    pad = len(b) - len(b.lstrip(b"\x00"))
    return "1" * pad + out


def is_valid_address(addr):
    """Địa chỉ Solana hợp lệ = base58 và đúng 32 byte."""
    try:
        return len(b58decode(addr)) == 32
    except ValueError:
        return False


_P = 2 ** 255 - 19
_D = (-121665 * pow(121666, -1, _P)) % _P


def is_on_curve(addr):
    """True nếu địa chỉ nằm trên đường cong ed25519 (ví thường có khóa riêng).
    False = địa chỉ PDA (do chương trình sở hữu, thường là pool/vault/escrow)."""
    raw = b58decode(addr)
    if len(raw) != 32:
        raise ValueError("địa chỉ phải đủ 32 byte")
    y = int.from_bytes(raw, "little") & ((1 << 255) - 1)
    if y >= _P:
        return False
    u = (y * y - 1) % _P
    v = (_D * y * y + 1) % _P
    x2 = (u * pow(v, -1, _P)) % _P
    if x2 == 0:
        return True
    return pow(x2, (_P - 1) // 2, _P) == 1


def assert_known_programs_valid():
    """Kiểm tra lúc nạp: mọi địa chỉ hard-code phải là base58 32 byte."""
    bad = [a for a in KNOWN_PROGRAM_IDS if not is_valid_address(a)]
    if bad:
        raise RuntimeError(f"Địa chỉ hard-code không hợp lệ: {bad}")


assert_known_programs_valid()


def redact(text, *secrets):
    """Che khóa API trong chuỗi lỗi trước khi in/log."""
    text = str(text)
    for s in secrets:
        if s:
            text = text.replace(s, "***")
    text = re.sub(r"(api-key=)[^&\s'\"]+", r"\1***", text, flags=re.I)
    text = re.sub(r"(/bot)\d+:[A-Za-z0-9_-]+", r"\1***", text)
    text = re.sub(r"(Bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1***", text, flags=re.I)
    text = re.sub(r"\bxai-[A-Za-z0-9]{8,}", "xai-***", text)
    return text


def safe_name(name):
    """Ký hiệu token -> tên thư mục an toàn (chặn ../ và ký tự lạ)."""
    cleaned = re.sub(r"[^A-Za-z0-9_-]", "_", str(name)).strip("_")
    return cleaned[:40] or "TOKEN"


def as_local(now=None):
    """Giờ máy (có múi giờ). now không có múi giờ được hiểu là giờ máy."""
    if now is None:
        return datetime.now().astimezone()
    if now.tzinfo is None:
        return now.astimezone()
    return now.astimezone()


def format_filename_stamp(now=None):
    """YYYY-MM-DD_HH-MM-SS+0700 — giờ máy kèm offset, không có dấu ':'."""
    now = as_local(now)
    return now.strftime("%Y-%m-%d_%H-%M-%S") + now.strftime("%z")


def _fmt_aware(now):
    """Định dạng datetime đã có múi giờ, không đổi sang giờ máy. Ví dụ: 2026-12-06 20:49:00 (UTC+07:00)."""
    off = now.strftime("%z")  # +0700 / -0530
    pretty = f"UTC{off[:3]}:{off[3:]}" if len(off) == 5 else f"UTC{off}"
    return now.strftime(f"%Y-%m-%d %H:%M:%S ({pretty})")


def format_display_stamp(now=None):
    """Giờ máy (hoặc now đã đưa về giờ máy). Ví dụ: 2026-12-06 20:49:00 (UTC+07:00)."""
    return _fmt_aware(as_local(now))


def pid_is_alive(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False


class RunLock:
    """Chặn hai lần chạy (--once hoặc --loop) ghi đè nhau.
    Dùng O_EXCL + PID; thêm flock (Unix) hoặc msvcrt (Windows).
    Nếu tiến trình giữ khóa đã chết, khóa được coi là hết hạn."""

    def __init__(self, path, stale_seconds=6 * 3600):
        self.path = Path(path)
        self.stale_seconds = stale_seconds
        self._fh = None

    def acquire(self):
        if self._fh is not None:
            return True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                fd = os.open(str(self.path), os.O_CREAT | os.O_EXCL | os.O_RDWR)
            except FileExistsError:
                if self._is_stale():
                    try:
                        self.path.unlink()
                    except OSError:
                        return False
                    continue
                return False
            try:
                fh = os.fdopen(fd, "r+")
            except OSError:
                try:
                    os.close(fd)
                except OSError:
                    pass
                return False
            if not self._try_lock(fh):
                fh.close()
                try:
                    self.path.unlink()
                except OSError:
                    pass
                return False
            fh.write(f"{os.getpid()} {time.time():.0f}\n")
            fh.flush()
            self._fh = fh
            return True
        return False

    def _try_lock(self, fh):
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False

    def _is_stale(self):
        try:
            text = self.path.read_text(encoding="utf-8", errors="ignore").strip().split()
            pid = int(text[0]) if text else 0
            ts = float(text[1]) if len(text) > 1 else 0.0
        except (OSError, ValueError, IndexError):
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                return True
            return age > self.stale_seconds
        if pid_is_alive(pid):
            return False
        if ts and (time.time() - ts) < 2:
            return False  # vừa ghi, tránh đua
        return True

    def release(self):
        fh, self._fh = self._fh, None
        if fh is not None:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            try:
                fh.close()
            except OSError:
                pass
        try:
            self.path.unlink()
        except OSError:
            pass

    def __enter__(self):
        if not self.acquire():
            raise RuntimeError("không lấy được khóa chạy")
        return self

    def __exit__(self, *exc):
        self.release()
        return False


# ============================================================
# HTTP: Session + retry/backoff
# ============================================================
class ApiError(Exception):
    pass


def new_session():
    s = requests.Session()
    s.headers.update({"User-Agent": "holder-tracker/1.0"})
    return s


def request_with_retry(session, method, url, max_tries=4, timeout=30, secrets=(),
                       allow_redirects=True, **kwargs):
    """Gọi HTTP, thử lại tối đa max_tries lần khi gặp 429/5xx/lỗi mạng.
    Tôn trọng header Retry-After. Lỗi cuối cùng ném ApiError (đã che khóa)."""
    last = "không rõ"
    for attempt in range(1, max_tries + 1):
        wait = min(2 ** attempt, 30)  # 2,4,8,16s
        try:
            resp = session.request(method, url, timeout=timeout,
                                   allow_redirects=allow_redirects, **kwargs)
        except requests.RequestException as e:
            last = f"lỗi mạng: {redact(e, *secrets)}"
        else:
            if 300 <= resp.status_code < 400 and not allow_redirects:
                raise ApiError(f"HTTP {resp.status_code} (không đi theo chuyển hướng)")
            if resp.status_code == 429 or resp.status_code >= 500:
                last = f"HTTP {resp.status_code}"
                ra = resp.headers.get("Retry-After")
                if ra:
                    try:
                        wait = min(max(float(ra), 0), 120)
                    except ValueError:
                        pass
            elif resp.status_code >= 400:
                raise ApiError(f"HTTP {resp.status_code} (không thử lại)")
            else:
                return resp
        if attempt < max_tries:
            print(f"   ⏳ {last} - thử lại sau {wait:.0f}s (lần {attempt}/{max_tries})")
            time.sleep(wait)
    raise ApiError(f"Thất bại sau {max_tries} lần thử ({last})")


# ============================================================
# Helius
# ============================================================
class CreditCounter:
    def __init__(self):
        self.get_token_accounts_calls = 0
        self.get_token_supply_calls = 0

    @property
    def credits(self):
        return (self.get_token_accounts_calls * HELIUS_CREDITS_PER_GETTOKENACCOUNTS
                + self.get_token_supply_calls * HELIUS_CREDITS_PER_GETTOKENSUPPLY)


HELIUS_HOST = "mainnet.helius-rpc.com"


def helius_url():
    return "https://mainnet.helius-rpc.com/"


def assert_helius_url(url):
    """Chỉ cho phép đúng host Helius mainnet (khóa nằm trên query, không được đi theo redirect)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host != HELIUS_HOST:
        raise ApiError("URL Helius không hợp lệ (chỉ được gọi https://mainnet.helius-rpc.com).")


def helius_rpc(session, cfg, method, params, counter=None):
    """Gọi JSON-RPC của Helius. Khóa gửi qua tham số URL nhưng luôn bị che khi báo lỗi."""
    url = helius_url()
    assert_helius_url(url)
    payload = {"jsonrpc": "2.0", "id": "holder-tracker", "method": method, "params": params}
    resp = request_with_retry(
        session, "POST", url, params={"api-key": cfg.helius_api_key},
        json=payload, secrets=(cfg.helius_api_key,), allow_redirects=False,
    )
    final = getattr(resp, "url", "") or url
    assert_helius_url(final)
    if counter is not None:
        if method == "getTokenAccounts":
            counter.get_token_accounts_calls += 1
        elif method == "getTokenSupply":
            counter.get_token_supply_calls += 1
    try:
        data = resp.json()
    except ValueError:
        raise ApiError("Helius trả về dữ liệu không phải JSON")
    if isinstance(data, dict) and data.get("error"):
        msg = data["error"].get("message") if isinstance(data["error"], dict) else data["error"]
        raise ApiError(f"Helius báo lỗi: {redact(msg, cfg.helius_api_key)}")
    if not isinstance(data, dict) or "result" not in data:
        raise ApiError("Helius trả về dữ liệu thiếu 'result'")
    return data["result"]


def get_token_supply(session, cfg, mint, counter=None):
    """Trả về (supply_raw:int, decimals:int)."""
    result = helius_rpc(session, cfg, "getTokenSupply", [mint], counter)
    value = (result or {}).get("value") or {}
    try:
        return int(value["amount"]), int(value["decimals"])
    except (KeyError, TypeError, ValueError):
        raise ApiError("getTokenSupply trả về dữ liệu không đọc được")


def fetch_token_accounts(session, cfg, mint, counter=None):
    """Lấy mọi token account của mint, phân trang 1..MAX_PAGES (mỗi trang tối đa page_limit).
    Dừng khi trang trả về ít hơn page_limit. Trả về (accounts, complete, pages)."""
    accounts = []
    complete = False
    pages = 0
    for page in range(1, cfg.max_pages + 1):
        params = {"mint": mint, "page": page, "limit": cfg.page_limit}
        result = helius_rpc(session, cfg, "getTokenAccounts", params, counter)
        pages += 1
        batch = (result or {}).get("token_accounts") or []
        accounts.extend(batch)
        if len(batch) < cfg.page_limit:
            complete = True
            break
    return accounts, complete, pages


# ============================================================
# Danh sách loại trừ động (pool/CEX)
# ============================================================
def load_exclude_file(path):
    """Đọc exclude_wallets.txt (mỗi dòng một địa chỉ, # là ghi chú). Bỏ dòng sai và báo."""
    found = {}
    path = Path(path)
    if not path.exists():
        return found
    for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        addr = line.split("#", 1)[0].strip()
        if not addr:
            continue
        if is_valid_address(addr):
            found[addr] = "do bạn tự thêm"
        else:
            print(f"⚠️ {path.name} dòng {lineno}: địa chỉ không hợp lệ, bỏ qua: {addr[:12]}...")
    return found


def fetch_dexscreener_pairs(session, mint):
    """Địa chỉ pool/pair của token từ DexScreener (công khai, không cần khóa)."""
    try:
        resp = request_with_retry(
            session, "GET", f"https://api.dexscreener.com/latest/dex/tokens/{mint}", timeout=20)
        pairs = (resp.json() or {}).get("pairs") or []
    except (ApiError, ValueError) as e:
        print(f"   ⚠️ DexScreener lỗi ({e}) - bỏ qua nguồn này.")
        return {}
    out = {}
    for p in pairs:
        addr = p.get("pairAddress")
        if addr and is_valid_address(addr):
            out[addr] = f"pool {p.get('dexId', '?')}"
    return out


def fetch_rugcheck_known(session, mint):
    """knownAccounts của RugCheck. Trả về (loại_trừ, creator).
    AMM/CLOB/LOCKER bị loại; CREATOR được giữ lại nhưng gắn nhãn."""
    try:
        resp = request_with_retry(
            session, "GET", f"https://api.rugcheck.xyz/v1/tokens/{mint}/report", timeout=30)
        data = resp.json() or {}
    except (ApiError, ValueError) as e:
        print(f"   ⚠️ RugCheck lỗi ({e}) - bỏ qua nguồn này.")
        return {}, {}
    excluded, creators = {}, {}
    known = data.get("knownAccounts") or {}
    if isinstance(known, dict):
        for addr, info in known.items():
            if not is_valid_address(addr):
                continue
            info = info if isinstance(info, dict) else {}
            kind = str(info.get("type", "")).upper()
            name = info.get("name") or kind or "known"
            if kind == "CREATOR":
                creators[addr] = "ví tạo token (creator)"
            else:
                excluded[addr] = f"RugCheck: {name}"
    creator = data.get("creator")
    if creator and is_valid_address(creator):
        creators.setdefault(creator, "ví tạo token (creator)")
    return excluded, creators


def build_exclusions(session, cfg, mint):
    """Trả về dict {địa chỉ: lý do}. Dùng để khớp CẢ owner lẫn token account."""
    excl = dict(KNOWN_PROGRAM_IDS)
    excl.update(load_exclude_file(cfg.exclude_file))
    excl.update(fetch_dexscreener_pairs(session, mint))
    rc_excl, creators = fetch_rugcheck_known(session, mint)
    excl.update(rc_excl)
    for c in creators:  # creator vẫn được giữ, chỉ gắn nhãn
        if c in excl and excl[c] != "do bạn tự thêm":
            del excl[c]
    return excl, creators


# ============================================================
# Snapshot
# ============================================================
SNAPSHOT_VERSION = 2
# Chấp nhận cả tên mới (có offset +0700) và tên cũ (không offset).
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}([+-]\d{4})?\.json$")


def build_snapshot(mint, accounts, complete, supply_raw, decimals, exclusions, pages):
    """Gộp token account -> số dư theo owner (số nguyên, đơn vị thô).
    Lưu TOÀN BỘ owner; danh sách loại trừ được áp dụng lúc so sánh."""
    holders = {}
    excluded_owners = set()
    for acc in accounts:
        owner = acc.get("owner")
        addr = acc.get("address")
        try:
            amount = int(acc.get("amount", 0))
        except (TypeError, ValueError):
            continue
        if not owner or amount <= 0:
            continue
        holders[owner] = holders.get(owner, 0) + amount
        if owner in exclusions or (addr and addr in exclusions):
            excluded_owners.add(owner)
    return {
        "version": SNAPSHOT_VERSION,
        "mint": mint,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "timestamp_local": as_local().isoformat(timespec="seconds"),
        "complete": bool(complete),
        "pages": pages,
        "fetched_accounts": len(accounts),
        "holder_count": len(holders),
        "decimals": decimals,
        "supply_raw": str(supply_raw),
        "excluded_owners": sorted(excluded_owners),
        "holders": {k: str(v) for k, v in holders.items()},
    }


def snapshot_is_valid(snap, min_holders=1):
    """Snapshot hợp lệ để dùng so sánh?"""
    try:
        if not isinstance(snap, dict) or snap.get("version") != SNAPSHOT_VERSION:
            return False
        holders = snap["holders"]
        if not isinstance(holders, dict) or len(holders) < min_holders:
            return False
        if int(snap["decimals"]) < 0 or int(snap["supply_raw"]) <= 0:
            return False
        if not isinstance(snap["complete"], bool):
            return False
        total = sum(int(v) for v in holders.values())
        if total <= 0:
            return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def check_new_snapshot(snap, prev, cfg):
    """Trả về (ok, lý do). Không lưu kết quả rỗng/ngắn bất thường."""
    if not snap["holders"]:
        return False, "kết quả rỗng"
    if len(snap["holders"]) < cfg.min_valid_holders:
        return False, f"quá ngắn ({len(snap['holders'])} ví < {cfg.min_valid_holders})"
    total = sum(int(v) for v in snap["holders"].values())
    if total > int(snap["supply_raw"]):
        return False, "tổng số dư holder lớn hơn tổng cung (dữ liệu lỗi)"
    if snap["complete"] and prev and prev.get("complete"):
        if snap["holder_count"] < cfg.min_ratio * prev["holder_count"]:
            return False, (f"số ví giảm bất thường ({prev['holder_count']} -> {snap['holder_count']}), "
                           "nghi API trả thiếu")
    return True, ""


def snapshot_files(token_dir):
    token_dir = Path(token_dir)
    if not token_dir.exists():
        return []
    return sorted(p for p in token_dir.iterdir() if TS_RE.match(p.name))


def load_snapshot(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def load_last_valid_snapshot(token_dir, min_holders=1):
    """Snapshot hợp lệ mới nhất (bỏ qua file hỏng). Trả về (snap, tên_file) hoặc (None, None)."""
    for p in reversed(snapshot_files(token_dir)):
        snap = load_snapshot(p)
        if snapshot_is_valid(snap, min_holders):
            return snap, p.stem
        print(f"   ⚠️ Bỏ qua snapshot không hợp lệ: {p.name}")
    return None, None


def save_snapshot(token_dir, snap, now=None):
    """Ghi atomic, tên theo giây giờ máy kèm offset. Trả về stem."""
    token_dir = Path(token_dir)
    token_dir.mkdir(parents=True, exist_ok=True)
    now = as_local(now)
    stem = format_filename_stamp(now)
    path = token_dir / f"{stem}.json"
    if path.exists():  # chạy 2 lần trong cùng 1 giây: hiếm, tăng 1 giây
        return save_snapshot(token_dir, snap, now + timedelta(seconds=1))
    tmp = token_dir / f"{stem}.json.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f)
    os.replace(tmp, path)
    return stem


def prune_snapshots(token_dir, keep=48):
    files = snapshot_files(token_dir)
    for p in files[:-keep] if len(files) > keep else []:
        try:
            p.unlink()
        except OSError as e:
            print(f"   ⚠️ Không xóa được {p.name}: {e}")


# ============================================================
# So sánh hai snapshot
# ============================================================
def pct_of_supply(raw_amount, supply_raw):
    """% của tổng cung. raw_amount và supply_raw cùng đơn vị thô."""
    if supply_raw <= 0:
        return 0.0
    return raw_amount / supply_raw * 100.0


def ui_amount(raw_amount, decimals):
    return raw_amount / (10 ** decimals)


def effective_exclusions(cur, prev, exclusions):
    ex = set(exclusions)
    ex.update(cur.get("excluded_owners", []))
    if prev:
        ex.update(prev.get("excluded_owners", []))
    return ex


def compare_snapshots(cur, prev, exclusions, creators=None, cfg=None):
    """So sánh. Phân loại:
      tang / giam           : có ở cả hai lần, số dư đổi, VÀ cả hai snapshot ĐỦ
      moi                   : chỉ có ở lần này VÀ lần trước ĐỦ -> ví mới thật sự
      thoat                 : chỉ có ở lần trước VÀ lần này ĐỦ -> đã bán sạch
      khong_ro_tang/giam    : có ở cả hai lần nhưng một snapshot CHƯA ĐỦ
                              (trang Helius không sắp theo số dư, có thể đếm thiếu)
      khong_ro_moi          : chỉ có ở lần này nhưng lần trước THIẾU -> chưa chắc là mới
      roi_top_khong_ro      : chỉ có ở lần trước nhưng lần này THIẾU -> chưa chắc đã thoát
    Mọi nhóm 'không rõ' KHÔNG được xếp hạng gom/xả."""
    creators = creators or {}
    suspect_pct = cfg.suspect_pct if cfg else 5.0
    exclude_suspects = cfg.exclude_suspects if cfg else False
    ex = effective_exclusions(cur, prev, exclusions)
    supply = int(cur["supply_raw"])
    dec = int(cur["decimals"])

    def label_for(wallet, amount_raw):
        notes = []
        if wallet in creators:
            notes.append("ví tạo token")
        pct = pct_of_supply(amount_raw, supply)
        pda = False
        try:
            pda = not is_on_curve(wallet)
        except ValueError:
            pass
        if pda:
            notes.append("nghi pool/CEX (địa chỉ PDA)")
        elif pct >= suspect_pct:
            notes.append(f"nghi pool/CEX (giữ {pct:.1f}% supply)")
        return notes

    cur_h = {k: int(v) for k, v in cur["holders"].items() if k not in ex}
    prev_h = {k: int(v) for k, v in prev["holders"].items() if k not in ex}
    both_complete = bool(cur["complete"] and prev["complete"])
    rows = []
    for w in set(cur_h) | set(prev_h):
        c = cur_h.get(w, 0)
        p = prev_h.get(w, 0)
        if w in cur_h and w in prev_h:
            if c == p:
                continue
            if both_complete:
                status = "tang" if c > p else "giam"
            else:
                status = "khong_ro_tang" if c > p else "khong_ro_giam"
        elif w in cur_h:
            status = "moi" if prev["complete"] else "khong_ro_moi"
        else:
            status = "thoat" if cur["complete"] else "roi_top_khong_ro"
        notes = label_for(w, max(c, p))
        suspect = any(n.startswith("nghi pool/CEX") for n in notes)
        if exclude_suspects and suspect:
            continue
        rows.append({
            "wallet": w, "status": status, "notes": notes, "suspect": suspect,
            "prev_raw": p, "current_raw": c, "diff_raw": c - p,
            "prev": ui_amount(p, dec), "current": ui_amount(c, dec),
            "diff": ui_amount(c - p, dec),
            "pct_supply_current": pct_of_supply(c, supply),
            "pct_supply_diff": pct_of_supply(c - p, supply),
            # bán gần hết (còn < 1% số dư cũ) nhưng không về đúng 0 (hay còn "bụi")
            "near_exit": status == "giam" and p > 0 and c * 100 < p,
            "remaining_pct": (c / p * 100.0) if p > 0 else None,
        })
    unknown_statuses = ("khong_ro_moi", "roi_top_khong_ro", "khong_ro_tang", "khong_ro_giam")
    ranked = [r for r in rows if r["status"] in ("tang", "moi", "giam", "thoat")]
    # Khoá phụ là địa chỉ ví để thứ tự khi hoà số dư luôn cố định giữa các lần chạy.
    acc = sorted((r for r in ranked if r["status"] in ("tang", "moi") and not r["suspect"]),
                 key=lambda r: (-r["diff_raw"], r["wallet"]))
    dist = sorted((r for r in ranked if r["status"] in ("giam", "thoat") and not r["suspect"]),
                  key=lambda r: (r["diff_raw"], r["wallet"]))
    # Ví nghi pool/CEX/PDA: tách riêng, KHÔNG xếp hạng gom/xả (biến động của pool phản ánh người mua bán).
    sus = sorted((r for r in ranked if r["suspect"]),
                 key=lambda r: (-abs(r["diff_raw"]), r["wallet"]))
    unknown = sorted((r for r in rows if r["status"] in unknown_statuses),
                     key=lambda r: (-abs(r["diff_raw"]), -max(r["current_raw"], r["prev_raw"]), r["wallet"]))
    n = cfg.top_n if cfg else 10
    return {
        "top_accumulating": acc[:n],
        "top_distributing": dist[:n],
        "suspects": sus[:n],
        "suspect_count": len(sus),
        "unknown": unknown[:n],
        "unknown_count": len(unknown),
        "changed_count": len(acc) + len(dist) + len(sus),
        "cur_complete": cur["complete"],
        "prev_complete": prev["complete"],
        "decimals": dec,
        "supply_ui": ui_amount(supply, dec),
        "gap_seconds": snapshot_gap_seconds(prev, cur),
        "summary": summarize_changes(cur, prev, ex, rows, supply, dec) if both_complete else None,
    }


def snapshot_gap_seconds(prev, cur):
    """Số giây giữa hai snapshot (theo timestamp_utc). None nếu thiếu/sai định dạng."""
    try:
        a = datetime.fromisoformat(prev["timestamp_utc"])
        b = datetime.fromisoformat(cur["timestamp_utc"])
        return max(0.0, (b - a).total_seconds())
    except (KeyError, TypeError, ValueError):
        return None


def summarize_changes(cur, prev, ex, rows, supply, dec):
    """Tổng kết toàn bộ biến động (không chỉ top N), để người đọc biết bức tranh chung.
    Chỉ tính khi CẢ HAI snapshot đủ. Ví pool/CEX nghi ngờ nằm riêng; ví bị loại hẳn tính ở excluded_*."""
    normal = [r for r in rows if not r["suspect"] and r["status"] in ("tang", "moi", "giam", "thoat")]
    sus = [r for r in rows if r["suspect"] and r["status"] in ("tang", "moi", "giam", "thoat")]
    up = [r for r in normal if r["diff_raw"] > 0]
    down = [r for r in normal if r["diff_raw"] < 0]
    ex_diff = sum(int(cur["holders"].get(w, 0)) - int(prev["holders"].get(w, 0)) for w in ex)
    ex_changed = sum(1 for w in ex if int(cur["holders"].get(w, 0)) != int(prev["holders"].get(w, 0)))
    return {
        "up_count": len(up),
        "down_count": len(down),
        "new_count": sum(1 for r in normal if r["status"] == "moi"),
        "exit_count": sum(1 for r in normal if r["status"] == "thoat" or r["near_exit"]),
        "up_pct": sum(pct_of_supply(r["diff_raw"], supply) for r in up),
        "down_pct": sum(pct_of_supply(r["diff_raw"], supply) for r in down),
        "net_pct": sum(pct_of_supply(r["diff_raw"], supply) for r in normal),
        "suspect_net_pct": sum(pct_of_supply(r["diff_raw"], supply) for r in sus),
        "excluded_net_pct": pct_of_supply(ex_diff, supply),
        "excluded_changed": ex_changed,
        "supply_change_ui": ui_amount(int(cur["supply_raw"]) - int(prev["supply_raw"]), dec),
    }


# ============================================================
# Quy trình cho một token
# ============================================================
def process_token(session, cfg, symbol, mint, counter, now=None):
    """Quét một token. Trả về dict kết quả để xuất file, hoặc None nếu chưa có gì để so sánh."""
    print(f"\n--> Đang quét {symbol} ({mint[:6]}...{mint[-4:]})")
    token_dir = cfg.data_dir / safe_name(symbol)
    try:
        supply_raw, decimals = get_token_supply(session, cfg, mint, counter)
        accounts, complete, pages = fetch_token_accounts(session, cfg, mint, counter)
    except ApiError as e:
        print(f"❌ [{symbol}] Lỗi Helius: {e}. KHÔNG lưu snapshot.")
        return None

    if not complete:
        print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: snapshot CHƯA ĐỦ "
              f"(MAX_PAGES={cfg.max_pages}, {len(accounts)} token account).")
        print("   Trang Helius không sắp theo số dư, ví có nhiều token account có thể bị đếm thiếu.")
        print("   Sẽ KHÔNG xếp hạng gom/xả. Tăng MAX_PAGES trong .env nếu muốn quét đủ "
              "(công thức và ví dụ EXAMPLE: xem README).")

    exclusions, creators = build_exclusions(session, cfg, mint)
    snap = build_snapshot(mint, accounts, complete, supply_raw, decimals, exclusions, pages)
    prev, prev_name = load_last_valid_snapshot(token_dir, cfg.min_valid_holders)

    ok, reason = check_new_snapshot(snap, prev, cfg)
    if not ok:
        print(f"❌ [{symbol}] Không lưu snapshot: {reason}.")
        return None

    cur_name = save_snapshot(token_dir, snap, now)
    prune_snapshots(token_dir, cfg.keep_snapshots)
    state = "ĐỦ" if complete else "CHƯA ĐỦ (bị cắt)"
    print(f"✅ [{symbol}] Đã lưu snapshot {cur_name}: {snap['holder_count']} ví, dữ liệu {state}.")

    if not prev:
        print(f"ℹ️ [{symbol}] Đây là mốc đầu tiên. Cần thêm 1 lần chạy nữa để đối soát.")
        return None

    result = compare_snapshots(snap, prev, exclusions, creators, cfg)
    result.update({"symbol": symbol, "mint": mint,
                   "time_current": cur_name, "time_previous": prev_name})
    if not result["cur_complete"] or not result["prev_complete"]:
        print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: một hoặc cả hai mốc chưa đủ dữ liệu "
              f"(lần trước: {'ĐỦ' if result['prev_complete'] else 'CHƯA ĐỦ'}, "
              f"lần này: {'ĐỦ' if result['cur_complete'] else 'CHƯA ĐỦ'}).")
        print("   Mọi thay đổi số dư chỉ được đưa vào mục KHÔNG RÕ (độ tin cậy thấp), không xếp hạng.")
    if not result["changed_count"] and not result["unknown_count"]:
        print(f"[{symbol}] Không có biến động số dư so với mốc {prev_name}.")
        return None
    return result


# ============================================================
# Xuất file
# ============================================================
_STAMP_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})_(\d{2})-(\d{2})-(\d{2})(?:([+-])(\d{2})(\d{2}))?$")


def pretty_stamp(stem):
    """'2026-01-01_09-00-00+0700' -> '2026-01-01 09:00:00 (UTC+07:00)'. Chuỗi lạ giữ nguyên.

    Khi stem có offset, dùng chung _fmt_aware() với dòng 'XUẤT LÚC', giữ nguyên múi giờ trong tên file (không đổi sang giờ máy).
    """
    m = _STAMP_RE.match(str(stem))
    if not m:
        return str(stem)
    day, hh, mm, ss, sign, oh, om = m.groups()
    if not sign:
        return f"{day} {hh}:{mm}:{ss}"
    minutes = (1 if sign == "+" else -1) * (int(oh) * 60 + int(om))
    dt = datetime.strptime(f"{day} {hh}:{mm}:{ss}", "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone(timedelta(minutes=minutes)))
    return _fmt_aware(dt)


def format_gap(seconds):
    """Số giây -> 'x ngày y giờ' / 'x giờ y phút' / 'x phút'. None -> ''."""
    if seconds is None:
        return ""
    minutes = int(seconds // 60)
    if minutes < 1:
        return "dưới 1 phút"
    days, rem = divmod(minutes, 1440)
    hours, mins = divmod(rem, 60)
    if days:
        return f"{days} ngày {hours} giờ"
    if hours:
        return f"{hours} giờ {mins} phút"
    return f"{mins} phút"


SHORT_GAP_SECONDS = 600


def gap_lines(item):
    """Dòng 'khoảng cách giữa hai lần quét' (kèm cảnh báo nếu quá ngắn). Rỗng nếu không biết."""
    gap = item.get("gap_seconds")
    if gap is None:
        return []
    out = [f"Khoảng cách giữa hai lần quét: {format_gap(gap)}"]
    if gap < SHORT_GAP_SECONDS:
        out.append("⚠️ Hai lần quét cách nhau rất ngắn nên gần như không có biến động thật. "
                   "Nên chạy cách nhau ít nhất vài giờ.")
    return out


def summary_lines(item, symbol):
    """Khối TỔNG KẾT (toàn bộ ví thay đổi, không chỉ top). Rỗng nếu dữ liệu chưa đủ."""
    sm = item.get("summary")
    if not sm:
        return []
    lines = [
        "  [TỔNG KẾT - toàn bộ ví đổi số dư, không chỉ top]:",
        f"  - Ví tăng: {sm['up_count']} (trong đó ví mới: {sm['new_count']}) | "
        f"ví giảm: {sm['down_count']} (bán sạch hoặc gần sạch: {sm['exit_count']})",
        f"  - Tổng tăng {sm['up_pct']:+.4f}% | tổng giảm {sm['down_pct']:+.4f}% | "
        f"chênh lệch ví thường {sm['net_pct']:+.4f}% supply",
    ]
    if item.get("suspect_count"):
        lines.append(f"  - Ví nghi pool/CEX ({item['suspect_count']} ví, tách riêng): "
                     f"{sm['suspect_net_pct']:+.4f}% supply")
    if sm["excluded_changed"]:
        lines.append(f"  - Ví pool/hạ tầng đã loại ({sm['excluded_changed']} ví đổi số dư): "
                     f"{sm['excluded_net_pct']:+.4f}% supply "
                     "(với ví pool: tăng thường là có người bán vào pool, giảm là có người mua ra; chỉ là gợi ý)")
    if abs(sm["supply_change_ui"]) >= 0.5:
        lines.append(f"  - Tổng cung đổi {sm['supply_change_ui']:+,.2f} {symbol} giữa hai lần quét "
                     "(đốt hoặc phát thêm token)")
    lines.append("")
    return lines


def _fmt_row_lines(w, symbol, verb):
    notes = f"  [{'; '.join(w['notes'])}]" if w["notes"] else ""
    tag_new = "  🔥 [VÍ MỚI - lần đầu xuất hiện trong dữ liệu ĐỦ]" if w["status"] == "moi" else ""
    tag_out = "  [ĐÃ BÁN SẠCH]" if w["status"] == "thoat" else ""
    if w.get("near_exit"):
        tag_out = f"  [GẦN NHƯ BÁN SẠCH - còn {w['remaining_pct']:.2f}% số dư cũ]"
    return [
        f"  - Ví: {w['wallet']}{tag_new}{tag_out}{notes}",
        f"    {verb}: {w['diff']:+,.2f} {symbol} ({w['pct_supply_diff']:+.4f}% supply) "
        f"| Trước: {w['prev']:,.2f} -> Nay: {w['current']:,.2f} "
        f"({w['pct_supply_current']:.4f}% supply)",
        f"    Soi ví: https://solscan.io/account/{w['wallet']}",
        "",
    ]


UNKNOWN_LABELS = {
    "khong_ro_tang": "đổi số dư tăng (độ tin cậy thấp — dữ liệu chưa đủ)",
    "khong_ro_giam": "đổi số dư giảm (độ tin cậy thấp — dữ liệu chưa đủ)",
    "khong_ro_moi": "xuất hiện (chưa chắc mới — dữ liệu chưa đủ)",
    "roi_top_khong_ro": "rời danh sách/không rõ (dữ liệu chưa đủ)",
}


def _any_incomplete(results):
    return any(not r.get("cur_complete") or not r.get("prev_complete") for r in results)


def render_export(results, stamp):
    lines = [
        "====================================================",
        "  DANH SÁCH VÍ GOM/XẢ (POOL/CEX ĐÃ TÁCH RIÊNG THEO HEURISTIC)",
        f"  XUẤT LÚC: {stamp}   |   holder-tracker v{VERSION}",
        "  CHỈ ĐỂ THAM KHẢO - KHÔNG PHẢI TÍN HIỆU MUA/BÁN",
        "====================================================",
        "",
    ]
    if _any_incomplete(results):
        lines += [
            "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!",
            "  CẢNH BÁO: dữ liệu CHƯA ĐỦ (một hoặc cả hai lần quét bị cắt ở MAX_PAGES).",
            "  Trang Helius không sắp theo số dư; ví có nhiều token account có thể bị đếm thiếu.",
            "  Chương trình KHÔNG xếp hạng TOP GOM/XẢ trong trường hợp này.",
            "  Mọi thay đổi số dư (nếu có) nằm ở mục KHÔNG RÕ, độ tin cậy thấp.",
            "  Để quét đủ token lớn, tăng MAX_PAGES trong .env (xem README, ví dụ EXAMPLE ≈ 51 trang).",
            "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!",
            "",
        ]
    for item in results:
        symbol = item["symbol"]
        lines += [
            "----------------------------------------------------",
            f"🟢 TOKEN: {symbol}   (mint: {item['mint']})",
            f"Đối soát giữa: {pretty_stamp(item['time_previous'])} và {pretty_stamp(item['time_current'])}",
            *gap_lines(item),
            f"Dữ liệu lần trước: {'ĐỦ' if item['prev_complete'] else 'CHƯA ĐỦ'} | "
            f"lần này: {'ĐỦ' if item['cur_complete'] else 'CHƯA ĐỦ'}",
            "----------------------------------------------------", "",
            *summary_lines(item, symbol),
            "  [TOP VÍ GOM MẠNH (ACCUMULATING)]:",
        ]
        if not item.get("cur_complete") or not item.get("prev_complete"):
            lines += ["  (không xếp hạng vì dữ liệu chưa đủ — xem mục KHÔNG RÕ)", ""]
        elif not item["top_accumulating"]:
            lines += ["  (không có)", ""]
        for w in item["top_accumulating"]:
            lines += _fmt_row_lines(w, symbol, "Gom thêm")
        lines.append("  [TOP VÍ XẢ MẠNH (DISTRIBUTING)]:")
        if not item.get("cur_complete") or not item.get("prev_complete"):
            lines += ["  (không xếp hạng vì dữ liệu chưa đủ — xem mục KHÔNG RÕ)", ""]
        elif not item["top_distributing"]:
            lines += ["  (không có)", ""]
        for w in item["top_distributing"]:
            lines += _fmt_row_lines(w, symbol, "Xả bớt")
        if item.get("suspects"):
            lines += [
                f"  [NGHI POOL/CEX/PDA - {item['suspect_count']} ví, KHÔNG xếp hạng gom/xả] "
                "Biến động của pool/sàn chủ yếu phản ánh người khác mua bán, không phải một cá mập gom/xả:",
            ]
            for w in item["suspects"]:
                lines += _fmt_row_lines(w, symbol, "Tăng" if w["diff_raw"] > 0 else "Giảm")
        if item["unknown_count"]:
            lines += [
                f"  [KHÔNG RÕ / ĐỘ TIN CẬY THẤP - {item['unknown_count']} ví] "
                "Dữ liệu một trong hai lần chưa đủ nên KHÔNG xếp hạng "
                "(không kết luận ví mới, ví đã thoát, hay gom/xả):",
            ]
            for w in item["unknown"]:
                kind = UNKNOWN_LABELS.get(w["status"], w["status"])
                notes = f" [{'; '.join(w['notes'])}]" if w["notes"] else ""
                lines.append(f"  - Ví: {w['wallet']} - {kind}{notes}")
                if w["status"] in ("khong_ro_tang", "khong_ro_giam"):
                    lines.append(
                        f"    Đổi: {w['diff']:+,.2f} {symbol} ({w['pct_supply_diff']:+.4f}% supply) "
                        f"| Trước: {w['prev']:,.2f} -> Nay: {w['current']:,.2f} "
                        f"({w['pct_supply_current']:.4f}% supply)"
                    )
                lines.append(f"    Soi ví: https://solscan.io/account/{w['wallet']}")
                lines.append("")
            lines.append("")
        lines.append("")
    return "\n".join(lines)


def export_wallets_to_file(results, cfg, now=None):
    if not results:
        return None
    now = as_local(now)
    file_stamp = format_filename_stamp(now)
    cfg.export_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.export_dir / f"WALLETS_{file_stamp}.txt"
    path.write_text(render_export(results, format_display_stamp(now)), encoding="utf-8")
    print(f"📁 Đã xuất danh sách ví ra file: {path}")
    return path


# ============================================================
# AI tóm tắt (tuỳ chọn): Grok (xAI) hoặc Gemini. Mặc định TẮT nếu không có khóa.
# Chỉ gửi số liệu on-chain công khai (địa chỉ ví + % supply), không gửi khóa/đường dẫn/dữ liệu cá nhân.
# ============================================================
def compact_for_ai(results):
    """Rút gọn dữ liệu gửi cho AI: địa chỉ ví công khai + % supply, tổng kết (tong_ket),
    khoảng cách giữa hai lần quét (khoang_cach_giay), và nhóm nghi pool/CEX
    (nghi_pool_cex_khong_xep_hang — không phải gom/xả). Không gửi khóa, đường dẫn hay dữ liệu cá nhân."""
    out = []
    for r in results:
        def cut(rows):
            return [{"wallet": w["wallet"], "status": w["status"], "ghi_chu": w["notes"],
                     "diff": round(w["diff"], 2), "pct_supply_diff": round(w["pct_supply_diff"], 4),
                     "pct_supply_now": round(w["pct_supply_current"], 4)} for w in rows]
        out.append({"symbol": r["symbol"], "truoc": r["time_previous"], "nay": r["time_current"],
                    "du_lieu_lan_truoc_day_du": r["prev_complete"],
                    "du_lieu_lan_nay_day_du": r["cur_complete"],
                    "khoang_cach_giay": r.get("gap_seconds"),
                    "tong_ket": r.get("summary"),
                    "top_gom": cut(r["top_accumulating"]), "top_xa": cut(r["top_distributing"]),
                    "nghi_pool_cex_khong_xep_hang": cut(r.get("suspects", []))})
    return out


def build_ai_prompt(results, lang=DEFAULT_AI_LANG):
    data = json.dumps(compact_for_ai(results), ensure_ascii=False, indent=2)
    if lang == "en":
        return (
            "You describe Solana on-chain data. Below are holder balance changes for a few tokens.\n\n"
            f"{data}\n\n"
            "How to read the keys: 'top_gom' / 'top_xa' are the rankings of accumulating and "
            "distributing wallets; 'nghi_pool_cex_khong_xep_hang' lists suspected pool/CEX/PDA wallets - "
            "these are NOT accumulation or distribution (pool/exchange movements mostly reflect other "
            "people trading, and may be missed or mislabeled); 'tong_ket' is the total over every wallet "
            "whose balance changed, not just the top; 'khoang_cach_giay' is the number of seconds "
            "between the two scans.\n"
            "IMPORTANT: this is NOT a buy or sell signal and you must NOT predict prices. "
            "One owner may split funds across many wallets. "
            "If a scan's data is incomplete, a 'new' wallet may not really be new.\n"
            "Write a short report in English: (1) which token has the most accumulation/distribution "
            "by % of supply (use only top_gom/top_xa, not the suspected-pool group); "
            "(2) notable wallets for each token; (3) the limits of this data. "
            "Give no investment advice."
        )
    return (
        "Bạn là người mô tả dữ liệu on-chain Solana. Dưới đây là biến động số dư ví holder "
        "của một số token.\n\n"
        f"{data}\n\n"
        "Cách đọc các khóa: 'top_gom' / 'top_xa' là bảng xếp hạng ví gom và ví xả; "
        "'nghi_pool_cex_khong_xep_hang' là ví nghi pool/CEX/PDA — đây KHÔNG phải gom hay xả "
        "(biến động của pool/sàn chủ yếu phản ánh người khác mua bán, có thể còn sót hoặc gắn nhầm); "
        "'tong_ket' là tổng mọi ví đổi số dư, không chỉ top; "
        "'khoang_cach_giay' là số giây giữa hai lần quét.\n"
        "QUAN TRỌNG: đây KHÔNG phải tín hiệu mua hay bán và KHÔNG được dự đoán giá. "
        "Một chủ ví có thể chia nhỏ tiền ra nhiều ví. "
        "Nếu dữ liệu một lần chưa đầy đủ thì ví 'mới' chưa chắc là mới.\n"
        "Hãy viết báo cáo ngắn bằng tiếng Việt: (1) token nào có nhiều gom/xả nhất theo % supply "
        "(chỉ dùng top_gom/top_xa, không dùng nhóm nghi pool); "
        "(2) các ví đáng chú ý của từng token; (3) những hạn chế của dữ liệu này. "
        "Không đưa ra lời khuyên đầu tư."
    )


_AI_SYSTEM = {
    "vi": "Bạn mô tả dữ liệu on-chain Solana. Không đưa lời khuyên đầu tư, không dự đoán giá.",
    "en": "You describe Solana on-chain data. Give no investment advice and make no price predictions.",
}


def _ai_lang(cfg):
    lang = getattr(cfg, "ai_lang", DEFAULT_AI_LANG)
    return lang if lang in AI_LANGS else DEFAULT_AI_LANG


def build_gemini_prompt(results):  # tên cũ, giữ để tương thích
    return build_ai_prompt(results)


def assert_xai_url(url):
    """Chỉ cho phép đúng https://api.x.ai (khóa nằm trong header, không được đi theo redirect)."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host != XAI_HOST:
        raise ApiError("URL xAI không hợp lệ (chỉ được gọi https://api.x.ai).")


def generate_report_with_grok(results, cfg, session=None):
    """Tóm tắt bằng Grok (xAI chat completions). Trả về văn bản hoặc None.
    Không bao giờ làm sập chương trình; không in khóa."""
    if not cfg.xai_api_key:
        print("⚠️ AI_PROVIDER=grok nhưng thiếu XAI_API_KEY - bỏ qua Grok.")
        return None
    model = cfg.xai_model or DEFAULT_XAI_MODEL
    session = session or new_session()
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _AI_SYSTEM[_ai_lang(cfg)]},
            {"role": "user", "content": build_ai_prompt(results, _ai_lang(cfg))},
        ],
        "temperature": 0.2,
        "stream": False,
    }
    try:
        assert_xai_url(XAI_CHAT_URL)
        resp = request_with_retry(
            session, "POST", XAI_CHAT_URL, timeout=60, secrets=(cfg.xai_api_key,),
            allow_redirects=False, json=payload,
            headers={"Authorization": f"Bearer {cfg.xai_api_key}", "Content-Type": "application/json"},
        )
        assert_xai_url(getattr(resp, "url", "") or XAI_CHAT_URL)
        data = resp.json()
        text = (data["choices"][0]["message"]["content"] or "").strip()
    except Exception as e:  # noqa: BLE001 - AI chỉ là phần phụ, lỗi gì cũng tắt AI
        print(f"❌ Lỗi Grok: {redact(e, cfg.xai_api_key)}")
        return None
    print("\n========= BÁO CÁO GROK (THAM KHẢO, KHÔNG PHẢI TÍN HIỆU) =========")
    print(text)
    return text or None


def generate_ai_report(results, cfg, session=None):
    """Gọi nhà cung cấp AI đã chọn (grok|gemini|none). Trả về (nhãn, văn bản) hoặc (None, None)."""
    if cfg.ai_provider == "grok":
        return "GROK", generate_report_with_grok(results, cfg, session)
    if cfg.ai_provider == "gemini":
        return "GEMINI", generate_report_with_gemini(results, cfg)
    return None, None


def generate_report_with_gemini(results, cfg):
    """Trả về văn bản báo cáo hoặc None. Không bao giờ làm sập chương trình."""
    if not cfg.gemini_api_key:
        print("⚠️ AI_PROVIDER=gemini (hoặc USE_GEMINI=1) nhưng thiếu GEMINI_API_KEY - bỏ qua Gemini.")
        return None
    if not cfg.gemini_model:
        print("⚠️ Dùng Gemini nhưng chưa đặt GEMINI_MODEL trong .env - bỏ qua Gemini.")
        return None
    try:
        from google import genai  # chỉ nạp khi cần
    except ImportError:
        print("⚠️ Chưa cài google-genai (pip install -r requirements-gemini.txt) - bỏ qua Gemini.")
        return None
    try:
        client = genai.Client(api_key=cfg.gemini_api_key)
        resp = client.models.generate_content(model=cfg.gemini_model, contents=build_ai_prompt(results, _ai_lang(cfg)))
        text = (resp.text or "").strip()
    except Exception as e:  # noqa: BLE001 - thư viện bên ngoài, lỗi gì cũng chỉ báo
        print(f"❌ Lỗi Gemini: {redact(e, cfg.gemini_api_key)}")
        return None
    print("\n========= BÁO CÁO GEMINI (THAM KHẢO, KHÔNG PHẢI TÍN HIỆU) =========")
    print(text)
    return text or None


# ============================================================
# Telegram (tuỳ chọn)
# ============================================================
def chunk_text(text, size=4000):
    return [text[i:i + size] for i in range(0, len(text), size)] or [""]


def send_telegram_message(session, cfg, text):
    """Gửi văn bản thuần (không parse_mode). Trả về số đoạn gửi thành công."""
    if not cfg.telegram_bot_token or not cfg.telegram_chat_id:
        return 0
    url = f"https://api.telegram.org/bot{cfg.telegram_bot_token}/sendMessage"
    sent = 0
    for part in chunk_text(text, 4000):
        try:
            resp = session.post(url, json={"chat_id": cfg.telegram_chat_id, "text": part}, timeout=15)
            if resp.status_code != 200:
                print(f"❌ Telegram trả HTTP {resp.status_code}")
                continue
            sent += 1
        except requests.RequestException as e:
            print(f"❌ Lỗi gửi Telegram: {redact(e, cfg.telegram_bot_token)}")
    return sent


def build_console_summary(results, top=3):
    """Bản tóm tắt ngắn in ra màn hình, để không phải mở file mới biết kết quả."""
    lines = []
    for r in results:
        sym = r["symbol"]
        head = f"\n📊 {sym}: {pretty_stamp(r.get('time_previous'))} -> {pretty_stamp(r.get('time_current'))}"
        gap = format_gap(r.get("gap_seconds"))
        lines.append(head + (f" (cách {gap})" if gap else ""))
        lines += ["   " + x for x in gap_lines(r)[1:]]
        sm = r.get("summary")
        if sm:
            lines.append(f"   Ví tăng {sm['up_count']} ({sm['new_count']} mới) | ví giảm {sm['down_count']} "
                         f"({sm['exit_count']} bán sạch/gần sạch) | chênh lệch ví thường {sm['net_pct']:+.4f}% supply")
            if sm["excluded_changed"]:
                lines.append(f"   Ví pool/hạ tầng đã loại: {sm['excluded_net_pct']:+.4f}% supply")
        for title, rows in (("Gom", r.get("top_accumulating", [])[:top]),
                            ("Xả", r.get("top_distributing", [])[:top])):
            for w in rows:
                lines.append(f"   {title}: {w['wallet'][:6]}...{w['wallet'][-4:]} "
                             f"{w['pct_supply_diff']:+.4f}% supply")
        if r.get("suspect_count"):
            lines.append(f"   ({r['suspect_count']} ví nghi pool/CEX được tách riêng trong file)")
        if r.get("unknown_count"):
            lines.append(f"   ({r['unknown_count']} ví không rõ vì dữ liệu chưa đủ)")
    return "\n".join(lines)


def build_telegram_text(results):
    lines = ["BÁO CÁO HOLDER (tham khảo, không phải tín hiệu mua/bán)"]
    for r in results:
        gap = format_gap(r.get("gap_seconds"))
        lines.append(f"\n== {r['symbol']} ({pretty_stamp(r['time_previous'])} -> "
                     f"{pretty_stamp(r['time_current'])}{', cách ' + gap if gap else ''}) ==")
        sm = r.get("summary")
        if sm:
            lines.append(f"Ví tăng {sm['up_count']} | ví giảm {sm['down_count']} | "
                         f"chênh lệch ví thường {sm['net_pct']:+.4f}% supply")
        for title, rows in (("Gom", r["top_accumulating"][:5]), ("Xả", r["top_distributing"][:5])):
            for w in rows:
                note = f" [{'; '.join(w['notes'])}]" if w["notes"] else ""
                new = " (mới)" if w["status"] == "moi" else ""
                lines.append(f"{title}: {w['wallet']}{new} {w['pct_supply_diff']:+.4f}% supply{note}")
        if r["unknown_count"]:
            lines.append(f"({r['unknown_count']} ví không rõ vì dữ liệu chưa đủ)")
    return "\n".join(lines)


# ============================================================
# Tokens
# ============================================================
def load_tokens(path):
    """Đọc tokens.json -> {symbol: mint}. Bỏ mint sai (không phải base58 32 byte)."""
    path = Path(path)
    if not path.exists():
        print(f"❌ Không tìm thấy {path.name}. Hãy copy tokens.example.json thành tokens.json rồi sửa.")
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as e:
        print(f"❌ {path.name} không phải JSON hợp lệ: {e}")
        return {}
    if not isinstance(raw, dict):
        print(f"❌ {path.name} phải có dạng {{\"KÝ_HIỆU\": \"địa chỉ mint\"}}.")
        return {}
    tokens = {}
    for sym, mint in raw.items():
        if isinstance(mint, str) and is_valid_address(mint.strip()):
            tokens[str(sym)] = mint.strip()
        else:
            print(f"⚠️ Bỏ qua {sym}: địa chỉ mint không hợp lệ.")
    return tokens


# ============================================================
# Chạy
# ============================================================
def run_once(cfg, session=None, now=None):
    session = session or new_session()
    tokens = load_tokens(cfg.tokens_file)
    if not tokens:
        print("⚠️ Danh sách token trống. Dừng.")
        return []
    worst = len(tokens) * (cfg.max_pages * HELIUS_CREDITS_PER_GETTOKENACCOUNTS
                           + HELIUS_CREDITS_PER_GETTOKENSUPPLY)
    print(f"ℹ️ {len(tokens)} token. Credit Helius tối đa có thể dùng lần này: {worst} "
          f"(MAX_PAGES={cfg.max_pages}, {HELIUS_CREDITS_PER_GETTOKENACCOUNTS} credit/trang).")
    counter = CreditCounter()
    results = []
    for symbol, mint in tokens.items():
        r = process_token(session, cfg, symbol, mint, counter, now)
        if r:
            results.append(r)
    print(f"\n💳 Ước tính credit Helius đã dùng lần này: {counter.credits} "
          f"({counter.get_token_accounts_calls} lần getTokenAccounts x {HELIUS_CREDITS_PER_GETTOKENACCOUNTS}"
          f" + {counter.get_token_supply_calls} lần getTokenSupply x {HELIUS_CREDITS_PER_GETTOKENSUPPLY}).")
    if not results:
        print("\n⚠️ Chưa có dữ liệu đối soát để báo cáo (cần ít nhất 2 lần quét hợp lệ).")
        return []
    export_wallets_to_file(results, cfg, now)
    print(build_console_summary(results))
    text = None
    label = None
    if cfg.ai_provider in ("grok", "gemini"):
        print(f"\nĐang gửi dữ liệu TÓM TẮT (địa chỉ ví công khai + % supply) sang {cfg.ai_provider.capitalize()}...")
        label, text = generate_ai_report(results, cfg, session)
    if cfg.telegram_bot_token and cfg.telegram_chat_id:
        msg = (f"BÁO CÁO {label} (tham khảo, không phải tín hiệu mua/bán)\n\n" + text) if text \
            else build_telegram_text(results)
        print("\n📱 Đang gửi Telegram...")
        send_telegram_message(session, cfg, msg)
    return results


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Theo dõi biến động holder token Solana (tham khảo).")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--once", action="store_true", help="Chạy một lần rồi thoát (mặc định)")
    g.add_argument("--loop", type=int, metavar="GIÂY", help="Chạy lặp lại mỗi GIÂY giây (Ctrl+C để dừng)")
    ap.add_argument("--version", action="version", version=f"holder-tracker {VERSION}")
    ap.add_argument("--tokens", help="Đường dẫn tokens.json (mặc định: cạnh script)")
    ap.add_argument("--ai-lang", choices=AI_LANGS, metavar="{vi,en}",
                    help="Ngôn ngữ tóm tắt AI: vi (mặc định) hoặc en. Ghi đè biến AI_LANG trong .env")
    return ap.parse_args(argv)


def setup_console():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


def main(argv=None):
    setup_console()
    args = parse_args(argv)
    if load_dotenv:
        load_dotenv(BASE_DIR / ".env")
    cfg = Config.from_env()
    if not cfg.helius_api_key:
        print("❌ Thiếu HELIUS_API_KEY. Hãy copy .env.example thành .env rồi điền khóa của bạn "
              "(xem README.md).")
        return 2
    if args.tokens:
        cfg.tokens_file = Path(args.tokens)
    if args.ai_lang:
        cfg.ai_lang = args.ai_lang
    if args.loop is not None and args.loop < 60:
        print("❌ --loop phải từ 60 giây trở lên (tránh tốn credit và bị chặn).")
        return 2
    lock = RunLock(cfg.lock_file)
    if not lock.acquire():
        print(f"❌ Đang có lần chạy khác (khóa {cfg.lock_file.name}). "
              "Dừng để tránh ghi đè snapshot. Nếu lần trước bị tắt đột ngột, xóa file khóa rồi chạy lại.")
        return 3
    try:
        if args.loop is None:
            run_once(cfg)
            return 0
        print(f"🔁 Chạy lặp mỗi {args.loop} giây. Nhấn Ctrl+C để dừng.")
        try:
            while True:
                try:
                    run_once(cfg)
                except Exception as e:  # noqa: BLE001 - vòng lặp không được chết vì một lỗi
                    print(f"❌ Lỗi không mong đợi: {redact(e, cfg.helius_api_key)}")
                time.sleep(args.loop)
        except KeyboardInterrupt:
            print("\n👋 Đã dừng.")
        return 0
    finally:
        lock.release()


if __name__ == "__main__":
    sys.exit(main())
