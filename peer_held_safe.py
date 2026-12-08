#!/usr/bin/env python3
"""peer_held_safe.py —— 邻组（甲 grp-alpha）held 安全隔离验收。

工单要点：「甲 held 在乙主袋前后各抄，禁被乙写袋带走」。

编排（听法口拨 keep）：
1. 先冻甲，给甲的 task-a1/task-a2 各造一笔已保留写袋，形成甲自己的 held；
2. 抄录甲 held 全量快照（任务表计数 + 缓冲档袋号/状态/字节）＝「乙主袋前」；
3. 冻乙，发乙主袋 write-hold-yi（task-b1，128B）；
4. 再抄甲 held 快照＝「乙主袋后」，两份必须逐字段一致；write-hold-yi 只能
   落在 grp-beta/task-b1，不得出现在甲的任务、在途写、缓冲档里；
5. 跨组误用（拿乙任务 task-b1 走甲的写口）必须被挡（400）；
6. 解冻两组，甲的袋照常呈解冻写出、计数回基线，乙袋同样正确冲刷；合缝 ok。

退出码：全部断言通过为 0，否则非零。
"""
from __future__ import annotations

import sys
from copy import deepcopy
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _fg_harness import Checker, obtain_api, run_script  # noqa: E402
from _fg_ops import (  # noqa: E402
    ALPHA,
    BAG_YI,
    BETA,
    TASK_A1,
    TASK_A2,
    TASK_B1,
    ensure_frozen,
    find_inflight,
    hold_bags,
    inflight_rows,
    set_dial,
    tasks,
    thaw_group,
    verify_seam,
    write_bag,
)

JIA_PEER_A = "write-peer-jia-a"
JIA_PEER_B = "write-peer-jia-b"


def snap_jia(api) -> dict:
    """抄录甲组 held 的完整可比对快照：任务计数 + 缓冲档明细 + 在途袋号。"""
    tmap = tasks(api, ALPHA)
    return {
        "task_held": {tid: int(t["writes_held"]) for tid, t in tmap.items()},
        "hold_rows": sorted(
            (
                {
                    "bag_id": b["bag_id"],
                    "task_id": b["task_id"],
                    "bytes": b["bytes"],
                    "status": b["status"],
                    "group_id": b["group_id"],
                }
                for b in hold_bags(api, ALPHA)
            ),
            key=lambda x: x["bag_id"],
        ),
        "inflight_bags": sorted(
            w["bag_id"] for w in inflight_rows(api, ALPHA) if w.get("bag_id")
        ),
    }


