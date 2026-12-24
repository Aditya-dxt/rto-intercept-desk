from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.db.models import BrandConfig

router = APIRouter(prefix="/api/brands", tags=["brands"])


class BrandConfigUpdate(BaseModel):
    tone: str = Field(default="casual", pattern="^(casual|formal)$")
    allow_prepaid: bool = True
    allow_address_update: bool = True
    languages: list[str] = Field(default_factory=lambda: ["en", "hinglish", "hi", "ta"])
    sender_name: str = Field(default="Dellivery Support", min_length=1, max_length=120)


@router.get("")
async def list_brand_configs(request: Request) -> dict[str, Any]:
    async with request.app.state.session_maker() as session:
        rows = list(
            (await session.execute(select(BrandConfig).order_by(BrandConfig.brand.asc())))
            .scalars()
            .all()
        )
    return {
        "items": [
            {
                "brand": r.brand,
                "tone": r.tone,
                "allow_prepaid": r.allow_prepaid,
                "allow_address_update": r.allow_address_update,
                "languages": r.languages,
                "sender_name": r.sender_name,
                "updated_at": r.updated_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.put("/{brand}")
async def upsert_brand_config(
    brand: str, body: BrandConfigUpdate, request: Request
) -> dict[str, Any]:
    clk = request.app.state.clock
    now = clk.now_ist()
    async with request.app.state.session_maker() as session:
        cfg = await session.get(BrandConfig, brand)
        if cfg is None:
            cfg = BrandConfig(
                brand=brand,
                tone=body.tone,
                allow_prepaid=body.allow_prepaid,
                allow_address_update=body.allow_address_update,
                languages=body.languages,
                sender_name=body.sender_name,
                updated_at=now,
            )
            session.add(cfg)
        else:
            cfg.tone = body.tone
            cfg.allow_prepaid = body.allow_prepaid
            cfg.allow_address_update = body.allow_address_update
            cfg.languages = body.languages
            cfg.sender_name = body.sender_name
            cfg.updated_at = now
        await session.commit()

    request.app.state.ops_bus.publish("brand_updated", {"brand": brand})
    return {
        "brand": brand,
        "tone": body.tone,
        "allow_prepaid": body.allow_prepaid,
        "allow_address_update": body.allow_address_update,
        "languages": body.languages,
        "sender_name": body.sender_name,
        "updated_at": now.isoformat(),
    }
