"""task-b1 场景脚本共用的领域操作（基于 _fg_harness 的 HTTP 句柄）。"""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from _fg_harness import ApiHandle, http_request

BETA = "grp-beta"   # 组册乙：后台批处理组乙
ALPHA = "grp-alpha"  # 组册甲：前台服务组甲
TASK_B1 = "task-b1"  # 乙·批跑主线程
TASK_A1 = "task-a1"  # 甲·受理主线程
TASK_A2 = "task-a2"  # 甲·写盘辅线程

BAG_YI = "write-hold-yi"
BAG_JIA = "write-hold-jia"
BAG_BYTES = 128

REJECT_CODE = "FROZEN_WRITE_REJECTED"


def set_dial(api: ApiHandle, mode: str) -> dict[str, Any]:
    """拨冻后写口：mode='keep'（保留档）或 'reject'（拒写档）。"""
    status, payload = api.post("/api/冻后写口/拨档", {"mode": mode})
    if status != 200:
        raise RuntimeError(f"拨档失败 mode={mode}: {status} {payload}")
    return payload


def get_dial(api: ApiHandle) -> dict[str, Any]:
    status, payload = api.get("/api/冻后写口")
    if status != 200:
        raise RuntimeError(f"读取冻后写口失败: {status} {payload}")
    return payload


def freeze_group(api: ApiHandle, gid: str, reason: str = "task-b1 工单演练：组已冻") -> dict:
    status, payload = api.post(f"/api/组/{gid}/挂起", {"reason": reason})
    if status == 400 and isinstance(payload, dict) and "已冻结" in str(payload.get("detail")):
        return payload  # 幂等：已冻
    if status != 200:
        raise RuntimeError(f"冻结 {gid} 失败: {status} {payload}")
    return payload


def thaw_group(api: ApiHandle, gid: str) -> dict:
    status, payload = api.post(f"/api/组/{gid}/解冻")
    if status == 400 and isinstance(payload, dict) and "未冻结" in str(payload.get("detail")):
        return payload  # 幂等：本就未冻
    if status != 200:
        raise RuntimeError(f"解冻 {gid} 失败: {status} {payload}")
    return payload


def freeze_state(api: ApiHandle, gid: str) -> dict | None:
    status, payload = api.get("/api/冻态")
    if status != 200:
        raise RuntimeError(f"读冻态失败: {status} {payload}")
    for row in payload:
        if row.get("group_id") == gid:
            return row
    return None


def ensure_frozen(api: ApiHandle, gid: str) -> None:
    fs = freeze_state(api, gid)
    if not fs or not fs.get("frozen"):
        freeze_group(api, gid)


def ensure_thawed(api: ApiHandle, gid: str) -> None:
    fs = freeze_state(api, gid)
    if fs and fs.get("frozen"):
        thaw_group(api, gid)


def tasks(api: ApiHandle, gid: str) -> dict[str, dict]:
    status, payload = api.get(f"/api/任务?group_id={gid}")
    if status != 200:
        raise RuntimeError(f"读任务表失败: {status} {payload}")
    return {t["id"]: t for t in payload}


def held_of(api: ApiHandle, gid: str, tid: str) -> int:
    return int(tasks(api, gid)[tid]["writes_held"])


def write_bag(
    api: ApiHandle, gid: str, tid: str, bag_id: str, nbytes: int = BAG_BYTES
) -> tuple[int, Any]:
    """经在途写页的冻后写口发一笔写袋，返回 (http_status, body)。"""
    return api.post(
        f"/api/组/{gid}/在途写",
        {"task_id": tid, "bytes": nbytes, "bag_id": bag_id},
        timeout=60,
    )


def inflight_rows(api: ApiHandle, gid: str | None = None) -> list[dict]:
    path = "/api/在途写" + (f"?group_id={gid}" if gid else "")
    status, payload = api.get(path)
    if status != 200:
        raise RuntimeError(f"读在途写失败: {status} {payload}")
    return payload


def find_inflight(api: ApiHandle, gid: str, bag_id: str) -> dict | None:
    for r in inflight_rows(api, gid):
        if r.get("bag_id") == bag_id:
            return r
    return None


def hold_bags(api: ApiHandle, gid: str | None = None) -> list[dict]:
    path = "/api/写袋/缓冲" + (f"?group_id={gid}" if gid else "")
    status, payload = api.get(path)
    if status != 200:
        raise RuntimeError(f"读缓冲档失败: {status} {payload}")
    return payload


def reject_bags(api: ApiHandle, gid: str | None = None) -> list[dict]:
    path = "/api/写袋/拒档" + (f"?group_id={gid}" if gid else "")
    status, payload = api.get(path)
    if status != 200:
        raise RuntimeError(f"读拒档失败: {status} {payload}")
    return payload


def events(api: ApiHandle) -> list[dict]:
    status, payload = api.get("/api/事记")
    if status != 200:
        raise RuntimeError(f"读事记失败: {status} {payload}")
    return payload


def verify_seam(api: ApiHandle) -> dict:
    status, payload = api.get("/api/合缝")
    if status != 200:
        raise RuntimeError(f"读合缝失败: {status} {payload}")
    return payload


def db_connection(api: ApiHandle) -> sqlite3.Connection | None:
    """托管 API 时直接打开其临时库做底层核对；外部 API 无路径则返回 None。"""
    if api.managed is None:
        return None
    path: Path = api.managed.db_path
    con = sqlite3.connect(str(path), timeout=15)
    con.row_factory = sqlite3.Row
    return con


def event_details_for(api: ApiHandle, bag_id: str) -> list[str]:
    """返回含该袋号的事记行文本，每行合并 ``kind｜detail``（类名与详情都可断言）。

    优先走托管库直读（避免 /事记 仅返回最近 80 条被截断）；外部 API 退回列表。
    """
    con = db_connection(api)
    if con is not None:
        try:
            return [
                f"{r['kind']}｜{r['detail']}"
                for r in con.execute(
                    "SELECT kind, detail FROM events WHERE detail LIKE ? ORDER BY id",
                    (f"%{bag_id}%",),
                ).fetchall()
            ]
        finally:
            con.close()
    return [
        f"{e.get('kind', '')}｜{e.get('detail', '')}"
        for e in events(api)
        if bag_id in e.get("detail", "")
    ]
