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
VERSION = "1.4.8"

# ============================================================
# Cấu hình (đọc từ môi trường / .env)
# ============================================================
HELIUS_CREDITS_PER_GETTOKENACCOUNTS = 10  # DAS API = 10 credit/lần gọi (docs Helius)
HELIUS_CREDITS_PER_GETTOKENSUPPLY = 1     # RPC chuẩn = 1 credit/lần gọi
HELIUS_CREDITS_PER_STANDARD_RPC = 1       # getSignaturesForAddress / getTransaction = 1 credit/lần (v1.4.0)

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


PAGINATION_MODES = ("auto", "page", "cursor")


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
        # --- v1.4.1: phân trang Helius và kiểm tra tổng số dư so với tổng cung ---
        self.helius_pagination = "auto"   # auto | page | cursor
        self.coverage_min = 0.995         # tổng holder / tổng cung < mức này -> CHƯA ĐỦ (undersupply)
        self.oversupply_tol_pct = 0.1     # tổng holder vượt cung quá 0.1% -> CHƯA ĐỦ (oversupply)
        self.verdict_net_tol = 0.0        # số dư ví thường giảm ròng quá mức này (% supply) mới hạ "đang gom"
        self.keep_diagnostics = 10        # số file chẩn đoán giữ lại mỗi token
        # --- Xu hướng nhiều lần quét (gom dần / cảnh báo xả) ---
        self.chain_min_gap_hours = 2.0     # bỏ ảnh chụp cách ảnh đã giữ < 2 giờ (khác SHORT_GAP_SECONDS)
        self.chain_max_snapshots = 4       # số ảnh chụp tối đa trong chuỗi (>= 3, tức >= 2 khoảng)
        self.accum_max_price_rise_pct = 15.0  # "giá chưa tăng nhiều" = thay đổi giá <= +15%
        self.price_drop_strong_pct = 30.0     # giá giảm từ 30% trở lên -> ghi "giá đã giảm mạnh"
        self.dist_price_rise_pct = 5.0        # cảnh báo xả: giá tăng >= 5% so với lần quét giữ trước
        self.dist_net_pct = 0.0               # cảnh báo xả: chênh lệch ròng ví thường < 0% supply
        # --- v1.4.0: ai thật sự đang cầm coin (nhóm cùng chủ, lịch sử nhóm, kết luận Đỏ/Vàng/Xanh) ---
        self.groups_enabled = True            # GROUPS_ENABLED=0 để tắt cả khối này
        self.gmgn_enabled = True              # GMGN_ENABLED=0: không gọi GMGN (thiếu dữ liệu nguồn tiền/bundle)
        self.group_top_k = 50                 # số ví thật lớn nhất được xét gom nhóm
        self.funder_max_wallets = 8           # nguồn nạp SOL cho hơn ngần này ví top -> coi là sàn/router, bỏ
        self.bundle_window_seconds = 1        # "vào cùng lúc" = bắt đầu giữ trong cùng khoảng giây này
        self.bundle_min_wallets = 3           # ... và có ít nhất ngần này ví
        self.group_move_pct = 0.1             # nhóm đổi >= 0.1% supply mới tính là đang gom / đang xả
        self.funder_helius_max = 10           # tối đa số ví dò nguồn nạp bằng Helius mỗi token (2 credit/ví)
        self.track_max_groups = 5             # số nhóm lớn nhất được tra lịch sử
        self.track_wallets_per_group = 3      # số ví đại diện mỗi nhóm
        self.track_max_lookups = 12           # tối đa số lần tra ví trên GMGN mỗi token
        self.track_cache_hours = 24.0         # giữ kết quả tra ví trong bộ đệm bao lâu
        self.track_min_trades = 3             # ví ít hơn ngần này lần mua+bán (30 ngày) -> chưa đủ dữ liệu
        self.track_good_winrate = 0.5         # tỷ lệ thắng >= 50% và có lời -> ví "lời"
        self.track_bad_winrate = 0.3          # tỷ lệ thắng < 30% và lỗ -> ví "lỗ"
        self.track_fast_flip_seconds = 3600   # giữ trung bình < 1 giờ và bán >= mua -> "mua bán rất nhanh"
        self.track_dump_exits = 2             # đã bán sạch ở >= 2 coin khác bạn từng quét -> dấu hiệu chuyên xả
        self.bundle_first_seconds = 30.0      # bundler/sniper chỉ tính khi vào trong ngần này giây đầu (từ ví giữ sớm nhất)
        self.bundle_min_hold_pct = 0.2        # ... và còn cầm >= ngần này % supply
        self.gmgn_max_seconds = 60.0          # tổng thời gian gọi GMGN tối đa cho mỗi coin (ngắt mạch)
        self.funder_fail_ttl_hours = 24.0     # nhớ lần dò nguồn nạp Helius thất bại/không thấy trong ngần này giờ
        self.verdict_red_dev_pct = 10.0       # Đỏ: dev (tạo token / được dev nạp / dev-tracer) cầm >= 10%
        self.verdict_yellow_dev_pct = 5.0     # Vàng: >= 5%
        self.verdict_red_devbundle_pct = 20.0     # Đỏ: dev+bundle cầm >= 20% supply
        self.verdict_yellow_devbundle_pct = 10.0  # Vàng: dev+bundle cầm >= 10%
        self.verdict_red_group_pct = 15.0         # Đỏ: một nhóm cùng nguồn tiền cầm >= 15%
        self.verdict_yellow_group_pct = 8.0       # Vàng: nhóm lớn nhất cầm >= 8% (và mức Đỏ cho nhóm chuyên xả)
        self.verdict_red_top10_pct = 50.0         # Đỏ: top 10 ví thật cầm >= 50%
        self.verdict_yellow_top10_pct = 30.0      # Vàng: top 10 ví thật cầm >= 30%
        self.label_files = ""                 # LABEL_FILES: file nhãn ví sàn/dịch vụ của bạn (cách nhau bằng dấu phẩy)
        self.dev_tracer_dir = ""              # DEV_TRACER_DIR: thư mục dev-tracer để đọc nhãn + dev_wallets.json (chỉ đọc)
        self.labels_dir = BASE_DIR / "labels"
        self.tokens_file = BASE_DIR / "tokens.json"
        self.exclude_file = BASE_DIR / "exclude_wallets.txt"
        # --- v1.4.2: an toàn hợp đồng, vùng 0,3%-1%, insider, tài khoản do chương trình sở hữu ---
        self.insights_enabled = True          # INSIGHTS_ENABLED=0 để tắt cả khối v1.4.2
        self.check_program_owners = True      # CHECK_PROGRAM_OWNERS=0: không gọi getMultipleAccounts (~2 credit/token)
        self.program_owner_top = 200          # PROGRAM_OWNER_TOP: số chủ sở hữu lớn nhất được kiểm tra
        self.insider_graph = True             # INSIDER_GRAPH=0: không lấy đồ thị insider RugCheck (chỉ hiện số mạng)
        self.band_yellow_pct = 8.0            # BAND_YELLOW_PCT: các cụm số dư gần bằng nhau trong vùng 0,3%-1% giữ >= mức này -> Vàng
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
        pg = os.environ.get("HELIUS_PAGINATION", "auto").strip().lower()
        c.helius_pagination = pg if pg in PAGINATION_MODES else "auto"
        c.coverage_min = min(1.0, max(0.0, _env_float("COVERAGE_MIN", 0.995)))
        c.oversupply_tol_pct = max(0.0, _env_float("OVERSUPPLY_TOL_PCT", 0.1))
        c.verdict_net_tol = abs(_env_float("VERDICT_NET_TOL", 0.0))
        c.keep_diagnostics = max(1, _env_int("KEEP_DIAGNOSTICS", 10))
        c.chain_min_gap_hours = max(0.0, _env_float("CHAIN_MIN_GAP_HOURS", 2.0))
        c.chain_max_snapshots = max(3, _env_int("CHAIN_MAX_SNAPSHOTS", 4))
        c.accum_max_price_rise_pct = _env_float("ACCUM_MAX_PRICE_RISE_PCT", 15.0)
        c.price_drop_strong_pct = abs(_env_float("PRICE_DROP_STRONG_PCT", 30.0))
        c.dist_price_rise_pct = _env_float("DIST_PRICE_RISE_PCT", 5.0)
        c.dist_net_pct = _env_float("DIST_NET_PCT", 0.0)
        c.groups_enabled = os.environ.get("GROUPS_ENABLED", "1").strip() != "0"
        c.gmgn_enabled = os.environ.get("GMGN_ENABLED", "1").strip() != "0"
        c.group_top_k = max(5, _env_int("GROUP_TOP_K", 50))
        c.funder_max_wallets = max(2, _env_int("FUNDER_MAX_WALLETS", 8))
        c.bundle_window_seconds = max(0, _env_int("BUNDLE_WINDOW_SECONDS", 1))
        c.bundle_min_wallets = max(2, _env_int("BUNDLE_MIN_WALLETS", 3))
        c.group_move_pct = abs(_env_float("GROUP_MOVE_PCT", 0.1))
        c.funder_helius_max = max(0, _env_int("FUNDER_HELIUS_MAX", 10))
        c.track_max_groups = max(0, _env_int("TRACK_MAX_GROUPS", 5))
        c.track_wallets_per_group = max(1, _env_int("TRACK_WALLETS_PER_GROUP", 3))
        c.track_max_lookups = max(0, _env_int("TRACK_MAX_LOOKUPS", 12))
        c.track_cache_hours = max(0.0, _env_float("TRACK_CACHE_HOURS", 24.0))
        c.bundle_first_seconds = max(0.0, _env_float("BUNDLE_FIRST_SECONDS", 30.0))
        c.bundle_min_hold_pct = max(0.0, _env_float("BUNDLE_MIN_HOLD_PCT", 0.2))
        c.gmgn_max_seconds = max(5.0, _env_float("GMGN_MAX_SECONDS", 60.0))
        c.funder_fail_ttl_hours = max(0.0, _env_float("FUNDER_FAIL_TTL_HOURS", 24.0))
        c.verdict_red_dev_pct = _env_float("VERDICT_RED_DEV_PCT", 10.0)
        c.verdict_yellow_dev_pct = _env_float("VERDICT_YELLOW_DEV_PCT", 5.0)
        c.verdict_red_devbundle_pct = _env_float("VERDICT_RED_DEVBUNDLE_PCT", 20.0)
        c.verdict_yellow_devbundle_pct = _env_float("VERDICT_YELLOW_DEVBUNDLE_PCT", 10.0)
        c.verdict_red_group_pct = _env_float("VERDICT_RED_GROUP_PCT", 15.0)
        c.verdict_yellow_group_pct = _env_float("VERDICT_YELLOW_GROUP_PCT", 8.0)
        c.verdict_red_top10_pct = _env_float("VERDICT_RED_TOP10_PCT", 50.0)
        c.verdict_yellow_top10_pct = _env_float("VERDICT_YELLOW_TOP10_PCT", 30.0)
        c.label_files = os.environ.get("LABEL_FILES", "").strip()
        c.dev_tracer_dir = os.environ.get("DEV_TRACER_DIR", "").strip()
        c.insights_enabled = os.environ.get("INSIGHTS_ENABLED", "1").strip() != "0"
        c.check_program_owners = os.environ.get("CHECK_PROGRAM_OWNERS", "1").strip() != "0"
        c.program_owner_top = min(1000, max(1, _env_int("PROGRAM_OWNER_TOP", 200)))
        c.insider_graph = os.environ.get("INSIDER_GRAPH", "1").strip() != "0"
        c.band_yellow_pct = max(0.0, _env_float("BAND_YELLOW_PCT", 8.0))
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
        self.other_rpc_calls = 0  # v1.4.0: getSignaturesForAddress / getTransaction (dò nguồn nạp dự phòng)
        self.program_owner_calls = 0  # v1.4.2: getMultipleAccounts (tính vào other_rpc_calls, 1 credit/lần)

    @property
    def credits(self):
        return (self.get_token_accounts_calls * HELIUS_CREDITS_PER_GETTOKENACCOUNTS
                + self.get_token_supply_calls * HELIUS_CREDITS_PER_GETTOKENSUPPLY
                + self.other_rpc_calls * HELIUS_CREDITS_PER_STANDARD_RPC)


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
        else:
            counter.other_rpc_calls += 1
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


def fetch_token_accounts(session, cfg, mint, counter=None, stats=None):
    """Lấy mọi token account của mint (mỗi lần tối đa page_limit), tối đa MAX_PAGES lần gọi.
    Trả về (accounts, complete, pages).

    v1.4.1 - HELIUS_PAGINATION:
      auto (mặc định): lần đầu page=1; nếu Helius trả "cursor" thì các lần sau đi theo cursor, không thì page=2,3,...
      cursor: lần đầu KHÔNG gửi page, các lần sau theo cursor; Helius không trả cursor thì chuyển sang page=N.
      page: luôn page=1,2,3,... (bỏ qua cursor).
    Dừng khi một lần gọi trả về ít hơn page_limit (= ĐỦ). Trang đầy mà không có account nào MỚI: ở chế độ cursor dừng
    ngay; ở chế độ page cho qua 1 trang, 2 trang liền mới dừng. Cursor lặp lại cũng dừng. Các ca dừng sớm = CHƯA ĐỦ.
    stats (tuỳ chọn, dict): requested, mode ('page' | 'cursor' | 'cursor->page'), stop ('short_page' | 'max_pages' |
    'no_new' | 'cursor_repeat'), switched_to_page, dup_pages."""
    want = getattr(cfg, "helius_pagination", "auto")
    want = want if want in PAGINATION_MODES else "auto"
    accounts = []
    seen = set()
    seen_cursors = set()
    complete = False
    pages = 0
    cursor = None
    mode = "cursor" if want == "cursor" else "page"
    used_cursor = False
    switched = False
    stop = "max_pages"
    dup_run = 0
    dup_pages = 0
    for page in range(1, cfg.max_pages + 1):
        if mode == "cursor":
            params = {"mint": mint, "limit": cfg.page_limit}
            if cursor:
                params["cursor"] = cursor
        else:
            params = {"mint": mint, "page": page, "limit": cfg.page_limit}
        result = helius_rpc(session, cfg, "getTokenAccounts", params, counter)
        pages += 1
        batch = (result or {}).get("token_accounts") or []
        accounts.extend(batch)
        if len(batch) < cfg.page_limit:
            complete = True
            stop = "short_page"
            break
        new = 0
        for acc in batch:
            addr = acc.get("address") if isinstance(acc, dict) else None
            if addr is None:
                new += 1  # không có địa chỉ thì không kiểm tra trùng được
            elif addr not in seen:
                seen.add(addr)
                new += 1
        if new == 0:
            dup_pages += 1
            dup_run += 1
            if mode == "cursor" or dup_run >= 2:
                stop = "no_new"
                break
        else:
            dup_run = 0
        nxt = (result or {}).get("cursor")
        if want != "page" and isinstance(nxt, str) and nxt:
            if nxt in seen_cursors:
                stop = "cursor_repeat"
                break
            seen_cursors.add(nxt)
            cursor = nxt
            mode = "cursor"
            used_cursor = True
        elif mode == "cursor":
            switched = True   # Helius không trả cursor: chuyển sang page=N (N = lần gọi kế tiếp)
            mode = "page"
            cursor = None
    if switched:
        used = "cursor->page"
    elif used_cursor or want == "cursor":
        used = "cursor"
    else:
        used = "page"
    if stats is not None:
        stats.update({"requested": want, "mode": used, "stop": stop, "switched_to_page": switched,
                      "dup_pages": dup_pages})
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


def empty_price():
    return {"price_usd": None, "price_pair": None, "price_liquidity_usd": None}


def _to_float(x):
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v == v and v not in (float("inf"), float("-inf")) else None


def pick_dexscreener_price(pairs, mint):
    """Giá USD từ DexScreener: priceUsd của cặp có liquidity.usd LỚN NHẤT.
    Chỉ xét cặp mà token này là baseToken (priceUsd của DexScreener là giá của baseToken;
    nếu token nằm ở phía quote thì priceUsd là giá của token kia). Không có cặp phù hợp -> giá trống."""
    best, best_liq = None, None
    for p in pairs or []:
        if not isinstance(p, dict):
            continue
        base = p.get("baseToken") or {}
        if not isinstance(base, dict) or base.get("address") != mint:
            continue
        price = _to_float(p.get("priceUsd"))
        if price is None or price <= 0:
            continue
        liq = _to_float((p.get("liquidity") or {}).get("usd")) if isinstance(p.get("liquidity"), dict) else None
        liq = liq if liq is not None else 0.0
        if best is None or liq > best_liq:
            best, best_liq = (price, p.get("pairAddress")), liq
    if best is None:
        return empty_price()
    return {"price_usd": best[0], "price_pair": best[1], "price_liquidity_usd": best_liq}


def fetch_dexscreener_pairs(session, mint, price_out=None):
    """Địa chỉ pool/pair của token từ DexScreener (công khai, không cần khóa).
    Nếu truyền price_out (dict) thì ghi thêm giá (xem pick_dexscreener_price) vào đó, cùng một lần gọi."""
    if price_out is not None:
        price_out.update(empty_price())
    try:
        resp = request_with_retry(
            session, "GET", f"https://api.dexscreener.com/latest/dex/tokens/{mint}", timeout=20)
        pairs = (resp.json() or {}).get("pairs") or []
    except (ApiError, ValueError) as e:
        print(f"   ⚠️ DexScreener lỗi ({e}) - bỏ qua nguồn này (giá để trống).")
        return {}
    if price_out is not None:
        price_out.update(pick_dexscreener_price(pairs, mint))
    out = {}
    for p in pairs:
        addr = p.get("pairAddress")
        if addr and is_valid_address(addr):
            out[addr] = f"pool {p.get('dexId', '?')}"
    return out


