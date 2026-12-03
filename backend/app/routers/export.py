from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.db import db
from app.services import export_audit as ea

router = APIRouter()


class PolicyIn(BaseModel):
    mode: str


class ExportIn(BaseModel):
    code: str = "14"
    bag: str = ""
    media_id: int | None = None
    window_kind: str = "短窗"
    start: str | None = None
    end: str | None = None
    since: str | None = None
    lba: int = Field(default=10, ge=0)
    save: bool = True


class MakeKeyIn(BaseModel):
    lba: int = Field(default=10, ge=0)
    payload: str = "本题关键行-逻10（页面造迁写）"


@router.get("/导出/听法")
def export_policy():
    with db() as conn:
        return ea.get_policy(conn)


@router.post("/导出/听法")
def set_export_policy(body: PolicyIn):
    with db() as conn:
        return ea.set_policy(conn, body.mode)


@router.get("/导出/盘点")
def export_inventory(lba: int = 10, media_id: int | None = None):
    with db() as conn:
        return ea.inventory(conn, lba=lba, media_id=media_id)


@router.post("/导出/窗口")
def export_window(body: ExportIn):
    with db() as conn:
        return ea.build_export(conn, **body.model_dump())


@router.get("/导出/记录")
def export_records():
    with db() as conn:
        return ea.list_records(conn)


@router.get("/导出/记录/{code}")
def export_record(code: str):
    with db() as conn:
        rec = ea.get_record(conn, code)
        if rec is None:
            raise HTTPException(404, f"导出记 {code} 不在")
        return rec


@router.post("/导出/造关键迁写")
def make_key_migration(body: MakeKeyIn):
    with db() as conn:
        return ea.ensure_key_migration(conn, lba=body.lba, payload=body.payload)
