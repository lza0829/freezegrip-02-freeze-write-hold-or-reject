from __future__ import annotations
import sqlite3

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from app.db import db, rows
from app.services import freeze as svc

router = APIRouter()


class PolicyIn(BaseModel):
    signal_fate: str = "积压待解冻"
    write_fate: str = "挂起保留"
    half_freeze_rollback: bool = True
    cross_group_block: bool = True


class FreezeIn(BaseModel):
    reason: str = ""


class SignalIn(BaseModel):
    task_id: str
    sig: str = "TERM"


class WriteIn(BaseModel):
    task_id: str
    bytes: int = Field(default=64, ge=1, le=1_000_000)
    # 写袋号（如 write-hold-yi）；缺省由服务端生成。同一写袋号唯一。
    bag_id: str | None = Field(default=None, min_length=1, max_length=128)


class DialIn(BaseModel):
    # mode: keep=write_hold_buffer 保留待解冻；reject=write_reject_gate 当场拒写
    mode: str | None = None
    write_fate: str | None = None


@router.get("/组")
def groups():
    return svc.list_groups()


@router.get("/任务")
def tasks(group_id: str | None = None):
    return svc.list_tasks(group_id)


@router.get("/冻态")
def freeze_states():
    with db() as con:
        return rows(con, "SELECT * FROM freeze_state ORDER BY group_id")


@router.get("/策略")
def policy():
    return svc.get_policy()


@router.put("/策略")
def put_policy(body: PolicyIn):
    return svc.save_policy(body.model_dump())


@router.get("/冻后写口")
def write_port_dial():
    """在途写页冻后写口的听法档：当前拨在保留档还是拒写档。"""
    return svc.get_dial()


@router.post("/冻后写口/拨档")
def switch_write_port_dial(body: DialIn):
    if body.mode is not None and body.mode not in ("keep", "reject"):
        raise HTTPException(400, "mode 只能是 keep（保留待解冻）或 reject（当场拒写）")
    if body.write_fate is not None and body.write_fate not in ("挂起保留", "挂起拒写"):
        raise HTTPException(400, "write_fate 只能是 挂起保留 或 挂起拒写")
    return svc.set_dial(mode=body.mode, write_fate=body.write_fate)


@router.post("/组/{group_id}/挂起")
def freeze(group_id: str, body: FreezeIn = FreezeIn()):
    try:
        return svc.freeze_group(group_id, body.reason)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/组/{group_id}/解冻")
def thaw(group_id: str):
    try:
        return svc.thaw_group(group_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/组/{group_id}/信号")
def signal(group_id: str, body: SignalIn):
    try:
        return svc.inject_signal(group_id, body.task_id, body.sig)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.post("/组/{group_id}/在途写")
def write(group_id: str, body: WriteIn):
    """冻后写口（在途写页入口）。

    保留档：200，返回该组最近在途写列表（与底座契约一致）。
    拒写档：409，扁平 JSON 带稳定拒码 FROZEN_WRITE_REJECTED；
            拒档与已拒绝在途写已在事务中落库。
    """
    try:
        outcome = svc.inject_write(group_id, body.task_id, body.bytes, body.bag_id)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    except sqlite3.IntegrityError as e:
        # 同一写袋号重复（未回执重试撞档的相邻情形，本单只保证不重复涨 held）。
        raise HTTPException(
            status_code=409,
            detail={
                "code": "BAG_ID_DUPLICATE",
                "message": f"写袋号已存在，不得重复入账：{body.bag_id}",
                "sqlite": str(e),
            },
        ) from e

    if outcome.get("fate") == "reject":
        payload = {k: v for k, v in outcome.items() if k != "recent"}
        payload["ok"] = False
        payload["recent"] = outcome.get("recent", [])
        return JSONResponse(status_code=409, content=payload)
    return outcome.get("recent", [])


@router.get("/信号")
def signals(group_id: str | None = None):
    with db() as con:
        if group_id:
            return rows(
                con,
                "SELECT * FROM pending_signals WHERE group_id=? ORDER BY id DESC LIMIT 50",
                (group_id,),
            )
        return rows(con, "SELECT * FROM pending_signals ORDER BY id DESC LIMIT 50")


@router.get("/在途写")
def writes(group_id: str | None = None):
    with db() as con:
        if group_id:
            return rows(
                con,
                "SELECT * FROM inflight_writes WHERE group_id=? ORDER BY id DESC LIMIT 50",
                (group_id,),
            )
        return rows(con, "SELECT * FROM inflight_writes ORDER BY id DESC LIMIT 50")


@router.get("/写袋/缓冲")
def hold_bags(group_id: str | None = None):
    """write_hold_buffer 缓冲档账（保留待解冻 / 已解冻写出）。"""
    return svc.list_hold_bag_rows(group_id)


@router.get("/写袋/拒档")
def reject_bags(group_id: str | None = None):
    """write_reject_gate 拒写档账（当场拒写，解冻不补写）。"""
    return svc.list_reject_bag_rows(group_id)


@router.get("/事记")
def events():
    with db() as con:
        return rows(con, "SELECT * FROM events ORDER BY id DESC LIMIT 80")


@router.get("/合缝")
def verify():
    return svc.verify()
