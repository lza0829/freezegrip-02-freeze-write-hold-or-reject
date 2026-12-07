from __future__ import annotations
from fastapi import APIRouter, HTTPException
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
    try:
        return svc.inject_write(group_id, body.task_id, body.bytes)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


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


@router.get("/事记")
def events():
    with db() as con:
        return rows(con, "SELECT * FROM events ORDER BY id DESC LIMIT 80")


@router.get("/合缝")
def verify():
    return svc.verify()
