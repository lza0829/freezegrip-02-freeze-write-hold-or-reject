#!/usr/bin/env python3
"""reject_write_now.py —— task-b1 拒写档验收（乙·write-hold-yi）+ 反向拨档对调。

工单要求：
1. 组册乙已冻，对 task-b1 新发写袋 write-hold-yi（128B）；
2. 听法口拨在「挂起拒写」（write_reject_gate）：冻后写口当场拒写，
   拒写码稳定（FROZEN_WRITE_REJECTED / HTTP 409），留拒档与已拒绝在途写；
3. writes_held 不因本笔增加；解冻后不得补写出（无「解冻写出」行、拒档不转态）；
4. 口拨到对面「挂起保留」，再冻甲发 write-hold-jia：必须对调为收下保留，
   held 可解释 +1，解冻后呈解冻写出——证明不是「只会拒写」。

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
    chk = Checker("reject_write_now（当场拒写→解冻不补写 + 反向拨档对调）")
    api = obtain_api()
    try:
        # ---- 0. 拨在拒写档；前提：乙已冻 ------------------------------------
        dial = set_dial(api, "reject")
        chk.eq(dial["mode"], "reject", "冻后写口拨到 reject（write_reject_gate）")
        chk.eq(dial["handler"], "write_reject_gate", "拒写档接线指向 write_reject_gate")
        chk.eq(dial["reject_code"], REJECT_CODE, "口档带出的拒码与 gate 一致")
        ensure_frozen(api, BETA)

        h0 = held_of(api, BETA, TASK_B1)

        # ---- 1. write-hold-yi 当场拒写 --------------------------------------
        status, body = write_bag(api, BETA, TASK_B1, BAG_YI, BAG_BYTES)
        chk.eq(status, 409, "拒写档下冻后新写当场返回 409")
        chk.ok(isinstance(body, dict), "409 响应为 JSON 结构", body)
        if isinstance(body, dict):
            chk.eq(body.get("code"), REJECT_CODE, "拒写码=FROZEN_WRITE_REJECTED")
            chk.eq(body.get("reject_code"), REJECT_CODE, "响应 reject_code 同值")
            chk.eq(body.get("bag_id"), BAG_YI, "响应回带袋号 write-hold-yi")
            chk.eq(body.get("task_id"), TASK_B1, "响应回带任务 task-b1")
            chk.eq(body.get("bytes"), 128, "响应回带字节 128")

        w = find_inflight(api, BETA, BAG_YI)
        chk.ok(w is not None, "在途写卷留有 write-hold-yi（已拒绝）行")
        if w:
            chk.eq(w["status"], "已拒绝", "在途写状态=已拒绝")
            chk.eq(w.get("reject_code"), REJECT_CODE, "在途写行带拒码")
            chk.eq(w.get("fate"), "reject", "在途写 fate=reject")

        rj = next((r for r in reject_bags(api, BETA) if r["bag_id"] == BAG_YI), None)
        chk.ok(rj is not None, "write_reject_gate 拒档有 write-hold-yi 凭据")
        if rj:
            chk.eq(rj["reject_code"], REJECT_CODE, "拒档拒码一致")
            chk.eq(rj["bytes"], 128, "拒档字节=128")

        chk.ok(not any(b["bag_id"] == BAG_YI for b in hold_bags(api, BETA)),
               "被拒袋未写入 write_hold_buffer 缓冲档（两档不串）")

        h1 = held_of(api, BETA, TASK_B1)
        chk.eq(h1, h0, f"拒写本笔后 task-b1 writes_held 不增加（{h0}→{h1}）")

        details = event_details_for(api, BAG_YI)
        chk.ok(
            any("写袋拒写" in d and REJECT_CODE in d and "writes_held 不增" in d for d in details),
            "事记卷有 write-hold-yi 的「写袋拒写」，写明拒码与 held 不增",
            details,
        )

        seam = verify_seam(api)
        chk.ok(seam["ok"], "拒写后五处并对（合缝 ok）", seam.get("issues"))

        # ---- 2. 解冻乙：拒袋不得补写出 --------------------------------------
        thaw_group(api, BETA)
        w2 = find_inflight(api, BETA, BAG_YI)
        chk.ok(w2 is not None and w2["status"] == "已拒绝",
               "解冻后 write-hold-yi 仍为已拒绝")
        chk.ok(not any(w["bag_id"] == BAG_YI and w["status"] == "解冻写出"
                       for w in inflight_rows(api, BETA)),
               "解冻后 write-hold-yi 没有「解冻写出」（不得补写）")
        rj2 = next((r for r in reject_bags(api, BETA) if r["bag_id"] == BAG_YI), None)
        chk.ok(rj2 is not None, "拒档解冻后原样保留")
        chk.eq(held_of(api, BETA, TASK_B1), h0,
               f"解冻后 task-b1 writes_held 仍为基线 {h0}")
        seam2 = verify_seam(api)
        chk.ok(seam2["ok"], "解冻后五处并对（合缝 ok）", seam2.get("issues"))

        # ---- 3. 口拨对面 keep；冻甲发 write-hold-jia，必须对调为保留 ---------
        dial2 = set_dial(api, "keep")
        chk.eq(dial2["mode"], "keep", "口拨到对面 keep")
        chk.eq(dial2["handler"], "write_hold_buffer", "对面接线指向 write_hold_buffer")
        ensure_frozen(api, ALPHA)
        hA0 = held_of(api, ALPHA, TASK_A1)

        st_j, body_j = write_bag(api, ALPHA, TASK_A1, BAG_JIA, BAG_BYTES)
        chk.eq(st_j, 200, "甲·write-hold-jia 在保留档下返回 200（对调成功，不是只会拒写）")
        wj = find_inflight(api, ALPHA, BAG_JIA)
        chk.ok(wj is not None and wj["status"] == "挂起保留", "甲袋在途状态=挂起保留")
        hj = next((b for b in hold_bags(api, ALPHA) if b["bag_id"] == BAG_JIA), None)
        chk.ok(hj is not None and hj["status"] == "保留待解冻", "甲袋入缓冲档=保留待解冻")
        chk.ok(not any(r["bag_id"] == BAG_JIA for r in reject_bags(api, ALPHA)),
               "甲保留袋未进拒档")
        hA1 = held_of(api, ALPHA, TASK_A1)
        chk.eq(hA1, hA0 + 1, f"甲 task-a1 writes_held 可解释 +1（{hA0}→{hA1}）")

        thaw_group(api, ALPHA)
        wj2 = find_inflight(api, ALPHA, BAG_JIA)
        chk.ok(wj2 is not None and wj2["status"] == "解冻写出",
               "甲袋解冻后呈解冻写出")
        hj2 = next((b for b in hold_bags(api, ALPHA) if b["bag_id"] == BAG_JIA), None)
        chk.ok(hj2 is not None and hj2["status"] == "已解冻写出", "甲缓冲档转已解冻写出")
        chk.eq(held_of(api, ALPHA, TASK_A1), hA0, "甲 task-a1 held 解冻后回基线")
        seam3 = verify_seam(api)
        chk.ok(seam3["ok"], "反向对调演练后五处并对（合缝 ok）", seam3.get("issues"))

        ok = chk.summary()
        print("RESULT reject_write_now:", "OK" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(run_script("reject_write_now.py", main))
