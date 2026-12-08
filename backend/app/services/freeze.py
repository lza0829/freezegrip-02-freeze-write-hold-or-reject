from __future__ import annotations
import uuid
from datetime import datetime, timezone

from app.db import db, one, rows, log
from app.services.midwrite import midwrite_hook
from write_hold_buffer import (
    DIAL_VALUE as KEEP_DIAL,
    keep_frozen_write,
    flush_group,
    list_bags as list_hold_bags,
    held_count_by_task,
)
from write_reject_gate import (
    DIAL_VALUE as REJECT_DIAL,
    REJECT_CODE,
    reject_frozen_write,
    list_rejected as list_reject_bags,
)


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def dial_descriptor(pol: dict | None) -> dict:
    """听法口（冻后写口拨档）的唯一权威读法。

    两档互斥：只有 ``挂起拒写`` 走 write_reject_gate；其余（含种子默认
    ``挂起保留``）走 write_hold_buffer。不存在两档并行的路径。
    """
    write_fate = (pol or {}).get("write_fate") or KEEP_DIAL
    if write_fate == REJECT_DIAL:
        return {
            "dial": REJECT_DIAL,
            "mode": "reject",
            "handler": "write_reject_gate",
            "reject_code": REJECT_CODE,
            "http_status": 409,
        }
    return {
        "dial": KEEP_DIAL,
        "mode": "keep",
        "handler": "write_hold_buffer",
        "reject_code": None,
        "http_status": 200,
    }


def get_dial() -> dict:
    with db() as con:
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        return dial_descriptor(pol)


def set_dial(mode: str | None = None, write_fate: str | None = None) -> dict:
    """拨冻后写口到对面/同侧，落 policy.write_fate 并写事记。"""
    if write_fate in (KEEP_DIAL, REJECT_DIAL):
        target = write_fate
    elif mode == "reject":
        target = REJECT_DIAL
    else:
        target = KEEP_DIAL
    with db() as con:
        con.execute("UPDATE policy SET write_fate=? WHERE id=1", (target,))
        log(
            con,
            "听法",
            f"冻后写口拨档 → {target}（"
            f"{'write_reject_gate 当场拒写' if target == REJECT_DIAL else 'write_hold_buffer 保留待解冻'}）",
        )
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        desc = dial_descriptor(pol)
        desc["policy"] = pol
        return desc


def list_groups():
    with db() as con:
        gs = rows(con, "SELECT * FROM groups ORDER BY id")
        for g in gs:
            fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (g["id"],))
            g["frozen"] = bool(fs and fs["frozen"])
            g["freeze_since"] = fs["since"] if fs else None
            g["task_count"] = one(
                con, "SELECT COUNT(*) AS c FROM tasks WHERE group_id=?", (g["id"],)
            )["c"]
        return gs


def list_tasks(group_id: str | None = None):
    with db() as con:
        if group_id:
            return rows(con, "SELECT * FROM tasks WHERE group_id=? ORDER BY id", (group_id,))
        return rows(con, "SELECT * FROM tasks ORDER BY group_id, id")


def get_policy():
    with db() as con:
        return one(con, "SELECT * FROM policy WHERE id=1")


def save_policy(body: dict):
    with db() as con:
        con.execute(
            "UPDATE policy SET signal_fate=?, write_fate=?, half_freeze_rollback=?, cross_group_block=? WHERE id=1",
            (
                body.get("signal_fate") or "积压待解冻",
                body.get("write_fate") or KEEP_DIAL,
                1 if body.get("half_freeze_rollback", True) else 0,
                1 if body.get("cross_group_block", True) else 0,
            ),
        )
        log(con, "听法", "更新信号/在途写命运")
        return one(con, "SELECT * FROM policy WHERE id=1")


def list_hold_bag_rows(group_id: str | None = None):
    with db() as con:
        return list_hold_bags(con, group_id=group_id)


def list_reject_bag_rows(group_id: str | None = None):
    with db() as con:
        return list_reject_bags(con, group_id=group_id)


def freeze_group(group_id: str, reason: str = ""):
    with db() as con:
        g = one(con, "SELECT * FROM groups WHERE id=?", (group_id,))
        if not g:
            raise ValueError("进程组不存在")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        if fs and fs["frozen"]:
            raise ValueError("该组已冻结")
        now = _now()
        con.execute(
            "UPDATE freeze_state SET frozen=1, since=?, reason=? WHERE group_id=?",
            (now, reason or "人工挂起", group_id),
        )
        con.execute("UPDATE tasks SET state=? WHERE group_id=?", ("冻结", group_id))
        log(con, "挂起", f"{group_id} 已冻结")
        return one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))


