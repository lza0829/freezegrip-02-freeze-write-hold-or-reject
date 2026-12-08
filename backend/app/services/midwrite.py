"""测试夹具钩子：写事务 DML 完成、提交前的确定性卡点。

仅在环境变量 ``FREEZEGRIP_MIDWRITE_HOOK=1`` 时生效，供
``fixtures/die_api_mid_write.py`` 在「写确认未落」窗口用 SIGKILL 杀 API，
验证未提交事务（含 hold_bags 与 writes_held 上涨）整体回滚。

生产路径不设置该环境变量时，:func:`midwrite_hook` 立即返回，零开销、零行为变化。

卡点契约：
- 已在调用方事务内执行完该写袋的全部 DML（尚未 commit）；
- 写 ``FREEZEGRIP_MIDWRITE_MARKER``（默认 ``midwrite.ready``），内容为
  ``{pid, bag_id, stage}``，夹具轮询到 marker 即知已到杀点；
- 然后等待 ``FREEZEGRIP_MIDWRITE_GO`` 指向的放行文件出现（或 30s 超时），
  正常演练中夹具直接 SIGKILL，不会放行。
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

STAGE = "mutations_done_uncommitted"
_WAIT_SECONDS = 30.0
_POLL_SECONDS = 0.05


def midwrite_hook(con, bag_id: str) -> None:  # noqa: ARG001 - con 仅标识事务上下文
    if os.environ.get("FREEZEGRIP_MIDWRITE_HOOK") != "1":
        return
    # 可指定只对某一个写袋生效（夹具的致命袋）；其他写袋（如前置已提交袋）
    # 直接放行，避免 marker 被非目标写袋污染。未指定时对所有写袋生效。
    target = os.environ.get("FREEZEGRIP_MIDWRITE_BAG")
    if target and target != bag_id:
        return
    marker = Path(os.environ.get("FREEZEGRIP_MIDWRITE_MARKER", "midwrite.ready"))
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(
            json.dumps(
                {"pid": os.getpid(), "bag_id": bag_id, "stage": STAGE},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
    except OSError:
        # 夹具环境异常不应影响正常提交路径之外的判断；直接进入等待。
        pass

    go = os.environ.get("FREEZEGRIP_MIDWRITE_GO")
    go_path = Path(go) if go else None
    deadline = time.monotonic() + _WAIT_SECONDS
    while time.monotonic() < deadline:
        if go_path is not None and go_path.exists():
            return
        time.sleep(_POLL_SECONDS)
    # 超时仍未被杀：放行提交，避免把 API 永久挂住。
