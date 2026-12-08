"""冻组 Freezegrip 后端包。

task-b1 起，冻态写口的两档实现位于仓库根的两个顶层包：
``write_hold_buffer``（保留待解冻）与 ``write_reject_gate``（当场拒写）。
容器内它们被 COPY 到 WORKDIR(/app) 下，本地直跑时位于 /workspace 下；
这里把所有可能的根目录加入 ``sys.path``，保证
``from write_hold_buffer import ...`` 在任何启动方式下都能解析，
从而把两个目录真正接进冻态写路径（而非空目录/死代码）。
"""
from __future__ import annotations

import sys
from pathlib import Path

_PKG_MARKERS = ("write_hold_buffer", "write_reject_gate")

for _base in Path(__file__).resolve().parents:
    if all((_base / m / "__init__.py").is_file() for m in _PKG_MARKERS):
        if str(_base) not in sys.path:
            sys.path.insert(0, str(_base))
        break
