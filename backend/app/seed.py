from __future__ import annotations
from app.db import db, one, log


def seed_if_empty() -> None:
    with db() as con:
        if one(con, "SELECT id FROM groups LIMIT 1"):
            return
        con.execute(
            "INSERT INTO groups(id, name, note) VALUES (?,?,?)",
            ("grp-alpha", "前台服务组甲", "种子甲组"),
        )
        con.execute(
            "INSERT INTO groups(id, name, note) VALUES (?,?,?)",
            ("grp-beta", "后台批处理组乙", "种子乙组"),
        )
        for tid, gid, name in [
            ("task-a1", "grp-alpha", "受理主线程"),
            ("task-a2", "grp-alpha", "写盘辅线程"),
            ("task-b1", "grp-beta", "批跑主线程"),
            ("task-b2", "grp-beta", "汇总辅线程"),
        ]:
            con.execute(
                "INSERT INTO tasks(id, group_id, name, state, writes_held) VALUES (?,?,?,?,0)",
                (tid, gid, name, "运行"),
            )
        for gid in ("grp-alpha", "grp-beta"):
            con.execute(
                "INSERT INTO freeze_state(group_id, frozen, since, reason) VALUES (?,?,?,?)",
                (gid, 0, None, ""),
            )
        con.execute(
            "INSERT INTO policy(id, signal_fate, write_fate, half_freeze_rollback, cross_group_block) VALUES (1,?,?,?,?)",
            ("积压待解冻", "挂起保留", 1, 1),
        )
        log(con, "种子", "甲乙进程组与冻组听法已落库")
