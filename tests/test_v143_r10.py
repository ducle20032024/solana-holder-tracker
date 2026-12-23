from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_incomplete_warning_names_top_ranking():
    src = (ROOT / "holder_tracker.py").read_text(encoding="utf-8")
    assert 'print("   Sẽ KHÔNG xếp hạng TOP VÍ GOM/XẢ giữa các lần quét.")' in src
    assert 'print("   Sẽ KHÔNG xếp hạng gom/xả.")' not in src
