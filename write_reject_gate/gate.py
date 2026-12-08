"""write_reject_gate —— 冻态写口「当场拒写」档（reject 档）。

task-b1 工单两档之一：听法口拨到 ``挂起拒写`` 时，冻态窗口里新到的写袋
由 :func:`reject_frozen_write` 在冻后写口当场拒掉：

1. 给出稳定拒写码 :data:`REJECT_CODE`（HTTP 409，响应体与
   ``reject_bags.reject_code`` / ``inflight_writes.reject_code`` 同值）；
2. ``reject_bags`` 落一条拒档凭据，``inflight_writes`` 落一条
   ``已拒绝`` 在途写（带拒码），事记卷写 ``写袋拒写``；
3. **绝不**改动 ``tasks.writes_held``，也**绝不**写 ``hold_bags``。

解冻手不会触碰拒档：解冻后不存在该写袋的「解冻写出」，即
「当场拒写、解冻后不得补写」。

本包只依赖标准库，函数在调用方事务内执行，不自行 commit。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

PACKAGE_NAME = "write_reject_gate"

# 听法钉上的拨档值
DIAL_VALUE = "挂起拒写"
DIAL_MODE = "reject"

# 稳定拒写码（实现自定义，脚本与 API 契约共用）
REJECT_CODE = "FROZEN_WRITE_REJECTED"
REJECT_HTTP_STATUS = 409

STATUS_REJECTED = "已拒绝"
FATE_REJECT = "reject"

DEFAULT_REASON = "听法口拨在当场拒写：冻态新写不入保留档，解冻不补写"


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _log(con, kind: str, detail: str) -> None:
    con.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))


def reject_frozen_write(
    con,
    *,
    group_id: str,
    task_id: str,
    bag_id: str,
    nbytes: int,
    reason: str = DEFAULT_REASON,
) -> dict[str, Any]:
    """在已打开的事务连接上当场拒掉一笔冻态新写袋。

    不增加 writes_held、不写 hold_bags；只留拒档与已拒绝在途写。
    """
    ts = now_stamp()
    cur = con.execute(
        """
        INSERT INTO inflight_writes
            (group_id, task_id, bytes, status, at, bag_id, fate, reject_code)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            group_id,
            task_id,
            int(nbytes),
            STATUS_REJECTED,
            ts,
            bag_id,
            FATE_REJECT,
            REJECT_CODE,
        ),
    )
    inflight_id = int(cur.lastrowid)
    con.execute(
        """
        INSERT INTO reject_bags
            (bag_id, group_id, task_id, bytes, reject_code, reason,
             inflight_id, rejected_at, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            bag_id,
            group_id,
            task_id,
            int(nbytes),
            REJECT_CODE,
            reason,
            inflight_id,
            ts,
            "冻态写口当场拒写；writes_held 不增；解冻不补写",
        ),
    )
    held = int(
        con.execute("SELECT writes_held FROM tasks WHERE id = ?", (task_id,))
        .fetchone()[0]
    )
    _log(
        con,
        "写袋拒写",
        f"写袋 {bag_id}（{int(nbytes)}B）经冻后写口当场拒写，拒码 {REJECT_CODE}；"
        f"不入 write_hold_buffer、tasks.{task_id}.writes_held 不增（现 {held}）；"
        f"解冻后不补写出",
    )
    return {
        "fate": FATE_REJECT,
        "outcome": "rejected",
        "rejected": True,
        "code": REJECT_CODE,
        "reject_code": REJECT_CODE,
        "http_status": REJECT_HTTP_STATUS,
        "message": f"冻态写口拒写：写袋 {bag_id} 命中 write_reject_gate（{REJECT_CODE}）",
        "bag_id": bag_id,
        "group_id": group_id,
        "task_id": task_id,
        "bytes": int(nbytes),
        "gate_status": STATUS_REJECTED,
        "inflight_status": STATUS_REJECTED,
        "inflight_id": inflight_id,
        "writes_held_now": held,
    }


def list_rejected(con, group_id: str | None = None) -> list[dict]:
    sql = "SELECT * FROM reject_bags"
    args: list[Any] = []
    if group_id:
        sql += " WHERE group_id = ?"
        args.append(group_id)
    sql += " ORDER BY rejected_at, bag_id"
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def rejected_bag_ids(con, group_id: str) -> list[str]:
    return [
        r["bag_id"]
        for r in con.execute(
            "SELECT bag_id FROM reject_bags WHERE group_id = ? ORDER BY rejected_at, bag_id",
            (group_id,),
        ).fetchall()
    ]
