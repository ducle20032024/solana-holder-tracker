import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import holder_groups as hg  # noqa: E402
import holder_tracker as ht  # noqa: E402

_REAL_INIT = ht.Config.__init__


@pytest.fixture(autouse=True)
def _offline_and_tmp_paths(tmp_path, monkeypatch):
    """Mọi test: không gọi GMGN thật, không dò nguồn nạp bằng Helius, và Config() mặc định trỏ vào thư mục tạm
    (không bao giờ ghi vào holder_data/ hay wallet_exports/ thật). Test nào cần thì tự bật lại."""
    sandbox = tmp_path / "_cfg_default"

    def init(self):
        _REAL_INIT(self)
        self.data_dir = sandbox / "holder_data"
        self.export_dir = sandbox / "wallet_exports"
        self.lock_file = sandbox / "holder_tracker.lock"
        self.labels_dir = sandbox / "labels"
        self.exclude_file = sandbox / "exclude_wallets.txt"
        self.tokens_file = sandbox / "tokens.json"
        self.gmgn_enabled = False
        self.funder_helius_max = 0
        # v1.4.1: bộ dữ liệu giả cũ không mô phỏng đủ 100% tổng cung -> tắt kiểm tra thiếu cung theo mặc định;
        # test v1.4.1 tự bật lại (coverage_min = 0.995).
        self.coverage_min = 0.0

    monkeypatch.setattr(ht.Config, "__init__", init)
    monkeypatch.setattr(hg, "default_gmgn_fetch", lambda url, timeout=20: (-1, None))
    yield