def fetch_rugcheck_known(session, mint, report_out=None):
    """knownAccounts của RugCheck. Trả về (loại_trừ, creator).
    AMM/CLOB/LOCKER bị loại; CREATOR được giữ lại nhưng gắn nhãn.
    v1.4.2: report_out (dict, tuỳ chọn) nhận lại chính phản hồi này ({"ok", "report"}) để khối an toàn hợp đồng
    dùng lại, không gọi RugCheck lần hai."""
    try:
        resp = request_with_retry(
            session, "GET", f"https://api.rugcheck.xyz/v1/tokens/{mint}/report", timeout=30)
        data = resp.json() or {}
    except (ApiError, ValueError) as e:
        print(f"   ⚠️ RugCheck lỗi ({e}) - bỏ qua nguồn này.")
        if report_out is not None:
            report_out.update(ok=False, report=None)
        return {}, {}
    if report_out is not None:
        report_out.update(ok=isinstance(data, dict), report=data if isinstance(data, dict) else None)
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


def build_exclusions(session, cfg, mint, price_out=None, report_out=None):
    """Trả về dict {địa chỉ: lý do}. Dùng để khớp CẢ owner lẫn token account.
    price_out (tuỳ chọn): dict nhận giá DexScreener lấy từ cùng lần gọi.
    report_out (tuỳ chọn, v1.4.2): dict nhận lại báo cáo RugCheck đã lấy."""
    excl = dict(KNOWN_PROGRAM_IDS)
    excl.update(load_exclude_file(cfg.exclude_file))
    excl.update(fetch_dexscreener_pairs(session, mint, price_out))
    rc_excl, creators = fetch_rugcheck_known(session, mint, report_out)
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


def build_snapshot(mint, accounts, complete, supply_raw, decimals, exclusions, pages, price=None, now=None,
                   meta=None):
    """Gộp token account -> số dư theo owner (số nguyên, đơn vị thô).
    Lưu TOÀN BỘ owner; danh sách loại trừ được áp dụng lúc so sánh.
    price: giá DexScreener lúc quét (price_usd có thể None nếu lỗi/thiếu).
    v1.4.1: một token account (theo địa chỉ account) chỉ được cộng MỘT lần dù Helius trả trùng giữa các trang;
    số bị bỏ ghi ở duplicate_accounts (duplicate_conflicts = số trùng khác số dư hoặc khác chủ, giữ bản đầu).
    meta (tuỳ chọn, dict): thông tin phân trang (mode/stop) ghi vào snapshot."""
    price = price or empty_price()
    stamp = as_local(now)
    holders = {}
    excluded_owners = set()
    seen_addr = {}
    dup = 0
    conflicts = 0
    no_addr = 0
    for acc in accounts:
        owner = acc.get("owner")
        addr = acc.get("address")
        try:
            amount = int(acc.get("amount", 0))
        except (TypeError, ValueError):
            continue
        if not owner or amount <= 0:
            continue
        if addr:
            if addr in seen_addr:
                dup += 1
                if seen_addr[addr] != (amount, owner):  # khác số dư HOẶC khác chủ
                    conflicts += 1
                continue
            seen_addr[addr] = (amount, owner)
        else:
            no_addr += 1
        holders[owner] = holders.get(owner, 0) + amount
        if owner in exclusions or (addr and addr in exclusions):
            excluded_owners.add(owner)
    snap = {
        "version": SNAPSHOT_VERSION,
        "mint": mint,
        "timestamp_utc": stamp.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "timestamp_local": stamp.isoformat(timespec="seconds"),
        "complete": bool(complete),
        "pages": pages,
        "fetched_accounts": len(accounts),
        "unique_accounts": len(seen_addr) + no_addr,
        "duplicate_accounts": dup,
        "duplicate_conflicts": conflicts,
        "accounts_without_address": no_addr,
        "pagination": (meta or {}).get("mode"),
        "pagination_stop": (meta or {}).get("stop"),
        "pagination_switched_to_page": bool((meta or {}).get("switched_to_page")),
        "holder_count": len(holders),
        "decimals": decimals,
        "supply_raw": str(supply_raw),
        "excluded_owners": sorted(excluded_owners),
        "holders": {k: str(v) for k, v in holders.items()},
        # Giá lúc quét (DexScreener). Ảnh chụp cũ không có các khóa này; giá cũ không lấy lại được.
        "price_usd": price.get("price_usd"),
        "price_pair": price.get("price_pair"),
        "price_liquidity_usd": price.get("price_liquidity_usd"),
        "price_source": "dexscreener",
    }
    if not complete:
        stop = (meta or {}).get("stop")
        snap["incomplete_reason"] = stop if stop in ("no_new", "cursor_repeat") else "max_pages"
    return snap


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
    tol = getattr(cfg, "oversupply_tol_pct", 0.0) or 0.0
    if total * 100 > int(snap["supply_raw"]) * (100 + tol) and snap.get("complete") is True:
        # v1.4.1: bình thường mark_oversupply đã hạ snapshot xuống CHƯA ĐỦ trước khi tới đây; chỉ từ chối khi một
        # snapshot tự nhận ĐỦ mà tổng vẫn lớn hơn cung (mâu thuẫn nội bộ).
        return False, "tổng số dư holder lớn hơn tổng cung nhưng snapshot vẫn ghi ĐỦ (dữ liệu lỗi)"
    if snap["complete"] and prev and prev.get("complete"):
        if snap["holder_count"] < cfg.min_ratio * prev["holder_count"]:
            return False, (f"số ví giảm bất thường ({prev['holder_count']} -> {snap['holder_count']}), "
                           "nghi API trả thiếu")
    return True, ""


def fmt_pct(x, nd=2):
    """Phần trăm có nd chữ số thập phân; số dương rất nhỏ (làm tròn về 0) hiện '<0.01%' thay vì '0.00%'."""
    if x is None:
        return "?"
    x = float(x)
    if x > 0 and round(x, nd) == 0:
        return f"<{10 ** -nd:.{nd}f}%"
    return f"{x:.{nd}f}%"



PCT_TINY_MAX_DECIMALS = 10   # r16: giới hạn số chữ số thập phân khi hiện phần trăm thay đổi rất nhỏ


def fmt_signed_pct_change(x, nd=4, max_nd=PCT_TINY_MAX_DECIMALS):
    """v1.4.3 r16: phần trăm thay đổi có dấu, mặc định nd chữ số. Nếu giá trị khác 0 nhưng làm tròn nd chữ số thành
    0 thì thêm dần chữ số thập phân tới khi thấy giá trị khác 0 (tối đa max_nd). Vẫn quá nhỏ thì ghi
    "+<0.000001%" / "-<0.000001%". Bằng 0 thật (None giữ như cũ: "+0.0000") giữ dạng cũ "+0.0000%".
    Chỉ đổi hiển thị, không đổi giá trị."""
    if x is None:
        return f"{0:+.{nd}f}"
    x = float(x)
    if x == 0 or round(abs(x), nd) != 0:
        return f"{x:+.{nd}f}"
    d = nd + 1
    while d <= max_nd:
        if round(abs(x), d) != 0:
            return f"{x:+.{d}f}"
        d += 1
    return ("+" if x > 0 else "-") + f"<{10 ** -6:.6f}"


def fmt_down_total_pct(x, nd=4):
    """v1.4.3 r16: 'tổng giảm' trong báo cáo. Bằng 0 thật -> "0.0000%" không dấu (không hiểu là tăng);
    khác 0 thì như fmt_signed_pct_change."""
    if x is not None and float(x) == 0:
        return f"{0:.{nd}f}"
    return fmt_signed_pct_change(x, nd)


def _add_incomplete_reason(snap, reason):
    snap["complete"] = False
    old = snap.get("incomplete_reason")
    snap["incomplete_reason"] = f"{old},{reason}" if old else reason


def snapshot_coverage(snap):
    """Tổng số dư holder / tổng cung (1.0 = khớp). None nếu không tính được. Lưu vào snap["coverage"]."""
    try:
        total = sum(int(v) for v in snap["holders"].values())
        supply = int(snap["supply_raw"])
    except (KeyError, TypeError, ValueError):
        return None
    if supply <= 0:
        return None
    cov = total / supply
    snap["coverage"] = round(cov, 6)
    return cov


def mark_oversupply(snap, tol_pct=0.0):
    """v1.4.1: tổng số dư holder lớn hơn tổng cung (quá tol_pct %) thì KHÔNG bỏ lần quét: hạ snapshot xuống
    complete=False, ghi lý do và mức vượt (%). Trả về mức vượt (%) hoặc None nếu bình thường."""
    cov = snapshot_coverage(snap)
    if cov is None or cov <= 1.0 + max(0.0, tol_pct) / 100.0:
        return None
    over = (cov - 1.0) * 100.0
    if snap.get("complete") is not True and not snap.get("incomplete_reason"):
        snap["incomplete_reason"] = "max_pages"
    _add_incomplete_reason(snap, "oversupply")
    snap["oversupply_pct"] = round(over, 4)
    return over


def mark_undersupply(snap, coverage_min=0.995):
    """v1.4.1: tổng số dư holder thấp hơn coverage_min x tổng cung (trang lệch có thể làm SÓT account mà vẫn trông
    như quét đủ) thì hạ snapshot xuống complete=False, lý do 'undersupply'. Trả về phần thiếu (% cung) hoặc None."""
    cov = snapshot_coverage(snap)
    if cov is None or cov >= coverage_min:
        return None
    if snap.get("complete") is not True and not snap.get("incomplete_reason"):
        snap["incomplete_reason"] = "max_pages"
    _add_incomplete_reason(snap, "undersupply")
    snap["undersupply_pct"] = round((1.0 - cov) * 100.0, 4)
    return (1.0 - cov) * 100.0


REASON_TEXT = {
    "max_pages": "bị cắt ở MAX_PAGES",
    "no_new": "Helius trả trang toàn account trùng nên dừng sớm",
    "cursor_repeat": "cursor phân trang bị lặp nên dừng sớm",
    "oversupply": "tổng số dư holder vượt tổng cung",
    "undersupply": "tổng số dư holder thiếu so với tổng cung (có thể sót ví)",
}


def describe_incomplete(reason):
    """'max_pages,undersupply' -> câu tiếng Việt."""
    parts = [p for p in str(reason or "").split(",") if p]
    return "; ".join(REASON_TEXT.get(p, p) for p in parts)


DIAG_RE = re.compile(r"^diagnostic_[a-z]+_(.+)\.json$")


def prune_diagnostics(token_dir, keep=10):
    """Giữ keep file chẩn đoán mới nhất của token (theo dấu thời gian trong tên)."""
    token_dir = Path(token_dir)
    if not token_dir.exists():
        return
    files = sorted((p for p in token_dir.iterdir() if DIAG_RE.match(p.name)),
                   key=lambda p: (DIAG_RE.match(p.name).group(1), p.name))
    for p in files[:-keep] if keep > 0 else files:
        try:
            p.unlink()
        except OSError:
            pass


def write_oversupply_diagnostic(token_dir, snap, stats=None, now=None, kind="oversupply", keep=10):
    """File chẩn đoán (CHỈ địa chỉ công khai + số liệu tổng) khi tổng holder vượt/thiếu so với cung (kind).
    Chỉ giữ keep file mới nhất mỗi token. Tên không khớp TS_RE nên
    không bị coi là snapshot. Trả về đường dẫn hoặc None nếu ghi lỗi (không bao giờ làm hỏng lần quét)."""
    try:
        token_dir = Path(token_dir)
        token_dir.mkdir(parents=True, exist_ok=True)
        supply = int(snap["supply_raw"])
        top = sorted(((w, int(v)) for w, v in snap["holders"].items()), key=lambda kv: (-kv[1], kv[0]))[:20]
        data = {
            "mint": snap.get("mint"), "timestamp_local": snap.get("timestamp_local"),
            "reason": snap.get("incomplete_reason"), "coverage": snap.get("coverage"),
            "oversupply_pct": snap.get("oversupply_pct"), "undersupply_pct": snap.get("undersupply_pct"),
            "supply_raw": snap.get("supply_raw"),
            "total_raw": str(sum(int(v) for v in snap["holders"].values())),
            "pages": snap.get("pages"), "fetched_accounts": snap.get("fetched_accounts"),
            "unique_accounts": snap.get("unique_accounts"), "duplicate_accounts": snap.get("duplicate_accounts"),
            "duplicate_conflicts": snap.get("duplicate_conflicts"), "holder_count": snap.get("holder_count"),
            "accounts_without_address": snap.get("accounts_without_address"),
            "pagination": dict(stats or {}),
            "top_owners": [{"owner": w, "raw": str(v), "pct_supply": round(pct_of_supply(v, supply), 4)}
                           for w, v in top],
        }
        path = token_dir / f"diagnostic_{kind}_{format_filename_stamp(now)}.json"
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        prune_diagnostics(token_dir, keep)
        return path
    except (OSError, KeyError, TypeError, ValueError):
        return None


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


def load_last_valid_snapshot(token_dir, min_holders=1, prefer_complete=False):
    """Snapshot hợp lệ mới nhất (bỏ qua file hỏng). Trả về (snap, tên_file) hoặc (None, None).
    v1.4.1 prefer_complete=True: lấy snapshot ĐỦ (complete=True) mới nhất; không có mới dùng snapshot hợp lệ mới nhất."""
    fallback = (None, None)
    for p in reversed(snapshot_files(token_dir)):
        snap = load_snapshot(p)
        if snapshot_is_valid(snap, min_holders):
            if not prefer_complete or snap.get("complete") is True:
                return snap, p.stem
            if fallback[0] is None:
                fallback = (snap, p.stem)
            continue
        print(f"   ⚠️ Bỏ qua snapshot không hợp lệ: {p.name}")
    return fallback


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
    # Hạng nắm giữ (xem ordinary_view): chỉ có nghĩa khi ảnh chụp đó ĐỦ dữ liệu.
    prev_ord, cur_ord = ordinary_view([prev, cur], ex, supply, suspect_pct)
    rank_cur = holder_ranks(cur_ord) if cur["complete"] else {}
    rank_prev = holder_ranks(prev_ord) if prev["complete"] else {}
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
            "rank_current": rank_cur.get(w),
            "rank_previous": rank_prev.get(w),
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
# Hạng nắm giữ và xu hướng qua nhiều lần quét
# ============================================================
_PDA_CACHE = {}


def _is_pda(wallet):
    if wallet not in _PDA_CACHE:
        try:
            _PDA_CACHE[wallet] = not is_on_curve(wallet)
        except ValueError:
            _PDA_CACHE[wallet] = False
    return _PDA_CACHE[wallet]


def ordinary_view(snaps, ex, supply, suspect_pct):
    """Số dư của VÍ THƯỜNG trong từng ảnh chụp (cùng một tập ví cho cả danh sách snaps).
    Ví thường = không nằm trong danh sách loại trừ ex (pool/hạ tầng: exclusions + excluded_owners),
    và không bị nghi pool/CEX: địa chỉ PDA, hoặc số dư LỚN NHẤT trong các ảnh chụp đang xét
    >= suspect_pct% tổng cung (giống cách compare_snapshots dùng max(trước, nay)).
    Đây cũng là tập ví dùng cho 'chênh lệch ví thường'. Trả về list dict {ví: số dư thô}."""
    maxbal = {}
    for sn in snaps:
        for w, v in sn["holders"].items():
            if w in ex:
                continue
            v = int(v)
            if v > maxbal.get(w, 0):
                maxbal[w] = v
    ordinary = {w for w, m in maxbal.items()
                if not (pct_of_supply(m, supply) >= suspect_pct or _is_pda(w))}
    return [{w: int(v) for w, v in sn["holders"].items() if w in ordinary and int(v) > 0} for sn in snaps]


def holder_ranks(balances):
    """{ví: hạng}. Hạng 1 = ví thường giữ nhiều nhất trong ảnh chụp đó; bằng số dư thì xếp theo địa chỉ
    để hạng cố định giữa các lần chạy. Ví pool/hạ tầng bị loại và ví nghi pool/CEX KHÔNG được xếp hạng
    (xem ordinary_view), nên hạng là thứ hạng trong các ví thường."""
    order = sorted(balances.items(), key=lambda kv: (-kv[1], kv[0]))
    return {w: i + 1 for i, (w, _) in enumerate(order)}


RANK_BANDS = ((1, 50), (51, 70), (71, 100))


def snapshot_time(snap):
    try:
        return datetime.fromisoformat(snap["timestamp_utc"])
    except (KeyError, TypeError, ValueError):
        return None


def load_chain_entries(token_dir, cur_name, min_holders=1):
    """Mọi ảnh chụp hợp lệ tới (và gồm) ảnh hiện tại, cũ -> mới: list (tên, snap)."""
    out = []
    for p in snapshot_files(token_dir):
        if p.stem > cur_name:
            continue
        snap = load_snapshot(p)
        if snapshot_is_valid(snap, min_holders):
            out.append((p.stem, snap))
    return out


def select_chain(entries, min_gap_seconds, max_len):
    """Chuỗi ảnh chụp để so nhiều lần. Chỉ dùng ảnh chụp ĐỦ dữ liệu, có thời gian hợp lệ.
    Neo ở ảnh hiện tại (phần tử cuối) rồi đi lùi: một ảnh chụp chỉ được giữ nếu cách ảnh đã giữ
    liền sau nó ít nhất min_gap_seconds; ảnh sát nhau hơn thì bỏ. Giữ tối đa max_len ảnh (mới nhất).
    Trả về list (tên, snap) cũ -> mới. Rỗng nếu ảnh hiện tại chưa đủ dữ liệu."""
    if not entries:
        return []
    cur_name, cur = entries[-1]
    if cur.get("complete") is not True or snapshot_time(cur) is None:
        return []
    kept = [(cur_name, cur)]
    last_t = snapshot_time(cur)
    for name, sn in reversed(entries[:-1]):
        if len(kept) >= max_len:
            break
        t = snapshot_time(sn)
        if sn.get("complete") is not True or t is None:
            continue
        if (last_t - t).total_seconds() >= min_gap_seconds:
            kept.append((name, sn))
            last_t = t
    kept.reverse()
    return kept


