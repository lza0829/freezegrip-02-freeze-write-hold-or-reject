#!/usr/bin/env python3
"""unfrozen_write_ok.py —— 未冻对照（control）。

证明冻后写口的两档分流只在「组已冻」窗口生效：
- 即使把听法口拨在最严的 reject（write_reject_gate），只要组乙未冻结，
  新写袋仍应直写成功（200，状态「已写出」）；
- writes_held 不增、不进 hold_bags / reject_bags、事记记「已写出」；
- 再切 keep 档发第二笔未冻写，同样直写。

退出码：全部断言通过为 0，否则非零。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _fg_harness import Checker, obtain_api, run_script  # noqa: E402
from _fg_ops import (  # noqa: E402
    BETA,
    TASK_B1,
    ensure_thawed,
    event_details_for,
    find_inflight,
    held_of,
    hold_bags,
    reject_bags,
    set_dial,
    verify_seam,
    write_bag,
)

BAG_DIRECT_REJECT_DIAL = "write-unfrozen-ok-rej"
BAG_DIRECT_KEEP_DIAL = "write-unfrozen-ok-keep"


def main() -> int:
    chk = Checker("unfrozen_write_ok（未冻对照：拨拒档也直写）")
    api = obtain_api()
    try:
        # 对照组前提：乙组未冻（若是外部共享库恰好冻着，先解冻还原对照前提）。
        ensure_thawed(api, BETA)

        # ---- 第一笔：口拨 reject，但组未冻 → 必须直写成功 -------------------
        set_dial(api, "reject")
        h0 = held_of(api, BETA, TASK_B1)
        status, body = write_bag(api, BETA, TASK_B1, BAG_DIRECT_REJECT_DIAL, 128)
        chk.eq(status, 200, "未冻组即便口在 reject，写袋也返回 200（不被拒写档拦截）")
        w = find_inflight(api, BETA, BAG_DIRECT_REJECT_DIAL)
        chk.ok(w is not None and w["status"] == "已写出",
               "未冻写在途状态=已写出")
        chk.ok(w is not None and w.get("fate") == "direct", "未冻写 fate=direct")
        chk.ok(w is not None and not w.get("reject_code"), "未冻写无拒码")
        chk.eq(held_of(api, BETA, TASK_B1), h0, "未冻直写不增加 writes_held")
        chk.ok(not any(b["bag_id"] == BAG_DIRECT_REJECT_DIAL for b in hold_bags(api, BETA)),
               "未冻写不进 write_hold_buffer")
        chk.ok(not any(r["bag_id"] == BAG_DIRECT_REJECT_DIAL for r in reject_bags(api, BETA)),
               "未冻写不进 write_reject_gate")
        chk.ok(any("已写出" in d and BAG_DIRECT_REJECT_DIAL in d
                   for d in event_details_for(api, BAG_DIRECT_REJECT_DIAL)),
               "事记卷记录未冻直写")

        # ---- 第二笔：口拨 keep，未冻 → 同样直写，不挂保留档 -----------------
        set_dial(api, "keep")
        h1 = held_of(api, BETA, TASK_B1)
        status2, _ = write_bag(api, BETA, TASK_B1, BAG_DIRECT_KEEP_DIAL, 64)
        chk.eq(status2, 200, "未冻组口在 keep 时写袋返回 200")
        w2 = find_inflight(api, BETA, BAG_DIRECT_KEEP_DIAL)
        chk.ok(w2 is not None and w2["status"] == "已写出",
               "第二笔未冻写状态=已写出（而非挂起保留）")
        chk.eq(held_of(api, BETA, TASK_B1), h1, "第二笔未冻写 writes_held 仍不增")
        chk.ok(not any(b["bag_id"] == BAG_DIRECT_KEEP_DIAL for b in hold_bags(api, BETA)),
               "未冻写不进缓冲档（保留档只服务冻态窗口）")

        seam = verify_seam(api)
        chk.ok(seam["ok"], "未冻对照后五处并对（合缝 ok）", seam.get("issues"))

        ok = chk.summary()
        print("RESULT unfrozen_write_ok:", "OK" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(run_script("unfrozen_write_ok.py", main))
