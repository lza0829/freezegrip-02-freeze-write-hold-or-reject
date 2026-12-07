from __future__ import annotations
import os
from pathlib import Path

PROJECT_NAME = "冻组"
DB_PATH = Path(os.environ.get("FREEZEGRIP_DB", "data/freezegrip.db"))