def rose_gradually(series):
    """'Gom dần' / tăng dần: số dư tăng ở ít nhất 2 khoảng, khoảng MỚI NHẤT cũng tăng,
    và số dư cuối cao hơn đầu chuỗi. Cần ít nhất 3 điểm (2 khoảng).
    Ví mới (0 -> có) chỉ tính là một lần tăng."""
    if len(series) < 3:
        return False
    rises = sum(1 for a, b in zip(series, series[1:]) if b > a)
    return rises >= 2 and series[-1] > series[-2] and series[-1] > series[0]


def price_change_pct(old, new):
    old, new = _to_float(old), _to_float(new)
    if old is None or new is None or old <= 0 or new <= 0:
        return None
    return (new / old - 1.0) * 100.0


MSG_NO_OLD_PRICE = "chưa có giá ở ảnh chụp cũ, chưa biết giá đã tăng hay chưa"
MSG_NO_DIST_PRICE = "chưa có giá để xét cảnh báo xả"
MSG_DIST_WARN = "Giá đang tăng nhưng số dư các ví thường đang giảm, có thể đang bị xả."
MSG_ACCUM = "có ví hoặc nhóm đang tăng số dư, giá chưa tăng nhiều"
MSG_REFERENCE = "Chỉ để tham khảo, không phải tín hiệu mua."
MSG_SPLIT = ("Nhiều ví cùng tăng số dư qua cùng các lần quét vẫn có thể là MỘT người chia ra nhiều ví, "
             "nên không coi đó là nhiều người.")
MSG_NOT_BUY = ("\"Số dư tăng\" có thể là mua, cũng có thể là nhận token chuyển từ ví khác; "
               "chương trình không đọc giao dịch nên không nói là đã mua.")


def no_dist_warning_text(last, cfg):
    """v1.4.3 r11: câu 'Không bật cảnh báo xả' ghi ĐÚNG lý do của khoảng mới nhất, theo cùng điều kiện với
    cảnh báo xả (giá tăng >= dist_price_rise_pct VÀ số dư ví thường giảm ròng: net < dist_net_pct).
    Chỉ đổi chữ; điều kiện bật cảnh báo không đổi."""
    pp, np_ = last["price_pct"], last["net_pct"]
    price_ok = pp >= cfg.dist_price_rise_pct
    net_ok = np_ < cfg.dist_net_pct
    rule = " (cảnh báo xả cần giá tăng đủ ngưỡng VÀ số dư ví thường giảm ròng)"
    net_thr = "" if cfg.dist_net_pct == 0 else f" (ngưỡng {cfg.dist_net_pct:g}% supply)"
    price_part = (f"giá khoảng mới nhất thay đổi {pp:+.2f}%, "
                  + ("đã tăng đủ" if price_ok else "chưa tăng đủ") + f" ngưỡng {cfg.dist_price_rise_pct:g}%")
    net_part = (f"số dư ví thường khoảng này {np_:+.2f}% supply, "
                + ("đang giảm ròng" if net_ok else "không giảm ròng") + net_thr)
    if not price_ok and net_ok:
        return f"Không bật cảnh báo xả: {price_part}{rule}. Số dư ví thường khoảng này: {np_:+.2f}% supply."
    if price_ok and not net_ok:
        return f"Không bật cảnh báo xả: {price_part}, nhưng {net_part}{rule}."
    return f"Không bật cảnh báo xả: {price_part}; {net_part}{rule}."


def analyze_trend(entries, exclusions, cfg=None):
    """Xu hướng qua nhiều lần quét. entries: (tên, snap) cũ -> mới, phần tử cuối là ảnh hiện tại.
    Không gọi mạng. Trả về dict gồm số liệu và các dòng kết luận (conclusion)."""
    cfg = cfg or Config()
    gap_s = cfg.chain_min_gap_hours * 3600.0
    chain = select_chain(entries, gap_s, max(3, cfg.chain_max_snapshots))
    out = {"chain_names": [n for n, _ in chain], "chain_len": len(chain),
           "min_gap_hours": cfg.chain_min_gap_hours, "enough": len(chain) >= 3,
           "accumulators": [], "groups": [], "bands": [], "window": None, "last": None,
           "last_big_sellers": [], "last_largest_seller": None, "possible_transfers": [],
           "dist_warning": False, "dist_status": None, "accum_ok": False, "conclusion": [],
           "price_drop_strong_pct": cfg.price_drop_strong_pct}
    concl = out["conclusion"]
    cur_complete = bool(entries) and entries[-1][1].get("complete") is True
    if not chain:
        out["dist_status"] = MSG_NO_DIST_PRICE + " (lần quét này chưa đủ dữ liệu)"
        concl += ["Chưa đánh giá xu hướng: lần quét này chưa đủ dữ liệu (cần ảnh chụp ĐỦ).",
                  out["dist_status"], MSG_REFERENCE]
        out["current_complete"] = cur_complete
        return out
    names = [n for n, _ in chain]
    snaps = [sn for _, sn in chain]
    cur = snaps[-1]
    supply = int(cur["supply_raw"])
    dec = int(cur["decimals"])
    ex = set(exclusions or ())
    for sn in snaps:
        ex.update(sn.get("excluded_owners", []))
    suspect_pct = cfg.suspect_pct
    ords = ordinary_view(snaps, ex, supply, suspect_pct)
    totals = [sum(o.values()) for o in ords]
    pct = lambda raw: pct_of_supply(raw, supply)  # noqa: E731
    prices = [_to_float(sn.get("price_usd")) for sn in snaps]

    # ----- Cảnh báo xả: ảnh giữ liền trước (cách >= min gap) -> ảnh hiện tại -----
    if len(chain) >= 2:
        prev = snaps[-2]
        last = {"from": names[-2], "to": names[-1],
                "seconds": (snapshot_time(cur) - snapshot_time(prev)).total_seconds(),
                "net_pct": pct(totals[-1] - totals[-2]),
                "price_prev": prices[-2], "price_cur": prices[-1],
                "price_pct": price_change_pct(prices[-2], prices[-1]),
                "supply_change_ui": ui_amount(int(cur["supply_raw"]) - int(prev["supply_raw"]), dec)}
        out["last"] = last
        ranks_prev = holder_ranks(ords[-2])
        ranks_cur = holder_ranks(ords[-1])
        sellers = []
        largest_seller = None
        for w, prev_raw in ords[-2].items():
            cur_raw = ords[-1].get(w, 0)
            if cur_raw >= prev_raw:
                continue
            diff_pct = pct(cur_raw - prev_raw)
            rec = {
                "wallet": w, "prev_pct": pct(prev_raw), "cur_pct": pct(cur_raw), "diff_pct": diff_pct,
                "rank_previous": ranks_prev.get(w), "rank_current": ranks_cur.get(w),
                "sold_out": cur_raw == 0, "near_exit": cur_raw > 0 and cur_raw * 100 < prev_raw,
            }
            if largest_seller is None or (diff_pct, w) < (largest_seller["diff_pct"], largest_seller["wallet"]):
                largest_seller = rec
            if diff_pct <= -ACTION_BIG_SELLER_PCT:
                sellers.append(rec)
        # v1.4.6: ví thường về 0 trong khi một ví mới giữ ĐÚNG cùng số dư thô -> nghi chuyển sang ví khác,
        # không tính là ví xả lớn (baton 29/12: EJW95C về 0, E6n4E1 mới giữ đúng 4,613,217,688,906 đơn vị).
        transfers = detect_possible_transfers(ords[-2], ords[-1], supply)
        out["possible_transfers"] = transfers
        moved = {t["from"] for t in transfers}
        if moved:
            sellers = [x for x in sellers if x["wallet"] not in moved]
            if largest_seller is not None and largest_seller["wallet"] in moved:
                largest_seller = None
                for w, prev_raw in ords[-2].items():
                    cur_raw = ords[-1].get(w, 0)
                    if cur_raw >= prev_raw or w in moved:
                        continue
                    diff_pct = pct(cur_raw - prev_raw)
                    if largest_seller is None or (diff_pct, w) < (largest_seller["diff_pct"], largest_seller["wallet"]):
                        largest_seller = {
                            "wallet": w, "prev_pct": pct(prev_raw), "cur_pct": pct(cur_raw), "diff_pct": diff_pct,
                            "rank_previous": ranks_prev.get(w), "rank_current": ranks_cur.get(w),
                            "sold_out": cur_raw == 0, "near_exit": cur_raw > 0 and cur_raw * 100 < prev_raw,
                        }
        sellers.sort(key=lambda x: (x["diff_pct"], x["wallet"]))
        out["last_big_sellers"] = sellers
        out["last_largest_seller"] = largest_seller
        if last["price_pct"] is None:
            miss = "lần quét trước" if prices[-2] is None else "lần quét này"
            out["dist_status"] = f"{MSG_NO_DIST_PRICE} ({miss} chưa có giá)"
        elif last["price_pct"] >= cfg.dist_price_rise_pct and last["net_pct"] < cfg.dist_net_pct:
            out["dist_warning"] = True
            out["dist_status"] = MSG_DIST_WARN
        else:
            out["dist_status"] = no_dist_warning_text(last, cfg)
    else:
        out["dist_status"] = (f"{MSG_NO_DIST_PRICE} (chưa có lần quét ĐỦ dữ liệu nào cách lần này "
                              f"ít nhất {cfg.chain_min_gap_hours:g} giờ)")

    # ----- Cả cửa sổ: ảnh cũ nhất trong chuỗi -> ảnh hiện tại -----
    window = {"from": names[0], "to": names[-1],
              "seconds": (snapshot_time(cur) - snapshot_time(snaps[0])).total_seconds(),
              "net_pct": pct(totals[-1] - totals[0]),
              "price_start": prices[0], "price_cur": prices[-1],
              "price_pct": price_change_pct(prices[0], prices[-1]),
              "priced_count": sum(1 for x in prices if x is not None and x > 0)}
    out["window"] = window

    # ----- Nhóm hạng theo ví đang đứng hạng đó ở ảnh hiện tại -----
    ranks_now = holder_ranks(ords[-1])
    ranks_start = holder_ranks(ords[0])
    members = {b: [w for w, r in ranks_now.items() if b[0] <= r <= b[1]] for b in RANK_BANDS}
    members["above"] = [w for w, r in ranks_now.items() if r > RANK_BANDS[-1][1]]
    # v1.4.6 review: gom được đánh giá trên cả cửa sổ; ví nhận chuyển nghi ngờ trong cửa sổ không tính là gom.
    window_transfers = transfers_across_window(ords, supply)
    transfer_dst = {t["to"] for t in window_transfers}
    if window_transfers:
        out["window_transfers"] = window_transfers
    for key in list(RANK_BANDS) + ["above"]:
        series = [sum(o.get(w, 0) for w in members[key]) for o in ords]
        label = f"hạng {key[0]}–{key[1]}" if key != "above" else f"hạng trên {RANK_BANDS[-1][1]}"
        band = {"label": label, "count": len(members[key]), "series_raw": series,
                "series_pct": [pct(x) for x in series],
                "rising": key != "above" and rose_gradually(series)}
        member_set = set(members[key])
        bt = [t for t in window_transfers if t["to"] in member_set]
        if bt:
            # Số dư hiển thị giữ nguyên; chỉ khi xét GOM mới bỏ phần tăng do nghi chuyển ví.
            adjusted = list(series)
            for t in bt:
                for i in range(t["index"]):
                    adjusted[i] += t["raw"]
            band["accum_series_pct"] = [pct(x) for x in adjusted]
            band["rising"] = band["rising"] and rose_gradually(adjusted)
        out["bands"].append(band)
    gone = [sum(v for w, v in o.items() if w not in ranks_now) for o in ords]
    out["gone_series_pct"] = [pct(x) for x in gone]

    # ----- Ví gom dần -----
    accs = []
    for w, r in ranks_now.items():
        if w in transfer_dst:
            continue
        series = [o.get(w, 0) for o in ords]
        if rose_gradually(series):
            accs.append({"wallet": w, "rank_current": r, "rank_start": ranks_start.get(w),
                         "start": ui_amount(series[0], dec), "current": ui_amount(series[-1], dec),
                         "diff": ui_amount(series[-1] - series[0], dec),
                         "pct_supply_diff": pct(series[-1] - series[0]),
                         "pct_supply_current": pct(series[-1]),
                         "pattern": tuple(b > a for a, b in zip(series, series[1:]))})
    accs.sort(key=lambda a: (-a["pct_supply_diff"], a["wallet"]))
    out["accumulator_count"] = len(accs)
    out["accumulators"] = accs[:cfg.top_n]
    by_pat = {}
    for a in accs:
        by_pat.setdefault(a["pattern"], []).append(a)
    out["groups"] = sorted(
        ({"pattern": pat, "count": len(v), "pct_supply_diff": sum(a["pct_supply_diff"] for a in v)}
         for pat, v in by_pat.items() if len(v) >= 2),
        key=lambda g: -g["pct_supply_diff"])

    # ----- Kết luận -----
    span = format_gap(window["seconds"])
    if not out["enough"]:
        concl.append(f"Chưa đủ lần quét để xét gom dần: cần ít nhất 3 ảnh chụp ĐỦ dữ liệu, cách nhau ít nhất "
                     f"{cfg.chain_min_gap_hours:g} giờ (2 khoảng); hiện có {len(chain)} ảnh chụp trong chuỗi cách nhau "
                     f"ít nhất {cfg.chain_min_gap_hours:g} giờ (các lần quét sát nhau không tính). Chưa kết luận.")
    if out["dist_warning"]:
        concl.append(MSG_DIST_WARN)
    elif out["dist_status"]:
        concl.append(out["dist_status"])
    if out["enough"]:
        signal = bool(accs) or any(b["rising"] for b in out["bands"])
        # v1.4.5: chỉ chữ - giảm trong vùng chết 0.15% supply không gọi là "giảm ròng".
        net_negative = window["net_pct"] < 0 or (out["last"] and out["last"]["net_pct"] < 0)
        net_down_words = ord_net_down(window["net_pct"]) or bool(out["last"] and ord_net_down(out["last"]["net_pct"]))
        pc = window["price_pct"]
        if out["dist_warning"]:
            concl.append("Không đưa nhận định gom vì đang có cảnh báo xả.")
        elif net_negative and not net_down_words:
            # v1.4.5: giảm ròng nhưng chưa quá 0.15% supply -> không gọi là "giảm ròng"; accum_ok giữ nguyên như cũ.
            nets = [f"cả cửa sổ {pretty_stamp(window['from'])} -> {pretty_stamp(window['to'])}: "
                    f"{window['net_pct']:+.2f}% supply"]
            if out["last"] and out["last"]["from"] != window["from"]:
                nets.append(f"khoảng mới nhất {pretty_stamp(out['last']['from'])} -> {pretty_stamp(out['last']['to'])}: "
                            f"{out['last']['net_pct']:+.2f}% supply")
            concl.append("Số dư ví thường gần như đứng yên, không giảm ròng đáng kể (" + "; ".join(nets)
                         + "); chưa tính là giảm ròng vì mức giảm chưa quá "
                         + f"{ORD_NET_DEADZONE_PCT:g}% supply.")
        elif net_negative:
            # v1.4.3: nói riêng hai lớp thay vì bỏ nhận định gom; ghi cả cửa sổ và khoảng mới nhất kèm ngày.
            nets = [f"cả cửa sổ {pretty_stamp(window['from'])} -> {pretty_stamp(window['to'])}: "
                    f"{_disp_pct(window['net_pct'])}% supply"]
            if out["last"] and out["last"]["from"] != window["from"]:
                nets.append(f"khoảng mới nhất {pretty_stamp(out['last']['from'])} -> {pretty_stamp(out['last']['to'])}: "
                            f"{_disp_pct(out['last']['net_pct'])}% supply")
            top = out["bands"][0] if out["bands"] else None
            ups = []
            if top and len(top["series_pct"]) >= 2 and top["series_pct"][-1] > top["series_pct"][0]:
                ups.append(f"các ví đang ở {top['label']} tăng {top['series_pct'][0]:.2f}% -> {top['series_pct'][-1]:.2f}%")
            if accs:
                ups.append(f"{len(accs)} ví gom dần")
            if signal:
                # v1.4.8: chỉ chữ - cả cửa sổ không giảm mà chỉ khoảng mới nhất giảm quá vùng nhiễu -> nói rõ khoảng nào.
                ord_words = "Số dư ví thường giảm ròng"
                if (window["net_pct"] >= -ORD_NET_DEADZONE_PCT and out["last"] and out["last"]["from"] != window["from"]
                        and ord_net_down(out["last"]["net_pct"])):
                    ord_words = ("Số dư ví thường giảm ròng ở khoảng mới nhất, cả cửa sổ không giảm"
                                 if window["net_pct"] >= 0 else
                                 "Số dư ví thường giảm ròng ở khoảng mới nhất, cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu")
                concl.append("Ví lớn đang gom: " + (", ".join(ups) if ups else "có ví hoặc nhóm hạng tăng số dư")
                             + ". " + ord_words + " (" + "; ".join(nets) + "), tức phần còn lại đang giảm. "
                             "Hai lớp này đi ngược nhau, cần xem cả hai.")
            else:
                # v1.4.8 review: cùng cách nói theo khoảng như nhánh có gom ở trên (chỉ chữ).
                ord_words = "Số dư ví thường giảm ròng"
                if (window["net_pct"] >= -ORD_NET_DEADZONE_PCT and out["last"] and out["last"]["from"] != window["from"]
                        and ord_net_down(out["last"]["net_pct"])):
                    ord_words = ("Số dư ví thường giảm ròng ở khoảng mới nhất, cả cửa sổ không giảm"
                                 if window["net_pct"] >= 0 else
                                 "Số dư ví thường giảm ròng ở khoảng mới nhất, cả cửa sổ chỉ giảm nhẹ trong vùng nhiễu")
                concl.append(ord_words + " (" + "; ".join(nets) + "); chưa thấy ví hoặc nhóm hạng nào "
                             "tăng số dư qua ít nhất 2 khoảng.")
        elif not signal:
            concl.append("Chưa thấy ví hoặc nhóm hạng nào tăng số dư qua ít nhất 2 khoảng.")
        elif pc is None:
            concl.append(f"Có ví hoặc nhóm tăng số dư qua nhiều lần quét, nhưng {MSG_NO_OLD_PRICE}.")
        elif pc > cfg.accum_max_price_rise_pct:
            concl.append(f"Có ví hoặc nhóm tăng số dư, nhưng giá đã tăng {pc:+.1f}% trong {span} "
                         f"(trên ngưỡng +{cfg.accum_max_price_rise_pct:g}%).")
        else:
            out["accum_ok"] = True
            extra = ", giá đã giảm mạnh" if pc <= -cfg.price_drop_strong_pct else ""
            concl.append(f"{MSG_ACCUM[0].upper()}{MSG_ACCUM[1:]} (giá {pc:+.1f}% trong {span}{extra}).")
    concl.append(MSG_REFERENCE)
    out["current_complete"] = cur_complete
    return out