def thaw_group(group_id: str):
    with db() as con:
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        if not fs or not fs["frozen"]:
            raise ValueError("该组未冻结")
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        con.execute(
            "UPDATE freeze_state SET frozen=0, since=NULL, reason='' WHERE group_id=?",
            (group_id,),
        )
        con.execute(
            "UPDATE tasks SET state=? WHERE group_id=? AND state=?",
            ("运行", group_id, "冻结"),
        )
        pending = rows(
            con,
            "SELECT * FROM pending_signals WHERE group_id=? AND status=?",
            (group_id, "积压"),
        )
        if pol and pol["signal_fate"] == "挂起丢弃":
            for p in pending:
                con.execute(
                    "UPDATE pending_signals SET status=? WHERE id=?",
                    ("已丢弃", p["id"]),
                )
        else:
            for p in pending:
                con.execute(
                    "UPDATE pending_signals SET status=? WHERE id=?",
                    ("已投递", p["id"]),
                )

        # 解冻手 · 写袋缝：保留档逐条呈「解冻写出」（含 held -1 与事记）。
        flushed_bags = flush_group(con, group_id)
        # 拒写档不动：当场拒写的袋子解冻后不得补写，只在事记里对账。
        rejected = list_reject_bags(con, group_id)
        log(
            con,
            "解冻",
            f"{group_id} 已解冻：保留档呈解冻写出 {len(flushed_bags)} 笔"
            f"（{', '.join(flushed_bags) if flushed_bags else '无'}）；"
            f"拒写档 {len(rejected)} 笔（{', '.join(r['bag_id'] for r in rejected) if rejected else '无'}）"
            f"当场拒写、解冻不补写",
        )
        return one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))


def inject_signal(group_id: str, task_id: str, sig: str):
    with db() as con:
        t = one(con, "SELECT * FROM tasks WHERE id=? AND group_id=?", (task_id, group_id))
        if not t:
            raise ValueError("任务不在该组")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        if fs and fs["frozen"]:
            status = "已丢弃" if pol and pol["signal_fate"] == "挂起丢弃" else "积压"
        else:
            status = "已投递"
        con.execute(
            "INSERT INTO pending_signals(group_id, task_id, sig, status) VALUES (?,?,?,?)",
            (group_id, task_id, sig, status),
        )
        log(con, "信号", f"{task_id} {sig} -> {status}")
        return rows(
            con,
            "SELECT * FROM pending_signals WHERE group_id=? ORDER BY id DESC LIMIT 20",
            (group_id,),
        )


def inject_write(group_id: str, task_id: str, nbytes: int, bag_id: str | None = None):
    """冻后写口唯一入口。

    按听法口 ``policy.write_fate`` 严格二选一分派：
    - 已冻 + 挂起拒写 → write_reject_gate 当场拒（409 语义由路由落状态码）；
    - 已冻 + 挂起保留 → write_hold_buffer 收下保留，held 可解释 +1；
    - 未冻 → 直写「已写出」，两档都不涉及。
    任何分支都在本函数的同一个 db 事务内提交；测试卡点钩子在 DML 后、
    提交前运行，供 die_api_mid_write 杀进程验证回滚。
    """
    bag_id = (bag_id or "").strip() or f"bag-{uuid.uuid4().hex[:12]}"
    nbytes = int(nbytes)
    with db() as con:
        t = one(con, "SELECT * FROM tasks WHERE id=? AND group_id=?", (task_id, group_id))
        if not t:
            raise ValueError("任务不在该组")
        g = one(con, "SELECT * FROM groups WHERE id=?", (group_id,))
        if not g:
            raise ValueError("进程组不存在")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        frozen = bool(fs and fs["frozen"])
        dial = dial_descriptor(pol)

        if frozen and dial["mode"] == "reject":
            outcome = reject_frozen_write(
                con,
                group_id=group_id,
                task_id=task_id,
                bag_id=bag_id,
                nbytes=nbytes,
            )
        elif frozen:
            outcome = keep_frozen_write(
                con,
                group_id=group_id,
                task_id=task_id,
                bag_id=bag_id,
                nbytes=nbytes,
            )
            # 故障演练钩子：正常环境变量未设置时立即返回。
            midwrite_hook(con, bag_id)
        else:
            ts = _now()
            con.execute(
                """
                INSERT INTO inflight_writes
                    (group_id, task_id, bytes, status, at, bag_id, fate, reject_code)
                VALUES (?, ?, ?, '已写出', ?, ?, 'direct', NULL)
                """,
                (group_id, task_id, nbytes, ts, bag_id),
            )
            log(
                con,
                "在途写",
                f"写袋 {bag_id}（{nbytes}B，任务 {task_id}）组 {group_id} 未冻 → 已写出",
            )
            outcome = {
                "fate": "direct",
                "outcome": "direct",
                "bag_id": bag_id,
                "group_id": group_id,
                "task_id": task_id,
                "bytes": nbytes,
                "inflight_status": "已写出",
            }

        outcome["dial"] = dial
        outcome["recent"] = rows(
            con,
            "SELECT * FROM inflight_writes WHERE group_id=? ORDER BY id DESC LIMIT 20",
            (group_id,),
        )
        return outcome


