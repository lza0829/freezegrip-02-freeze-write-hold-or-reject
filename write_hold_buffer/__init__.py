"""write_hold_buffer —— 冻态写口·保留档（keep）。

工单 task-b1 两档之一。听法钉 ``policy.write_fate = '挂起保留'`` 时，
冻后写口（``POST /api/组/{group_id}/在途写``）把新写袋接入本包：

- :func:`keep_frozen_write` 收下并标「保留待解冻」，``writes_held`` 可解释 +1；
- :func:`flush_group` 在解冻手把保留档逐条呈为「解冻写出」。

接线点：``backend/app/services/freeze.py`` 的 ``inject_write`` / ``thaw_group``
按听法口唯一分派到本包，与 :mod:`write_reject_gate` 互斥，不并行。
"""
from __future__ import annotations

from .buffer import (
    DIAL_MODE,
    DIAL_VALUE,
    FATE_KEEP,
    INFLIGHT_FLUSHED,
    INFLIGHT_HELD,
    PACKAGE_NAME,
    STATUS_FLUSHED,
    STATUS_HELD,
    flush_group,
    held_count_by_task,
    keep_frozen_write,
    list_bags,
    pending_bag_ids,
)

__all__ = [
    "PACKAGE_NAME",
    "DIAL_VALUE",
    "DIAL_MODE",
    "STATUS_HELD",
    "STATUS_FLUSHED",
    "INFLIGHT_HELD",
    "INFLIGHT_FLUSHED",
    "FATE_KEEP",
    "keep_frozen_write",
    "flush_group",
    "list_bags",
    "held_count_by_task",
    "pending_bag_ids",
]
