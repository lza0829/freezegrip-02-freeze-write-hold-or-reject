#!/usr/bin/env python3
"""two_writes_same_freeze.py —— 同一冻态下并发两笔新写的同命运验收。

工单要求：「two_writes_same_freeze.py 冻态并发两笔新写，不得一留一拒无解释」。

做法：在乙组同一冻结窗口、同一个听法口档位下，用 Barrier 让两笔写袋
（不同袋号）同时打进冻后写口，然后要求两笔命运严格一致：

- keep 档一轮：两笔都 200、都「挂起保留/保留待解冻」，writes_held 恰 +2，
  解冻后两笔都呈解冻写出；
- reject 档一轮（重新冻乙）：两笔都 409、同一拒码，writes_held 零增长，
  解冻后两笔都不补写。

若出现一留一拒，脚本以非零退出并打印两笔的实际响应作为解释线索。
"""
from __future__ import annotations

import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _fg_harness import Checker, obtain_api, run_script  # noqa: E402
from _fg_ops import (  # noqa: E402
    BETA,
    REJECT_CODE,
    TASK_B1,
    ensure_frozen,
    held_of,
    hold_bags,
    reject_bags,
    set_dial,
    thaw_group,
    verify_seam,
    write_bag,
)

KEEP_BAGS = ["write-conc-keep-1", "write-conc-keep-2"]
REJ_BAGS = ["write-conc-rej-1", "write-conc-rej-2"]


def concurrent_two(api, bag_ids: list[str]) -> list[dict]:
    """两笔写在同一屏障后并发发出；返回每笔 {bag,status,body,error}。"""
    barrier = threading.Barrier(2, timeout=30)
    results: list[dict] = []
    lock = threading.Lock()

    def worker(bag_id: str) -> None:
        try:
            barrier.wait()  # 尽量让两个请求同时进入写口
            status, body = write_bag(api, BETA, TASK_B1, bag_id, 128)
            with lock:
                results.append({"bag": bag_id, "status": status, "body": body, "error": None})
        except Exception as e:  # noqa: BLE001 - 记下来交给断言判定
            with lock:
                results.append({"bag": bag_id, "status": None, "body": None,
                                "error": f"{type(e).__name__}: {e}"})

    threads = [threading.Thread(target=worker, args=(b,), daemon=True) for b in bag_ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=90)
    if any(t.is_alive() for t in threads):
        raise RuntimeError("并发写线程超时未结束")
    order = {b: i for i, b in enumerate(bag_ids)}
    results.sort(key=lambda r: order[r["bag"]])
    return results


def main() -> int:
    chk = Checker("two_writes_same_freeze（同冻态并发两笔必须同档同命运）")
    api = obtain_api()
    try:
        # ================= 第一轮：keep 档并发两笔 ============================
        set_dial(api, "keep")
        ensure_frozen(api, BETA)
        h0 = held_of(api, BETA, TASK_B1)

        rk = concurrent_two(api, KEEP_BAGS)
        for r in rk:
            chk.ok(r["error"] is None, f"keep 并发 {r['bag']} 无传输异常", r["error"])
        chk.eq([r["status"] for r in rk], [200, 200], "keep 并发两笔都返回 200")
        chk.eq(len({r["status"] for r in rk}), 1, "keep 两笔 HTTP 命运一致（无一留一拒）")

        kept_map = {b["bag_id"]: b for b in hold_bags(api, BETA) if b["bag_id"] in KEEP_BAGS}
        for bid in KEEP_BAGS:
            hb = kept_map.get(bid)
            chk.ok(hb is not None and hb["status"] == "保留待解冻",
                   f"keep 并发袋 {bid} 同入缓冲档=保留待解冻")
        chk.eq(held_of(api, BETA, TASK_B1), h0 + 2,
               f"keep 并发两笔后 task-b1 writes_held 恰 +2（{h0}→{h0 + 2}），无半截/无漏记")
        seam_k = verify_seam(api)
        chk.ok(seam_k["ok"], "keep 并发后五处并对（合缝 ok）", seam_k.get("issues"))

        thaw_group(api, BETA)
        # 解冻后两笔都呈解冻写出、计数回基线。
        from _fg_ops import find_inflight

        for bid in KEEP_BAGS:
            w = find_inflight(api, BETA, bid)
            chk.ok(w is not None and w["status"] == "解冻写出",
                   f"keep 并发袋 {bid} 解冻后呈解冻写出")
        chk.eq(held_of(api, BETA, TASK_B1), h0, "keep 轮解冻后 held 回基线")

        # ================= 第二轮：reject 档并发两笔 ==========================
        set_dial(api, "reject")
        ensure_frozen(api, BETA)  # 上一轮已解冻，重新冻上
        h1 = held_of(api, BETA, TASK_B1)

        rr = concurrent_two(api, REJ_BAGS)
        for r in rr:
            chk.ok(r["error"] is None, f"reject 并发 {r['bag']} 无传输异常", r["error"])
        chk.eq([r["status"] for r in rr], [409, 409], "reject 并发两笔都返回 409")
        codes = {
            (r["body"] or {}).get("code") if isinstance(r["body"], dict) else None
            for r in rr
        }
        chk.eq(codes, {REJECT_CODE}, "reject 并发两笔同一拒码（同命运、有统一解释）")

        rej_map = {r["bag_id"]: r for r in reject_bags(api, BETA) if r["bag_id"] in REJ_BAGS}
        for bid in REJ_BAGS:
            rg = rej_map.get(bid)
            chk.ok(rg is not None and rg["reject_code"] == REJECT_CODE,
                   f"reject 并发袋 {bid} 同入拒档且拒码一致")
        chk.ok(not any(b["bag_id"] in REJ_BAGS for b in hold_bags(api, BETA)),
               "reject 并发两笔均未串入缓冲档")
        chk.eq(held_of(api, BETA, TASK_B1), h1,
               f"reject 并发两笔后 task-b1 writes_held 零增长（仍 {h1}）")
        seam_r = verify_seam(api)
        chk.ok(seam_r["ok"], "reject 并发后五处并对（合缝 ok）", seam_r.get("issues"))

        thaw_group(api, BETA)
        for bid in REJ_BAGS:
            w = find_inflight(api, BETA, bid)
            chk.ok(w is not None and w["status"] == "已拒绝",
                   f"reject 并发袋 {bid} 解冻后仍已拒绝")
            chk.ok(w is not None and w["status"] != "解冻写出",
                   f"reject 并发袋 {bid} 解冻后未补写出")
        chk.eq(held_of(api, BETA, TASK_B1), h1, "reject 轮解冻后 held 仍为基线")
        seam_r2 = verify_seam(api)
        chk.ok(seam_r2["ok"], "reject 轮解冻后五处并对（合缝 ok）", seam_r2.get("issues"))

        # 总结性解释行：同一听法口档 + 同一冻结态 → 并发命运由拨档唯一决定。
        print("  [解释] 两轮并发各自命运一致：keep 轮两留、reject 轮两拒；"
              "不存在一留一拒的无解释分叉。")

        ok = chk.summary()
        print("RESULT two_writes_same_freeze:", "OK" if ok else "FAIL")
        return 0 if ok else 1
    finally:
        api.close()


if __name__ == "__main__":
    sys.exit(run_script("two_writes_same_freeze.py", main))