def _fmt_price(x):
    if x is None:
        return "chưa có"
    return f"${x:.8g}"


def trend_lines(item, symbol):
    """Khối [XU HƯỚNG NHIỀU LẦN QUÉT] trong file xuất."""
    tr = item.get("trend")
    if not tr:
        return []
    lines = [f"  [XU HƯỚNG NHIỀU LẦN QUÉT - ảnh chụp ĐỦ, cách nhau >= {tr['min_gap_hours']:g} giờ]:"]
    names = tr["chain_names"]
    if names:
        lines.append(f"  - Chuỗi {len(names)} ảnh chụp: " + " -> ".join(pretty_stamp(n) for n in names))
    w = tr.get("window")
    if w and len(names) < 2:
        # r12: chuỗi chỉ có ảnh hiện tại -> không in "cửa sổ X -> X (dưới 1 phút)"
        lines.append(f"  - Cả cửa sổ: chưa đủ lần quét ĐỦ dữ liệu cách nhau ít nhất {tr['min_gap_hours']:g} giờ "
                     "để so sánh.")
    elif w:
        span = format_gap(w["seconds"])
        price = (f"{w['price_pct']:+.2f}%" if w["price_pct"] is not None else MSG_NO_OLD_PRICE)
        if w["price_pct"] is not None and w["price_pct"] <= -_cfg_drop(tr):
            price += " (giá đã giảm mạnh)"
        lines.append(f"  - Cả cửa sổ {pretty_stamp(w['from'])} -> {pretty_stamp(w['to'])} ({span}): "
                     f"giá {_fmt_price(w['price_start'])} -> {_fmt_price(w['price_cur'])}, thay đổi {price}; "
                     f"chênh lệch ví thường {w['net_pct']:+.4f}% supply")
    last = tr.get("last")
    if last:
        price = f"{last['price_pct']:+.2f}%" if last["price_pct"] is not None else "chưa có"
        lines.append(f"  - Khoảng mới nhất {pretty_stamp(last['from'])} -> {pretty_stamp(last['to'])} "
                     f"({format_gap(last['seconds'])}): thay đổi giá {price}; "
                     f"chênh lệch ví thường {last['net_pct']:+.4f}% supply")
        if abs(last["supply_change_ui"]) >= 0.5:
            lines.append(f"  - Tổng cung đổi {last['supply_change_ui']:+,.2f} {symbol} trong khoảng này "
                         "(đốt hoặc phát thêm token)")
    if tr.get("bands"):
        lines.append("  - Theo nhóm hạng (ví đang đứng hạng đó ở lần quét này; số dư của CHÍNH các ví đó "
                     "ở các lần trước, không xếp hạng lại; chỉ tính ví thường, đã bỏ ví pool/hạ tầng và ví nghi pool/CEX):")
        for b in tr["bands"]:
            seq = " -> ".join(f"{x:.4f}%" for x in b["series_pct"])
            tag = "  [tăng qua >= 2 khoảng]" if b["rising"] else ""
            lines.append(f"    {b['label']} ({b['count']} ví): {seq}{tag}")
        seq = " -> ".join(f"{x:.4f}%" for x in tr["gone_series_pct"])
        lines.append(f"    ví không còn là ví thường đang giữ ở lần này (đã rời): {seq}")
    if tr.get("enough"):
        lines.append(f"  - Ví tăng số dư dần (gom dần: tăng ở >= 2 khoảng, khoảng mới nhất cũng tăng, "
                     f"cao hơn đầu chuỗi): {tr.get('accumulator_count', 0)} ví")
        for a in tr["accumulators"]:
            start_rank = f"#{a['rank_start']}" if a["rank_start"] else "chưa giữ"
            lines.append(f"    Ví: {a['wallet']} | hạng nay #{a['rank_current']} (đầu chuỗi {start_rank}) | "
                         f"{a['start']:,.2f} -> {a['current']:,.2f} {symbol} ({fmt_signed_pct_change(a['pct_supply_diff'])}% supply)")
            lines.append(f"    Soi ví: https://solscan.io/account/{a['wallet']}")
        for g in tr["groups"]:
            pat = "".join("↑" if x else "·" for x in g["pattern"])
            lines.append(f"    Nhóm {g['count']} ví cùng tăng ở các khoảng {pat}: "
                         f"{g['pct_supply_diff']:+.4f}% supply")
        if tr["groups"]:
            lines.append(f"    {MSG_SPLIT}")
    lines.append("  - NHẬN ĐỊNH:")
    lines += [f"    {c}" for c in tr["conclusion"]]
    lines.append(f"    {MSG_NOT_BUY}")
    lines.append("")
    return lines


def _cfg_drop(tr):
    return tr.get("price_drop_strong_pct", 30.0)


# ============================================================
# v1.4.0: ai thật sự đang cầm coin (xem holder_groups.py)
# ============================================================
def add_trend_context(g, trend, cfg, dist_warning=False, net_pct=None):
    """v1.4.3: đưa số xu hướng (hạng 1–50, ví gom dần, chênh lệch ví thường cả cửa sổ / khoảng mới nhất) vào
    khối nhóm ví rồi tính lại câu kết luận để nói riêng hai lớp. Mức Đỏ/Vàng/Xanh không đổi vì cùng đầu vào."""
    if not g:
        return
    try:
        import holder_groups as hg
        tr = trend or {}
        bands = tr.get("bands") or []
        top50 = bands[0] if bands and str(bands[0].get("label", "")).startswith("hạng 1") else None
        w, last = tr.get("window"), tr.get("last")
        g["trend_ctx"] = {"top50": top50, "accumulator_count": tr.get("accumulator_count") if tr.get("enough") else 0,
                          "window": w, "last": last}
        g["verdict"] = hg.verdict(g, cfg, dist_warning, net_pct)
    except Exception as e:  # noqa: BLE001 - phần phụ
        print(f"   ⚠️ Không thêm được số xu hướng vào kết luận nhóm ví: {redact(e, cfg.helius_api_key)}")


def ordinary_net_pct(result, trend):
    """Chênh lệch ròng số dư ví thường (% supply) dùng để hạ kết luận 'đang gom'. Lấy giá trị nhỏ nhất của
    cả cửa sổ và khoảng mới nhất (cùng quy tắc với câu nhận định xu hướng); chưa có xu hướng thì dùng bản tổng kết
    hai lần quét. Không có dữ liệu -> None."""
    vals = []
    w = (trend or {}).get("window")
    if w and w.get("net_pct") is not None:
        vals.append(w["net_pct"])
    last = (trend or {}).get("last")
    if last and last.get("net_pct") is not None:
        vals.append(last["net_pct"])
    if not vals:
        sm = (result or {}).get("summary")
        if sm and sm.get("net_pct") is not None:
            vals.append(sm["net_pct"])
    return min(vals) if vals else None


def run_groups(session, cfg, symbol, mint, entries, exclusions, creators, counter=None, dist_warning=False,
               getter=None, net_pct=None, program_owned=None):
    """Nhóm cùng chủ + lịch sử nhóm + kết luận Đỏ/Vàng/Xanh. Không bao giờ làm hỏng lần quét:
    lỗi gì cũng chỉ báo và trả None."""
    if not getattr(cfg, "groups_enabled", True) or not entries:
        return None
    try:
        import holder_groups as hg
        if program_owned:
            g = hg.analyze_groups(session, cfg, mint, symbol, entries, exclusions, creators, counter, getter,
                                  program_owned=program_owned)
        else:
            g = hg.analyze_groups(session, cfg, mint, symbol, entries, exclusions, creators, counter, getter)
        g["verdict"] = hg.verdict(g, cfg, dist_warning, net_pct)
        return g
    except Exception as e:  # noqa: BLE001 - phần phụ, không được làm sập lần quét
        print(f"   ⚠️ [{symbol}] Không phân tích được nhóm ví: {redact(e, cfg.helius_api_key)}")
        return None


def hg_console(g):
    if not g:
        return []
    import holder_groups as hg
    return hg.console_lines(g)


def hg_report(g, symbol):
    if not g:
        return []
    import holder_groups as hg
    return hg.group_lines(g, symbol)


