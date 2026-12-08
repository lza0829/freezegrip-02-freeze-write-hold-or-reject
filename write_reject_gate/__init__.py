"""write_reject_gate —— 冻态写口「当场拒写」档（reject 档）。

工单 task-b1 两档之一。听法钉 ``policy.write_fate = '挂起拒写'`` 时，
冻态新写袋经唯一入口进入 ``app.services.freeze.inject_write``，由其
**唯一分派**到本包 :func:`reject_frozen_write`：

- 拒写码固定为 :data:`~write_reject_gate.gate.REJECT_CODE`
  （``FROZEN_WRITE_REJECTED``，HTTP 409）；
- ``reject_bags`` / ``inflight_writes(status=已拒绝)`` / ``events(写袋拒写)``
  留痕；
- ``tasks.writes_held`` 不因本笔增加，``hold_bags`` 无记录；
- 解冻手不补写：解冻后该袋不会出现 ``解冻写出``。

与 :mod:`write_hold_buffer` 互斥，不并行、不串账。
"""
from __future__ import annotations

from .gate import (
    DEFAULT_REASON,
    DIAL_MODE,
    DIAL_VALUE,
    FATE_REJECT,
    PACKAGE_NAME,
    REJECT_CODE,
    REJECT_HTTP_STATUS,
    STATUS_REJECTED,
    list_rejected,
    reject_frozen_write,
    rejected_bag_ids,
)

__all__ = [
    "PACKAGE_NAME",
    "DIAL_VALUE",
    "DIAL_MODE",
    "REJECT_CODE",
    "REJECT_HTTP_STATUS",
    "STATUS_REJECTED",
    "FATE_REJECT",
    "DEFAULT_REASON",
    "reject_frozen_write",
    "list_rejected",
    "rejected_bag_ids",
]
