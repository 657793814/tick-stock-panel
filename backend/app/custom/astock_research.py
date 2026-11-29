"""研究数据后端扩展: 研报 / 涨停池 / 事件驱动 / 宏观日历只读查询。

使用后端扩展注册器, 不改 app/main.py。取数与归一化在 services/astock_research,
这里只做参数校验与响应映射; 不落盘、不参与行情能力路由。
"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.extensions import BACKEND_EXTENSION_API_VERSION, BackendExtensionRegistrar
from app.services import astock_research as research

EXTENSION_ID = "official.astock_research"
EXTENSION_API_VERSION = BACKEND_EXTENSION_API_VERSION


def setup(registrar: BackendExtensionRegistrar) -> None:
    router = APIRouter(prefix="/api/astock-research", tags=["astock-research"])

    @router.get("/status")
    def status() -> dict:
        return {
            "source": "astock_research",
            "available": True,
            "kinds": list(research.KINDS),
            "event_kinds": list(research.EVENT_KINDS),
            "pool_kinds": list(research.POOL_KINDS),
        }

    @router.get("/query")
    def query(kind: str, symbol: str | None = None, page: int | None = None,
              size: int | None = None, pool: str | None = None, date: str | None = None,
              event: str | None = None, start: str | None = None, end: str | None = None,
              country: str | None = None, min_importance: int | None = None,
              limit: int | None = None) -> dict:
        params = {
            "symbol": symbol, "page": page, "size": size, "pool": pool, "date": date,
            "event": event, "start": start, "end": end, "country": country,
            "min_importance": min_importance, "limit": limit,
        }
        try:
            return research.query(kind, params)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from None
        except research.ResearchSourceError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None

    registrar.include_router(router)
