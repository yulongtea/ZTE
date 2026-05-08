from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "algorithm" / "python"))

from app.agent import AgentStore, PrivacyGuard
from app.mask import MaskModule


def test_privacy_guard_uses_stable_aliases(tmp_path):
    store = AgentStore(db_path=tmp_path / "agent.db")
    guard = PrivacyGuard(mask_module=MaskModule(enable_onnx=False), store=store)

    first = guard.mask_for_cloud("我叫李敏，账号是 limin01，密码是 abc12345", user_id=1)
    second = guard.mask_for_cloud("我叫李敏，账号是 limin01", user_id=1)

    assert "PERSON_1" in first.masked_text
    assert "ACCOUNT_1" in first.masked_text
    assert "ACCOUNT_2" in first.masked_text
    assert "PERSON_1" in second.masked_text
    assert "ACCOUNT_1" in second.masked_text
    assert "李敏" not in first.masked_text
    assert "abc12345" not in first.masked_text
