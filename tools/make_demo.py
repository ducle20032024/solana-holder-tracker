#!/usr/bin/env python3
"""Render docs/sample-output.png, docs/sample-output.gif and docs/sample-output.en.png from the program's REAL report formatter.

The report formatter only produces Vietnamese text. docs/sample-output.en.png is the same real
render with an English reading guide (glossary) added BELOW the terminal area. The glossary is
hand-written documentation: it is not program output and not output of any AI model.

The input is a small SYNTHETIC fixture ("example data"): made-up wallet addresses, balances and
DexScreener-style prices (four made-up scans, 6 hours apart, so the report also shows the price line and
the multi-scan trend block), the placeholder mint from tokens.example.json. No network, no API key,
no personal data. The version printed in the sample is ht.VERSION.

    pip install pillow
    python tools/make_demo.py
"""
import hashlib
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import holder_tracker as ht  # noqa: E402

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    sys.exit("Cần Pillow / needs Pillow:  pip install pillow")

MINT = "Fake9okPPqisPjoXnUKsb8uRLDwrXDxfEXMnRXr9SegB"   # placeholder from tokens.example.json
RAYDIUM_AUTHORITY = "5Q544fKrFoe6tsEbD7S8EmxGTJYAKtTVhAW5Q5pge4j1"  # public program-derived address
SUPPLY = 1_000_000_000 * 10 ** 6
DEC = 6


def fake_wallet(i):
    """Synthetic wallet address: starts with "Fake", valid base58, 44 characters, on the ed25519 curve.

    The 40 characters after the prefix come from a SHA-256 of a fixed seed, so the output is
    deterministic. It looks like a normal wallet to the report formatter but belongs to nobody."""
    salt = 0
    while True:
        digest = hashlib.sha256(f"solana-holder-tracker-example:{i}:{salt}".encode()).digest()
        n = int.from_bytes(digest + digest, "big") % (58 ** 40)
        tail = ""
        for _ in range(40):
            n, r = divmod(n, 58)
            tail = ht.B58_ALPHABET[r] + tail
        addr = "Fake" + tail
        if ht.is_valid_address(addr) and ht.is_on_curve(addr):
            return addr
        salt += 1


def tok(n):
    return int(n * 10 ** DEC)


TZ = timezone(timedelta(hours=7))
# Four synthetic scans, 6 hours apart (>= CHAIN_MIN_GAP_HOURS), made-up DexScreener prices in USD.
SCAN_TIMES = [datetime(2025, 12, 31, 21, 0, 0, tzinfo=TZ), datetime(2026, 1, 1, 3, 0, 0, tzinfo=TZ),
              datetime(2026, 1, 1, 9, 0, 0, tzinfo=TZ), datetime(2026, 1, 1, 15, 0, 0, tzinfo=TZ)]
SCAN_PRICES = [0.00100, 0.00101, 0.00103, 0.00104]


def stamp_name(t):
    return t.strftime("%Y-%m-%d_%H-%M-%S%z")


def snap(holders, when=None, price=None, complete=True):
    s = {"holders": {k: str(tok(v)) for k, v in holders.items()}, "complete": complete,
         "supply_raw": str(SUPPLY), "decimals": DEC, "excluded_owners": []}
    if when is not None:
        s["timestamp_utc"] = when.astimezone(timezone.utc).isoformat()
    if price is not None:
        s["price_usd"] = price
    return s


def build_chain(w):
    """Four synthetic snapshots, oldest -> newest. Wallet 1 grows scan after scan, wallet 3 shrinks."""
    sets = [
        {w[1]: 3_000_000, w[2]: 11_000_000, w[3]: 34_000_000, w[4]: 26_000_000, w[5]: 3_000_000,
         w[6]: 1_000_000, RAYDIUM_AUTHORITY: 64_000_000},
        {w[1]: 5_500_000, w[2]: 11_500_000, w[3]: 32_000_000, w[4]: 25_500_000, w[5]: 3_000_000,
         w[6]: 1_000_000, RAYDIUM_AUTHORITY: 62_000_000},
        {w[1]: 8_000_000, w[2]: 12_000_000, w[3]: 30_000_000, w[4]: 25_000_000, w[5]: 3_000_000,
         w[6]: 1_000_000, RAYDIUM_AUTHORITY: 60_000_000},
        {w[1]: 19_500_000, w[2]: 14_200_000, w[3]: 18_000_000, w[4]: 21_000_000, w[5]: 3_000_000,
         w[7]: 9_000_000, w[8]: 2_500_000, RAYDIUM_AUTHORITY: 52_000_000},
    ]
    return [snap(h, t, p) for h, t, p in zip(sets, SCAN_TIMES, SCAN_PRICES)]


