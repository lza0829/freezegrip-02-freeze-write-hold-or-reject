"""write_hold_buffer —— 冻态写口「保留待解冻」档（keep 档）。

本包是 task-b1 工单两档之一：听法口拨到 ``挂起保留`` 时，冻态窗口里新到的
写袋由 :func:`keep_frozen_write` 收下，在同一个 SQLite 事务里完成三件事：

1. ``inflight_writes`` 落一条 ``挂起保留`` 在途写（写袋号 bag_id 唯一）；
2. ``hold_bags`` 落一条缓冲档（status=``保留待解冻``），这是 writes_held
   增加的可解释凭据——任务表的计数必须能逐条对到本档写袋；
3. ``tasks.writes_held`` 恰好 +1，并写一条 ``写袋保留`` 事记。

解冻手调用 :func:`flush_group`，把本档写袋逐条呈为 ``解冻写出``：
hold_bags 转 ``已解冻写出``、inflight_writes 转 ``解冻写出``、
writes_held 恰好 -1，并逐条写事记。

本包只依赖标准库，所有函数都在调用方传入的 sqlite 连接事务内执行，
不自行 commit —— 这样「写确认未落即杀进程」时整笔（含 held 上涨）
会随事务一起回滚，不会出现半截 held。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

PACKAGE_NAME = "write_hold_buffer"

# 听法钉上的拨档值（与 backend policy.write_fate 词表一致）
DIAL_VALUE = "挂起保留"
DIAL_MODE = "keep"

# 缓冲档状态（hold_bags.status）
STATUS_HELD = "保留待解冻"
STATUS_FLUSHED = "已解冻写出"

# 在途写状态（inflight_writes.status，沿用底座词表）
INFLIGHT_HELD = "挂起保留"
INFLIGHT_FLUSHED = "解冻写出"

FATE_KEEP = "keep"


def now_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _log(con, kind: str, detail: str) -> None:
    con.execute("INSERT INTO events(kind, detail) VALUES (?, ?)", (kind, detail))


def keep_frozen_write(
    con,
    *,
    group_id: str,
    task_id: str,
    bag_id: str,
    nbytes: int,
    reason: str = "冻态写口收下：标保留，待解冻写出",
) -> dict[str, Any]:
    """在已打开的事务连接上收下一笔冻态新写袋。

    返回写袋处置描述。调用方负责提交/回滚。bag_id 重复时由 SQLite 唯一
    约束抛 ``sqlite3.IntegrityError``，整笔回滚，不会重复涨 held。
    """
    ts = now_stamp()
    cur = con.execute(
        """
        INSERT INTO inflight_writes
            (group_id, task_id, bytes, status, at, bag_id, fate, reject_code)
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
        """,
        (group_id, task_id, int(nbytes), INFLIGHT_HELD, ts, bag_id, FATE_KEEP),
    )
    inflight_id = int(cur.lastrowid)
    con.execute(
        """
        INSERT INTO hold_bags
            (bag_id, group_id, task_id, bytes, status, inflight_id, held_at, note)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            bag_id,
            group_id,
            task_id,
            int(nbytes),
            STATUS_HELD,
            inflight_id,
            ts,
            reason,
        ),
    )
    con.execute(
        "UPDATE tasks SET writes_held = writes_held + 1 WHERE id = ?",
        (task_id,),
    )
    held = int(
        con.execute("SELECT writes_held FROM tasks WHERE id = ?", (task_id,))
        .fetchone()[0]
    )
    _log(
        con,
        "写袋保留",
        f"写袋 {bag_id}（{int(nbytes)}B）经冻后写口收下→{STATUS_HELD}；"
        f"任务 {task_id} writes_held +1（现 {held}），缓冲档可逐条解释；"
        f"待解冻由解冻手呈{INFLIGHT_FLUSHED}",
    )
    return {
        "fate": FATE_KEEP,
        "outcome": "kept",
        "bag_id": bag_id,
        "group_id": group_id,
        "task_id": task_id,
        "bytes": int(nbytes),
        "buffer_status": STATUS_HELD,
        "inflight_status": INFLIGHT_HELD,
        "inflight_id": inflight_id,
        "writes_held_now": held,
    }


