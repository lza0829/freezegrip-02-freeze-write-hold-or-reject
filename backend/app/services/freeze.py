from __future__ import annotations
from datetime import datetime, timezone
from app.db import db, one, rows, log


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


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
                body.get("write_fate") or "挂起保留",
                1 if body.get("half_freeze_rollback", True) else 0,
                1 if body.get("cross_group_block", True) else 0,
            ),
        )
        log(con, "听法", "更新信号/在途写命运")
        return one(con, "SELECT * FROM policy WHERE id=1")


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
        held = rows(
            con,
            "SELECT * FROM inflight_writes WHERE group_id=? AND status=?",
            (group_id, "挂起保留"),
        )
        for w in held:
            con.execute(
                "UPDATE inflight_writes SET status=? WHERE id=?",
                ("解冻写出", w["id"]),
            )
            con.execute(
                "UPDATE tasks SET writes_held=MAX(writes_held-1,0) WHERE id=?",
                (w["task_id"],),
            )
        log(con, "解冻", f"{group_id} 已解冻")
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


def inject_write(group_id: str, task_id: str, nbytes: int):
    with db() as con:
        t = one(con, "SELECT * FROM tasks WHERE id=? AND group_id=?", (task_id, group_id))
        if not t:
            raise ValueError("任务不在该组")
        fs = one(con, "SELECT * FROM freeze_state WHERE group_id=?", (group_id,))
        pol = one(con, "SELECT * FROM policy WHERE id=1")
        if fs and fs["frozen"]:
            if pol and pol["write_fate"] == "挂起拒写":
                status = "已拒绝"
            else:
                status = "挂起保留"
                con.execute(
                    "UPDATE tasks SET writes_held=writes_held+1 WHERE id=?",
                    (task_id,),
                )
        else:
            status = "已写出"
        con.execute(
            "INSERT INTO inflight_writes(group_id, task_id, bytes, status) VALUES (?,?,?,?)",
            (group_id, task_id, int(nbytes), status),
        )
        log(con, "在途写", f"{task_id} {nbytes}B -> {status}")
        return rows(
            con,
            "SELECT * FROM inflight_writes WHERE group_id=? ORDER BY id DESC LIMIT 20",
            (group_id,),
        )


def verify():
    with db() as con:
        issues = []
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
        return {
            "ok": len(issues) == 0,
            "issues": issues,
            "groups": list_groups(),
            "policy": one(con, "SELECT * FROM policy WHERE id=1"),
        }
