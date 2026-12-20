"""Tests run against a temp data dir so they never touch your real data/profile.json."""

import os
import shutil
import tempfile
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
_TMP = Path(tempfile.mkdtemp(prefix="careerpr-test-"))
shutil.copy(_ROOT / "data" / "profile.example.json", _TMP / "profile.example.json")
os.environ["DATA_DIR"] = str(_TMP)  # must be set before app.main is imported
