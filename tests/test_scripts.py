import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_smoke_live_exits_nonzero_without_keys(tmp_path):
    env = {k: v for k, v in os.environ.items() if k in ("SYSTEMROOT", "PATH", "TEMP", "TMP")}
    env.update({"NEBIUS_API_KEY": "", "COMPOSIO_API_KEY": "", "TAVILY_API_KEY": "", "CHIEF_FAKE_SERVICES": "0"})
    env.update({"DB_PATH": str(tmp_path / "smoke.db"), "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8"})
    proc = subprocess.run([sys.executable, "scripts/smoke_live.py"], cwd=ROOT, env=env, capture_output=True,
                          text=True, encoding="utf-8", timeout=120)
    assert proc.returncode != 0
    assert "FAIL" in proc.stdout