def build_results():
    w = {n: fake_wallet(n) for n in range(1, 10)}
    chain = build_chain(w)
    prev, cur = chain[-2], chain[-1]
    cfg = ht.Config()
    cfg.top_n = 2
    res = ht.compare_snapshots(cur, prev, set(), {}, cfg)
    names = [stamp_name(t) for t in SCAN_TIMES]
    res.update({"symbol": "DEMO", "mint": MINT,
                "time_previous": names[-2], "time_current": names[-1],
                "price_current": cur["price_usd"], "price_previous": prev["price_usd"]})
    res["trend"] = ht.analyze_trend(list(zip(names, chain)), set(), cfg)
    return [res]


def report_lines():
    text = ht.render_export(build_results(), "2026-01-01 15:00:00 (example)")
    # Terminal-style image only: the DejaVu mono font has no colour emoji, swap them for plain glyphs.
    text = text.replace("🟢", "●").replace("🔥", "*")
    return text.rstrip().splitlines()


def colour_for(line):
    s = line.strip()
    if s.startswith("TOKEN") or "● TOKEN" in s:
        return (126, 231, 135)
    if "GOM MẠNH" in s or "Gom thêm" in s:
        return (126, 231, 135)
    if "XẢ MẠNH" in s or "Xả bớt" in s:
        return (255, 123, 114)
    if "TÍN HIỆU" in s or "nghi pool" in s or "VÍ MỚI" in s:
        return (255, 211, 105)
    if "solscan" in s:
        return (121, 192, 255)
    if s.startswith("="):
        return (139, 148, 158)
    return (201, 209, 217)


FONT_PATHS = ["/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
              "C:/Windows/Fonts/consola.ttf", "/System/Library/Fonts/Menlo.ttc"]
BG, BAR = (13, 17, 23), (33, 38, 45)
CAPTION = "EXAMPLE DATA - synthetic wallets & balances, placeholder mint. Output of render_export(). Not real holders, not financial advice."


