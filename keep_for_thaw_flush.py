#!/usr/bin/env python3
"""keep_for_thaw_flush.py —— task-b1 保留档验收（乙·write-hold-yi）+ 拨档对调。

工单要求：
1. 组册乙（grp-beta）已冻，对 task-b1 新发写袋 write-hold-yi（128B）；
2. 听法口拨在「挂起保留」（write_hold_buffer）：收下并标保留待解冻，
   writes_held 须可解释地 +1，事记/缓冲档/在途写三处对得上；
3. 解冻手之后，该袋呈「解冻写出」，writes_held 恰好回退；
4. 把口拨到对面「挂起拒写」，再冻甲（grp-alpha）发 write-hold-jia：
   必须对调为当场拒写（拒码 FROZEN_WRITE_REJECTED），held 不增、解冻不补写。

退出码：全部断言通过为 0，否则非零。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _fg_harness import Checker, obtain_api, run_script  # noqa: E402
from _fg_ops import (  # noqa: E402
    ALPHA,
    BAG_BYTES,
    BAG_JIA,
    BAG_YI,
    BETA,
    REJECT_CODE,
    TASK_A1,
    TASK_B1,
    ensure_frozen,
    ensure_thawed,
    event_details_for,
    find_inflight,
    held_of,
    hold_bags,
    inflight_rows,
    reject_bags,
    set_dial,
    thaw_group,
    verify_seam,
    write_bag,
)


def main() -> int:
    chk = Checker("keep_for_thaw_flush（保留待解冻→解冻写出 + 拨档对调）")
    api = obtain_api()
    try:
        # ---- 0. 拨在保留档；前提：乙已冻 ------------------------------------
        dial = set_dial(api, "keep")
        chk.eq(dial["mode"], "keep", "冻后写口拨到 keep（write_hold_buffer）")
        chk.eq(dial["handler"], "write_hold_buffer", "保留档接线指向 write_hold_buffer")
        ensure_frozen(api, BETA)

        h0 = held_of(api, BETA, TASK_B1)
        chk.ok(isinstance(h0, int), f"乙 task-b1 起始 writes_held 可读（基线 {h0}）")

        # ---- 1. 新发写袋 write-hold-yi（128B），经冻后写口 ------------------
        status, body = write_bag(api, BETA, TASK_B1, BAG_YI, BAG_BYTES)
        chk.eq(status, 200, "保留档收写返回 200（而非拒写 409）")

        w = find_inflight(api, BETA, BAG_YI)
        chk.ok(w is not None, "在途写卷出现 write-hold-yi 行")
        if w:
            chk.eq(w["bytes"], 128, "write-hold-yi 字节数为 128")
            chk.eq(w["task_id"], TASK_B1, "write-hold-yi 挂在 task-b1")
            chk.eq(w["group_id"], BETA, "write-hold-yi 归属 grp-beta")
            chk.eq(w["status"], "挂起保留", "在途写状态=挂起保留")
            chk.eq(w.get("fate"), "keep", "在途写 fate=keep")
            chk.ok(not w.get("reject_code"), "保留袋不带拒写码")

        bags = hold_bags(api, BETA)
        hb = next((b for b in bags if b["bag_id"] == BAG_YI), None)
        chk.ok(hb is not None, "write_hold_buffer 缓冲档有 write-hold-yi")
        if hb:
            chk.eq(hb["status"], "保留待解冻", "缓冲档状态=保留待解冻")
            chk.eq(hb["bytes"], 128, "缓冲档字节=128")
            chk.eq(hb["task_id"], TASK_B1, "缓冲档任务=task-b1")
            chk.ok(hb.get("inflight_id"), "缓冲档与在途写有 inflight_id 缝合")

        h1 = held_of(api, BETA, TASK_B1)
        chk.eq(h1, h0 + 1, f"task-b1 writes_held 可解释 +1（{h0}→{h1}）")

        # 可解释性：任务计数必须等于该任务在缓冲档「保留待解冻」条数。
        explained = sum(
            1
            for b in hold_bags(api, BETA)
            if b["task_id"] == TASK_B1 and b["status"] == "保留待解冻"
        )
        chk.eq(h1, explained, "writes_held 与缓冲档在保条数逐条对得上")

        details = event_details_for(api, BAG_YI)
        chk.ok(
            any("写袋保留" in d and BAG_YI in d and "writes_held +1" in d for d in details),
            "事记卷有 write-hold-yi 的「写袋保留」且写明 held +1",
            details,
        )

        seam = verify_seam(api)
        chk.ok(seam["ok"], "保留后五处并对（合缝 ok）", seam.get("issues"))

        # ---- 2. 解冻手：保留档呈解冻写出 -------------------------------------
        thaw_group(api, BETA)
        w2 = find_inflight(api, BETA, BAG_YI)
        chk.ok(w2 is not None and w2["status"] == "解冻写出",
               "解冻后 write-hold-yi 在途状态=解冻写出")
        hb2 = next((b for b in hold_bags(api, BETA) if b["bag_id"] == BAG_YI), None)
        chk.ok(hb2 is not None and hb2["status"] == "已解冻写出" and hb2.get("flushed_at"),
               "缓冲档转「已解冻写出」并记 flushed_at")
        h2 = held_of(api, BETA, TASK_B1)
        chk.eq(h2, h0, f"解冻后 task-b1 writes_held 回退到基线（{h1}→{h2}，基线 {h0}）")
        details2 = event_details_for(api, BAG_YI)
        chk.ok(any("解冻写出" in d and BAG_YI in d for d in details2),
               "事记卷有 write-hold-yi 的「解冻写出」")
        seam2 = verify_seam(api)
        chk.ok(seam2["ok"], "解冻后五处并对（合缝 ok）", seam2.get("issues"))

        # ---- 3. 口拨对面：reject；冻甲发 write-hold-jia，必须对调 ------------
        dial2 = set_dial(api, "reject")
        chk.eq(dial2["mode"], "reject", "口拨到对面 reject")
        chk.eq(dial2["handler"], "write_reject_gate", "对面接线指向 write_reject_gate")
        ensure_frozen(api, ALPHA)
        hA0 = held_of(api, ALPHA, TASK_A1)

        st_j, body_j = write_bag(api, ALPHA, TASK_A1, BAG_JIA, BAG_BYTES)
        chk.eq(st_j, 409, "甲·write-hold-jia 在拒写档下当场返回 409")
        if isinstance(body_j, dict):
            chk.eq(body_j.get("code"), REJECT_CODE, "拒写响应带稳定拒码 FROZEN_WRITE_REJECTED")
            chk.eq(body_j.get("bag_id"), BAG_JIA, "拒写响应回带袋号 write-hold-jia")
        wj = find_inflight(api, ALPHA, BAG_JIA)
        chk.ok(wj is not None and wj["status"] == "已拒绝", "甲袋在途写状态=已拒绝")
        chk.ok(wj is not None and wj.get("reject_code") == REJECT_CODE,
               "甲袋在途写带拒码")
        rj = next((r for r in reject_bags(api, ALPHA) if r["bag_id"] == BAG_JIA), None)
        chk.ok(rj is not None and rj["reject_code"] == REJECT_CODE,
               "write_reject_gate 拒档有 write-hold-jia 凭据")
        chk.ok(not any(b["bag_id"] == BAG_JIA for b in hold_bags(api, ALPHA)),
               "被拒甲袋未串入 write_hold_buffer 缓冲档")
        hA1 = held_of(api, ALPHA, TASK_A1)
        chk.eq(hA1, hA0, f"拒写档下 task-a1 writes_held 不因本笔增加（{hA0}→{hA1}）")
        chk.ok(any("写袋拒写" in d and BAG_JIA in d for d in event_details_for(api, BAG_JIA)),
               "事记卷有 write-hold-jia 的「写袋拒写」")

        # 解冻甲：拒袋不得补写出。
        thaw_group(api, ALPHA)
        wj2 = find_inflight(api, ALPHA, BAG_JIA)
        chk.ok(wj2 is not None and wj2["status"] == "已拒绝",
               "解冻后甲拒袋仍为已拒绝（不得补写出）")
        chk.ok(not any(w["bag_id"] == BAG_JIA and w["status"] == "解冻写出"
                       for w in inflight_rows(api, ALPHA)),
               "解冻后不存在 write-hold-jia 的解冻写出")
        chk.eq(held_of(api, ALPHA, TASK_A1), hA0, "解冻后甲 task-a1 held 仍为基线")
        seam3 = verify_seam(api)
        chk.ok(seam3["ok"], "对调演练后五处并对（合缝 ok）", seam3.get("issues"))

        ok = chk.summary()
        print("RESULT keep_for_thaw_flush:", "OK" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(run_script("keep_for_thaw_flush.py", main))