def flush_group(con, group_id: str) -> list[str]:
    """解冻手调用：把该组所有「保留待解冻」写袋呈为解冻写出。

    逐条转档、转在途状态、writes_held -1、写事记，全部在调用方事务内。
    返回本次呈写出的 bag_id 列表（按收下顺序）。

    另对底座旧数据（inflight 为挂起保留但没有 hold_bags 档）做一次
    兼容扫尾，保证五处对得上。
    """
    ts = now_stamp()
    bags = con.execute(
        "SELECT * FROM hold_bags WHERE group_id = ? AND status = ? ORDER BY held_at, bag_id",
        (group_id, STATUS_HELD),
    ).fetchall()
    flushed: list[str] = []
    for b in bags:
        bag_id = b["bag_id"]
        con.execute(
            "UPDATE hold_bags SET status = ?, flushed_at = ? WHERE bag_id = ?",
            (STATUS_FLUSHED, ts, bag_id),
        )
        if b["inflight_id"] is not None:
            con.execute(
                "UPDATE inflight_writes SET status = ? WHERE id = ?",
                (INFLIGHT_FLUSHED, int(b["inflight_id"])),
            )
        else:
            con.execute(
                "UPDATE inflight_writes SET status = ? WHERE bag_id = ? AND status = ?",
                (INFLIGHT_FLUSHED, bag_id, INFLIGHT_HELD),
            )
        con.execute(
            "UPDATE tasks SET writes_held = MAX(writes_held - 1, 0) WHERE id = ?",
            (b["task_id"],),
        )
        _log(
            con,
            "解冻写出",
            f"写袋 {bag_id}（{b['bytes']}B，任务 {b['task_id']}）随组 {group_id} "
            f"解冻呈{INFLIGHT_FLUSHED}；writes_held -1",
        )
        flushed.append(bag_id)

    # 兼容扫尾：旧底座留下的挂起保留在途写（无缓冲档）。
    legacy = con.execute(
        """
        SELECT w.* FROM inflight_writes w
        WHERE w.group_id = ? AND w.status = ?
          AND (w.bag_id IS NULL
               OR NOT EXISTS (SELECT 1 FROM hold_bags h WHERE h.bag_id = w.bag_id))
        ORDER BY w.id
        """,
        (group_id, INFLIGHT_HELD),
    ).fetchall()
    for w in legacy:
        con.execute(
            "UPDATE inflight_writes SET status = ? WHERE id = ?",
            (INFLIGHT_FLUSHED, w["id"]),
        )
        con.execute(
            "UPDATE tasks SET writes_held = MAX(writes_held - 1, 0) WHERE id = ?",
            (w["task_id"],),
        )
        _log(
            con,
            "解冻写出",
            f"旧档在途写 #{w['id']}（任务 {w['task_id']}，{w['bytes']}B）随组 {group_id} 解冻写出",
        )
        flushed.append(w["bag_id"] or f"inflight#{w['id']}")
    return flushed


def list_bags(con, group_id: str | None = None, status: str | None = None) -> list[dict]:
    sql = "SELECT * FROM hold_bags"
    args: list[Any] = []
    where = []
    if group_id:
        where.append("group_id = ?")
        args.append(group_id)
    if status:
        where.append("status = ?")
        args.append(status)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY held_at, bag_id"
    return [dict(r) for r in con.execute(sql, args).fetchall()]


def held_count_by_task(con) -> dict[str, int]:
    """任务表 writes_held 应对账的缓冲在保计数（含旧底座无袋号挂起写）。"""
    out: dict[str, int] = {}
    for r in con.execute(
        """
        SELECT task_id, COUNT(*) AS c FROM hold_bags WHERE status = ?
        GROUP BY task_id
        """,
        (STATUS_HELD,),
    ).fetchall():
        out[r["task_id"]] = out.get(r["task_id"], 0) + int(r["c"])
    for r in con.execute(
        """
        SELECT task_id, COUNT(*) AS c FROM inflight_writes
        WHERE status = ? AND bag_id IS NULL
        GROUP BY task_id
        """,
        (INFLIGHT_HELD,),
    ).fetchall():
        out[r["task_id"]] = out.get(r["task_id"], 0) + int(r["c"])
    return out


def pending_bag_ids(con, group_id: str) -> Iterable[str]:
    return [
        r["bag_id"]
        for r in con.execute(
            "SELECT bag_id FROM hold_bags WHERE group_id = ? AND status = ? ORDER BY held_at, bag_id",
            (group_id, STATUS_HELD),
        ).fetchall()
    ]
