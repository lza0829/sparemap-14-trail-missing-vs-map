from __future__ import annotations
from fastapi import APIRouter
from app.db import db
from app.services.remap import list_trail

router = APIRouter()


@router.get("/迁迹")
def trail(media_id: int | None = None):
    with db() as conn:
        return list_trail(conn, media_id)