def main() -> int:
    chk = Checker("peer_held_safe（甲 held 前后抄录，不被乙写袋带走）")
    api = obtain_api()
    try:
        set_dial(api, "keep")

        # 甲组起始基线（可能是外部共享库，按实际值记账）。
        jia_base = {tid: int(t["writes_held"]) for tid, t in tasks(api, ALPHA).items()}

        # ---- 1. 先冻甲，造甲自己的两笔保留 held -----------------------------
        ensure_frozen(api, ALPHA)
        st_a, _ = write_bag(api, ALPHA, TASK_A1, JIA_PEER_A, 64)
        st_b, _ = write_bag(api, ALPHA, TASK_A2, JIA_PEER_B, 96)
        chk.eq(st_a, 200, "甲邻组写袋 A（task-a1,64B）保留成功")
        chk.eq(st_b, 200, "甲邻组写袋 B（task-a2,96B）保留成功")

        jia_before_yi = snap_jia(api)  # 「乙主袋前」抄
        chk.eq(jia_before_yi["task_held"].get(TASK_A1), jia_base.get(TASK_A1, 0) + 1,
               "前抄：甲 task-a1 held 因自家袋 +1")
        chk.eq(jia_before_yi["task_held"].get(TASK_A2), jia_base.get(TASK_A2, 0) + 1,
               "前抄：甲 task-a2 held 因自家袋 +1")
        chk.ok(any(r["bag_id"] == JIA_PEER_A and r["status"] == "保留待解冻"
                   for r in jia_before_yi["hold_rows"]),
               "前抄含甲袋 A 保留档")
        chk.ok(any(r["bag_id"] == JIA_PEER_B and r["status"] == "保留待解冻"
                   for r in jia_before_yi["hold_rows"]),
               "前抄含甲袋 B 保留档")

        # ---- 2. 冻乙，发乙主袋 write-hold-yi（128B） -------------------------
        ensure_frozen(api, BETA)
        yi_held_before = tasks(api, BETA)[TASK_B1]["writes_held"]
        st_y, body_y = write_bag(api, BETA, TASK_B1, BAG_YI, 128)
        chk.eq(st_y, 200, "乙主袋 write-hold-yi 保留成功")

        # ---- 3. 「乙主袋后」再抄甲 held，必须与前抄逐字段一致 ----------------
        jia_after_yi = snap_jia(api)
        chk.ok(jia_after_yi == deepcopy(jia_before_yi),
               "乙主袋前后甲 held 快照完全一致（计数/缓冲档/在途袋号）",
               detail={"before": jia_before_yi, "after": jia_after_yi})

        chk.eq(jia_after_yi["task_held"].get(TASK_A1),
               jia_before_yi["task_held"].get(TASK_A1),
               "甲 task-a1 writes_held 未被乙袋带动")
        chk.eq(jia_after_yi["task_held"].get(TASK_A2),
               jia_before_yi["task_held"].get(TASK_A2),
               "甲 task-a2 writes_held 未被乙袋带动")
        chk.ok(BAG_YI not in jia_after_yi["inflight_bags"],
               "甲在途写袋号集合中没有 write-hold-yi")
        chk.ok(not any(r["bag_id"] == BAG_YI for r in jia_after_yi["hold_rows"]),
               "甲缓冲档中没有 write-hold-yi（乙袋未被甲档带走）")

        # 乙袋自身落点正确。
        wy = find_inflight(api, BETA, BAG_YI)
        chk.ok(wy is not None and wy["group_id"] == BETA and wy["task_id"] == TASK_B1
               and wy["bytes"] == 128 and wy["status"] == "挂起保留",
               "write-hold-yi 只落在乙/task-b1/128B/挂起保留")
        chk.eq(int(tasks(api, BETA)[TASK_B1]["writes_held"]), yi_held_before + 1,
               "乙 task-b1 held 仅因本主袋 +1")

        # 全局视角：write-hold-yi 在任何甲的记录里都不存在。
        all_hold = hold_bags(api)
        chk.ok(all(b["bag_id"] == BAG_YI and b["group_id"] == BETA
                   for b in all_hold if b["bag_id"] == BAG_YI),
               "全局缓冲档中 write-hold-yi 唯一归属 grp-beta")

        # ---- 4. 跨组误用护栏：拿乙任务走甲的写口，必须 400 --------------------
        st_cross, body_cross = api.post(
            f"/api/组/{ALPHA}/在途写",
            {"task_id": TASK_B1, "bytes": 128, "bag_id": "write-cross-misuse"},
        )
        chk.eq(st_cross, 400, "跨组误用（乙任务走甲写口）被挡 400")
        chk.ok(not any(b["bag_id"] == "write-cross-misuse" for b in hold_bags(api)),
               "跨组误用笔未入账")

        seam = verify_seam(api)
        chk.ok(seam["ok"], "邻组隔离下五处并对（合缝 ok）", seam.get("issues"))

        # ---- 5. 解冻两组：甲袋各自冲刷，计数回各自基线 ------------------------
        thaw_group(api, ALPHA)
        thaw_group(api, BETA)

        for bid, tid in ((JIA_PEER_A, TASK_A1), (JIA_PEER_B, TASK_A2)):
            w = find_inflight(api, ALPHA, bid)
            hb = next((b for b in hold_bags(api, ALPHA) if b["bag_id"] == bid), None)
            chk.ok(w is not None and w["status"] == "解冻写出",
                   f"甲邻组袋 {bid} 解冻后呈解冻写出")
            chk.ok(hb is not None and hb["status"] == "已解冻写出",
                   f"甲邻组袋 {bid} 缓冲档转已解冻写出")
            chk.eq(int(tasks(api, ALPHA)[tid]["writes_held"]),
                   jia_base.get(tid, 0),
                   f"甲 {tid} held 解冻后回到开跑基线 {jia_base.get(tid, 0)}")

        wy2 = find_inflight(api, BETA, BAG_YI)
        chk.ok(wy2 is not None and wy2["status"] == "解冻写出",
               "乙主袋 write-hold-yi 解冻后呈解冻写出")
        chk.eq(int(tasks(api, BETA)[TASK_B1]["writes_held"]), yi_held_before,
               "乙 task-b1 held 解冻后回到乙主袋前基线")

        seam2 = verify_seam(api)
        chk.ok(seam2["ok"], "全部解冻后五处并对（合缝 ok）", seam2.get("issues"))

        ok = chk.summary()
        print("RESULT peer_held_safe:", "OK" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(run_script("peer_held_safe.py", main))