def font(size):
    for p in FONT_PATHS:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def draw(lines, size=15, pad=18, ref=None):
    f = font(size)
    lh = size + 6
    cap_f = font(size - 2)
    w = max(int(f.getlength(l)) for l in (ref or lines) + [""]) + pad * 2
    w = max(w, int(cap_f.getlength(CAPTION)) + pad * 2)
    bar_h, cap_h = 34, 40
    h = bar_h + pad + lh * len(lines) + pad + cap_h
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, bar_h], fill=BAR)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        d.ellipse([14 + i * 22, 11, 26 + i * 22, 23], fill=c)
    d.text((w // 2 - 120, 9), "$ python holder_tracker.py --once", font=cap_f, fill=(139, 148, 158))
    y = bar_h + pad
    for l in lines:
        d.text((pad, y), l, font=f, fill=colour_for(l))
        y += lh
    d.rectangle([0, h - cap_h, w, h], fill=(60, 30, 30))
    d.text((pad, h - cap_h + 11), CAPTION, font=cap_f, fill=(255, 220, 160))
    return im


GLOSSARY = [
    ("DANH SÁCH VÍ GOM/XẢ", "List of accumulating / distributing wallets"),
    ("CHỈ ĐỂ THAM KHẢO", "For reference only - not a buy/sell signal"),
    ("Đối soát giữa ... và ...", "Compared between the two scans (previous and current)"),
    ("Dữ liệu lần trước: ĐỦ | lần này: ĐỦ", "Data: previous = complete | current = complete"),
    ("TỔNG KẾT", "SUMMARY - every wallet that changed, not only the top"),
    ("Ví tăng / ví giảm", "Wallets up / wallets down (incl. new / sold-out)"),
    ("TOP VÍ GOM MẠNH (ACCUMULATING)", "Top wallets that accumulated most"),
    ("TOP VÍ XẢ MẠNH (DISTRIBUTING)", "Top wallets that distributed most"),
    ("Gom thêm / Xả bớt", "Added / Reduced"),
    ("Trước -> Nay", "Before -> Now (% of total supply in brackets)"),
    ("VÍ MỚI", "NEW WALLET - first seen in complete data"),
    ("Soi ví", "Inspect wallet (Solscan link)"),
    ("NGHI POOL/CEX/PDA", "Suspected pool / exchange / program-derived address - listed separately, never ranked"),
    ("Giảm", "Decrease"),
    ("Giá DexScreener", "DexScreener price (USD): previous scan | this scan"),
    ("XU HƯỚNG NHIỀU LẦN QUÉT", "MULTI-SCAN TREND - complete snapshots at least 2 h apart"),
    ("Theo nhóm hạng", "By rank band: the same wallets' balances in earlier scans"),
    ("Ví tăng số dư dần", "Wallets whose balance rose gradually over several scans"),
    ("NHẬN ĐỊNH", "CONCLUSIONS - cautious, reference only, not a buy signal"),
]
EN_TITLE = "English reading guide (added outside the program's output)"
EN_NOTE = ("The terminal text above is the program's real report, which is Vietnamese. This glossary is hand-written "
           "documentation. It is not program output and not output of Grok or any other AI. Synthetic data only.")


def wrap(text, f, width):
    words, line, out = text.split(), "", []
    for w_ in words:
        t = (line + " " + w_).strip()
        if f.getlength(t) <= width or not line:
            line = t
        else:
            out.append(line)
            line = w_
    return out + ([line] if line else [])


def draw_en_companion(term_img, pad=22):
    """Terminal render (real Vietnamese output) + English glossary panel below it."""
    w = term_img.width
    f_title = font(19)
    f_row = font(15)
    f_note = font(14)
    col_w = (w - pad * 3) // 2
    rows = []
    for vi, en in GLOSSARY:
        rows.append((wrap(vi, f_row, col_w * 0.45), wrap(en, f_row, col_w * 0.55 - 10)))
    lh = 21
    note_lines = wrap(EN_NOTE, f_note, w - pad * 2)
    PANEL = (16, 22, 34)
    # split rows into two columns (balanced by height)
    heights = [max(len(a), len(b)) * lh + 7 for a, b in rows]
    half, acc, cut = sum(heights) / 2, 0, 0
    for i, h_ in enumerate(heights):
        acc += h_
        cut = i + 1
        if acc >= half:
            break
    cols = [rows[:cut], rows[cut:]]
    col_h = max(sum(heights[:cut]), sum(heights[cut:]))
    panel_h = pad + 36 + col_h + 12 + len(note_lines) * 20 + pad + 16
    im = Image.new("RGB", (w, term_img.height + panel_h), PANEL)
    im.paste(term_img, (0, 0))
    d = ImageDraw.Draw(im)
    y0 = term_img.height
    d.rectangle([0, y0, w, y0 + 4], fill=(56, 139, 253))
    d.text((pad, y0 + pad), EN_TITLE, font=f_title, fill=(121, 192, 255))
    for ci, col in enumerate(cols):
        x = pad + ci * (col_w + pad)
        y = y0 + pad + 36
        for (left, right), h_ in zip(col, heights[:cut] if ci == 0 else heights[cut:]):
            for k, t in enumerate(left):
                d.text((x, y + k * lh), t, font=f_row, fill=(255, 211, 105))
            for k, t in enumerate(right):
                d.text((x + col_w * 0.45 + 10, y + k * lh), t, font=f_row, fill=(230, 237, 243))
            y += h_
    ny = y0 + pad + 36 + col_h + 12
    d.rectangle([pad - 8, ny - 6, w - pad + 8, ny + len(note_lines) * 20 + 8], outline=(56, 139, 253), width=1)
    for k, t in enumerate(note_lines):
        d.text((pad, ny + k * 20), t, font=f_note, fill=(160, 190, 230))
    return im


def main():
    lines = report_lines()
    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    img = draw(lines)
    img.save(out / "sample-output.png", optimize=True)
    print("wrote", out / "sample-output.png", img.size)
    en = draw_en_companion(img)
    en.save(out / "sample-output.en.png", optimize=True)
    print("wrote", out / "sample-output.en.png", en.size)
    # GIF: report "types" itself line by line (fixed canvas size)
    full = draw(lines)
    frames = []
    step = 3
    for n in list(range(step, len(lines), step)) + [len(lines)]:
        fr = draw(lines[:n] + [""] * (len(lines) - n), ref=lines).convert("P", palette=Image.ADAPTIVE)
        frames.append(fr)
    assert frames[0].size == full.size
    durations = [120] * (len(frames) - 1) + [3500]
    frames[0].save(out / "sample-output.gif", save_all=True, append_images=frames[1:],
                   duration=durations, loop=0, optimize=True)
    print("wrote", out / "sample-output.gif", len(frames), "frames")


if __name__ == "__main__":
    main()