def verify():
    """冻组合缝：在途写 / 任务表 / 解冻手结果 / 事记依据 / 冻态钉五处并对。"""
    with db() as con:
        issues: list[str] = []
        for fs in rows(con, "SELECT * FROM freeze_state"):
            gid = fs["group_id"]
            tasks = rows(con, "SELECT * FROM tasks WHERE group_id=?", (gid,))
            if fs["frozen"]:
                bad = [t["id"] for t in tasks if t["state"] != "冻结"]
                if bad:
                    issues.append(f"{gid} 已冻但任务未冻: {','.join(bad)}")
            else:
                bad = [t["id"] for t in tasks if t["state"] == "冻结"]
                if bad:
                    issues.append(f"{gid} 未冻但任务仍冻: {','.join(bad)}")

        # 1) 任务表 writes_held 必须与保留档在保条数逐条对得上（可解释增加）。
        expected_held = held_count_by_task(con)
        for t in rows(con, "SELECT * FROM tasks"):
            exp = int(expected_held.get(t["id"], 0))
            cur_held = int(t["writes_held"])
            if cur_held < 0:
                issues.append(f"任务表 {t['id']} writes_held 为负: {cur_held}")
            if cur_held != exp:
                issues.append(
                    f"任务表 {t['id']}.writes_held={cur_held} 与保留档在保数 {exp} 对不上"
                )

        # 2) 保留档 ↔ 在途写状态/归属一致。
        for h in rows(con, "SELECT * FROM hold_bags"):
            w = one(con, "SELECT * FROM inflight_writes WHERE bag_id=?", (h["bag_id"],))
            if not w:
                issues.append(f"保留档写袋 {h['bag_id']} 缺少在途写记录")
                continue
            want_status = {
                "保留待解冻": "挂起保留",
                "已解冻写出": "解冻写出",
            }.get(h["status"], h["status"])
            if w["status"] != want_status:
                issues.append(
                    f"保留档 {h['bag_id']} 状态 {h['status']} 与在途写状态 {w['status']} 不合"
                    f"（应为 {want_status}）"
                )
            if w["group_id"] != h["group_id"] or w["task_id"] != h["task_id"]:
                issues.append(f"保留档 {h['bag_id']} 与在途写的组/任务归属不一致")
            if h["status"] == "已解冻写出" and not h["flushed_at"]:
                issues.append(f"保留档 {h['bag_id']} 已解冻写出但缺 flushed_at")

        # 3) 拒档 ↔ 在途写/拒码一致；拒袋不得串入保留档，解冻后不得补写。
        for r in rows(con, "SELECT * FROM reject_bags"):
            w = one(con, "SELECT * FROM inflight_writes WHERE bag_id=?", (r["bag_id"],))
            if not w:
                issues.append(f"拒写档写袋 {r['bag_id']} 缺少在途写记录")
            else:
                if w["status"] != "已拒绝":
                    issues.append(f"拒写档 {r['bag_id']} 在途状态为 {w['status']}，应为 已拒绝")
                if (w["reject_code"] or r["reject_code"]) != REJECT_CODE:
                    issues.append(
                        f"拒写档 {r['bag_id']} 拒码不一致: "
                        f"inflight={w['reject_code']} gate={r['reject_code']} 期望 {REJECT_CODE}"
                    )
            if one(con, "SELECT 1 FROM hold_bags WHERE bag_id=?", (r["bag_id"],)):
                issues.append(f"写袋 {r['bag_id']} 同时落入保留档与拒档（两档串账）")
            if one(
                con,
                "SELECT 1 FROM inflight_writes WHERE bag_id=? AND status='解冻写出'",
                (r["bag_id"],),
            ):
                issues.append(f"拒写档写袋 {r['bag_id']} 解冻后被补写出，违反当场拒写")

        # 4) 在途写的任务必须属于其记录的组（邻组隔离缝）。
        for w in rows(con, "SELECT * FROM inflight_writes"):
            t = one(con, "SELECT group_id FROM tasks WHERE id=?", (w["task_id"],))
            if not t or t["group_id"] != w["group_id"]:
                issues.append(
                    f"在途写 #{w['id']} 写袋 {w['bag_id']} 的任务 {w['task_id']} "
                    f"不属于组 {w['group_id']}"
                )

        pol = one(con, "SELECT * FROM policy WHERE id=1")
        return {
            "ok": len(issues) == 0,
            "issues": issues,
            "groups": list_groups(),
            "policy": pol,
            "dial": dial_descriptor(pol),
            "hold_bags": list_hold_bags(con),
            "reject_bags": list_reject_bags(con),
        }