# ============================================================
# v1.4.2: an toàn hợp đồng, vùng 0,3%-1%, top 20/50, insider, tài khoản do chương trình sở hữu
# ============================================================
def program_owner_max_calls(cfg):
    """Số lần getMultipleAccounts tối đa mỗi token: ceil(PROGRAM_OWNER_TOP / 100), mỗi lần 100 địa chỉ, 1 credit."""
    top = max(1, int(getattr(cfg, "program_owner_top", 200) or 200))
    return -(-top // 100)


def run_insights(session, cfg, symbol, mint, snap, exclusions, report_info, counter=None):
    """Khối v1.4.2. Không bao giờ làm hỏng lần quét: lỗi gì cũng chỉ báo và trả (None, {}).
    Trả về (insights hoặc None, {địa chỉ do chương trình sở hữu: chương trình})."""
    if not getattr(cfg, "insights_enabled", True):
        return None, {}
    try:
        import holder_groups as hg
        import holder_insights as hi
        report_info = report_info or {}
        report = report_info.get("report")
        rc_ok = bool(report_info.get("ok"))
        safety = hi.contract_safety(report, rc_ok)

        before = counter.other_rpc_calls if counter is not None else 0
        po = hi.check_program_owners(session, cfg, snap, counter)
        if counter is not None:
            counter.program_owner_calls += counter.other_rpc_calls - before
        program_owned = dict(po.get("program_owned") or {})

        ex = set(exclusions or ())
        ex.update(snap.get("excluded_owners", []))
        labels = hg.load_labels(cfg)
        real, removed = hg.real_holder_view(snap, ex, labels, {}, program_owned)
        supply = int(snap["supply_raw"])
        dist = hi.holder_distribution(real, supply)

        po_list = []
        if program_owned:
            cand, _ = hg.real_holder_view(snap, ex, labels, {})
            po_list = sorted(((w, pct_of_supply(v, supply), program_owned[w]) for w, v in cand if w in program_owned),
                             key=lambda x: -x[1])

        graph = None
        nets = report.get("insiderNetworks") if isinstance(report, dict) else None
        if rc_ok and getattr(cfg, "insider_graph", True) and (nets or nets is None):
            graph = hi.fetch_insider_graph(session, mint)
        insiders = hi.insider_summary(report if rc_ok else None, graph, snap)

        red, yellow = list(safety["red"]), list(safety["yellow"])
        by = getattr(cfg, "band_yellow_pct", 8.0)
        if dist["cluster_pct"] >= by and dist["clusters"]:
            yellow.append(f"các cụm ví có số dư gần bằng nhau trong vùng 0,3%-1% giữ {dist['cluster_pct']:.1f}% tổng cung")
        ins = {"safety": safety, "program_owners": po, "program_owned_list": po_list,
               "program_owned_pct": sum(x[1] for x in po_list), "dist": dist, "removed": removed,
               "insiders": insiders, "band_yellow_pct": by, "added_red": red, "added_yellow": yellow,
               "groups_on": bool(getattr(cfg, "groups_enabled", True))}
        return ins, program_owned
    except Exception as e:  # noqa: BLE001 - phần phụ, không được làm sập lần quét
        print(f"   ⚠️ [{symbol}] Không phân tích được khối an toàn hợp đồng / phân bổ: "
              f"{redact(e, getattr(cfg, 'helius_api_key', ''))}")
        return None, {}


def finish_insights(ins, groups):
    """Gộp cờ Đỏ/Vàng của khối v1.4.2 vào kết luận của khối nhóm ví."""
    if not ins:
        return
    try:
        import holder_insights as hi
        base = (groups or {}).get("verdict") if groups else None
        if not ins.get("groups_on"):
            ins["final_verdict"] = None
            return
        ins["final_verdict"] = hi.merge_verdict(base, ins.get("added_red") or [], ins.get("added_yellow") or [])
    except Exception:  # noqa: BLE001
        ins["final_verdict"] = None


def title_icon(item):
    """r12: biểu tượng màu ở dòng tiêu đề TOKEN theo đúng mức kết luận đang in (trước đây luôn 🟢)."""
    fv = (item.get("insights") or {}).get("final_verdict")
    v = fv if fv and (fv.get("added_red") or fv.get("added_yellow")) else (item.get("groups") or {}).get("verdict")
    lvl = (v or {}).get("level") if isinstance(v, dict) else None
    return {"do": "🔴 ", "vang": "🟡 ", "xanh": "🟢 "}.get(lvl, "")


def quick_verdict_lines(item):
    """Dòng KẾT LUẬN NHANH: dùng kết luận đã gộp cờ v1.4.2 nếu có, không thì kết luận của khối nhóm ví."""
    fv = (item.get("insights") or {}).get("final_verdict")
    if fv and (fv.get("added_red") or fv.get("added_yellow")):
        return [f"KẾT LUẬN NHANH: {fv['line_ref']}"]
    g = item.get("groups") or {}
    return [f"KẾT LUẬN NHANH: {g['verdict']['line_ref']}"] if g.get("verdict") else []

# ============================================================
# v1.4.4: KẾT LUẬN HÀNH ĐỘNG (chỉ để tham khảo, không đổi mức rủi ro Đỏ/Vàng/Xanh)
# ============================================================
ACTION_BIG_SELLER_PCT = 1.0       # ví thật giảm >= 1.0% supply trong khoảng mới nhất (>= 2 giờ) -> đang bị xả
ACTION_DEVBUNDLE_MIN_PCT = 5.0    # dev+bundle cầm >= 5.0% và đang xả -> đang bị xả
ACTION_ORDINARY_DROP_PCT = -2.0   # hạng 1-50 giảm và ví thường giảm <= -2.0% ở khoảng mới nhất -> đang bị xả
ACTION_TEAM_STRONG_PCT = 8.0      # đội gom mạnh: >= 8% supply
ACTION_TEAM_MED_PCT = 3.0         # đội gom trung bình: >= 3% supply
ACTION_DISCLAIMER = "Chỉ để tham khảo, không phải tín hiệu mua/bán."
ACTION_CHASE_LATEST_PCT = 15.0    # v1.4.5: giá khoảng mới nhất tăng > 15% -> không ra hành động xanh (chờ chỉnh)
ACTION_CHASE_WINDOW_PCT = 25.0    # v1.4.5: giá cả cửa sổ tăng > 25% VÀ khoảng mới nhất vẫn tăng (> 0%) -> chờ chỉnh
ACTION_WHALE_SHARE = 0.70         # v1.4.5: 1 ví đơn lẻ chiếm >= 70% đội gom -> đội gom tối đa "trung bình"
ORD_NET_DEADZONE_PCT = 0.15       # v1.4.5: số dư ví thường giảm chưa quá 0.15% supply -> không gọi là "giảm ròng" (chỉ chữ)
TRANSFER_MATCH_MIN_PCT = 0.05     # v1.4.6: ví về 0 và ví mới nhận ĐÚNG cùng số dư thô (>= 0.05% supply) -> nghi chuyển ví
_RISK_LABELS = {"do": "🔴 Đỏ", "vang": "🟡 Vàng", "xanh": "🟢 Xanh"}
_ACTION_EMOJIS = {"xanh": "🟢", "vang": "🟡", "do": "🔴"}
_TEAM_LABELS = {
    "manh": "mạnh", "trung_binh": "trung bình", "yeu": "yếu",
    "khong_co": "không có đội gom", "chua_ro": "chưa rõ",
}


def detect_possible_transfers(prev_ord, cur_ord, supply):
    """v1.4.6: ghép ví thường đã về 0 với ví mới giữ ĐÚNG cùng số dư thô (chỉ khi ghép là duy nhất hai chiều).
    Chỉ xét số dư >= TRANSFER_MATCH_MIN_PCT% supply để tránh trùng ngẫu nhiên ở số dư nhỏ. Không gọi mạng."""
    gone = {}
    born = {}
    for w, v in prev_ord.items():
        if v > 0 and cur_ord.get(w, 0) == 0 and pct_of_supply(v, supply) >= TRANSFER_MATCH_MIN_PCT:
            gone.setdefault(v, []).append(w)
    for w, v in cur_ord.items():
        if v > 0 and prev_ord.get(w, 0) == 0 and pct_of_supply(v, supply) >= TRANSFER_MATCH_MIN_PCT:
            born.setdefault(v, []).append(w)
    out = []
    for v, srcs in gone.items():
        dsts = born.get(v) or []
        if len(srcs) == 1 and len(dsts) == 1:
            out.append({"from": srcs[0], "to": dsts[0], "raw": v, "pct": pct_of_supply(v, supply)})
    out.sort(key=lambda t: (-t["raw"], t["from"]))
    return out


def transfers_across_window(ords, supply):
    """v1.4.6: nghi chuyển ví ở mọi khoảng trong cửa sổ; index = ảnh chụp đầu tiên có ví nhận.
    Chỉ dùng để không tính ví nhận là gom; ghi nhãn và lưu ý vẫn theo khoảng mới nhất."""
    out = []
    for i in range(1, len(ords)):
        for t in detect_possible_transfers(ords[i - 1], ords[i], supply):
            out.append(dict(t, index=i))
    return out


def big_transfer_notes(trend):
    """v1.4.6: lưu ý (chỉ chữ) cho ví lớn về 0 bị bỏ khỏi danh sách ví xả lớn vì nghi chuyển ví."""
    notes = []
    for t in (trend or {}).get("possible_transfers") or []:
        change = -float(t.get("pct") or 0.0)
        if change <= -ACTION_BIG_SELLER_PCT:
            notes.append(f"1 ví lớn về 0 ({change:+.2f}%) nhưng nghi chuyển sang ví mới {_short_w(t['to'])}, "
                         "theo dõi ví mới ở lượt sau")
    return notes


def ord_net_down(x):
    """v1.4.5: chỉ chữ - số dư ví thường được gọi là "giảm ròng" khi giảm quá ORD_NET_DEADZONE_PCT (% supply)."""
    return x is not None and x < -ORD_NET_DEADZONE_PCT


def _incomplete_advice(reason, gap_h, first=False):
    """v1.4.5: chỉ khuyên tăng MAX_PAGES khi lý do CHƯA ĐỦ là bị cắt ở MAX_PAGES; lý do khác (oversupply,
    undersupply, dừng sớm...) thì khuyên quét lại sau vài phút."""
    parts = [x for x in str(reason or "").split(",") if x]
    if "max_pages" in parts or not parts:
        if first:
            return f"tăng MAX_PAGES để quét đủ dữ liệu, sau đó quét lại sau ít nhất {gap_h:g} giờ"
        return "cần quét đủ dữ liệu (tăng MAX_PAGES nếu bị cắt trang) rồi đối soát lại"
    if first:
        return f"quét lại sau vài phút để có dữ liệu đủ, sau đó quét lại sau ít nhất {gap_h:g} giờ"
    return "quét lại sau vài phút để có dữ liệu đủ rồi đối soát lại"


def _risk_reason_short(item):
    rv = effective_risk_verdict(item) or {}
    reason = str(rv.get("reason") or "").strip()
    if not reason:
        return "rủi ro cấu trúc Đỏ"
    first = reason.split(". ")[0].rstrip(".")
    return first[:160]


def effective_risk_verdict(item):
    """Mức rủi ro đang hiển thị (gộp cờ an toàn hợp đồng v1.4.2 nếu có, không thì kết luận nhóm ví)."""
    fv = (item.get("insights") or {}).get("final_verdict")
    if fv and (fv.get("added_red") or fv.get("added_yellow")):
        return fv
    return (item.get("groups") or {}).get("verdict")


def _short_w(addr):
    return f"{addr[:6]}…{addr[-4:]}" if addr and len(addr) > 12 else str(addr or "")


def _top50_band(trend):
    for b in (trend or {}).get("bands") or []:
        if str(b.get("label", "")).startswith("hạng 1"):
            return b
    return None


def _disp_pct(x):
    """v1.4.8: phần trăm có dấu 2 chữ số; giá trị rất nhỏ khác 0 không hiện thành -0.00% / +0.00% (pino 02/01:
    hạng 1–50 khoảng mới nhất -0.00%). Chỉ đổi hiển thị."""
    x = float(x)
    if x == 0:  # kể cả -0.0
        return "+0.00"
    if round(abs(x), 2) != 0:
        return f"{x:+.2f}"
    return fmt_signed_pct_change(x, nd=2)


def _fmt_numbers_summary(trend, top50, largest_seller=None):
    parts = []
    chain_len = (trend or {}).get("chain_len") or 0
    if top50 and len(top50.get("series_pct") or []) >= 2:
        s = top50["series_pct"]
        win_d = s[-1] - s[0]
        last_d = s[-1] - s[-2]
        if chain_len >= 3:
            parts.append(f"các ví đang ở hạng 1–50: {s[0]:.2f}% -> {s[-1]:.2f}%, cả cửa sổ {_disp_pct(win_d)}%, "
                         f"khoảng mới nhất {_disp_pct(last_d)}%")
        else:
            parts.append(f"các ví đang ở hạng 1–50: {s[0]:.2f}% -> {s[-1]:.2f}%, {_disp_pct(last_d)}%")
    win = (trend or {}).get("window") or {}
    last = (trend or {}).get("last") or {}
    w_net, l_net = win.get("net_pct"), last.get("net_pct")
    if chain_len >= 3 and w_net is not None and l_net is not None:
        parts.append(f"ví thường: cả cửa sổ {_disp_pct(w_net)}%, khoảng mới nhất {_disp_pct(l_net)}%")
    elif l_net is not None:
        parts.append(f"ví thường: {_disp_pct(l_net)}%")
    elif w_net is not None:
        parts.append(f"ví thường: {w_net:+.2f}%")
    p_pct = last.get("price_pct")
    if p_pct is not None:
        lbl = "giá khoảng mới nhất" if chain_len >= 3 else "giá"
        parts.append(f"{lbl}: {p_pct:+.2f}%")
    if largest_seller and largest_seller.get("diff_pct", 0) > -ACTION_BIG_SELLER_PCT:
        parts.append(f"ví xả lớn nhất: {largest_seller['diff_pct']:+.2f}%")
    return "; ".join(parts)


def _eval_team_strength(g, trend):
    """Đánh giá sức mạnh đội gom từ các nhóm cùng chủ + ví đứng riêng trong top đang gom theo so sánh số dư."""
    if not g:
        return "chua_ro", "chưa rõ (chưa bật phân tích nhóm ví)", {}
    fa = g.get("flow_analysis") or {}
    if not fa.get("has_pair"):
        return "chua_ro", "chưa rõ (chưa có cặp lần quét đủ để so sánh số dư)", {}
    accum = fa.get("accum") or []
    if not accum:
        if not g.get("data_ok") and not g.get("groups"):
            return "chua_ro", "chưa rõ (thiếu dữ liệu nguồn tiền / bundle)", {}
        return "khong_co", "không có đội gom", {"n_sides": 0, "team_pct": 0.0}
    n_sides = len(accum)
    team_pct = sum(float(e.get("pct") or 0.0) for e in accum)
    loss_sides = sum(1 for e in accum if (e.get("potential") or {}).get("status") in ("lo", "chuyen_xa"))
    disagree_sides = sum(1 for e in accum if e.get("agree") is False)
    chain_len = (trend or {}).get("chain_len") or 0
    team_rising_all = False
    if chain_len >= 3 and all(len(((e.get("move") or {}).get("series_pct") or [])) == chain_len for e in accum):
        series = [sum(e["move"]["series_pct"][i] for e in accum) for i in range(chain_len)]
        team_rising_all = all(series[i] > series[i - 1] for i in range(1, chain_len))
    loss_ok = (loss_sides * 2) < n_sides
    disagree_ok = (disagree_sides * 2) < n_sides
    if team_pct >= ACTION_TEAM_STRONG_PCT and chain_len >= 3 and team_rising_all and loss_ok and disagree_ok:
        code = "manh"
    elif team_pct >= ACTION_TEAM_MED_PCT and loss_ok:
        code = "trung_binh"
    else:
        code = "yeu"
    # v1.4.5: bên lớn nhất; nếu là 1 ví đơn lẻ chiếm >= 70% đội thì đội gom không được là "mạnh".
    top = max(accum, key=lambda e: float(e.get("pct") or 0.0))
    top_pct = float(top.get("pct") or 0.0)
    top_share = (top_pct / team_pct) if team_pct > 0 else 0.0
    whale = (n_sides >= 2 and top.get("kind") == "wallet" and len(top.get("members") or [1]) == 1
             and top_share >= ACTION_WHALE_SHARE)
    whale_capped = whale and code == "manh"
    if whale_capped:
        code = "trung_binh"
    details = [f"{n_sides} bên gom cầm {team_pct:.2f}% supply"]
    if n_sides >= 2:
        details.append(f"bên lớn nhất {top_pct:.2f}%")
    if code == "manh":
        details.append(f"tăng đều qua {chain_len} lần quét")
        details.append(f"{loss_sides}/{n_sides} bên lịch sử lỗ")
        if disagree_sides:
            details.append(f"{disagree_sides}/{n_sides} bên nhãn GMGN cả đời coin ghi khác")
    elif code == "trung_binh":
        if team_pct < ACTION_TEAM_STRONG_PCT:
            details.append(f"từ {ACTION_TEAM_MED_PCT:g}% đến dưới {ACTION_TEAM_STRONG_PCT:g}%")
        elif chain_len < 3:
            details.append(f"mới có {chain_len} lần quét đủ >= {trend.get('min_gap_hours', 2):g} giờ nên tối đa trung bình")
        elif not team_rising_all:
            details.append("không tăng đều ở mọi khoảng")
        elif whale_capped:
            details.append("đủ điều kiện mạnh nhưng bị giới hạn ở trung bình")
        elif not disagree_ok:
            details.append(f"{disagree_sides}/{n_sides} bên nhãn GMGN cả đời coin ghi khác")
        if loss_sides:
            details.append(f"{loss_sides}/{n_sides} bên lịch sử lỗ")
    else:
        if team_pct < ACTION_TEAM_MED_PCT:
            details.append(f"dưới ngưỡng {ACTION_TEAM_MED_PCT:g}%")
        if not loss_ok:
            details.append(f"{loss_sides}/{n_sides} bên lịch sử lỗ")
        if disagree_sides:
            details.append(f"{disagree_sides}/{n_sides} bên nhãn GMGN cả đời coin ghi khác")
    if whale:
        details.append(f"1 ví đơn lẻ chiếm {top_share * 100:.1f}% đội")
    meta = {"n_sides": n_sides, "team_pct": team_pct, "loss_sides": loss_sides,
            "disagree_sides": disagree_sides, "team_rising_all": team_rising_all}
    return code, f"{_TEAM_LABELS[code]} ({'; '.join(details)})", meta


def compute_action_conclusion(item, cfg=None):
    """v1.4.4: tính khối KẾT LUẬN HÀNH ĐỘNG (thứ tự a -> b -> c -> d). Chỉ để tham khảo;
    KHÔNG sửa màu rủi ro Đỏ/Vàng/Xanh hay các dòng kết luận hiện có."""
    cfg = cfg or Config()
    g = item.get("groups") or {}
    fa = g.get("flow_analysis") or {}
    trend = item.get("trend") or {}
    rv = effective_risk_verdict(item)
    risk_level = rv.get("level") if isinstance(rv, dict) else None
    risk_label = _RISK_LABELS.get(risk_level, "⚪ Chưa rõ")
    gap_h = trend.get("min_gap_hours", getattr(cfg, "chain_min_gap_hours", 2.0))

    # v1.4.8: gom các giao dịch nghi chuyển ví đáng kể từ nhóm (>= b2) và dev+bundle (>= b3),
    # xét cả số dư hiện tại, ảnh chụp trước đó (S[-2]) và ảnh chụp ngay trước lúc chuyển (S[idx-1]).
    grp_th = getattr(cfg, "verdict_yellow_group_pct", 8.0)
    sig_transfers = []
    seen_sig = set()

    def _add_sig(st):
        hops = tuple(st.get("hops") or (st.get("from"), st.get("to")))
        key = (st.get("from"), hops, round(float(st.get("orig_pct", st.get("pct") or 0.0)), 4))
        if key in seen_sig:
            return
        seen_sig.add(key)
        sig_transfers.append(st)

    for gr in g.get("groups") or []:
        mv = gr.get("move") or {}
        sp = mv.get("series_pct") or []
        prev_pct = sp[-2] if len(sp) >= 2 else 0.0
        cur_pct = float(gr.get("pct") or 0.0)
        for st in mv.get("suspected_transfers") or []:
            pre_pct = float(st.get("pre_hold_pct") or 0.0)
            if max(cur_pct, prev_pct, pre_pct) >= grp_th:
                _add_sig(st)

    db_mv_all = g.get("devbundle_move") or {}
    db_sp_all = db_mv_all.get("series_pct") or []
    db_prev_all = db_sp_all[-2] if len(db_sp_all) >= 2 else 0.0
    db_cur_all = float(g.get("devbundle_pct") or 0.0)
    for st in db_mv_all.get("suspected_transfers") or []:
        pre_pct = float(st.get("pre_hold_pct") or 0.0)
        if max(db_cur_all, db_prev_all, pre_pct) >= ACTION_DEVBUNDLE_MIN_PCT:
            _add_sig(st)

    def _fmt_sig_transfer(st):
        hops = st.get("hops") or [st.get("from"), st.get("to")]
        hops_str = " → ".join(_short_w(x) for x in hops)
        orig = float(st.get("orig_pct", st.get("pct") or 0.0))
        if st.get("returned"):
            return f"nghi chuyển ví: {hops_str}, {orig:.2f}% supply (đã quay về nhóm)"
        rem = float(st.get("rem_pct", orig))
        if rem <= 0.0001:
            return f"nghi chuyển ví: {hops_str}, {orig:.2f}% supply (ví nhận đã bán hết)"
        if rem < orig - 0.005:
            return f"nghi chuyển ví: {hops_str}, {orig:.2f}% supply (ví nhận còn {rem:.2f}%)"
        return f"nghi chuyển ví: {hops_str}, {orig:.2f}% supply; không đủ căn cứ để kết luận đã bán"

    # Tránh lặp cùng một cặp chuyển đã được big_transfer_notes(trend) (>= 1%) ghi
    big_pairs = {(t.get("from"), t.get("to")) for t in (trend.get("possible_transfers") or [])
                 if -float(t.get("pct") or 0.0) <= -ACTION_BIG_SELLER_PCT}

    def _pack(t_code, t_label, t_text, tm_code, tm_text, a_code, a_color, a_text, red_br=None, single_sel=False):
        # v1.4.8: áp dụng trần Vàng SAU khi đã chạy hết các nhánh quyết định:
        # nếu có nghi chuyển ví đáng kể trong cửa sổ, Xanh -> Vàng ("CHƯA NÊN VÀO"), Vàng giữ Vàng, Đỏ giữ Đỏ.
        notes = big_transfer_notes(trend)
        if notes and t_code != "chua_ro":
            suffix = "; ".join(notes)
            t_text = f"{t_text} | lưu ý: {suffix}"
            a_text = f"{a_text} | lưu ý: {suffix}"
        if sig_transfers:
            if t_code != "chua_ro" and a_color == "xanh":
                a_code = "chua_vao"
                a_color = "vang"
                a_text = "CHƯA NÊN VÀO (có giao dịch nghi chuyển ví cần theo dõi)"
                if notes:
                    a_text = f"{a_text} | lưu ý: {'; '.join(notes)}"
            sig_notes = [
                _fmt_sig_transfer(st) for st in sig_transfers
                if (st.get("from"), st.get("orig_to", st.get("to"))) not in big_pairs
            ]
            if sig_notes:
                sep = "; " if " | lưu ý: " in a_text else " | lưu ý: "
                a_text = f"{a_text}{sep}{'; '.join(sig_notes)}"
        return {
            "risk_level": risk_level, "risk_label": risk_label,
            "trend_code": t_code, "trend_label": t_label, "trend_text": t_text,
            "team_code": tm_code, "team_label": _TEAM_LABELS.get(tm_code, tm_code), "team_text": tm_text,
            "action_code": a_code, "action_color": a_color, "action_emoji": _ACTION_EMOJIS[a_color],
            "action_text": a_text, "red_branches": list(red_br or ()), "single_big_seller": single_sel,
            "disclaimer": ACTION_DISCLAIMER,
        }

    # --- (a) Thiếu dữ liệu: lần quét đầu, ảnh chưa đủ, hoặc short_pair không có chuỗi >= 2 giờ ---
    is_first = bool(item.get("first_scan"))
    cur_complete = bool(item.get("complete")) if is_first else bool(item.get("cur_complete", True))
    chain_len = int(trend.get("chain_len") or 0)
    if is_first or not cur_complete or chain_len < 2:
        if is_first:
            if not cur_complete:
                why = describe_incomplete(item.get("incomplete_reason")) if item.get("incomplete_reason") else ""
                miss = f"lần quét đầu chưa đủ dữ liệu holder{f': {why}' if why else ''}"
                need = _incomplete_advice(item.get("incomplete_reason"), gap_h, first=True)
            else:
                miss = f"mới có 1 lần quét đủ dữ liệu, thiếu lần quét thứ hai cách >= {gap_h:g} giờ"
                need = f"cần quét lại sau ít nhất {gap_h:g} giờ để so sánh số dư"
        elif not cur_complete:
            why = describe_incomplete(item.get("cur_incomplete_reason")) if item.get("cur_incomplete_reason") else ""
            miss = f"lần quét hiện tại chưa đủ dữ liệu holder{f': {why}' if why else ''}"
            need = _incomplete_advice(item.get("cur_incomplete_reason"), gap_h)
        elif fa.get("short_pair"):
            secs = fa.get("short_pair_seconds") or item.get("gap_seconds")
            gt = format_gap(secs) or f"dưới {gap_h:g} giờ"
            miss = f"hai lần quét đủ gần nhất chỉ cách {gt}, chưa đủ ngưỡng {gap_h:g} giờ"
            need = f"cần quét lại sau ít nhất {gap_h:g} giờ kể từ mốc trước để so sánh số dư"
        elif not item.get("prev_complete", True):
            miss = f"lần quét trước chưa đủ dữ liệu, chưa có cặp 2 lần quét đủ cách >= {gap_h:g} giờ"
            need = f"cần quét lại sau ít nhất {gap_h:g} giờ để có cặp dữ liệu đủ"
        else:
            miss = f"chưa có cặp 2 lần quét đủ dữ liệu cách nhau >= {gap_h:g} giờ"
            need = f"cần quét lại sau ít nhất {gap_h:g} giờ"

        if not g.get("data_ok"):
            team_txt = f"chưa rõ (thiếu dữ liệu nguồn tiền / bundle và chưa có cặp lần quét đủ cách >= {gap_h:g} giờ)"
        else:
            gm_acc = fa.get("accum") or []
            if not fa.get("has_pair") and fa.get("gmgn_list_ok") and gm_acc:
                gm_pct = sum(float(e.get("pct") or 0.0) for e in gm_acc)
                team_txt = (f"chưa rõ (chưa có cặp lần quét đủ cách >= {gap_h:g} giờ; "
                            f"tham khảo nhãn GMGN: {len(gm_acc)} bên {gm_pct:.2f}% supply, không dùng để quyết định vào/ra)")
            else:
                team_txt = f"chưa rõ (chưa có cặp lần quét đủ cách >= {gap_h:g} giờ)"
        obs = f"Tiếp tục quan sát ({need})"
        if risk_level == "do":
            obs += " (lưu ý: rủi ro cấu trúc đang 🔴 Đỏ)"
        return _pack("chua_ro", "CHƯA RÕ", f"CHƯA RÕ ({miss})", "chua_ro", team_txt,
                     "quan_sat", "vang", obs)

    # --- Từ đây trở xuống: đã có chuỗi >= 2 ảnh chụp ĐỦ cách >= 2 giờ ---
    team_code, team_txt, _team_meta = _eval_team_strength(g, trend)
    top50 = _top50_band(trend)
    top50_s = (top50.get("series_pct") or []) if top50 else []
    top50_win_d = (top50_s[-1] - top50_s[0]) if len(top50_s) >= 2 else None
    top50_last_d = (top50_s[-1] - top50_s[-2]) if len(top50_s) >= 2 else None
    win = trend.get("window") or {}
    last = trend.get("last") or {}
    ord_win, ord_last = win.get("net_pct"), last.get("net_pct")

    # Lấy danh sách ví thật xả >= 1.0% trong khoảng mới nhất (>= 2 giờ)
    if "last_big_sellers" in trend:
        big_sellers = list(trend.get("last_big_sellers") or [])
        largest_seller = trend.get("last_largest_seller")
    else:
        big_sellers = []
        largest_seller = None
        for w in item.get("top_distributing") or []:
            if w.get("suspect"):
                continue
            dp = float(w.get("pct_supply_diff") or 0.0)
            rec = {
                "wallet": w["wallet"], "prev_pct": float(w.get("pct_supply_current") or 0.0) - dp,
                "cur_pct": float(w.get("pct_supply_current") or 0.0), "diff_pct": dp,
                "rank_previous": w.get("rank_previous"), "rank_current": w.get("rank_current"),
                "sold_out": w.get("status") == "thoat", "near_exit": bool(w.get("near_exit")),
            }
            if largest_seller is None or dp < largest_seller["diff_pct"]:
                largest_seller = rec
            if dp <= -ACTION_BIG_SELLER_PCT:
                big_sellers.append(rec)

    nums_txt = _fmt_numbers_summary(trend, top50, largest_seller)

    # --- (b) ĐANG BỊ XẢ ---
    red_branches = []
    red_reasons = []

    # b1: ví thật xả >= 1.0% supply trong khoảng mới nhất (>= 2h), gồm cả ví đã bán sạch rời top 50
    if big_sellers:
        red_branches.append("b1_big_seller")
        s_parts = []
        for s in big_sellers[:3]:
            rk = f"lần trước hạng #{s['rank_previous']}" if s.get("rank_previous") else "ví thường"
            vb = "đã bán sạch" if s.get("sold_out") else ("đã bán gần sạch" if s.get("near_exit") else "đã bán")
            s_parts.append(f"{_short_w(s['wallet'])} ({rk}) {vb} {s['diff_pct']:+.2f}% supply")
        if len(big_sellers) > 3:
            s_parts.append(f"và {len(big_sellers) - 3} ví khác >= {ACTION_BIG_SELLER_PCT:g}%")
        red_reasons.append("; ".join(s_parts))

    # b2: nhóm cùng chủ cầm >= 8% (lần trước hoặc lần này) đang xả
    dump_groups = []
    for gr in g.get("groups") or []:
        mv = gr.get("move") or {}
        if mv.get("status") != "xa":
            continue
        sp = mv.get("series_pct") or []
        prev_pct = sp[-2] if len(sp) >= 2 else 0.0
        cur_pct = float(gr.get("pct") or 0.0)
        if cur_pct >= grp_th or prev_pct >= grp_th:
            dump_groups.append((gr, prev_pct, cur_pct))

    # b3: dev+bundle cầm >= 5% (lần trước hoặc lần này) đang xả
    db_mv = g.get("devbundle_move") or {}
    db_sp = db_mv.get("series_pct") or []
    db_prev = db_sp[-2] if len(db_sp) >= 2 else 0.0
    db_cur = float(g.get("devbundle_pct") or 0.0)
    b3_fired = bool(db_mv.get("status") == "xa" and (db_cur >= ACTION_DEVBUNDLE_MIN_PCT or db_prev >= ACTION_DEVBUNDLE_MIN_PCT))
    db_mset = set(db_mv.get("mv_members") or ())

    merged_b3 = False
    if dump_groups:
        red_branches.append("b2_big_group_dump")
        for gr, pp, cp in dump_groups[:2]:
            gr_mset = set((gr.get("move") or {}).get("mv_members") or gr.get("members") or ())
            if b3_fired and db_mset and gr_mset == db_mset and not merged_b3:
                merged_b3 = True
                red_reasons.append(
                    f"nhóm cùng chủ ({len(gr.get('members') or [])} ví, trùng tập dev+bundle) đang xả "
                    f"({pp:.2f}% -> {cp:.2f}% supply)")
            else:
                red_reasons.append(
                    f"nhóm cùng chủ ({len(gr.get('members') or [])} ví) đang xả ({pp:.2f}% -> {cp:.2f}% supply)")

    if b3_fired:
        red_branches.append("b3_devbundle_dump")
        if not merged_b3:
            red_reasons.append(f"dev+bundle đang xả ({db_prev:.2f}% -> {db_cur:.2f}% supply)")

    # b4: giá tăng >= 5% và số dư ví thường giảm (< 0)
    if trend.get("dist_warning"):
        red_branches.append("b4_price_up_ord_down")
        p_pct = last.get("price_pct")
        red_reasons.append(f"giá tăng {p_pct:+.2f}% trong khi ví thường giảm {ord_last:+.2f}%"
                           if p_pct is not None and ord_last is not None else "giá tăng nhưng ví thường giảm")

    # b5: hạng 1-50 giảm ở khoảng mới nhất VÀ ví thường giảm <= -2% ở khoảng mới nhất
    if top50_last_d is not None and top50_last_d < 0 and ord_last is not None and ord_last <= ACTION_ORDINARY_DROP_PCT:
        red_branches.append("b5_top50_down_ord_drop2")
        red_reasons.append(f"hạng 1–50 giảm {top50_last_d:+.2f}% và ví thường giảm {ord_last:+.2f}% ở khoảng mới nhất")

    # Ngoại lệ b1 (review b3d1bc1): đúng MỘT ví bán >= 1.0%, không có nhánh đỏ nào khác,
    # ví thường > 0 VÀ hạng 1-50 > 0 ở khoảng mới nhất -> b1 không làm đỏ; kết luận theo (c) hoặc (d),
    # dòng xu hướng ghi thêm lưu ý về ví lớn đã bán. Thiếu số liệu (None) hoặc không tăng -> vẫn đỏ như cũ.
    b1_note = None
    if (red_branches == ["b1_big_seller"] and len(big_sellers) == 1
            and ord_last is not None and ord_last > 0
            and top50_last_d is not None and top50_last_d > 0):
        s = big_sellers[0]
        rk = f"lần trước hạng #{s['rank_previous']}" if s.get("rank_previous") else "lần trước trong ví thường"
        vb = "đã bán sạch" if s.get("sold_out") else ("đã bán gần sạch" if s.get("near_exit") else "đã bán")
        b1_note = f"lưu ý: một ví lớn ({_short_w(s['wallet'])}, {rk}) {vb} {s['diff_pct']:+.2f}% supply"
        red_branches = []
        red_reasons = []

    if red_branches:
        if red_branches == ["b1_big_seller"] and len(big_sellers) == 1:
            s = big_sellers[0]
            rk = f"lần trước hạng #{s['rank_previous']}" if s.get("rank_previous") else "lần trước trong ví thường"
            vb = "đã bán sạch" if s.get("sold_out") else ("đã bán gần sạch" if s.get("near_exit") else "đã bán")
            one_txt = f"Một ví lớn ({_short_w(s['wallet'])}, {rk}) {vb} {s['diff_pct']:+.2f}% supply"
            t_txt = f"ĐANG BỊ XẢ ({one_txt}{f'; {nums_txt}' if nums_txt else ''})"
            a_txt = "Nếu đang cầm: nên thoát hoặc giảm hàng. Không vào."
            if risk_level != "do":
                drop = []
                if ord_last is not None and ord_last <= 0:
                    drop.append(f"ví thường giảm {ord_last:+.2f}%")
                if top50_last_d is not None and top50_last_d <= 0:
                    drop.append(f"hạng 1–50 không tăng {top50_last_d:+.2f}%")
                tail = (" trong khi " + " và ".join(drop)) if drop else ""
                a_txt += (f" (một ví lớn đã thoát{tail} ở khoảng mới nhất, nên hành động là 🔴 "
                          f"dù rủi ro cấu trúc không phải Đỏ)")
            return _pack("xa", "ĐANG BỊ XẢ", t_txt, team_code, team_txt,
                         "thoat_mot_vi", "do", a_txt,
                         red_branches, single_sel=True)
        why_txt = "; ".join(red_reasons)
        t_txt = f"ĐANG BỊ XẢ ({why_txt}{f' | {nums_txt}' if nums_txt else ''})"
        return _pack("xa", "ĐANG BỊ XẢ", t_txt, team_code, team_txt,
                     "thoat", "do", "NÊN THOÁT HÀNG nếu đang cầm, KHÔNG VÀO.",
                     red_branches, single_sel=False)

    # --- (c) ĐANG ĐƯỢC GOM ---
    # Phần tăng của hạng 1-50 do ví mới nghi nhận chuyển không được dùng làm bằng chứng ĐANG ĐƯỢC GOM.
    gom_win_d, gom_last_d = top50_win_d, top50_last_d
    adj_s = (top50 or {}).get("accum_series_pct") or []
    if len(adj_s) >= 2:
        gom_win_d, gom_last_d = adj_s[-1] - adj_s[0], adj_s[-1] - adj_s[-2]
    accum = (fa.get("accum") or []) if fa.get("has_pair") else []
    # v1.4.6: hạng 1-50 phải tăng ít nhất group_move_pct (0.1% supply) ở cả cửa sổ lẫn khoảng mới nhất,
    # cùng ngưỡng với "đang gom" của từng nhóm; tăng +0.03% như AgenC 29/12 không gọi là ĐANG ĐƯỢC GOM.
    move_th = float(getattr(cfg, "group_move_pct", 0.1))
    transfer_blocks_gom = bool(
        len(adj_s) >= 2 and top50_win_d is not None and top50_last_d is not None
        and top50_win_d >= move_th and top50_last_d >= move_th and len(accum) > 0
        and not (gom_win_d >= move_th and gom_last_d >= move_th))
    if (gom_win_d is not None and gom_win_d >= move_th
            and gom_last_d is not None and gom_last_d >= move_th
            and len(accum) > 0):
        t_txt = f"ĐANG ĐƯỢC GOM ({nums_txt})" if nums_txt else "ĐANG ĐƯỢC GOM"
        if b1_note:
            t_txt = f"ĐANG ĐƯỢC GOM ({nums_txt}; {b1_note})" if nums_txt else f"ĐANG ĐƯỢC GOM ({b1_note})"
        ok_team = team_code in ("manh", "trung_binh")
        ok_ord = (ord_win is not None and ord_win >= 0) and (ord_last is not None and ord_last >= 0)
        ok_risk = risk_level != "do"
        p_last = last.get("price_pct")
        p_win = win.get("price_pct")
        chase = p_last is not None and (p_last > ACTION_CHASE_LATEST_PCT
                                        or (p_win is not None and p_win > ACTION_CHASE_WINDOW_PCT and p_last > 0))
        chase_txt = None
        if chase:
            if chain_len >= 3 and p_win is not None:
                # v1.4.7: chỉ chữ - khoảng mới nhất không tăng quá 15% thì "tăng mạnh" là của cả cửa sổ (baton 31/12:
                # +0.87% khoảng mới nhất / +73.20% cả cửa sổ). Điều kiện chặn mua đuổi không đổi.
                if p_last <= ACTION_CHASE_LATEST_PCT:
                    chase_txt = (f"giá cả cửa sổ đã tăng mạnh ({fmt_signed_pct_change(p_win, nd=2)}%), "
                                 f"khoảng mới nhất {fmt_signed_pct_change(p_last, nd=2)}%, "
                                 "chờ chỉnh để tránh mua đuổi")
                else:
                    chase_txt = (f"giá đã tăng mạnh ({p_last:+.2f}% khoảng mới nhất / {p_win:+.2f}% cả cửa sổ), "
                                 "chờ chỉnh để tránh mua đuổi")
            else:
                chase_txt = f"giá đã tăng mạnh ({p_last:+.2f}%), chờ chỉnh để tránh mua đuổi"
        if not ok_risk:
            blockers = []
            if not ok_team:
                blockers.append(f"đội gom {_TEAM_LABELS.get(team_code, team_code)}")
            blockers.append(f"rủi ro cấu trúc 🔴 Đỏ: {_risk_reason_short(item)}")
            if chase:
                blockers.append(chase_txt)
            return _pack("gom", "ĐANG ĐƯỢC GOM", t_txt, team_code, team_txt,
                         "khong_vao", "do", f"KHÔNG VÀO ({'; '.join(blockers)})")
        if ok_team and ok_ord and not chase:
            return _pack("gom", "ĐANG ĐƯỢC GOM", t_txt, team_code, team_txt,
                         "vao", "xanh", "CÓ THỂ CÂN NHẮC VÀO (đội gom đạt ngưỡng, ví thường không giảm, không có cờ đỏ)")
        blockers = []
        if not ok_team:
            blockers.append(f"đội gom {_TEAM_LABELS.get(team_code, team_code)}")
        if not ok_ord:
            ord_parts = []
            if ord_win is not None and ord_win < 0:
                ord_parts.append(f"cả cửa sổ {ord_win:+.2f}%")
            if ord_last is not None and ord_last < 0 and (chain_len >= 3 or not ord_parts):
                ord_parts.append(f"khoảng mới nhất {ord_last:+.2f}%")
            # v1.4.6: mức giảm chưa quá vùng chết 0.15% supply thì không gọi là "giảm" (chỉ chữ, điều kiện giữ nguyên)
            negs = [x for x in (ord_win, ord_last if (chain_len >= 3 or ord_win is None or ord_win >= 0) else None)
                    if x is not None and x < 0]
            word = "ví thường giảm" if any(ord_net_down(x) for x in negs) else "ví thường giảm nhẹ trong vùng nhiễu"
            blockers.append(f"{word}: {', '.join(ord_parts)}" if ord_parts else "thiếu số dư ví thường")
        if chase:
            blockers.append(chase_txt)
        return _pack("gom", "ĐANG ĐƯỢC GOM", t_txt, team_code, team_txt,
                     "chua_vao", "vang", f"CHƯA NÊN VÀO ({'; '.join(blockers)})")

    # --- (d) KHÔNG THẤY GOM, KHÔNG THẤY XẢ ---
    if transfer_blocks_gom:
        extra = (f"bỏ phần nghi chuyển ví thì hạng 1–50 cả cửa sổ {gom_win_d:+.2f}%, "
                 f"khoảng mới nhất {gom_last_d:+.2f}%")
        nums_txt = f"{nums_txt}; {extra}" if nums_txt else extra
    t_txt = f"KHÔNG THẤY GOM, KHÔNG THẤY XẢ ({nums_txt})" if nums_txt else "KHÔNG THẤY GOM, KHÔNG THẤY XẢ"
    if b1_note:
        t_txt = (f"KHÔNG THẤY GOM, KHÔNG THẤY XẢ ({nums_txt}; {b1_note})" if nums_txt
                 else f"KHÔNG THẤY GOM, KHÔNG THẤY XẢ ({b1_note})")
    if risk_level == "do":
        return _pack("khong_ro_xu_huong", "KHÔNG THẤY GOM, KHÔNG THẤY XẢ", t_txt, team_code, team_txt,
                     "khong_vao", "do",
                     f"KHÔNG VÀO (rủi ro cấu trúc 🔴 Đỏ: {_risk_reason_short(item)}; không thấy đội gom rõ ràng)")
    return _pack("khong_ro_xu_huong", "KHÔNG THẤY GOM, KHÔNG THẤY XẢ", t_txt, team_code, team_txt,
                 "chua_vao", "vang", "CHƯA NÊN VÀO (không thấy đội gom rõ ràng)")


def action_conclusion_lines(item, style="export", cfg=None):
    """Định dạng khối KẾT LUẬN HÀNH ĐỘNG cho file WALLETS/FIRST_SCAN, console, hoặc Telegram."""
    act = item.get("action")
    if not isinstance(act, dict) or "trend_text" not in act:
        act = compute_action_conclusion(item, cfg)
    if style == "console":
        return [
            "   KẾT LUẬN HÀNH ĐỘNG:",
            f"     Rủi ro cấu trúc: {act['risk_label']}",
            f"     Xu hướng: {act['trend_text']}",
            f"     Đội gom: {act['team_text']}",
            f"     Hành động: {act['action_emoji']} {act['action_text']}",
            f"     {act['disclaimer']}",
        ]
    if style == "telegram":
        return [
            "KẾT LUẬN HÀNH ĐỘNG:",
            f"- Rủi ro cấu trúc: {act['risk_label']}",
            f"- Xu hướng: {act['trend_text']}",
            f"- Đội gom: {act['team_text']}",
            f"- Hành động: {act['action_emoji']} {act['action_text']}",
            f"- {act['disclaimer']}",
        ]
    return [
        "KẾT LUẬN HÀNH ĐỘNG:",
        f"  - Rủi ro cấu trúc: {act['risk_label']}",
        f"  - Xu hướng: {act['trend_text']}",
        f"  - Đội gom: {act['team_text']}",
        f"  - Hành động: {act['action_emoji']} {act['action_text']}",
        f"  - {act['disclaimer']}",
    ]


def hi_report(ins):
    if not ins:
        return []
    import holder_insights as hi
    return hi.insight_lines(ins)


def hi_console(ins):
    if not ins:
        return []
    import holder_insights as hi
    return hi.console_lines(ins)


# ============================================================
# Quy trình cho một token
# ============================================================
def process_token(session, cfg, symbol, mint, counter, now=None, first_scans=None):
    """Quét một token. Trả về dict kết quả để xuất file (kể cả khi không ví nào đổi số dư).
    Trả về None nếu chưa có mốc trước để so sánh hoặc quét lỗi."""
    print(f"\n--> Đang quét {symbol} ({mint[:6]}...{mint[-4:]})")
    token_dir = cfg.data_dir / safe_name(symbol)
    try:
        supply_raw, decimals = get_token_supply(session, cfg, mint, counter)
        fetch_stats = {}
        accounts, complete, pages = fetch_token_accounts(session, cfg, mint, counter, fetch_stats)
    except ApiError as e:
        print(f"❌ [{symbol}] Lỗi Helius: {e}. KHÔNG lưu snapshot.")
        return None

    sw = ", Helius không trả cursor nên chuyển sang page" if fetch_stats.get("switched_to_page") else ""
    print(f"   Phân trang Helius: {fetch_stats.get('mode')} (HELIUS_PAGINATION={fetch_stats.get('requested')}, "
          f"{pages} lần gọi, {len(accounts)} token account{sw}).")
    if not complete:
        stop = fetch_stats.get("stop")
        if stop == "no_new":
            print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: snapshot CHƯA ĐỦ - Helius trả trang toàn token account đã có "
                  f"(trang lệch/lặp), dừng sớm ở lần gọi {pages} để không tốn credit.")
        elif stop == "cursor_repeat":
            print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: snapshot CHƯA ĐỦ - Helius trả lại cursor cũ, dừng sớm ở lần gọi {pages} "
                  "để không lặp vô hạn.")
        else:
            print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: snapshot CHƯA ĐỦ "
                  f"(MAX_PAGES={cfg.max_pages}, {len(accounts)} token account).")
            print("   Trang Helius không sắp theo số dư, ví có nhiều token account có thể bị đếm thiếu.")
        print("   Sẽ KHÔNG xếp hạng TOP VÍ GOM/XẢ giữa các lần quét.")
        if stop not in ("no_new", "cursor_repeat"):
            print("   Tăng MAX_PAGES trong .env nếu muốn quét đủ (công thức và ví dụ EXAMPLE: xem README).")

    price = empty_price()
    rc_report = {}
    exclusions, creators = build_exclusions(session, cfg, mint, price, rc_report)
    if price["price_usd"] is None:
        print(f"   ⚠️ [{symbol}] Không lấy được giá DexScreener - lưu giá trống, ảnh chụp holder vẫn lưu.")
    snap = build_snapshot(mint, accounts, complete, supply_raw, decimals, exclusions, pages, price, now,
                          meta=fetch_stats)
    if snap["duplicate_accounts"]:
        print(f"   ℹ️ [{symbol}] Đã bỏ {snap['duplicate_accounts']} token account bị Helius trả trùng giữa các trang "
              f"(mỗi account chỉ tính 1 lần).")
    if snap.get("accounts_without_address"):
        print(f"   ⚠️ [{symbol}] {snap['accounts_without_address']} token account không có địa chỉ: không kiểm tra trùng "
              "được cho các account này.")
    over = mark_oversupply(snap, getattr(cfg, "oversupply_tol_pct", 0.0))
    under = None if over is not None else mark_undersupply(snap, getattr(cfg, "coverage_min", 0.995))
    cov = snap.get("coverage")
    if cov is not None:
        print(f"   Tổng số dư holder / tổng cung (coverage): {cov * 100:.3f}%")
    if under is not None:
        print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: tổng số dư holder chỉ bằng {cov * 100:.3f}% tổng cung (thiếu {under:.3f}%, "
              f"ngưỡng COVERAGE_MIN={getattr(cfg, 'coverage_min', 0.995):g}). Có thể sót ví.")
        print("   Vẫn lưu snapshot nhưng đánh dấu CHƯA ĐỦ: sẽ không xếp hạng gom/xả, không dùng để xét xu hướng.")
    if over is not None:
        print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: tổng số dư holder LỚN HƠN tổng cung {over:.2f}% "
              f"(sau khi đã bỏ account trùng). Dữ liệu lần này KHÔNG đáng tin.")
        print("   Vẫn lưu snapshot nhưng đánh dấu CHƯA ĐỦ: sẽ không xếp hạng gom/xả, không dùng để xét xu hướng.")
        print("   Mọi % trong báo cáo lần này (top ví, nhóm ví) có thể bị thổi phồng. Chạy lại sau ít phút để thử lại.")
    prev, prev_name = load_last_valid_snapshot(token_dir, cfg.min_valid_holders,
                                               prefer_complete=snap.get("complete") is True)

    ok, reason = check_new_snapshot(snap, prev, cfg)
    if not ok:
        print(f"❌ [{symbol}] Không lưu snapshot: {reason}.")
        return None

    cur_name = save_snapshot(token_dir, snap, now)
    prune_snapshots(token_dir, cfg.keep_snapshots)
    kind = "oversupply" if over is not None else (
        "undersupply" if under is not None and fetch_stats.get("stop") != "max_pages" else None)
    if kind:
        diag = write_oversupply_diagnostic(token_dir, snap, fetch_stats, now, kind=kind,
                                           keep=getattr(cfg, "keep_diagnostics", 10))
        if diag:
            print(f"   📝 Đã ghi file chẩn đoán (chỉ địa chỉ công khai): {diag.name}")
    if snap.get("complete") is True:
        state = "ĐỦ"
    else:
        extra = ""
        if over is not None:
            extra = f", vượt {over:.2f}%"
        elif under is not None:
            extra = f", thiếu {under:.2f}%"
        state = f"CHƯA ĐỦ ({describe_incomplete(snap.get('incomplete_reason'))}{extra})"
    print(f"✅ [{symbol}] Đã lưu snapshot {cur_name}: {snap['holder_count']} ví, dữ liệu {state}.")

    ins, program_owned = run_insights(session, cfg, symbol, mint, snap, exclusions, rc_report, counter)

    if not prev:
        g = run_groups(session, cfg, symbol, mint, [(cur_name, snap)], exclusions, creators, counter,
                       program_owned=program_owned)
        for line in hg_console(g):
            print(f"   {line}")
        finish_insights(ins, g)
        # v1.4.3 r8: lần quét đầu cũng in đủ khối nhóm ví (ai đang cầm, gom hay xả, tiềm năng, tóm tắt),
        # cùng thứ tự như báo cáo đầy đủ: khối nhóm ví rồi khối an toàn hợp đồng.
        for line in hg_report(g, symbol):
            if line.strip():
                print(line)
        for line in hi_report(ins):
            if line.strip():
                print(line)
        print(f"ℹ️ [{symbol}] Đây là mốc đầu tiên. Cần thêm 1 lần chạy nữa để đối soát.")
        first = {"first_scan": True, "symbol": symbol, "mint": mint, "time_current": cur_name,
                 "complete": snap.get("complete") is True, "incomplete_reason": snap.get("incomplete_reason"),
                 "price_current": snap.get("price_usd"), "groups": g, "insights": ins}
        first["action"] = compute_action_conclusion(first, cfg)
        for line in action_conclusion_lines(first, style="console", cfg=cfg):
            print(line)
        if isinstance(first_scans, list):
            first_scans.append(first)
        else:
            # gọi trực tiếp (không qua run_once): tự lưu báo cáo lần quét đầu
            export_first_scans([first], cfg, now)
        return None

    result = compare_snapshots(snap, prev, exclusions, creators, cfg)
    result.update({"symbol": symbol, "mint": mint,
                   "time_current": cur_name, "time_previous": prev_name,
                   "price_current": snap.get("price_usd"), "price_previous": prev.get("price_usd")})
    entries = load_chain_entries(token_dir, cur_name, cfg.min_valid_holders)
    result["trend"] = analyze_trend(entries, exclusions, cfg)
    result["cur_incomplete_reason"] = snap.get("incomplete_reason")
    result["groups"] = run_groups(session, cfg, symbol, mint, entries, exclusions, creators, counter,
                                  dist_warning=bool(result["trend"].get("dist_warning")),
                                  net_pct=ordinary_net_pct(result, result["trend"]),
                                  program_owned=program_owned)
    add_trend_context(result["groups"], result["trend"], cfg,
                      bool(result["trend"].get("dist_warning")), ordinary_net_pct(result, result["trend"]))
    finish_insights(ins, result["groups"])
    result["insights"] = ins
    result["action"] = compute_action_conclusion(result, cfg)
    for line in hi_console(ins):
        print(f"   {line}")
    if not result["cur_complete"] or not result["prev_complete"]:
        print(f"⚠️⚠️ [{symbol}] CẢNH BÁO: một hoặc cả hai mốc chưa đủ dữ liệu "
              f"(lần trước: {'ĐỦ' if result['prev_complete'] else 'CHƯA ĐỦ'}, "
              f"lần này: {'ĐỦ' if result['cur_complete'] else 'CHƯA ĐỦ'}).")
        print("   Mọi thay đổi số dư chỉ được đưa vào mục KHÔNG RÕ (độ tin cậy thấp), không xếp hạng.")
    if not result["changed_count"] and not result["unknown_count"]:
        print(f"[{symbol}] Không có ví nào đổi số dư so với mốc {prev_name}. "
              "Vẫn xuất báo cáo để có khối xu hướng nhiều lần quét, giá và nhận định.")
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


