"""CreatorFlow FastAPI 应用入口。"""
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.database import engine
from app.api import comment_rpa, prediction
from app.routers import (
    agents,
    matrix,
    mcn,
    memory,
    orchestrator,
    platforms,
    privacy,
    rules,
    settings,
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """应用生命周期：启动时初始化数据库连接池，关闭时释放。"""
    # 启动阶段：连接池由 SQLAlchemy 引擎懒加载管理
    yield
    # 关闭阶段：释放数据库连接池
    await engine.dispose()


app = FastAPI(
    title="CreatorFlow",
    description="博主全链路 AI 数字员工系统 - 多智能体平台",
    version="0.1.0",
    lifespan=lifespan,
)

# CORS 中间件
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 路由注册
app.include_router(orchestrator.router, prefix="/api", tags=["orchestrator"])
app.include_router(agents.router, prefix="/api", tags=["agents"])
app.include_router(platforms.router, prefix="/api", tags=["platforms"])
app.include_router(memory.router, prefix="/api", tags=["memory"])
app.include_router(rules.router, prefix="/api", tags=["rules"])
app.include_router(privacy.router, prefix="/api", tags=["privacy"])
app.include_router(settings.router, prefix="/api", tags=["settings"])
app.include_router(matrix.router, prefix="/api", tags=["matrix"])
app.include_router(mcn.router, prefix="/api", tags=["mcn"])
app.include_router(comment_rpa.router, prefix="/api", tags=["comments"])
app.include_router(prediction.router, prefix="/api", tags=["prediction"])


@app.get("/health")
async def health_check() -> dict:
    """健康检查端点。"""
    return {"status": "ok", "service": "creatorflow-backend"}
