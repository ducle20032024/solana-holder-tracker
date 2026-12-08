#!/usr/bin/env python3
"""Render docs/sample-output.png (and docs/sample-output.gif) from the program's REAL report formatter.

The input is a small SYNTHETIC fixture ("example data"): made-up wallet addresses and balances,
the placeholder mint from tokens.example.json. No network, no API key, no personal data.

    pip install pillow
    python tools/make_demo.py
"""
import sys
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
    """Synthetic address on the ed25519 curve (looks like a normal wallet, belongs to nobody)."""
    salt = 0
    while True:
        addr = ht.b58encode(bytes([i, 0xD3, salt]) + b"\x5a" * 29)
        if ht.is_on_curve(addr):
            return addr
        salt += 1


def tok(n):
    return int(n * 10 ** DEC)


def snap(holders, complete=True):
    return {"holders": {k: str(tok(v)) for k, v in holders.items()}, "complete": complete,
            "supply_raw": str(SUPPLY), "decimals": DEC, "excluded_owners": []}


def build_results():
    w = {n: fake_wallet(n) for n in range(1, 10)}
    prev = snap({w[1]: 8_000_000, w[2]: 12_000_000, w[3]: 30_000_000, w[4]: 25_000_000,
                 w[5]: 3_000_000, w[6]: 1_000_000, RAYDIUM_AUTHORITY: 60_000_000})
    cur = snap({w[1]: 19_500_000, w[2]: 14_200_000, w[3]: 18_000_000, w[4]: 21_000_000,
                w[5]: 3_000_000, w[7]: 9_000_000, w[8]: 2_500_000, RAYDIUM_AUTHORITY: 52_000_000})
    cfg = ht.Config()
    cfg.top_n = 2
    res = ht.compare_snapshots(cur, prev, set(), {}, cfg)
    res.update({"symbol": "DEMO", "mint": MINT,
                "time_previous": "2026-01-01_09-00-00+0700", "time_current": "2026-01-01_15-00-00+0700"})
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


def main():
    lines = report_lines()
    out = ROOT / "docs"
    out.mkdir(exist_ok=True)
    img = draw(lines)
    img.save(out / "sample-output.png", optimize=True)
    print("wrote", out / "sample-output.png", img.size)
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