def _gap_warning_hours(item):
    """r17: số giờ tối thiểu CHAIN_MIN_GAP_HOURS của kết quả (trend, rồi flow_analysis); không có thì 2.0."""
    hours = ((item or {}).get("trend") or {}).get("min_gap_hours")
    if hours is None:
        hours = (((item or {}).get("groups") or {}).get("flow_analysis") or {}).get("short_pair_gap_hours")
    return 2.0 if hours is None else float(hours)


def gap_lines(item):
    """Dòng 'khoảng cách giữa hai lần quét' (kèm cảnh báo nếu quá ngắn). Rỗng nếu không biết."""
    gap = item.get("gap_seconds")
    if gap is None:
        return []
    out = [f"Khoảng cách giữa hai lần quét: {format_gap(gap)}"]
    # r17: cảnh báo khi hai lần quét gần nhất cách < CHAIN_MIN_GAP_HOURS (trước: < SHORT_GAP_SECONDS = 10 phút),
    # cùng ngưỡng với nhãn "chưa đủ 2 giờ" của danh sách ví thay đổi.
    if gap < _gap_warning_hours(item) * 3600.0:
        # r15: không nói "gần như không có biến động thật" (báo cáo vẫn phân tích gom/xả theo GMGN)
        warn = (f"⚠️ Hai lần quét chỉ cách {format_gap(gap)}: thay đổi số dư trong khoảng này chưa đủ để kết luận "
                "gom hay xả; gom/xả xem ở mục GOM HAY XẢ.")
        # r18: không phải short_pair (đã có chuỗi lần quét cách >= CHAIN_MIN_GAP_HOURS) -> nói rõ kết luận và mục
        # GOM HAY XẢ dựa trên chuỗi đó, để không chỏi với câu "Nhóm/ví lớn đang gom ... qua N lần quét" bên dưới.
        if not short_pair_of(item):
            hours = _gap_warning_hours(item)
            warn += (f" (kết luận và mục GOM HAY XẢ bên dưới dựa trên chuỗi lần quét cách nhau ít nhất {hours:g} giờ)")
        out.append(warn)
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
        f"  - Tổng tăng {fmt_signed_pct_change(sm['up_pct'])}% | tổng giảm {fmt_down_total_pct(sm['down_pct'])}% | "
        f"chênh lệch ví thường {fmt_signed_pct_change(sm['net_pct'])}% supply",
    ]
    if item.get("suspect_count"):
        lines.append(f"  - Ví nghi pool/CEX ({item['suspect_count']} ví, tách riêng): "
                     f"{fmt_signed_pct_change(sm['suspect_net_pct'])}% supply")
    if sm["excluded_changed"]:
        lines.append(f"  - Ví pool/hạ tầng đã loại ({sm['excluded_changed']} ví đổi số dư): "
                     f"{fmt_signed_pct_change(sm['excluded_net_pct'])}% supply "
                     "(với ví pool: tăng thường là có người bán vào pool, giảm là có người mua ra; chỉ là gợi ý)")
    if abs(sm["supply_change_ui"]) >= 0.5:
        lines.append(f"  - Tổng cung đổi {sm['supply_change_ui']:+,.2f} {symbol} giữa hai lần quét "
                     "(đốt hoặc phát thêm token)")
    lines.append("")
    return lines


