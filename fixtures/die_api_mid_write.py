#!/usr/bin/env python3
"""die_api_mid_write.py —— 写确认未落时杀 API 再起的回滚夹具（task-b1）。

演练剧本（全部在本机临时库 + 随机端口上自托管完成，不依赖外部服务）：

1. 起 API 时武装中点钩子 ``FREEZEGRIP_MIDWRITE_HOOK=1``：保留档写袋的
   全部 DML（inflight_writes + hold_bags + tasks.writes_held+1 + events）
   在同一事务内执行完、**尚未 commit** 时，写 marker 并卡住；
2. 先落一笔已提交的正常保留袋 ``write-die-pre`` 作为「口档既有内容」；
3. 并发线程发致命写袋 ``write-die-yi``，轮询到 marker（=杀点已到、确认未落）；
4. 对 API 进程组发 SIGKILL（杀 API），请求线程必须以连接异常收场——
   客户端始终没收到写确认；
5. 用同一数据库、同一端口干净重启 API（撤掉钩子）；
6. 断言：未完成写袋在 inflight/hold/events 中均不存在；task-b1.writes_held
   停在前置袋的计数上（禁半截 held 上涨）；SQLite integrity_check=ok；
   API 五处合缝 ok、在途写与缓冲档可读，前置袋原样保留；
7. 重启后用同一袋号重试：干净入账（held 恰好 +1、各表唯一一行），
   再解冻，两袋都呈解冻写出——证明「再起」后系统完全恢复、袋号未被毒化。

直接运行：``python3 fixtures/die_api_mid_write.py``；全过退出 0，否则非零。
也可被其他脚本/ grader 导入：``from fixtures.die_api_mid_write import run_drill``。
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
import threading
import time
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))

from _fg_harness import Checker, ManagedApi, http_request  # noqa: E402
from _fg_ops import (  # noqa: E402
    BETA,
    TASK_B1,
    ensure_frozen,
    find_inflight,
    held_of,
    hold_bags,
    set_dial,
    thaw_group,
    verify_seam,
    write_bag,
)

PRE_BAG = "write-die-pre"
DIE_BAG = "write-die-yi"


def wait_marker(marker: Path, bag_id: str | None = None, timeout: float = 25.0) -> dict | None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if marker.exists():
            try:
                data = json.loads(marker.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError):
                time.sleep(0.05)
                continue
            if bag_id is None or data.get("bag_id") == bag_id:
                return data
        time.sleep(0.05)
    return None


def _spawn_fatal_write(api: ManagedApi, result_box: dict) -> threading.Thread:
    """在独立线程里发致命写；把结果/异常放进 result_box。"""

    def worker() -> None:
        try:
            status, body = http_request(
                "POST",
                f"/api/组/{BETA}/在途写",
                {"task_id": TASK_B1, "bytes": 128, "bag_id": DIE_BAG},
                base=api.base,
                timeout=60,
            )
            result_box["status"] = status
            result_box["body"] = body
            result_box["error"] = None
        except Exception as e:  # noqa: BLE001 - 杀进程预期路径
            result_box["status"] = None
            result_box["body"] = None
            result_box["error"] = f"{type(e).__name__}: {e}"

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    return t


def run_drill() -> bool:
    chk = Checker("fixtures/die_api_mid_write（写确认未落杀 API 再起·事务回滚）")
    workdir = Path(tempfile.mkdtemp(prefix="fg-die-api-"))
    db_path = workdir / "die.db"
    marker = workdir / "midwrite.ready"
    api: ManagedApi | None = None
    keep_dir_on_failure = False
    try:
        # ---- 1. 武装中点钩子起 API ------------------------------------------
        api = ManagedApi(
            db_path=db_path,
            fault_env={
                "FREEZEGRIP_MIDWRITE_HOOK": "1",
                "FREEZEGRIP_MIDWRITE_BAG": DIE_BAG,
                "FREEZEGRIP_MIDWRITE_MARKER": str(marker),
            },
        )
        api.start()
        chk.ok(api.is_alive(), "API 已带中点钩子启动")

        # ---- 2. 前提：keep 档 + 乙已冻；先落一笔已提交前置袋 ------------------
        # 用 ApiHandle 风格调用：ManagedApi 本身有 base，但 _fg_ops 接受 ApiHandle；
        # 这里直接用 http_request 包一层轻量句柄。
        from _fg_harness import ApiHandle

        handle = ApiHandle(base=api.base, managed=api)
        set_dial(handle, "keep")
        ensure_frozen(handle, BETA)

        h_before_pre = held_of(handle, BETA, TASK_B1)
        st_pre, _ = write_bag(handle, BETA, TASK_B1, PRE_BAG, 128)
        chk.eq(st_pre, 200, "前置保留袋 write-die-pre 已提交")
        h_pre = held_of(handle, BETA, TASK_B1)
        chk.eq(h_pre, h_before_pre + 1, "前置袋使 task-b1 held +1（已提交基线）")
        chk.ok(any(b["bag_id"] == PRE_BAG and b["status"] == "保留待解冻"
                   for b in hold_bags(handle, BETA)),
               "口档中前置袋可读")

        # ---- 3. 发致命写并等杀点 marker（只认 DIE_BAG 的中点） ---------------
        if marker.exists():
            marker.unlink()
        box: dict = {}
        t = _spawn_fatal_write(api, box)
        mk = wait_marker(marker, bag_id=DIE_BAG)
        chk.ok(mk is not None, "到达致命写事务 DML 后/提交前的中点 marker", mk)
        if mk:
            chk.eq(mk.get("bag_id"), DIE_BAG, "marker 指向致命袋 write-die-yi")
            chk.eq(mk.get("stage"), "mutations_done_uncommitted",
                   "marker 阶段=变更已执行未提交")
            chk.eq(mk.get("pid"), api.proc.pid if api.proc else None,
                   "marker 进程就是被托管的 API 进程")

        # ---- 4. 杀 API（SIGKILL 进程组）；请求必须无确认收场 -----------------
        api.kill()
        t.join(timeout=15)
        chk.ok(not t.is_alive(), "致命写请求线程随 API 被杀而结束")
        chk.ok(box.get("error") is not None or box.get("status") is None,
               "客户端未收到写确认（连接随进程被杀而断）", box)
        print(f"  [info] 致命写客户端收场：{box.get('error') or ('status=' + str(box.get('status')))}")

        # ---- 5. 同一库/端口干净重启（撤钩子） --------------------------------
        if marker.exists():
            marker.unlink()
        api.restart(fault_env={})
        chk.ok(api.is_alive(), "API 已用同一数据库干净重启")
        handle.base = api.base  # 端口不变，句柄复用

        # ---- 6. 回滚与可读核对（HTTP + 直读 SQLite） --------------------------
        seam = verify_seam(handle)
        chk.ok(seam["ok"], "重启后五处并对（合缝 ok）", seam.get("issues"))

        h_after_restart = held_of(handle, BETA, TASK_B1)
        chk.eq(h_after_restart, h_pre,
               f"重启后 task-b1 held 停在前置袋基线 {h_pre}（禁半截 held 上涨，实际 {h_after_restart}）")

        w_die = find_inflight(handle, BETA, DIE_BAG)
        chk.ok(w_die is None, "在途写卷无未完成袋 write-die-yi（事务已回滚）")
        chk.ok(not any(b["bag_id"] == DIE_BAG for b in hold_bags(handle, BETA)),
               "缓冲档无 write-die-yi（口档退回）")
        w_pre = find_inflight(handle, BETA, PRE_BAG)
        chk.ok(w_pre is not None and w_pre["status"] == "挂起保留",
               "前置袋 write-die-pre 重启后仍在且仍挂起保留（既有口档可读）")

        con = sqlite3.connect(str(db_path), timeout=15)
        con.row_factory = sqlite3.Row
        try:
            integ = con.execute("PRAGMA integrity_check").fetchone()[0]
            chk.eq(integ, "ok", "SQLite integrity_check=ok（热日志恢复成功）")
            n_inf = con.execute(
                "SELECT COUNT(*) FROM inflight_writes WHERE bag_id=?", (DIE_BAG,)
            ).fetchone()[0]
            n_hold = con.execute(
                "SELECT COUNT(*) FROM hold_bags WHERE bag_id=?", (DIE_BAG,)
            ).fetchone()[0]
            n_ev = con.execute(
                "SELECT COUNT(*) FROM events WHERE detail LIKE ?", (f"%{DIE_BAG}%",)
            ).fetchone()[0]
            n_pre = con.execute(
                "SELECT COUNT(*) FROM hold_bags WHERE bag_id=? AND status='保留待解冻'",
                (PRE_BAG,),
            ).fetchone()[0]
            chk.eq(n_inf, 0, "直读：inflight_writes 无致命袋残留")
            chk.eq(n_hold, 0, "直读：hold_bags 无致命袋残留")
            chk.eq(n_ev, 0, "直读：events 无致命袋事记（未提交即不存在）")
            chk.eq(n_pre, 1, "直读：前置袋缓冲档完好")
            held_db = con.execute(
                "SELECT writes_held FROM tasks WHERE id=?", (TASK_B1,)
            ).fetchone()[0]
            chk.eq(int(held_db), h_pre, "直读任务表 writes_held 与 API 一致且无半截上涨")
        finally:
            con.close()

        # ---- 7. 同袋号重试 → 干净入账；解冻两袋都写出 ------------------------
        st_retry, _ = write_bag(handle, BETA, TASK_B1, DIE_BAG, 128)
        chk.eq(st_retry, 200, "重启后用同一袋号重试 write-die-yi 成功（袋号未毒化）")
        chk.eq(held_of(handle, BETA, TASK_B1), h_pre + 1,
               "重试后 held 恰好 +1（死尝试零残留，不重复涨）")
        con = sqlite3.connect(str(db_path), timeout=15)
        try:
            n_inf = con.execute(
                "SELECT COUNT(*) FROM inflight_writes WHERE bag_id=?", (DIE_BAG,)
            ).fetchone()[0]
            n_hold = con.execute(
                "SELECT COUNT(*) FROM hold_bags WHERE bag_id=?", (DIE_BAG,)
            ).fetchone()[0]
            chk.eq(n_inf, 1, "重试后致命袋在途行恰好一行")
            chk.eq(n_hold, 1, "重试后缓冲档恰好一行")
        finally:
            con.close()

        thaw_group(handle, BETA)
        for bid in (PRE_BAG, DIE_BAG):
            w = find_inflight(handle, BETA, bid)
            chk.ok(w is not None and w["status"] == "解冻写出",
                   f"解冻后 {bid} 呈解冻写出")
        chk.eq(held_of(handle, BETA, TASK_B1), h_before_pre,
               "全部解冻后 task-b1 held 回到演练前基线")
        seam_final = verify_seam(handle)
        chk.ok(seam_final["ok"], "杀再起演练终态五处并对（合缝 ok）", seam_final.get("issues"))

        ok = chk.summary()
        print("RESULT die_api_mid_write:", "OK" if ok else "FAIL")
        if not ok:
            keep_dir_on_failure = True
            print(f"[diag] 保留现场目录：{workdir}")
        return ok
    except Exception as e:  # noqa: BLE001
        import traceback

        traceback.print_exc()
        print(f"[ERROR] die_api_mid_write 演练异常：{type(e).__name__}: {e}")
        keep_dir_on_failure = True
        print(f"[diag] 保留现场目录：{workdir}")
        return False
    finally:
        if api is not None:
            api.close()
        if not keep_dir_on_failure:
            shutil.rmtree(workdir, ignore_errors=True)


def main() -> int:
    print("\n########## fixtures/die_api_mid_write.py ##########")
    return 0 if run_drill() else 1


if __name__ == "__main__":
    sys.exit(main())