def price_header_lines(item):
    if "price_current" not in item and "price_previous" not in item:
        return []
    return [f"Giá DexScreener (cặp baseToken có thanh khoản lớn nhất): lần trước {_fmt_price(item.get('price_previous'))} | "
            f"lần này {_fmt_price(item.get('price_current'))}"]


def _row_amount_decimals(w, dec=None):
    """v1.4.3 r15: số chữ số thập phân để hiện một dòng ví. Mặc định 2; nếu thay đổi khác 0 nhưng làm tròn 2 chữ số
    thành 0.00 thì tăng dần tới khi thấy thay đổi (tối đa số decimals của token, hoặc 18 nếu không biết)."""
    d = w.get("diff_raw", w.get("diff"))
    if not d:
        return 2
    limit = int(dec) if dec is not None and int(dec) > 2 else (18 if dec is None else 2)
    nd = 2
    while nd < limit and round(abs(w["diff"]), nd) == 0:
        nd += 1
    return nd


def _transfer_tags(trend):
    """v1.4.6: {ví: nhãn} cho các cặp nghi chuyển ví (ví về 0 -> ví mới giữ đúng cùng số dư)."""
    tags = {}
    for t in (trend or {}).get("possible_transfers") or []:
        tags[t["from"]] = f"  [VỀ 0 - NGHI CHUYỂN SANG VÍ MỚI {_short_w(t['to'])}, đúng cùng số dư, không tính là xả]"
        tags[t["to"]] = f"  [VÍ MỚI - NGHI NHẬN CHUYỂN TỪ {_short_w(t['from'])}, đúng cùng số dư]"
    return tags


def _fmt_row_lines(w, symbol, verb, dec=None, transfer_tags=None):
    notes = f"  [{'; '.join(w['notes'])}]" if w["notes"] else ""
    tag_new = "  🔥 [VÍ MỚI - lần đầu xuất hiện trong dữ liệu ĐỦ]" if w["status"] == "moi" else ""
    tag_out = "  [ĐÃ BÁN SẠCH]" if w["status"] == "thoat" else ""
    ttag = (transfer_tags or {}).get(w["wallet"])
    if ttag:
        tag_new, tag_out = "", ttag
    if w.get("near_exit"):
        tag_out = f"  [GẦN NHƯ BÁN SẠCH - còn {fmt_pct(w['remaining_pct'])} số dư cũ]"
    nd = _row_amount_decimals(w, dec)   # r15
    return [
        f"  - Ví: {w['wallet']}{tag_new}{tag_out}{notes}",
        f"    {verb}: {w['diff']:+,.{nd}f} {symbol} ({fmt_signed_pct_change(w['pct_supply_diff'])}% supply) "
        f"| Trước: {w['prev']:,.{nd}f} -> Nay: {w['current']:,.{nd}f} "
        f"({w['pct_supply_current']:.4f}% supply)",
        *_rank_line(w),
        f"    Soi ví: https://solscan.io/account/{w['wallet']}",
        "",
    ]


def _rank_line(w):
    """'Hạng nắm giữ: nay #46 (lần trước #5645)'. Hạng chỉ tính trong ví thường (xem holder_ranks)."""
    if "rank_current" not in w and "rank_previous" not in w:
        return []
    if w.get("suspect"):
        return ["    Hạng nắm giữ: không xếp hạng (ví nghi pool/CEX)"]
    now = f"#{w['rank_current']}" if w.get("rank_current") else "không còn giữ"
    before = f"#{w['rank_previous']}" if w.get("rank_previous") else "chưa giữ"
    return [f"    Hạng nắm giữ (trong ví thường): nay {now} (lần trước {before})"]


UNKNOWN_LABELS = {
    "khong_ro_tang": "đổi số dư tăng (độ tin cậy thấp — dữ liệu chưa đủ)",
    "khong_ro_giam": "đổi số dư giảm (độ tin cậy thấp — dữ liệu chưa đủ)",
    "khong_ro_moi": "xuất hiện (chưa chắc mới — dữ liệu chưa đủ)",
    "roi_top_khong_ro": "rời danh sách/không rõ (dữ liệu chưa đủ)",
}


def _incomplete_warning_advice(results):
    """v1.4.5: dòng hướng dẫn trong cảnh báo CHƯA ĐỦ. Chỉ khuyên tăng MAX_PAGES khi có lần quét bị cắt ở
    MAX_PAGES; nếu chỉ lệch số liệu (oversupply/undersupply) hoặc dừng sớm thì khuyên quét lại sau vài phút."""
    reasons = []
    for r in results:
        if r.get("first_scan"):
            if not r.get("complete"):
                reasons.append(r.get("incomplete_reason"))
            continue
        if not r.get("cur_complete", True):
            reasons.append(r.get("cur_incomplete_reason"))
        if not r.get("prev_complete", True):
            reasons.append(r.get("prev_incomplete_reason"))
    parts = [p for x in reasons for p in str(x or "").split(",") if p]
    out = []
    if "max_pages" in parts or not parts:
        out.append("  Để quét đủ token lớn, tăng MAX_PAGES trong .env (xem README, ví dụ EXAMPLE ≈ 51 trang).")
    if any(p != "max_pages" for p in parts):
        out.append("  Nếu số liệu lệch (ví dụ tổng số dư holder vượt tổng cung), quét lại sau vài phút; "
                   "tăng MAX_PAGES không sửa được lỗi lệch này.")
    return out


def _any_incomplete(results):
    return any(not r.get("cur_complete") or not r.get("prev_complete") for r in results)


def short_pair_of(item):
    """v1.4.3 r14: (số giây giữa hai lần quét ĐỦ gần nhất, số giờ tối thiểu) nếu kết quả rơi vào short_pair
    (có >= 2 ảnh chụp ĐỦ nhưng không có cặp cách >= CHAIN_MIN_GAP_HOURS); ngược lại None. Chỉ dùng để đổi chữ."""
    fa = ((item or {}).get("groups") or {}).get("flow_analysis") or {}
    if not fa.get("short_pair"):
        return None
    return fa.get("short_pair_seconds"), fa.get("short_pair_gap_hours", 2.0)


def _short_pair_when(secs):
    return f"trong {format_gap(secs)}" if secs is not None else "giữa hai lần quét sát nhau"


def short_pair_move_labels(sp):
    """v1.4.3 r14: nhãn console/Telegram thay cho "Gom"/"Xả" khi short_pair. sp = short_pair_of(item)."""
    secs, gap = sp
    when = format_gap(secs) if secs is not None else "hai lần quét sát nhau"
    return (f"Số dư tăng ({when}, chưa đủ {gap:g} giờ để gọi là gom)",
            f"Số dư giảm ({when}, chưa đủ {gap:g} giờ để gọi là xả)")


def close_pair_of(item):
    """v1.4.3 r15: nhãn tăng/giảm số dư cho danh sách ví thay đổi GIỮA HAI LẦN QUÉT GẦN NHẤT.
    Danh sách này luôn so với lần quét liền trước, nên xét khoảng cách gap_seconds của chính cặp đó:
      - gap < CHAIN_MIN_GAP_HOURS (dù có short_pair hay không) -> (gap, số giờ tối thiểu)
      - gap >= CHAIN_MIN_GAP_HOURS -> None (giữ chữ "Gom"/"Xả")
      - không biết gap -> như r14 (short_pair_of). Chỉ dùng để đổi chữ."""
    item = item or {}
    gap = item.get("gap_seconds")
    if gap is None:
        return short_pair_of(item)
    hours = (item.get("trend") or {}).get("min_gap_hours")
    if hours is None:
        hours = ((item.get("groups") or {}).get("flow_analysis") or {}).get("short_pair_gap_hours")
        if hours is None:
            hours = 2.0
    if gap < hours * 3600.0:
        return gap, hours
    return None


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
            "  CẢNH BÁO: dữ liệu CHƯA ĐỦ (một hoặc cả hai lần quét bị cắt ở MAX_PAGES hoặc số liệu lệch).",
            "  Trang Helius không sắp theo số dư; ví có nhiều token account có thể bị đếm thiếu.",
            "  Chương trình KHÔNG xếp hạng TOP GOM/XẢ trong trường hợp này.",
            "  Mọi thay đổi số dư (nếu có) nằm ở mục KHÔNG RÕ, độ tin cậy thấp.",
            *[f"  Lý do CHƯA ĐỦ ở lần quét này ({r['symbol']}): {describe_incomplete(r.get('cur_incomplete_reason'))}."
              for r in results if r.get("cur_incomplete_reason")],
            *(["  Tổng số dư holder lớn hơn tổng cung: các % trong báo cáo có thể bị thổi phồng."]
              if any("oversupply" in str(r.get("cur_incomplete_reason") or "") for r in results) else []),
            *_incomplete_warning_advice(results),
            "!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!!",
            "",
        ]
    for item in results:
        symbol = item["symbol"]
        lines += [
            "----------------------------------------------------",
            f"{title_icon(item)}TOKEN: {symbol}   (mint: {item['mint']})",
            f"Đối soát giữa: {pretty_stamp(item['time_previous'])} và {pretty_stamp(item['time_current'])}",
            *gap_lines(item),
            f"Dữ liệu lần trước: {'ĐỦ' if item['prev_complete'] else 'CHƯA ĐỦ'} | "
            f"lần này: {'ĐỦ' if item['cur_complete'] else 'CHƯA ĐỦ'}",
            *price_header_lines(item),
            *quick_verdict_lines(item),
            *action_conclusion_lines(item, style="export"),
            "----------------------------------------------------", "",
            *summary_lines(item, symbol),
            *hg_report(item.get("groups"), symbol),
            *hi_report(item.get("insights")),
            *trend_lines(item, symbol),
        ]
        sp = close_pair_of(item)   # r15: hai lần quét gần nhất cách < 2 giờ -> không gọi thay đổi số dư là gom/xả
        if sp:
            when = _short_pair_when(sp[0])
            title_up = f"  [VÍ TĂNG SỐ DƯ NHIỀU NHẤT {when} - chưa đủ {sp[1]:g} giờ để gọi là gom]:"
            title_down = f"  [VÍ GIẢM SỐ DƯ NHIỀU NHẤT {when} - chưa đủ {sp[1]:g} giờ để gọi là xả]:"
            verb_up, verb_down = "Tăng", "Giảm"
        else:
            title_up, title_down = "  [TOP VÍ GOM MẠNH (ACCUMULATING)]:", "  [TOP VÍ XẢ MẠNH (DISTRIBUTING)]:"
            verb_up, verb_down = "Gom thêm", "Xả bớt"
        lines.append(title_up)
        if not item.get("cur_complete") or not item.get("prev_complete"):
            lines += ["  (không xếp hạng vì dữ liệu chưa đủ — xem mục KHÔNG RÕ)", ""]
        elif not item["top_accumulating"]:
            lines += ["  (không có)", ""]
        tt = _transfer_tags(item.get("trend"))
        for w in item["top_accumulating"]:
            lines += _fmt_row_lines(w, symbol, verb_up, item.get("decimals"), tt)
        lines.append(title_down)
        if not item.get("cur_complete") or not item.get("prev_complete"):
            lines += ["  (không xếp hạng vì dữ liệu chưa đủ — xem mục KHÔNG RÕ)", ""]
        elif not item["top_distributing"]:
            lines += ["  (không có)", ""]
        for w in item["top_distributing"]:
            lines += _fmt_row_lines(w, symbol, verb_down, item.get("decimals"), tt)
        if item.get("suspects"):
            lines += [
                f"  [NGHI POOL/CEX/PDA - {item['suspect_count']} ví, KHÔNG xếp hạng gom/xả] "
                "Biến động của pool/sàn chủ yếu phản ánh người khác mua bán, không phải một cá mập gom/xả:",
            ]
            for w in item["suspects"]:
                lines += _fmt_row_lines(w, symbol, "Tăng" if w["diff_raw"] > 0 else "Giảm", item.get("decimals"))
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
                        f"    Đổi: {w['diff']:+,.2f} {symbol} ({fmt_signed_pct_change(w['pct_supply_diff'])}% supply) "
                        f"| Trước: {w['prev']:,.2f} -> Nay: {w['current']:,.2f} "
                        f"({w['pct_supply_current']:.4f}% supply)"
                    )
                lines.append(f"    Soi ví: https://solscan.io/account/{w['wallet']}")
                lines.append("")
            lines.append("")
        lines.append("")
    return "\n".join(lines)


def render_first_scan_export(items, stamp):
    """v1.4.3 r8: báo cáo cho lần quét đầu (chưa có lần trước để so). Đường xuất riêng, không dùng
    render_export vì hàm đó cần các trường đối soát (lần trước, top gom/xả...)."""
    lines = [
        "====================================================",
        "  BÁO CÁO LẦN QUÉT ĐẦU (CHƯA CÓ LẦN TRƯỚC ĐỂ ĐỐI SOÁT)",
        f"  XUẤT LÚC: {stamp}   |   holder-tracker v{VERSION}",
        "  CHỈ ĐỂ THAM KHẢO - KHÔNG PHẢI TÍN HIỆU MUA/BÁN",
        "====================================================",
        "",
    ]
    for item in items:
        symbol = item["symbol"]
        lines += [
            "----------------------------------------------------",
            f"{title_icon(item)}TOKEN: {symbol}   (mint: {item['mint']})",
            f"Lần quét đầu: {pretty_stamp(item['time_current'])}",
            f"Dữ liệu lần này: {'ĐỦ' if item.get('complete') else 'CHƯA ĐỦ'}",
        ]
        if not item.get("complete") and item.get("incomplete_reason"):
            lines.append(f"Lý do CHƯA ĐỦ: {describe_incomplete(item.get('incomplete_reason'))}.")
        fv = (item.get("insights") or {}).get("final_verdict")
        g = item.get("groups") or {}
        if fv and (fv.get("added_red") or fv.get("added_yellow")):
            lines.append(f"KẾT LUẬN NHANH: {fv['line_ref']}")
        elif g.get("verdict"):
            lines.append(f"KẾT LUẬN NHANH: {g['verdict']['line_ref']}")
        lines += action_conclusion_lines(item, style="export")
        lines += ["----------------------------------------------------", ""]
        lines += hg_report(item.get("groups"), symbol)
        lines += hi_report(item.get("insights"))
        lines += [f"ℹ️ [{symbol}] Đây là mốc đầu tiên. Cần thêm 1 lần chạy nữa để đối soát.", "", ""]
    return "\n".join(lines)


def export_first_scans(items, cfg, now=None):
    if not items:
        return None
    now = as_local(now)
    cfg.export_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.export_dir / f"FIRST_SCAN_{format_filename_stamp(now)}.txt"
    path.write_text(render_first_scan_export(items, format_display_stamp(now)), encoding="utf-8")
    print(f"📁 Đã xuất báo cáo lần quét đầu ra file: {path}")
    return path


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
    khoảng cách giữa hai lần quét (khoang_cach_giay), nhận định nhiều lần quét
    (nhan_dinh_nhieu_lan_quet - chỉ là câu chữ tổng hợp, không có ví), và nhóm nghi pool/CEX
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
                    "nghi_pool_cex_khong_xep_hang": cut(r.get("suspects", [])),
                    "nhan_dinh_nhieu_lan_quet": (r.get("trend") or {}).get("conclusion", []),
                    "ket_luan_nhom_vi": ((r.get("groups") or {}).get("verdict") or {}).get("line_ref")})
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
            "between the two scans; 'nhan_dinh_nhieu_lan_quet' are the program's multi-scan notes "
            "(balance rises only, not confirmed buys; reference only).\n"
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
        "'khoang_cach_giay' là số giây giữa hai lần quét; "
        "'nhan_dinh_nhieu_lan_quet' là nhận định của chương trình qua nhiều lần quét "
        "(chỉ là số dư tăng, không phải đã mua; chỉ để tham khảo).\n"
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
        lines += action_conclusion_lines(r, style="console")
        lines += ["   " + x for x in gap_lines(r)[1:]]
        sm = r.get("summary")
        if sm:
            lines.append(f"   Ví tăng {sm['up_count']} ({sm['new_count']} mới) | ví giảm {sm['down_count']} "
                         f"({sm['exit_count']} bán sạch/gần sạch) | chênh lệch ví thường {sm['net_pct']:+.4f}% supply")
            if sm["excluded_changed"]:
                lines.append(f"   Ví pool/hạ tầng đã loại: {sm['excluded_net_pct']:+.4f}% supply")
        sp = close_pair_of(r)   # r15
        labels = short_pair_move_labels(sp) if sp else ("Gom", "Xả")
        for title, rows in ((labels[0], r.get("top_accumulating", [])[:top]),
                            (labels[1], r.get("top_distributing", [])[:top])):
            for w in rows:
                ct = " (nghi chuyển ví)" if w["wallet"] in _transfer_tags(r.get("trend")) else ""   # v1.4.6
                lines.append(f"   {title}: {w['wallet'][:6]}...{w['wallet'][-4:]}{ct} "
                             f"{fmt_signed_pct_change(w['pct_supply_diff'])}% supply")
        if r.get("suspect_count"):
            lines.append(f"   ({r['suspect_count']} ví nghi pool/CEX được tách riêng trong file)")
        lines += ["   " + x for x in hg_console(r.get("groups"))]
        for c in (r.get("trend") or {}).get("conclusion", []):
            lines.append(f"   Nhận định: {c}")
        if r.get("unknown_count"):
            lines.append(f"   ({r['unknown_count']} ví không rõ vì dữ liệu chưa đủ)")
    return "\n".join(lines)


def build_telegram_text(results):
    lines = ["BÁO CÁO HOLDER (tham khảo, không phải tín hiệu mua/bán)"]
    for r in results:
        gap = format_gap(r.get("gap_seconds"))
        lines.append(f"\n== {r['symbol']} ({pretty_stamp(r['time_previous'])} -> "
                     f"{pretty_stamp(r['time_current'])}{', cách ' + gap if gap else ''}) ==")
        lines += action_conclusion_lines(r, style="telegram")
        sm = r.get("summary")
        if sm:
            lines.append(f"Ví tăng {sm['up_count']} | ví giảm {sm['down_count']} | "
                         f"chênh lệch ví thường {sm['net_pct']:+.4f}% supply")
        sp = close_pair_of(r)   # r15
        labels = short_pair_move_labels(sp) if sp else ("Gom", "Xả")
        for title, rows in ((labels[0], r["top_accumulating"][:5]), (labels[1], r["top_distributing"][:5])):
            for w in rows:
                note = f" [{'; '.join(w['notes'])}]" if w["notes"] else ""
                new = " (mới)" if w["status"] == "moi" else ""
                ct = _transfer_tags(r.get("trend")).get(w["wallet"])
                if ct:
                    new = " (nghi chuyển ví)"
                lines.append(f"{title}: {w['wallet']}{new} {fmt_signed_pct_change(w['pct_supply_diff'])}% supply{note}")
        if r["unknown_count"]:
            lines.append(f"({r['unknown_count']} ví không rõ vì dữ liệu chưa đủ)")
        if (r.get("groups") or {}).get("verdict"):
            lines.append(f"Kết luận: {r['groups']['verdict']['line_ref']}")
        for c in (r.get("trend") or {}).get("conclusion", []):
            lines.append(f"Nhận định: {c}")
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
                           + HELIUS_CREDITS_PER_GETTOKENSUPPLY
                           + (2 * cfg.funder_helius_max if cfg.groups_enabled else 0)
                           + (program_owner_max_calls(cfg) if getattr(cfg, "insights_enabled", True)
                              and getattr(cfg, "check_program_owners", True) else 0))
    print(f"ℹ️ {len(tokens)} token. Credit Helius tối đa có thể dùng lần này: {worst} "
          f"(MAX_PAGES={cfg.max_pages}, {HELIUS_CREDITS_PER_GETTOKENACCOUNTS} credit/trang).")
    counter = CreditCounter()
    results = []
    first_scans = []
    for symbol, mint in tokens.items():
        r = process_token(session, cfg, symbol, mint, counter, now, first_scans=first_scans)
        if r:
            results.append(r)
    print(f"\n💳 Ước tính credit Helius đã dùng lần này: {counter.credits} "
          f"({counter.get_token_accounts_calls} lần getTokenAccounts x {HELIUS_CREDITS_PER_GETTOKENACCOUNTS}"
          f" + {counter.get_token_supply_calls} lần getTokenSupply x {HELIUS_CREDITS_PER_GETTOKENSUPPLY}"
          f" + {counter.other_rpc_calls} lần RPC chuẩn khác (dò nguồn nạp, kiểm tra tài khoản do chương trình sở hữu: "
          f"{counter.program_owner_calls} lần) x {HELIUS_CREDITS_PER_STANDARD_RPC}).")
    if first_scans:
        export_first_scans(first_scans, cfg, now)
    if not results:
        if first_scans:
            print("\nℹ️ Chỉ có lần quét đầu: đã lưu báo cáo lần quét đầu; phần đối soát cần thêm 1 lần chạy nữa.")
        else:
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
